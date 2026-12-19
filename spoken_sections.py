"""Cited cross-segment facts for explicit corrections, allocations and broken sentences."""
import re

from speech_facts import DAY, DAYS, HOURS, INVALID_OWNER, WORDS, before, before_minutes, normalize, number, structured_facts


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
    result = (budget(text, cite) or corrected_meeting(text, cite, lines)
              or revised_schedule(text, cite) or reassignment_and_postponement(text, cite)
              or team_assignments(text, cite) or timed_task(text, cite))
    if result:
        out = dict(notes=[], actions=[], schedule=[], corrections=[])
        if questions:
            out["questions"] = []
        out.update(result)
        return out


TEEN_TY = {13: 30, 14: 40, 15: 50, 16: 60, 17: 70, 18: 80, 19: 90}
CLOCK_RE = r"(?:1[0-2]|[1-9])(?::[0-5]\d)?\s*[ap]\.?m\.?"
NO_INVITE_RE = re.compile(
    r"(?:please )?(?:do not|don['’]t|never) send (?:any |the |that |this )?"
    r"(?:invitations?|invites?|progress |status |follow-up )?(?:e-?mails?|messages?|replies?|invitations?|invites?)?(?: yet)?[.!]?",
    re.I,
)


def _std_clock(raw):
    text = normalize(raw.strip(" .")).upper()
    m = re.fullmatch(r"(\d{1,2})(?::(\d\d))?\s*([AP])\.?M\.?", text)
    if not m:
        return None
    return f"{int(m[1])}:{m[2] or '00'} {m[3]}M"


def _clean_breaks(text):
    # Stitch mid-clause ASR period splits without altering character indices in original text.
    text = re.sub(r"\bby\.\s+(?=" + DAY + r"\b)", "by ", text, flags=re.I)
    text = re.sub(r"\bhas been\.\s+(?=postponed|pushed|moved|rescheduled|delayed)", "has been ", text, flags=re.I)
    text = re.sub(r"\buntil next\.\s+(?=" + DAY + r"\b)", "until next ", text, flags=re.I)
    text = re.sub(r"\b(?:on|at)\.\s+(?=" + DAY + r"|\d)", lambda m: m[0].replace(".", ""), text, flags=re.I)
    return text


