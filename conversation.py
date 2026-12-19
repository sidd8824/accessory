"""Extract independently supported clauses while preserving context for the rest."""
import re

from spoken_sections import sections
from speech_facts import DAY, INVALID_OWNER, normalize, structured_facts, NUM

BOUNDARY = re.compile(r"(?<!\bDr)(?<!\bMr)(?<!\bMs)(?<!\b[ap]\.)(?<=[?!।。;.])\s+(?=\S)", re.I)
FILLER = re.compile(r"(?:quick update|just an update|good point|एक सवाल है|एक प्रश्न है|one question|ek doubt hai|ek sawaal hai|yes|okay|ok|haan|हाँ|hmm|thanks|thank you)[.!।]*", re.I)
NO_SEND = re.compile(r"(?:please )?(?:do not|don['’]t|never) send (?:the |that |this |an? )?(?:progress |status |follow-up )?(?:e-?mail|message|reply)(?: yet)?[.!]?", re.I)
CONFLICT = re.compile(r"\b(?:actually|cancel|instead|ignore|correction|make that|sorry|earlier|revised|"
                      r"rescheduled|maybe|unless|possibly|tentative|perhaps|if|not|never|nahi|no longer)\b|नहीं|मत ", re.I)
ROMAN_TASK = re.compile(r"([A-Z][a-zA-Z'-]+) (.{2,90}?) (?:karega|karegi|karenge|karegaa|karegee)$")
HINDI_TASK = re.compile(r"([\u0900-\u097f]+) (.{2,90}?(?:ेगा|ेगी|ेंगी|ेंगे))$")
WHEN = re.compile(rf"(?P<day>{DAY})\s+(?:(?:at|ko)\s+)?(?P<time>noon|midnight|"
                  r"(?:[01]?\d|2[0-3]):[0-5]\d(?:\s*[ap]\.?m\.?)?|(?:1[0-2]|0?[1-9])\s*[ap]\.?m\.?)(?!\w)", re.I)
QUANTITY = re.compile(r"[₹£$€]\s*\d|\d+(?:\.\d+)?\s*(?:kg|km|litres?|liters?|metres?|meters?|grams?|rupees?)\b", re.I)
SEPARATE = re.compile(r"\s+(?:and|aur|और)\s+|,\s+(?!\d)", re.I)
GROUPS = ("notes", "actions", "schedule", "questions", "corrections")


def _clauses(sentence):
    chunks = SEPARATE.split(sentence.rstrip(" .।。"))
    if len(chunks) > 1 and any(all(pattern.search(normalize(c)) for c in chunks)
                               for pattern in (WHEN, QUANTITY, ROMAN_TASK, HINDI_TASK)):
        return chunks
    return [sentence]


TIME_QUESTIONS = (
    re.compile(r"(?:when (?:is|are|was|will be)|what time (?:is|are|does)) (?:the )?(.+)", re.I),
    re.compile(r"(.+?) (?:kab|kitne baje)(?: (?:hai|hoga|hogi|rakha|rakhi|shuru hai))?", re.I),
    re.compile(r"(.+?) (?:कब|कितने बजे)(?: (?:है|होता है|होगा|होगी|रखा|रखी))?"),
)


def question_subject(question):
    """Only link an explicit single-event time question to its immediate answer."""
    for pattern in TIME_QUESTIONS:
        hit = pattern.fullmatch(re.sub(r"^(?:and|aur|और) ", "", question.strip().rstrip("?"), flags=re.I))
        if hit:
            name = re.sub(r" (?:start|begin|take place)$", "", hit[1], flags=re.I).strip()
            if (not name or len(name.split()) > 8 or name.lower() in {"it", "that", "this", "we", "they"}
                    or re.search(r"[,/&]|\b(?:or|and|ya|aur|if|maybe|not)\b|और|या |नहीं", name, re.I)):
                return
            return name


def _normalize_clock(phrase):
    # ASR may separate the letters or omit the period in a clock suffix.
    text = normalize(phrase.strip(" .।。"))
    return re.sub(r"(?<=\d)\s*([ap])(?:\.\s*|\s+)m\.?(?!\w)",
                  lambda m: " " + m[1].upper() + "M", text, flags=re.I)


