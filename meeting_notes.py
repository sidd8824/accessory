"""Extract complete, cited planning updates. Unknown clauses defer to the general extractor."""
import re
from speech_facts import DAY, NUM, INVALID_OWNER, normalize

CLOCK = rf"({DAY}) (?:at )?((?:1[0-2]|0?[1-9]):[0-5]\d [AP]M)"
PERSON = r"[A-Z][a-zA-Z'’-]{1,35}"
TASK = re.compile(
    rf"({PERSON}|I) (?:will|shall) ((?:finish|prepare|handle|research|review|deliver|submit|complete|"
    rf"check|build|design|test|write|update|implement) [\w -]{{2,85}}?)(?: (?:on|by) {CLOCK})?", re.I)
BUDGET = re.compile(r"(?:initially,? )?(?:our |the )?(?:initial )?budget was (₹[\d,]*\d),? but "
                    r"we (?:decided|agreed) to (increase|decrease|reduce|raise|lower) it to (₹[\d,]+)", re.I)
EVENT = re.compile(rf"((?:our |the )?(?:next )?[\w -]{{0,32}}meeting) (?:is |was )?(?:scheduled |set )?for {CLOCK}", re.I)
MOVE = re.compile(rf"(?:actually,? )?(?:let['’]s |please )?(?:move|shift|reschedule) (?:it|the meeting) to {CLOCK}", re.I)
REMIND = re.compile(r"(?:also,? )?remind me (\w+) (hours?|minutes?) before (?:the |my )?([\w -]{2,45}) deadline", re.I)


def clauses(lines):
    parts = []
    for line in lines:
        text = normalize(line["text"].strip())
        text = re.sub(r"\bI['’]ll\b", "I will", text, flags=re.I)
        text = re.sub(r"(?<![:\d])(\d{1,2})\s*([ap])\.?m\.?", lambda m: f"{m[1]}:00 {m[2].upper()}M.", text, flags=re.I)
        for part in re.split(r"(?<=[.!?])\s+|(?<= [AP]M)\s+(?=[A-Z])|,? and (?=[A-Z][\w'-]+ will )", text):
            part = part.strip().rstrip(".")
            if not part:
                continue
            if parts and re.search(r"\b(?:budget was|will \w+ the)$", parts[-1][0], re.I):
                prev, evidence = parts[-1]
                first = evidence[-1]
                if first != line:
                    if line["id"] != first["id"]+1 or line.get("speaker") != first.get("speaker"):
                        return []
                    if line.get("start_ms", 0) - first.get("end_ms", 0) > 1500:
                        return []
                    evidence.append(line)
                parts[-1] = (prev + " " + re.sub(r"^(?:ah|uh|um),? ", "", part, flags=re.I), evidence)
            else:
                parts.append((part, [line]))
    return parts


def extract(lines, questions):
    if len(lines) < 2 or len(lines) > 50:
        return
    result = dict(notes=[], actions=[], schedule=[], corrections=[], engine="Meeting rules")
    if questions:
        result["questions"] = []
    event = None
    last_event_line = None
    reminders = []
    for text, evidence in clauses(lines):
        ids = [line["id"] for line in evidence]
        if re.search(r"\b(if|unless|not|never|maybe|possibly|except|instead|cancel|don't|or)\b", text, re.I):
            return
        change = MOVE.fullmatch(text)
        if change and event:
            if (evidence[0].get("speaker") != last_event_line.get("speaker")
                    or evidence[0].get("start_ms", 0) - last_event_line.get("end_ms", 0) > 4000):
                return
            event["when"] = " at ".join(change.groups())
            event["line_ids"] = list(dict.fromkeys(event["line_ids"] + ids))
            event.update(uncertain=True, reason="Check the revised time. It replaces the earlier meeting.")
            continue
        event = None
        if match := EVENT.fullmatch(text):
            event = dict(text=match[1], when=f"{match[2]} at {match[3]}", line_ids=ids)
            if any(l.get("warnings") for l in evidence):
                event.update(uncertain=True, reason="Confirm the meeting time.")
            result["schedule"].append(event)
            last_event_line = evidence[-1]
        elif match := BUDGET.fullmatch(text):
            old, direction, new = match.groups()
            if not all(re.fullmatch(r"₹(?:\d+|\d{1,3}(?:,\d{3})+)", v) for v in (old, new)):
                return
            a, b = (int(v[1:].replace(",", "")) for v in (old, new))
            if a == b or (b > a) != (direction.lower() in ("increase", "raise")):
                return
            result["notes"].append(dict(title="Budget decision", text=f"₹{b:,} (initially ₹{a:,})",
                financial=True, uncertain=True, reason="Confirm the revised budget.", line_ids=ids))
        elif match := TASK.fullmatch(text):
            owner, work, day, clock = match.groups()
            if re.search(r"\b(?:will|by|and|until|deadline|on|before|after)\b", work, re.I):
                return
            if owner.lower() == "i":
                owner = evidence[0].get("speaker") or "I (speaker)"
                if not owner.startswith("Speaker "):
                    owner = "I (speaker)"
            elif not owner[0].isupper() or owner.casefold() in INVALID_OWNER:
                return
            work = re.sub(r"^(\w+) the ", r"\1 ", work)
            reason = next((w for l in evidence for w in (l.get("warnings") or []) if isinstance(w, str)
                           and w.startswith(("Check owner spelling", "Check name:"))), None)
            if owner.startswith("Speaker "):
                reason = None
            task = dict(text=work[0].upper()+work[1:], owner=owner, deadline=f"{day} at {clock}" if day else None, line_ids=ids)
            if reason or day or any(l.get("warnings") for l in evidence):
                task.update(uncertain=True, reason=reason or "Check the assignment and deadline.")
            result["actions"].append(task)
        elif match := REMIND.fullmatch(text):
            reminders.append((match, ids))
        elif text.endswith("?"):
            if questions:
                question = re.sub(r"^(?:one |the )?question (?:we still need to answer )?is[:,]? ", "", text, flags=re.I)
                result["questions"].append(dict(text=question[0].upper()+question[1:], line_ids=ids))
        elif re.fullmatch(rf"(?:Yesterday,? |Today,? )?{PERSON} and I discussed [\w -]{{2,90}}", text):
            item = dict(title="Discussion", text=text+".", line_ids=ids)
            if any(l.get("warnings") for l in evidence):
                item.update(uncertain=True, reason="Verify the participant’s name.")
            result["notes"].append(item)
        else:
            return
    for match, ids in reminders:
        count, unit, subject = match.groups()
        count = NUM.get(count.lower(), int(count) if count.isascii() and count.isdigit() and len(count) <= 3 else 0)
        lead = count * (60 if unit.lower().startswith("hour") else 1)
        def key(value):
            return re.sub(r"\b(back|front)[ -]end\b", r"\1end", value.casefold()).split()
        def matches_subject(work):
            target, tokens = key(subject), key(work)
            return target and any(tokens[i:i+len(target)] == target for i in range(len(tokens)))
        matches = [t for t in result["actions"] if t["deadline"] and matches_subject(t["text"])]
        if len(matches) != 1 or not 0 < lead <= 1440 or "lead_minutes" in matches[0]:
            return
        task = matches[0]
        task.update(lead_minutes=lead, uncertain=True, reason="Check the deadline and requested reminder.")
        task["line_ids"] = list(dict.fromkeys(task["line_ids"]+ids))
    if result["actions"] and (result["schedule"] or reminders or any(i.get("financial") for i in result["notes"])):
        return result