def revised_schedule(text, cite):
    """Handle chained meeting time revisions, minute/hour prep deadlines, and no-send rules."""
    cleaned = re.sub(r"(?<=\S)\.\s+(?=(?:on|at)\s+(?:" + DAY + r"|\d)|[ap]\.?m\b)", " ", text, flags=re.I)
    head = re.match(
        r"(?:a )?schedule(?:d)? a meeting with (?P<person>(?:Professor|Prof\.?|Dr\.?|Mr\.?|Ms\.?|Mrs\.?)\s+[A-Z][a-zA-Z'-]+|[A-Z][a-zA-Z'-]+(?:\s+(?!On\b|At\b|In\b|For\b|To\b|By\b)[A-Z][a-zA-Z'-]+)?)",
        cleaned, re.I,
    )
    if not head:
        return
    final = re.search(
        rf"(?:let['’]s\s+)?(?:finalize|finalise|confirm|set it for|make it finally)\s+(?P<day>{DAY})\s+at\s+(?P<clock>{CLOCK_RE})",
        cleaned[head.end():], re.I,
    )
    if not final:
        return
    # Require at least one rejected/revised earlier day or time so simple single schedules stay on normal path.
    between = cleaned[head.end():head.end() + final.start()]
    if not re.search(rf"\b(?:actually|wait|won['’]t work|not|instead|make it)\b", between, re.I):
        return
    person = " ".join(head["person"].split())
    day = DAYS.get(final["day"], final["day"].title())
    clock = _std_clock(final["clock"])
    if not clock:
        return
    final_end = head.end() + final.end()
    # Map citation onto full meeting+revision span.
    span_obj = re.match(r".+", text)
    sched_cite = cite(span_obj)
    # Narrow schedule citation to lines up through finalization if possible.
    m_final_orig = re.search(rf"(?:finalize|finalise|confirm)\s+{re.escape(final['day'])}", text, re.I)
    if m_final_orig:
        sched_cite = cite(re.match(r".{" + str(min(len(text), m_final_orig.end() + 25)) + r"}", text, re.S))
    schedule = [dict(text=f"Meeting with {person}", when=f"{day} {clock}", status="Confirmed", **sched_cite)]
    actions, notes = [], []
    tail = cleaned[final_end:].strip(" .,")
    prep = re.search(
        rf"prepare (?:the )?(?P<work>[\w -]{{2,40}}?)(?:[.,]\s*(?:ah|uh|um)?[.,]?\s*|\s+)"
        rf"(?P<qty>\d+|(?:{WORDS})(?:[ -](?:{WORDS})){{0,2}})\s+(?P<unit>minutes?|mins?|hours?|hrs?)\s+before (?:the )?meeting",
        tail, re.I,
    )
    if prep:
        raw_qty = prep["qty"].strip().lower()
        qty = int(raw_qty) if raw_qty.isdigit() else number(raw_qty.replace("-", " ").split())
        if not qty or qty <= 0:
            return
        is_hour = prep["unit"].lower().startswith("h")
        mins = qty * 60 if is_hour else qty
        deadline = before_minutes(clock, mins)
        unit_label = ("hour" if qty == 1 else "hours") if is_hour else ("minute" if qty == 1 else "minutes")
        act = dict(
            text=f"prepare {prep['work'].strip()} · {qty} {unit_label} before {clock}",
            owner=None,
            deadline=deadline,
            status="Confirmed",
            **cite(span_obj),
        )
        if not is_hour and qty in TEEN_TY:
            alt = TEEN_TY[qty]
            act.update(
                uncertain=True,
                status="Review",
                reason=f"Calculated {deadline} from {qty} minutes before {clock}. Check {qty} vs {alt} minutes ({before_minutes(clock, alt)}) against the audio.",
            )
        actions.append(act)
        tail = (tail[:prep.start()] + " " + tail[prep.end():]).strip(" .,")
    if tail:
        no_send = NO_INVITE_RE.fullmatch(tail)
        if not no_send:
            return
        notes.append(dict(title="Do not send", text=tail.rstrip(".") + ".", status="Confirmed", **cite(span_obj)))
    return dict(notes=notes, actions=actions, schedule=schedule)


def reassignment_and_postponement(text, cite):
    """Capture explicit owner reassignments, continuations and postponed milestones cleanly."""
    cleaned = _clean_breaks(text)
    if not re.search(r"\b(?:postponed|pushed|rescheduled|delayed|busy with|continue working)\b", cleaned, re.I):
        return
    if re.search(r"\b(?:budget|rupees|monthly|subscription)\b|₹", cleaned, re.I):
        return
    sentences = [s.strip() for s in re.split(r"(?<=[.!?।])\s+", cleaned) if s.strip()]
    if not sentences or len(sentences) > 6:
        return
    notes, actions, schedule = [], [], []
    span_obj = re.match(r".+", text, re.S)
    for sent in sentences:
        plain = sent.rstrip(".! ")
        # Reassignment: "[Actually,] <Old> is busy with <reason>, so <New> will <work> [now]"
        reassign = re.fullmatch(
            r"(?:Actually,?\s+)?(?P<old>[A-Z][a-zA-Z'-]+) is (?P<status>busy with|away for|unavailable due to|unavailable with|out for) "
            r"(?P<reason>[^,]+?),\s*so (?P<new>[A-Z][a-zA-Z'-]+) will (?P<work>.+?)(?:\s+now)?",
            plain, re.I,
        )
        if reassign and reassign["old"].casefold() not in INVALID_OWNER and reassign["new"].casefold() not in INVALID_OWNER:
            old, new = reassign["old"], reassign["new"]
            reason_txt = f"{old} is {reassign['status']} {reassign['reason'].strip()}"
            work = reassign["work"].strip()
            topic_work = re.sub(r"^(?:handle|work on|take over|manage|lead)\s+", "", work, flags=re.I)
            m_pos = re.search(re.escape(new), text)
            c = cite(m_pos) if m_pos else cite(span_obj)
            notes.append(dict(
                title="Reassignment",
                text=f"{new} takes over {topic_work} ({reason_txt})",
                status="Confirmed",
                reassigned_from=old,
                reassigned_to=new,
                **c,
            ))
            actions.append(dict(text=work, owner=new, deadline=None, status="Confirmed", **c))
            continue
        # Continuation: "<Owner> will continue [working on] <work>"
        cont = re.fullmatch(r"(?P<owner>[A-Z][a-zA-Z'-]+) will (?P<work>continue .+?)", plain)
        if cont and cont["owner"].casefold() not in INVALID_OWNER:
            m_pos = re.search(re.escape(cont["owner"]), text)
            c = cite(m_pos) if m_pos else cite(span_obj)
            actions.append(dict(text=cont["work"].strip(), owner=cont["owner"], deadline=None, status="Confirmed", **c))
            continue
        # Postponement: "[The] <subject> has been postponed until [next] <day>"
        post = re.fullmatch(
            rf"(?:The )?(?P<subject>[A-Za-z][\w -]{{1,60}}?) (?:has been |is |was )?"
            rf"(?P<verb>postponed|pushed|moved|rescheduled|delayed) (?:until|to|till) "
            rf"(?P<when>(?:next |this )?(?:{DAY}|tomorrow|next week)(?:\s+at\s+{CLOCK_RE})?)",
            plain, re.I,
        )
        if post:
            subj = post["subject"].strip()
            subj_title = subj[0].upper() + subj[1:]
            when = f"Postponed until {post['when'].strip()}"
            m_pos = re.search(re.escape(subj[:12]), text, re.I)
            c = cite(m_pos) if m_pos else cite(span_obj)
            schedule.append(dict(text=subj_title, when=when, status="Confirmed", **c))
            continue
        return
    if actions or schedule or notes:
        return dict(notes=notes, actions=actions, schedule=schedule)