def _simple(phrase, line, question, question_line=None):
    text = _normalize_clock(phrase)
    base = {"line_ids":[line["id"]]}
    if line.get("warnings") or line.get("speaker") in ("Mixed / unclear", "Unclear"):
        base.update(uncertain=True, reason="Check this detail against the recording.")
    text = re.sub(r"\b(" + "|".join(k for k,v in NUM.items() if 0 < v <= 12) + r") (?=[ap]\.?m\b)",
                  lambda m: str(NUM[m[1].lower()]) + " ", text, flags=re.I)
    full_name = re.fullmatch(r"([A-Z][a-z]+) ([A-Z][a-z]+) (will .+)", text)
    if full_name and all(w.casefold() not in INVALID_OWNER | {"if","unless","the","only","do","no","when","then"}
                         for w in full_name.groups()[:2]):
        single = structured_facts([dict(line, text=full_name[2] + " " + full_name[3])], False)
        if single and len(single["actions"]) == 1 and not single["notes"] and not single["schedule"]:
            task = single["actions"][0]
            task.update(owner=full_name[1] + " " + full_name[2], uncertain=True,
                        reason="Check whether the spoken name is one word or two.")
            return "actions", task
    if NO_SEND.fullmatch(text):
        return "notes", dict(base, title="Do not send", text=phrase)
    if CONFLICT.search(text):
        return
    if re.fullmatch(r"Initially,? [\w -]+ was supposed to [\w -]+,? but [\w '’-]+", text, re.I):
        return "notes", dict(base, title="Previous plan", text=phrase)
    if re.fullmatch(r"Let[’']s (?:explore|discuss|review) (?:that|this|it) later", text, re.I):
        return "notes", dict(base, title="Deferred", text=phrase)
    if re.fullmatch(r"[A-Z][\w'-]+ will only work on [\w -]+", text) and not re.search(
            r"\b(?:and|by|until|on Monday|or|then|except)\b", text, re.I):
        owner, work = text.split(" will ", 1)
        if owner.casefold() not in INVALID_OWNER:
            return "actions", dict(base, owner=owner, text=work, deadline=None)
    hindi_time = re.search(r"(?:सोमवार|मंगलवार|बुधवार|गुरुवार|शुक्रवार|शनिवार|रविवार) (?:सुबह|दोपहर|शाम|रात) "
                           r"(?:[\d:]+|एक|दो|तीन|चार|पाँच|पांच|छह|सात|आठ|नौ|दस|ग्यारह|बारह) बजे", text)
    if hindi_time and hindi_time[0] == text:
        # Use the same adjacent-question and citation checks as an English clock.
        times = [hindi_time]
    else:
        times = list(WHEN.finditer(text))
    if hindi_time and hindi_time[0] != text:
        subject = text.replace(hindi_time[0], "").strip()
        if subject and subject != "है":
            return "schedule", dict(base, text=subject, when=hindi_time[0])
    action = ROMAN_TASK.fullmatch(text) or HINDI_TASK.fullmatch(text)
    if (action and action[1].casefold() not in INVALID_OWNER
            and not re.search(r"\b(?:aur|karega|karegi|will)\b|और|करेगा|करेगी|बजे|सोमवार|मंगलवार|बुधवार|गुरुवार|शुक्रवार|शनिवार|रविवार", text[:action.start(2)] + action[2].rsplit(" ", 1)[0])):
        return "actions", dict(base, text=action[2], owner=action[1], deadline=None)
    if len(times) == 1:
        hit = times[0]
        if hit.re is WHEN and re.search(r"\bby\s*$", text[:hit.start()], re.I):
            prefix = text[:hit.start()].strip()
            timed = structured_facts([dict(line, text=prefix + " " + hit["day"])], False)
            if timed and len(timed["actions"]) == 1 and not timed["notes"] and not timed["schedule"]:
                task = timed["actions"][0]
                if any("Possible missing speech" in w for w in line.get("warnings", [])):
                    task.update(uncertain=True, reason="Verify the deadline. Overlapping speech may have joined two events.")
                else:
                    task["deadline"] = hit[0]
                return "actions", task
        subject = re.sub(r"\b(?:on|at|ko|is|hai)$", "", text[:hit.start()].strip(), flags=re.I).strip()
        rest = text[hit.end():].strip()
        if rest and rest.lower() not in ("hai", "है"):
            return
        moved = re.fullmatch(r"(?:(?:the )?[a-z]+ )?(?:moved|rescheduled) it to", subject, re.I)
        if moved:
            original = re.fullmatch(r"is (?:the )?(.+?) (?:still )?(?:on )?" + WHEN.pattern + r"\?", normalize(question), re.I)
            if not original or not question_subject("When is " + original[1] + "?"):
                return
            subject = original[1]
        if (not subject or moved) and question:
            subject = subject or question_subject(question)
            if not subject:
                return
            if question_line and question_line["id"] != line["id"]:
                base["line_ids"].insert(0, question_line["id"])
                if question_line.get("warnings") or question_line.get("speaker") in ("Mixed / unclear", "Unclear"):
                    base.update(uncertain=True, reason="Check the question against the recording.")
        if subject:
            return "schedule", dict(base, text=subject, when=hit[0])
    if re.fullmatch(r"I(?:['’]ll| will) be there", text, re.I):
        return "notes", dict(base, title="Attendance reply", text=phrase)
    if re.fullmatch(r"(?:let['’]s |please )?(?:leave|keep|put) (?:the )?[\w -]+ on hold", text, re.I):
        return "notes", dict(base, title="On hold", text=phrase)
    if ((QUANTITY.search(text) or re.search(r"रुपये|[०-९]", text)) and len(text) <= 240):
        return "notes", dict(base, text=text, title="Amounts and units")
    if re.search(r"^(?:i prefer|please (?:do not|don't)|my preference is|we decided|we agreed)\b", text, re.I):
        return "notes", dict(base, text=phrase, title="Preference or decision")
    return None


