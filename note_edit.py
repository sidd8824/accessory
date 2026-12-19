"""Apply voice or typed review commands to a draft note."""
import json
import re
from http.client import HTTPException

from speech_facts import before_minutes

CONFIRM_RE = re.compile(
    r"^(?:yes,?\s*)?(?:confirm(?: all| it| note| this)?|looks? good|all (?:good|correct|fine|right)|"
    r"save(?: it| note| this| all)?|approve(?: all| it)?|done|ok(?:ay)?(?:,?\s*save(?: it)?)?|"
    r"haan(?:,?\s*(?:theek|thik|sahi) hai)?|(?:theek|thik|sahi) hai|save karo|confirm karo|"
    r"हाँ(?:,?\s*ठीक है)?|ठीक है|सही है)[.!। ]*$",
    re.I,
)
DISCARD_RE = re.compile(
    r"^(?:discard(?: it| note| draft| this)?|delete(?: this)? note|cancel(?: this)? note|drop it|"
    r"mat save karo|delete karo)[.!। ]*$",
    re.I,
)
ORDINALS = {"first": 1, "1st": 1, "second": 2, "2nd": 2, "third": 3, "3rd": 3,
            "fourth": 4, "4th": 4, "fifth": 5, "5th": 5, "last": -1}


def _recalc_minutes(item, old_text, new_text):
    """Recalculate relative prep deadlines when the user fixes e.g. 19 minutes -> 90 minutes."""
    m = re.search(r"(\d+)\s+minutes?\s+before\s+(\d{1,2}:\d\d\s*[AP]M)", item.get("text", ""), re.I)
    if not m:
        return
    mins = int(m[1])
    clock = m[2].upper()
    if not re.search(r" [AP]M$", clock):
        clock = re.sub(r"([AP]M)$", r" \1", clock)
    new_deadline = before_minutes(clock, mins)
    detail = item.get("detail") or ""
    if re.search(r"\d{1,2}:\d\d\s*[AP]M", detail, re.I):
        item["detail"] = re.sub(r"\d{1,2}:\d\d\s*[AP]M", new_deadline, detail, count=1, flags=re.I)
    elif not detail:
        item["detail"] = new_deadline
    item["uncertain"] = False
    item["status"] = "Confirmed"
    item.pop("reason", None)


def _format_rupee(raw):
    clean = re.sub(r"[^\d]", "", raw)
    if not clean:
        return raw
    return f"₹{int(clean):,}"


def _deterministic(title, items, command):
    cmd = command.strip().strip("।.")
    if not cmd:
        return dict(action="unclear", title=title, items=items, summary="No edit command provided.")
    if CONFIRM_RE.fullmatch(cmd):
        confirmed = [dict(it, uncertain=False, status="Confirmed") for it in items]
        for it in confirmed:
            it.pop("reason", None)
        return dict(action="confirm", title=title, items=confirmed, summary="Confirmed all items.")
    if DISCARD_RE.fullmatch(cmd):
        return dict(action="discard", title=title, items=[], summary="Discarded draft note.")

    # Rename title
    ren = re.fullmatch(r"(?:rename|change|set)(?: the)? title to (.+)", cmd, re.I)
    if ren:
        new_title = ren[1].strip().strip("\"'")
        return dict(action="edit", title=new_title, items=items, summary=f"Renamed title to “{new_title}”.")

    # Remove / delete item by index or ordinal
    rem = re.fullmatch(r"(?:delete|remove)(?: the)? (?:item\s+#?(\d+)|(\w+) item)", cmd, re.I)
    if rem:
        idx = int(rem[1]) if rem[1] else ORDINALS.get((rem[2] or "").lower())
        if idx is not None and items:
            pos = len(items) - 1 if idx == -1 else idx - 1
            if 0 <= pos < len(items):
                removed = items[pos]
                kept = [it for i, it in enumerate(items) if i != pos]
                return dict(action="edit", title=title, items=kept,
                            summary=f"Removed item: {removed.get('text', '')[:60]}.")

    # Add item
    add = re.fullmatch(r"add (?:a )?(note|task|action|schedule|reminder)[: ]+(.+)", cmd, re.I)
    if add:
        kind_map = {"note": "Notes", "task": "Action items", "action": "Action items",
                    "schedule": "Schedule", "reminder": "Schedule"}
        kind = kind_map[add[1].lower()]
        text = add[2].strip()
        next_items = [*items, dict(kind=kind, text=text, detail="", status="Confirmed", uncertain=False)]
        return dict(action="edit", title=title, items=next_items, summary=f"Added {kind.lower()}: {text}.")

    # Replace / change X to Y
    rep = re.fullmatch(
        r"(?:change|replace|fix|update|correct)\s+(.+?)\s+(?:to|with)\s+(.+)", cmd, re.I
    )
    if rep:
        old, new = rep[1].strip().strip("\"'"), rep[2].strip().strip("\"'")
        pattern = re.compile(re.escape(old), re.I)
        changed = False
        updated = [dict(it) for it in items]
        # Label -> amount edit (e.g. "change marketing to 15000", "change subscription to 1500")
        if not re.search(r"\d", old) and re.fullmatch(r"(?:₹\s*)?[\d,]+(?:\s*(?:rupees?|rs\.?|inr))?", new, re.I):
            rupee = _format_rupee(new)
            for copy in updated:
                if pattern.search(copy.get("text", "") + " " + copy.get("title", "")):
                    if re.search(r"₹[\d,]+|amount unresolved", copy.get("text", ""), re.I):
                        copy["text"] = re.sub(r"₹[\d,]+|amount unresolved", rupee, copy["text"], count=1, flags=re.I)
                        copy["uncertain"] = False
                        copy["status"] = "Confirmed"
                        copy.pop("reason", None)
                        changed = True
                        break
            if changed:
                return dict(action="edit", title=title, items=updated, summary=f"Updated {old} to {rupee}.")
        updated = []
        for it in items:
            copy = dict(it)
            hit = False
            for field in ("text", "detail", "title"):
                val = copy.get(field)
                if isinstance(val, str) and pattern.search(val):
                    copy[field] = pattern.sub(lambda _: new, val)
                    hit = True
            if hit:
                changed = True
                copy["uncertain"] = False
                copy["status"] = "Confirmed"
                copy.pop("reason", None)
                _recalc_minutes(copy, old, new)
            updated.append(copy)
        new_title = pattern.sub(lambda _: new, title) if pattern.search(title) else title
        if new_title != title:
            changed = True
        if changed:
            res = dict(action="edit", title=new_title, items=updated, summary=f"Updated “{old}” to “{new}”.")
            if re.fullmatch(r"[A-Z][a-z]{2,29}", old) and re.fullmatch(r"[A-Z][a-z]{2,29}", new):
                res["learned_pair"] = [old, new]
            return res

    return None