def team_assignments(text, cite):
    """Split multi-person assignment lists without leaking a trailing deadline onto earlier owners."""
    cleaned = _clean_breaks(text)
    if re.search(r"\b(?:actually|instead|not|never|maybe|probably|postponed|busy|budget|rupees)\b|₹|\?", cleaned, re.I):
        return
    intro = re.match(r"^(?P<intro>[^?!]{4,180}?\b(?:are|is) working on [\w -]{2,60})\.\s*", cleaned, re.I)
    body = cleaned[intro.end():] if intro else cleaned
    clauses = [c.strip(" .,") for c in re.split(r"(?:\.\s+|,\s+and\s+|\s+and\s+(?=[A-Z][a-zA-Z'-]+\s+will\b)|,\s+(?=[A-Z][a-zA-Z'-]+\s+will\b))", body) if c.strip(" .,")]
    if len(clauses) < 2:
        return
    actions, schedule = [], []
    span_obj = re.match(r".+", text, re.S)
    for clause in clauses:
        m = re.fullmatch(
            rf"(?P<owner>[A-Z][a-zA-Z'-]+) will (?P<work>(?:handle|design|complete|finish|build|work on|review|prepare|deliver|submit|lead|manage|test|write|fix|update|develop) [\w -]{{2,100}}?)"
            rf"(?:\s+by\s+(?P<day>{DAY}))?",
            clause, re.I,
        )
        if not m or m["owner"].casefold() in INVALID_OWNER:
            return
        owner = m["owner"][0].upper() + m["owner"][1:]
        work = m["work"].strip()
        day = DAYS.get(m["day"], m["day"].title()) if m["day"] else None
        m_pos = re.search(re.escape(owner) + r"\s+will\b", text)
        c = cite(m_pos) if m_pos else cite(span_obj)
        actions.append(dict(text=work, owner=owner, deadline=day, status="Confirmed", **c))
        if day:
            schedule.append(dict(text=f"{owner} · {work}", when=day, status="Confirmed", **c))
    notes = []
    if intro:
        c = cite(re.match(r".{" + str(min(len(text), len(intro["intro"]) + 1)) + r"}", text, re.S))
        notes.append(dict(title="Project team", text=intro["intro"].strip() + ".", status="Confirmed", **c))
    return dict(notes=notes, actions=actions, schedule=schedule)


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