def extract(lines, questions):
    """Return verified templates and residual segments. No splitting across corrections."""
    found = {k: [] for k in GROUPS if questions or k != "questions"}
    remaining = []
    unanswered = False
    report = sections(lines, questions)
    if report:
        return report, []
    repair = corrected_statement(lines, questions)
    if repair:
        return repair, []
    if len(lines) == 1:
        resolved = dialogue(lines[0], questions)
        if resolved:
            return resolved, []
    parts = [part for line in lines for part in BOUNDARY.split(line["text"].strip())]
    # A stand-alone prohibition is a note. Keep competing instructions together
    # for contextual review if any other clause could authorize sending.
    blocked = any(NO_SEND.fullmatch(p) for p in parts)
    if blocked and any(not NO_SEND.fullmatch(p) and re.search(
            r"\b(?:send|forward|email|mail|reply|dispatch|deliver)\b", p, re.I) for p in parts):
        return found, lines
    if any(CONFLICT.search(part) and not UNKNOWN.fullmatch(part) and not NO_SEND.fullmatch(part)
           for part in parts):
        return found, lines
    question, question_line = "", None
    for index, line in enumerate(lines):
        unused = []
        if question and question_line:
            start, end = line.get("start_ms"), question_line.get("end_ms")
            if (not isinstance(start, int) or not isinstance(end, int) or not 0 <= start-end <= 4000
                    or question_line["id"]+1 != line["id"]):
                question = ""
        parts = BOUNDARY.split(line["text"].strip())
        # Keep adjacent clauses together when a relative deadline depends on its meeting.
        i = 0
        while i < len(parts):
            phrase = parts[i]
            i += 1
            if i < len(parts) and not phrase.endswith("?"):
                joined = structured_facts([dict(line, text=phrase + " " + parts[i])], questions)
                if joined:
                    for group in found:
                        found[group].extend(joined.get(group, []))
                    i += 1
                    question = ""
                    continue
            if question and UNKNOWN.fullmatch(phrase):
                unanswered = True
                question = ""
                continue
            if not phrase or FILLER.fullmatch(phrase):
                question = ""
                continue
            if phrase.endswith("?"):
                question, question_line = phrase, line
                follow = re.fullmatch(r"And the ([\w -]+)\?", phrase, re.I)
                if (follow and index >= 2 and i == 1 and found["schedule"]
                        and question_subject(lines[index-2]["text"])
                        and found["schedule"][-1]["line_ids"] == [lines[index-2]["id"], lines[index-1]["id"]]
                        and isinstance(line.get("start_ms"), int) and isinstance(lines[index-1].get("end_ms"), int)
                        and 0 <= line["start_ms"] - lines[index-1]["end_ms"] <= 4000):
                    question = "When is " + follow[1] + "?"
                if (follow and i >= 3 and question_subject(parts[i-3]) and found["schedule"]
                        and found["schedule"][-1]["when"].casefold() == _normalize_clock(parts[i-2]).casefold()):
                    question = "When is " + follow[1] + "?"
                if questions:
                    item = dict(text=phrase, line_ids=[line["id"]])
                    if line.get("warnings"):
                        item.update(uncertain=True, reason="Check the wording of the question.")
                    found["questions"].append(item)
                continue
            if questions and question and re.fullmatch(r"No, nobody has[.]*", phrase, re.I):
                item = dict(text=question + " " + phrase, title="Reply", line_ids=[line["id"]])
                if line.get("warnings") or line != question_line:
                    item.update(uncertain=True, reason="Check this reply against the question.")
                if line != question_line:
                    item["line_ids"].insert(0, question_line["id"])
                found["notes"].append(item)
                question = ""
                continue
            evidence = line.get("task_evidence")
            scoped = line
            if (isinstance(evidence, dict) and evidence.get("transcript") == line["text"]
                    and isinstance(evidence.get("phrases"), list) and phrase in evidence["phrases"]
                    and len(line.get("warnings", [])) == 1
                    and re.fullmatch(r"Whisper Turbo and (?:Small|Base) support this reading[.] Check against Qwen[.]",
                                     str(line["warnings"][0]))):
                scoped = dict(line, warnings=[])
            phrase = re.sub(r"^(?:yes|haan|हाँ|okay|no),\s*", "", phrase, flags=re.I)
            phrase = re.sub(r"^So (?=[A-Z][\w'-]+ will )", "", phrase)
            if phrase.lower().startswith("but ") and question:
                phrase = phrase[4:]
            for clause in _clauses(phrase):
                exact = structured_facts([dict(scoped, text=clause)], questions)
                if exact:
                    for group in found:
                        found[group].extend(exact.get(group, []))
                    continue
                fact = _simple(clause, scoped, question, question_line)
                if fact:
                    found[fact[0]].append(fact[1])
                else:
                    unused.append(clause)
            question = ""
        if unused:
            remaining.append(dict(line, text=" ".join(unused)))
    if not unanswered and (not any(found.values()) or (remaining and not any(
            found[g] for g in ("notes", "schedule", "actions")))):
        return {k: [] for k in found}, lines
    return found, remaining

