"""Cited cross-segment facts for explicit corrections, allocations and broken sentences."""
import re

from speech_facts import DAY, DAYS, HOURS, INVALID_OWNER, WORDS, before, normalize, number, structured_facts


def joined(lines):
    parts, ranges = [], []
    pos = 0
    for line in lines:
        part = normalize(line["text"].strip())
        ranges.append((pos, pos + len(part), line))
        parts.append(part)
        pos += len(part) + 1

    def cite(match, reason=""):
        evidence = [l for a,b,l in ranges if a < match.end() and b > match.start()]
        item = dict(line_ids=[l["id"] for l in evidence])
        if reason or any(l.get("warnings") or l.get("speaker") in ("Mixed / unclear", "Unclear") for l in evidence):
            item.update(uncertain=True, reason=reason or "Check this detail against the cited audio.")
        return item
    return " ".join(parts), cite


def amount(raw):
    clean = raw.strip().lower().strip("₹").strip()
    if re.fullmatch(r"\d{1,9}|\d{1,3}(?:,\d{3}){1,2}", clean):
        return int(clean.replace(",", ""))
    return number(clean.replace("-", " ").split())


MONEY = rf"(?:₹?[\d,]+|(?:{WORDS})(?:[ -](?:{WORDS})){{0,10}})"
BUDGET = re.compile(
    rf"(?:हमारा |our )?(?:initial|original|इनीशियल|शुरुआती) (?:budget|बजट) (?:was )?({MONEY})"
    rf"(?: था)?[, ]+(?:लेकिन अब|but (?:now )?|now) *(?:the )?(?:final|फाइनल) (?:approved |अप्रोव्ड )?"
    rf"(?:budget|बजट) (?:is )?({MONEY})(?: है)?[.।, ]+", re.I)
ALLOCATION = re.compile(rf"(?:(?:इसमें से|of which|and|और|आह) )*({MONEY}) (?:for )?([\w\u0900-\u097f-]+)"
                        r"(?: के लिए)?(?: हैं)?[.।, ]*", re.I)
RECURRING = re.compile(rf"(?:the )?(monthly|weekly|annual|yearly) ([a-z -]{{2,50}}) (?:is|was) (₹\d+(?:,\d{3})*)"
                       rf"(?:,? not[.]? ({MONEY}))?[.]?", re.I)


def budget(text, cite):
    head = BUDGET.match(text)
    if not head or "₹" not in head[0]:
        return
    initial, final = map(amount, head.groups())
    if initial is None or final is None:
        return
    notes = [dict(title="Approved budget", text=f"₹{final:,} approved (initially ₹{initial:,})", **cite(head))]
    pos, total, labels = head.end(), 0, set()
    while pos < len(text):
        item = ALLOCATION.match(text, pos)
        if not item:
            break
        value, label = amount(item[1]), item[2]
        if value is None or label.casefold() in labels or label.lower() in ("not","or","if","maybe","and"):
            return
        total += value
        labels.add(label.casefold())
        notes.append(dict(title="Allocation", text=f"{label} · ₹{value:,}", **cite(item)))
        pos = item.end()
    if len(labels) < 2:
        return
    notes[0]["line_ids"] = list(dict.fromkeys(i for entry in notes for i in entry["line_ids"]))
    if any(entry.get("uncertain") for entry in notes):
        notes[0].update(uncertain=True, reason="Check the budget and individual allocations.")
    if total != final:
        for entry in notes:
            entry.update(uncertain=True, reason=f"Allocations total ₹{total:,}. Approved budget is ₹{final:,}. Check the difference.")
    else:
        notes[0]["text"] += f" · allocations total ₹{total:,}"
    if pos < len(text):
        cost = RECURRING.fullmatch(text, pos)
        if not cost or amount(cost[3]) is None or (cost[4] and amount(cost[4]) is None):
            return
        notes.append(dict(title="Recurring cost", text=f"{cost[2]} · {cost[3]} {cost[1].lower()}", **cite(cost)))
    return dict(notes=notes)


# Negation must be part of the time contrast, never a cancellation of the meeting.
MEETING = re.compile(
    rf"(?:(?:हाँ|haan|hey|hi) [^ ,]+[, ]+)?(?:कल |आज )?(?:जो )?"
    rf"(?P<person>(?:प्रोफेसर |डॉक्टर |Professor |Dr[.]? ){{1,2}}[^ ,]+) के साथ मीटिंग है (?:वो )?"
    rf"(?P<day>{DAY}) (?:को )?\d{{1,2}}[ :]\d{{2}} [ap]m (?:पे |पर )?(?:नही|नहीं|nahi)[,. ]+"
    r"(?:actually |बल्कि )?(?P<clock>(?:1[0-2]|[1-9]):[0-5]\d [ap]m)(?: (?:पे |पर )?है)?[.।, ]*", re.I)