def apply_edit(data, request=None):
    if not isinstance(data, dict):
        raise ValueError("Expected an edit request.")
    title = str(data.get("title") or "").strip()[:160]
    items = data.get("items")
    command = str(data.get("command") or "").strip()
    if not isinstance(items, list) or len(items) > 40 or not command or len(command) > 600:
        raise ValueError("Provide a valid note and edit command.")
    clean_items = [dict(it) for it in items if isinstance(it, dict) and isinstance(it.get("text"), str)]

    fast = _deterministic(title, clean_items, command)
    if fast:
        return fast

    if request is None:
        from recording import _ollama_json
        request = _ollama_json

    schema = {
        "type": "object",
        "properties": {
            "action": {"type": "string", "enum": ["edit", "confirm", "discard", "unclear"]},
            "title": {"type": "string"},
            "summary": {"type": "string"},
            "edits": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "index": {"type": "integer"},
                        "text": {"type": "string"},
                        "detail": {"type": "string"},
                        "remove": {"type": "boolean"},
                    },
                    "required": ["index", "text", "detail", "remove"],
                    "additionalProperties": False,
                },
            },
        },
        "required": ["action", "title", "summary", "edits"],
        "additionalProperties": False,
    }
    compact = [dict(index=i, kind=it.get("kind", "Notes"), title=it.get("title") or "",
                    text=it.get("text", ""), detail=it.get("detail") or "")
               for i, it in enumerate(clean_items)]
    body = {
        "model": "qwen3:4b",
        "stream": False,
        "think": False,
        "format": schema,
        "options": {"temperature": 0, "num_ctx": 4096, "num_predict": 600},
        "messages": [
            {"role": "system", "content": (
                "Apply the user's English, Hindi or Hinglish review command to the draft note items. "
                "Return action='confirm' if user approves/confirms, 'discard' if user rejects the whole note, "
                "'edit' with only the changed item indices in edits, or 'unclear' if the command doesn't match. "
                "Never invent facts not in the command or existing items."
            )},
            {"role": "user", "content": json.dumps({"title": title, "items": compact, "command": command}, ensure_ascii=False)},
        ],
    }
    try:
        raw = request("/api/chat", 25, body)
        if not raw.get("done") or raw.get("done_reason") != "stop":
            raise ValueError("incomplete")
        plan = json.loads(raw["message"]["content"])
    except (OSError, HTTPException, ValueError, KeyError, TypeError):
        return dict(action="unclear", title=title, items=clean_items,
                    summary="Could not apply that command automatically. Try saying 'change X to Y' or edit inline.")

    act = plan["action"]
    if act == "confirm":
        confirmed = [dict(it, uncertain=False, status="Confirmed") for it in clean_items]
        for it in confirmed:
            it.pop("reason", None)
        return dict(action="confirm", title=plan["title"] or title, items=confirmed, summary=plan["summary"] or "Confirmed.")
    if act == "discard":
        return dict(action="discard", title=title, items=[], summary=plan["summary"] or "Discarded.")
    if act != "edit":
        return dict(action="unclear", title=title, items=clean_items, summary=plan["summary"] or "No changes made.")

    removed = set()
    updated = [dict(it) for it in clean_items]
    for change in plan["edits"]:
        idx = change["index"]
        if not 0 <= idx < len(updated):
            continue
        if change["remove"]:
            removed.add(idx)
            continue
        if change["text"].strip():
            updated[idx]["text"] = change["text"].strip()
        updated[idx]["detail"] = change["detail"].strip()
        updated[idx]["uncertain"] = False
        updated[idx]["status"] = "Confirmed"
        updated[idx].pop("reason", None)
        _recalc_minutes(updated[idx], "", "")
    kept = [it for i, it in enumerate(updated) if i not in removed]
    return dict(action="edit", title=(plan["title"].strip() or title), items=kept,
                summary=plan["summary"] or "Applied your edit.")