# Explicit repairs are kept verbatim only when the replacement stands on its own.
# Never turn an unlabelled replacement ("sorry, 4") into a fact without its subject.
REPAIR = re.compile(r"(?:\b(?:sorry|correction|make that|revised|actually|i mean|correct that to)\b|माफ़? करना)[:, ]+", re.I)
UNKNOWN = re.compile(r"^(?:i (?:don['’]t know(?: yet)?|do not know(?: yet)?|have not heard back)|i(?: am|['’]m) not sure(?: yet)?|(?:abhi )?pata nahi(?:n)?|still open|not sure(?: yet)?|"
                     r"पता नहीं|अभी पता नहीं|let me think|good point,? still open)[.।!]*$", re.I)


def corrected_statement(lines, questions):
    if len(lines) != 1:
        return
    line = lines[0]
    parts = BOUNDARY.split(line["text"].strip())
    statements = [p for p in parts if not p.endswith("?")]
    if not statements:
        return
    # A final independent correction can supersede a question or a tentative
    # guess. Do not discard unrelated earlier decisions, instructions or tasks.
    intro = statements[:-1]
    if intro and (len(intro) > 1 or not re.fullmatch(
            r"(?:(?:i )?(?:thought|guessed|assumed|read the wrong|misread) .+|[^.?!]{1,60} confirm karo)[.।]?",
            intro[0], re.I) or re.search(r"\b(?:will|must|shall|and|also|deadline|by)\b", intro[0], re.I)):
        return
    clause = re.sub(r"^(?:yes|haan|हाँ),\s*", "", statements[-1], flags=re.I)
    replacement = _final_value(clause, line)
    if replacement:
        group, item = replacement
        out = {k: [] for k in GROUPS if questions or k != "questions"}
        out[group].append(item)
        if questions:
            out["questions"] = [dict(text=p, line_ids=[line["id"]]) for p in parts if p.endswith("?")]
        if line.get("warnings") or line.get("speaker") in ("Mixed / unclear", "Unclear"):
            for items in out.values():
                for value in items:
                    value.update(uncertain=True, reason="Check the correction against the recording.")
        return out
    repairs = list(REPAIR.finditer(clause))
    if len(repairs) != 1 or len(clause) > 300 or re.search(r"\b(?:will|shall|must|deadline|before|after|until|by|meeting)\b", clause, re.I):
        return
    repair = repairs[0]
    corrected = clause[repair.end():].strip()
    if (len(corrected.split()) < 3 or CONFLICT.search(corrected)
            or re.search(r"\b(?:will|shall|before|after|instead|or|might|except|don't|cannot)\b|[:₹$£€]?\d+:\d+", corrected, re.I)
            or re.search(r"\b(?:and|also|plus|aur)\b|और", clause[:repair.start()], re.I)):
        return
    if not re.search(r"\d|\b(?:final|confirmed|is|hai)\b|पर|है", corrected, re.I):
        return
    out = {k: [] for k in GROUPS if questions or k != "questions"}
    out["notes"].append(dict(title="Spoken correction", text=corrected, line_ids=[line["id"]]))
    if questions:
        out["questions"] = [dict(text=p, line_ids=[line["id"]]) for p in parts if p.endswith("?")]
    if line.get("warnings"):
        for items in out.values():
            for item in items:
                item.update(uncertain=True, reason="Confirm the correction against the recording.")
    return out


