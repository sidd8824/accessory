"""Extract independently supported clauses while preserving context for the rest."""
import re

from speech_facts import DAY, INVALID_OWNER, normalize, structured_facts, NUM

BOUNDARY = re.compile(r"(?<!\bDr)(?<!\bMr)(?<!\bMs)(?<!\b[ap]\.)(?<=[?!।。;.])\s+(?=\S)", re.I)
FILLER = re.compile(r"(?:quick update|just an update|good point|एक सवाल है|एक प्रश्न है|one question|ek sawaal hai|yes|okay|ok|haan|हाँ|hmm|thanks|thank you)[.!।]*", re.I)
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
    re.compile(r"(.+?) (?:kab|kitne baje)(?: (?:hai|hoga|hogi|rakha|rakhi|hoga hai|shuru hai))?", re.I),
    re.compile(r"(.+?) (?:कब|कितने बजे)(?: (?:है|होता है|होगा|होगी|रखा|रखी))?"),
)


def question_subject(question):
    """Only link an explicit single-event time question to its immediate answer."""
    for pattern in TIME_QUESTIONS:
        hit = pattern.fullmatch(question.strip().rstrip("?"))
        if hit:
            name = re.sub(r" (?:start|begin|take place)$", "", hit[1], flags=re.I).strip()
            if (not name or len(name.split()) > 8 or name.lower() in {"it", "that", "this", "we", "they"}
                    or re.search(r"[,/&]|\b(?:or|and|ya|aur|if|maybe|not)\b|और|या |नहीं", name, re.I)):
                return
            return name


def _simple(phrase, line, question, question_line=None):
    text = normalize(phrase.strip(" .।。"))
    base = {"line_ids":[line["id"]]}
    if line.get("warnings") or line.get("speaker") in ("Mixed / unclear", "Unclear"):
        base.update(uncertain=True, reason="Check this detail against the recording.")
    text = re.sub(r"\b(" + "|".join(k for k,v in NUM.items() if 0 < v <= 12) + r") (?=[ap]\.?m\b)",
                  lambda m: str(NUM[m[1].lower()]) + " ", text, flags=re.I)
    if CONFLICT.search(text):
        return
    hindi_time = re.search(r"(?:सोमवार|मंगलवार|बुधवार|गुरुवार|शुक्रवार|शनिवार|रविवार) (?:सुबह|दोपहर|शाम|रात) "
                           r"(?:[\d:]+|एक|दो|तीन|चार|पाँच|पांच|छह|सात|आठ|नौ|दस|ग्यारह|बारह) बजे", text)
    if hindi_time:
        subject = text.replace(hindi_time[0], "").strip()
        if subject and subject != "है":
            return "schedule", dict(base, text=subject, when=hindi_time[0])
    action = ROMAN_TASK.fullmatch(text) or HINDI_TASK.fullmatch(text)
    if (action and action[1].casefold() not in INVALID_OWNER
            and not re.search(r"\b(?:aur|karega|karegi|will)\b|और|करेगा|करेगी|बजे|सोमवार|मंगलवार|बुधवार|गुरुवार|शुक्रवार|शनिवार|रविवार", text[:action.start(2)] + action[2].rsplit(" ", 1)[0])):
        return "actions", dict(base, text=action[2], owner=action[1], deadline=None)
    times = list(WHEN.finditer(text))
    if len(times) == 1:
        hit = times[0]
        subject = re.sub(r"\b(?:on|at|ko|is|hai)$", "", text[:hit.start()].strip(), flags=re.I).strip()
        rest = text[hit.end():].strip()
        if rest and rest.lower() not in ("hai", "है"):
            return
        if not subject and question:
            subject = question_subject(question)
            if not subject:
                return
            if question_line and question_line["id"] != line["id"]:
                base["line_ids"].insert(0, question_line["id"])
                if question_line.get("warnings") or question_line.get("speaker") in ("Mixed / unclear", "Unclear"):
                    base.update(uncertain=True, reason="Check the question against the recording.")
        if subject:
            return "schedule", dict(base, text=subject, when=hit[0])
    if ((QUANTITY.search(text) or re.search(r"रुपये|[०-९]", text)) and len(text) <= 240):
        return "notes", dict(base, text=text, title="Amounts and units")
    if re.search(r"^(?:i prefer|please (?:do not|don't)|my preference is|we decided|we agreed)\b", text, re.I):
        return "notes", dict(base, text=phrase, title="Preference or decision")
    return None


def extract(lines, questions):
    """Return verified templates and residual segments. No splitting across corrections."""
    found = {k: [] for k in GROUPS if questions or k != "questions"}
    remaining = []
    repair = corrected_statement(lines, questions)
    if repair:
        return repair, []
    if any(CONFLICT.search(part) and not UNKNOWN.fullmatch(part)
           for line in lines for part in BOUNDARY.split(line["text"].strip())):
        return found, lines
    question, question_line = "", None
    for line in lines:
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
                question = ""
                continue
            if not phrase or FILLER.fullmatch(phrase):
                continue
            if phrase.endswith("?"):
                question, question_line = phrase, line
                if questions:
                    item = dict(text=phrase, line_ids=[line["id"]])
                    if line.get("warnings"):
                        item.update(uncertain=True, reason="Check the wording of the question.")
                    found["questions"].append(item)
                continue
            phrase = re.sub(r"^(?:yes|haan|हाँ|okay|no),\s*", "", phrase, flags=re.I)
            if phrase.lower().startswith("but ") and question:
                phrase = phrase[4:]
            for clause in _clauses(phrase):
                exact = structured_facts([dict(line, text=clause)], questions)
                if exact:
                    for group in found:
                        found[group].extend(exact.get(group, []))
                    continue
                fact = _simple(clause, line, question, question_line)
                if fact:
                    found[fact[0]].append(fact[1])
                else:
                    unused.append(clause)
            question = ""
        if unused:
            remaining.append(dict(line, text=" ".join(unused)))
    if not any(found.values()) or (not any(found[g] for g in ("notes","schedule","actions")) and remaining):
        return {k: [] for k in found}, lines
    return found, remaining

# Explicit repairs are kept verbatim only when the replacement stands on its own.
# Never turn an unlabelled replacement ("sorry, 4") into a fact without its subject.
REPAIR = re.compile(r"(?:\b(?:sorry|correction|make that|revised|actually|i mean|correct that to)\b|माफ़? करना)[:, ]+", re.I)
UNKNOWN = re.compile(r"^(?:i (?:don't know|have not heard back)|pata nahi|still open|"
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