OFFSET = re.compile(r"([\w\u0900-\u097f-]+) (?:मीटिंग से )?(\S+) घंटे पहले (?:रेडी|तैयार) (?:होनी चाहिए|करनी है)[.।, ]*")
RESERVE = re.compile(r"([\w\u0900-\u097f-]+) के लिए (₹\d+(?:,\d{3})*) reserve रखना[.।, ]*")


def corrected_meeting(text, cite, lines):
    event = MEETING.match(text)
    if not event:
        return
    clock = event["clock"].upper()
    day = DAYS.get(event["day"], event["day"].title())
    person = re.sub(r"^(\S+) \1 ", r"\1 ", event["person"])
    reason = "Confirm the name and corrected weekday and time."
    for line in lines:
        suggestion = line.get("surname_candidate")
        if (isinstance(suggestion, dict) and isinstance(suggestion.get("suggested"), str)
                and re.fullmatch(r"[A-Z][a-z]{1,40}", suggestion["suggested"])
                and person.split()[-1] == suggestion.get("heard")):
            person = person.split()[0] + " " + suggestion["suggested"] + " (check surname)"
            reason += " Whisper and Qwen disagree on the surname."
    schedule = [dict(text="Meeting with " + person, when=day+" "+clock, **cite(event, reason))]
    pos, actions, notes = event.end(), [], []
    offset = OFFSET.match(text, pos)
    if offset:
        hours = HOURS.get(offset[2])
        if not hours:
            return
        pos = offset.end()
        evidence = cite(offset, "Calculated from the corrected meeting time.")
        evidence["line_ids"] = list(dict.fromkeys(schedule[0]["line_ids"] + evidence["line_ids"]))
        actions.append(dict(text=f"{offset[1]} ready · {hours} hours before {clock}",
                            deadline=before(clock, hours), owner=None, **evidence))
    reserve = RESERVE.match(text, pos)
    if reserve:
        if amount(reserve[2]) is None:
            return
        notes.append(dict(text=f"{reserve[2]} for {reserve[1]}", title="Reserve",
                          **cite(reserve, "Check the reserve against the spoken amount.")))
        pos = reserve.end()
    if pos < len(text):
        tail = re.compile(r".+").fullmatch(text,pos)
        if not tail:
            return
        ids = cite(tail)["line_ids"]
        rest = [l for l in lines if l["id"] in ids]
        if normalize(" ".join(l["text"].strip() for l in rest)) != tail[0]:
            return
        result = structured_facts(rest, False)
        if not result or not result["actions"] or result["notes"] or result["schedule"]:
            return
        actions.extend(result["actions"])
    return dict(notes=notes, actions=actions, schedule=schedule)


def sections(lines, questions):
    if (len(lines) > 30 or len({l.get("speaker") for l in lines}) > 1
            or any(isinstance(a.get("end_ms"),int) and isinstance(b.get("start_ms"),int)
                   and b["start_ms"] - a["end_ms"] > 4000 for a,b in zip(lines, lines[1:]))):
        return
    text, cite = joined(lines)
    if len(text) > 3000 or "?" in text:
        return
    result = budget(text, cite) or corrected_meeting(text, cite, lines) or timed_task(text, cite)
    if result:
        out = dict(notes=[], actions=[], schedule=[], corrections=[])
        if questions:
            out["questions"] = []
        out.update(result)
        return out


# An ASR pause may insert a full stop immediately after "will" or before "on".
TIMED_TASK = re.compile(
    rf"(?P<owner>[A-Z][a-zA-Z'-]+) will[.]? (?P<work>(?:review|submit|prepare|check|present|finish|test|"
    rf"complete|call|meet|deliver|discuss) [\w '-]{{1,120}}?)[.]? on (?P<time>(?:{DAY}) at "
    r"(?:1[0-2]|[1-9])(?::[0-5]\d)? [ap]\.?m\.?)\.?", re.I)


def timed_task(text, cite):
    split = re.search(r"^.{1,160}? (?:are|is) working on [\w -]+[.] ", text, re.I)
    task = TIMED_TASK.fullmatch(text, split.end() if split else 0)
    if (not task or task["owner"].casefold() in INVALID_OWNER
            or re.search(r"\b(?:unless|if|maybe|not|never|actually|instead|but|should|might|cancel|or|by|and|will)\b",
                         task["work"], re.I)):
        return
    if split and re.search(r"[.?!]|\b(?:not|maybe|unless|if|will)\b", split[0][:-2], re.I):
        return
    work = task["work"][0].lower() + task["work"][1:]
    when = re.sub(r"([ap])\.?m\.?$", lambda m: m[1].upper()+"M", task["time"], flags=re.I)
    return dict(notes=[dict(title="Project", text=split[0].strip(), **cite(split))] if split else [],
                actions=[dict(text=work, owner=task["owner"], deadline=when, **cite(task))],
                schedule=[dict(text=f"{task['owner']} · {work}", when=when, **cite(task))])