def _final_value(clause, line):
    """Resolve an explicit contrast only if the positive side stands alone."""
    text = clause.strip(" .।")
    if len(text) > 300 or re.search(r"\b(?:unless|maybe|perhaps|possibly|might|if|will|must|could|would)\b", text, re.I):
        return
    confirmation = re.fullmatch(r"(.+?\b(?:confirmed|verified|identified|selected|chose)\s+.+?)\s+instead", text, re.I)
    contrast = re.fullmatch(r"([^,]+),\s*(?:not\s+([^,]+)|([^,]+)\s+(?:nahi|nahin|नहीं))", text, re.I)
    if confirmation:
        current = confirmation[1]
    elif contrast:
        current, rejected = contrast[1], contrast[2] or contrast[3]
        if (len(rejected.split()) > 5 or re.search(r"\b(?:and|or|but|only|until|before|after|sure|yet|confirmed|final|anymore|now|really|necessarily|possible|available|today|tomorrow)\b", rejected, re.I)
                or re.search(r"\b(?:not|never|nahi|no|was|were|thought)\b|नहीं", current, re.I)):
            return
        if WHEN.search(normalize(current)):
            if not re.fullmatch(r"(?:\d{1,2}(?::\d\d)?\s*[ap]m|\d{1,2}:\d\d)", normalize(rejected), re.I):
                return
            return _simple(current, line, "")
        # Require a repeated label on numeric corrections, or a named
        # alternative to an explicit outcome.
        if re.search(r"\d", rejected):
            labels = set(re.findall(r"[a-zA-Z]{3,}", current.lower())) & set(re.findall(r"[a-zA-Z]{3,}", rejected.lower()))
            if not labels or not re.search(r"\d", current):
                return
        elif not (re.search(r"\b(?:won|selected|chose|approved|confirmed|assigned|named)\b", current, re.I)
                  and re.fullmatch(r"[A-Z][\w'-]*(?: [A-Z][\w'-]*)?", rejected)):
            return
    else:
        return
    if len(current.split()) < 3 or CONFLICT.search(current):
        return
    return "notes", dict(text=current, title="Correction", line_ids=[line["id"]])


def dialogue(line, questions):
    """Consume a complete question and explicit answer, never a partial match."""
    parts = BOUNDARY.split(line["text"].strip())
    if not 2 <= len(parts) <= 5 or not parts[0].endswith("?"):
        return
    out = {k: [] for k in GROUPS if questions or k != "questions"}
    source = dict(line_ids=[line["id"]])
    if line.get("warnings") or line.get("speaker") in ("Mixed / unclear", "Unclear"):
        source.update(uncertain=True, reason="Check the answer against the recording.")
    first = parts[0]
    total = len(parts)
    while parts and parts[0].endswith("?"):
        q = parts.pop(0)
        if questions:
            out["questions"].append(dict(source, text=q))
    if not parts:
        return
    answer = re.sub(r"^(?:nahi|nahin|नहीं|no),\s+", "", parts[0], flags=re.I)
    if answer != parts[0]:
        topic = re.fullmatch(r"([\w -]{1,50}) ka daily (?:rent|rate|price) kitna hai\?", first, re.I)
        quote = re.fullmatch(r"(?:vendor|supplier|seller) ne ₹([\d,]+) se ₹([\d,]+) per day bola hai[.]?", answer, re.I)
        if (topic and quote and total <= 3 and (first == q or re.fullmatch(r"[\w ]+ se [\w ]+ (?:hazaar|hazar|thousand)\?", q, re.I)) and len(parts) == 1 and not CONFLICT.search(topic[1])
                and not re.search(r"\b(?:aur|ya|and|or)\b", topic[1], re.I)
                and all(re.fullmatch(r"\d{1,9}|\d{1,3}(?:,\d{3}){1,2}", n) for n in quote.groups())
                and int(quote[1].replace(",", "")) <= int(quote[2].replace(",", ""))):
            out["notes"].append(dict(source, title="Quoted daily rate", text=topic[1] + " · " + answer))
            return out
        tasks = [_simple(p, line, "") for p in [answer, *parts[1:]]]
        if all(t and t[0] == "actions" for t in tasks):
            out["actions"] = [t[1] for t in tasks]
            return out
        if len(parts) == 2 and re.fullmatch(r".{1,70} (?:band hai|is closed)[.।]?", answer, re.I) and re.search(r"\bfinal\b", parts[1], re.I):
            if not CONFLICT.search(parts[1]) and re.fullmatch(r"[\w ]+ (?:hai|is open)[.।]?", parts[1], re.I):
                out["notes"] = [dict(source, title="Update", text=p) for p in (answer, parts[1])]
                return out
    if (len(parts) == 2 and re.fullmatch(r"(?:we did, but )?[\w'-]+ is (?:away|unavailable)\.", parts[0], re.I)
            and re.search(r" instead[.]?$", parts[1], re.I)):
        task = structured_facts([dict(line, text=re.sub(r" instead[.]?$", "", parts[1], flags=re.I))], False)
        if task and len(task["actions"]) == 1 and not task["notes"] and not task["schedule"]:
            out["actions"] = task["actions"]
            out["notes"].append(dict(source, title="Availability", text=parts[0]))
            return out


def unresolved_replies(lines):
    """Find direct replies independently of the extraction/model path."""
    previous = None
    for line in lines:
        for part in BOUNDARY.split(line["text"].strip()):
            if previous and UNKNOWN.fullmatch(part):
                question, origin = previous
                end, start = origin.get("end_ms"), line.get("start_ms")
                if origin is line or (origin["id"] + 1 == line["id"] and isinstance(end, int)
                                      and isinstance(start, int) and 0 <= start - end <= 4000):
                    yield question, origin, part, line
            previous = (part, line) if part.endswith("?") else None


def preserve_replies(result, lines):
    """Attach a quoted uncertainty to its question without inferring yes or no."""
    if "questions" not in result:
        return
    for question, origin, reply, line in unresolved_replies(lines):
        item = next((q for q in result["questions"] if q["text"] == question
                     and origin["id"] in q.get("line_ids", []) and not q.get("answer")), None)
        if item is None:
            item = dict(text=question, line_ids=[origin["id"]])
            result["questions"].append(item)
        item.update(answer=reply, status="Unresolved")
        if line["id"] not in item["line_ids"]:
            item["line_ids"].append(line["id"])
        if any(l.get("warnings") or l.get("speaker") in ("Unclear", "Mixed / unclear") for l in (origin, line)):
            item.update(uncertain=True, reason="Check the question and its reply together.")
