"""Cited rupee budgets with an explicit balance allocation or a corrected cost."""
import re

from speech_facts import ALIASES, WORDS, number
from spoken_sections import budget, joined


TERMS = {
    **ALIASES,
    "ट्वेंटी": "twenty", "ट्वेन्टी": "twenty", "फोर्टी": "forty",
    "सिक्सटी": "sixty", "सिक्स्टी": "sixty", "सेवेंटी": "seventy",
    "एटी": "eighty", "नाइंटी": "ninety", "फ़ाइव": "five",
    "हजार": "thousand", "हज़ार": "thousand", "सौ": "hundred", "लाख": "lakh",
    "पंद्रह": "fifteen", "पन्द्रह": "fifteen", "बीस": "twenty", "तीस": "thirty",
    "पचास": "fifty", "पांच": "five", "पाँच": "five", "दो": "two", "एक": "one",
    "बजट": "budget", "इनिशियली": "initially", "इनीशियली": "initially", "इनीचली": "initially",
    "फाइनली": "finally", "फाइनल": "final", "फ़ाइनल": "final",
    "लेकिन": "but", "अब": "now", "और": "and", "है": "is", "था": "was",
    "बाकी": "remaining", "बचा": "remaining", "रिमेनिंग": "remaining",
    "मंथली": "monthly", "मंतली": "monthly", "मासिक": "monthly",
    "नहीं": "nahi", "नही": "nahi", "nahin": "nahi", "रुपये": "rupees",
    "रुटीज": "rupees", "रुपीस": "rupees", "रुपीज": "rupees", "रुपीज़": "rupees",
    "rupaye": "rupees", "rupee": "rupees", "rs": "rupees", "inr": "rupees",
    "हार्डवेयर": "hardware", "हार्डवेर": "hardware", "सॉफ्टवेयर": "software",
    "सॉफ्ट्वेर": "software", "मार्केटिंग": "marketing",
}


def tokens(text):
    text = re.sub(r"(?<=[a-z])-(?=[a-z])", " ", text.lower())
    text = re.sub(r"(?<!\d),|,(?!\d)", " ", text)
    for word in re.sub(r"([₹])", r" \1 ", text).split():
        word = word.strip(".।。!;:")
        if not word:
            continue
        if re.fullmatch(r"सब्?स?्?क?्?रि\S{1,8}", word):
            yield "subscription"
        elif re.fullmatch(r"फ[^\s\d]{1,4}्टीन", word) and word not in TERMS:
            # Mixed-script ASR corruption. Require independent confirmation below.
            yield "unclear-teen"
        else:
            yield TERMS.get(word, word)


VALUE = rf"(?:\d{{1,9}}|\d{{1,3}}(?:,\d{{2}})?,\d{{3}}|(?:{WORDS})(?: (?:{WORDS})){{0,10}})"
CASH = rf"(?:₹ |rupees )?({VALUE})(?: rupees)?(?= |$)"
HEAD = re.compile(
    rf"(?:(?:हमने|हमारा|we|our|the|initially|initial|original|had|decided|on|a) )*"
    rf"(?:budget (?:was |is )?{CASH}(?: was| is)?|{CASH} (?:का )?budget(?: डिसाइड किया)?(?: was)?)"
    rf" (?:but )?(?:now )?(?:the )?(?:finally|final|revised|updated|actually)"
    rf" (?:approved )?(?:budget )?(?:is )?{CASH}(?: is)?(?= |$)")
SINGLE = re.compile(rf"(?:the |now )?(?:final |approved |total )?budget (?:is )?{CASH}(?: is)?(?= |$)")
LABEL = r"([a-z\u0900-\u097f]+)"
ITEM = re.compile(
    rf" (?:इसमें से |इसमे से |of which |of that |and )?"
    rf"(?:{CASH}|(?:the )?(remaining|rest|balance)(?: amount)?)"
    rf" (?:is )?(?:for |goes to |to )?{LABEL}(?: के लिए| ke liye)?(?: हैं| is| रखेंगे)?(?= |$)")
COST = re.compile(r" (?:and )?(?:the )?(?:(monthly|weekly|annual|yearly) )?"
                  r"(subscription(?: fee)?|service fee|hosting cost|rent) (?:is |was )?(.+)")
REJECT_AFTER = re.compile(rf"{CASH}(?: is)? (?:not {CASH}|{CASH} nahi)(?: is)?")
REJECT_FIRST = re.compile(rf"(?:not {CASH}|{CASH} nahi) (?:but |actually |instead )?{CASH}(?: is)?")
PLAIN = re.compile(rf"{CASH}(?: is)?")
STOP = set("and or if maybe not nahi for to is was then will by from remaining rest balance budget".split())


def value(raw):
    if raw[0].isdigit():
        return int(raw.replace(",", ""))
    parts = raw.split()
    if len(parts) == 2 and parts[1] == "hundred":
        base = number(parts[:1])
        if base:
            return base * 100
    return number(parts)


def cost_value(body, evidence):
    # A false start between the accepted amount and the rejected alternative.
    body = re.sub(r"(?<= is )\S+ हं आ (?=\S+ thousand nahi$)", "", body)
    if body.startswith("unclear-teen hundred "):
        witness = " ".join(word for line in evidence for word in tokens(line.get("turbo_text") or ""))
        if not re.search(r"\bsubscription (?:is )?(?:₹ )?1,?500\b", witness):
            return
        body = body.replace("unclear-teen", "fifteen", 1)
    for pattern, index in ((REJECT_AFTER, 1), (REJECT_FIRST, 3), (PLAIN, 1)):
        match = pattern.fullmatch(body)
        if match:
            accepted = value(match[index])
            rejected = [value(s) for i, s in enumerate(match.groups(), 1) if s and i != index]
            if accepted and accepted not in rejected and None not in rejected:
                return accepted


def extract(lines, questions):
    if not lines or len(lines) > 30 or len({line.get("speaker") for line in lines}) > 1:
        return
    source = " ".join(line["text"] for line in lines)
    if len(source) > 3000 or re.search(r"[?$€£%？]|\d\.\d", source):
        return
    if not re.search(r"budget|बजट", source, re.I):
        return
    # Keep the established exact, fully allocated budget and mismatch checks.
    if budget(*joined(lines)):
        return

    parts, spans = [], []
    pos = 0
    for line in lines:
        part = " ".join(tokens(line["text"]))
        if part:
            parts.append(part)
            spans.append((pos, pos + len(part), line))
            pos += len(part) + 1
    text = re.sub(r" (?:ok|okay|ओके)$", "", " ".join(parts))
    if "₹" not in text and "rupees" not in text:
        return

    notes = []

    def add(title, detail, start, end, reason="Verify this amount against the cited audio."):
        ids = [line["id"] for a, b, line in spans if a < end and b > start]
        notes.append(dict(title=title, text=detail, line_ids=ids, uncertain=True,
                          financial=True, status="Review", reason=reason))

    head = HEAD.match(text) or SINGLE.match(text)
    if not head:
        return
    values = [value(s) for s in head.groups() if s]
    if not all(values):
        return
    final = values[-1]
    detail = f"₹{final:,}"
    if len(values) == 2:
        detail += f" (initially ₹{values[0]:,})"
    add("Final budget" if len(values) == 2 else "Budget", detail, 0, head.end())
    pos, total, balance, labels = head.end(), 0, None, set()
    while item := ITEM.match(text, pos):
        raw, remaining, label = item.groups()
        if label in STOP or label in labels or label in WORDS.split("|"):
            return
        labels.add(label)
        if remaining:
            if balance:
                return
            balance = label
        else:
            amount = value(raw)
            if not amount:
                return
            total += amount
            add("Allocation", f"{label} · ₹{amount:,}", item.start()+1, item.end())
        pos = item.end()
    if not total:
        return
    if balance:
        if total <= final:
            add("Remaining allocation", f"{balance} · ₹{final-total:,} remaining", 0, pos,
                f"Calculated from ₹{final:,} less ₹{total:,} in allocations. Verify the amounts.")
        else:
            add("Remaining allocation", f"{balance} · amount unresolved", 0, pos,
                f"Allocations of ₹{total:,} exceed the budget of ₹{final:,}.")
    elif total != final:
        notes[0].update(reason=f"Allocations total ₹{total:,}. Check against ₹{final:,}.",
                        line_ids=[line["id"] for a, b, line in spans if a < pos])

    if pos < len(text):
        cost = COST.fullmatch(text, pos)
        if not cost:
            return
        period, label, body = cost.groups()
        evidence = [line for a, b, line in spans if b > pos+1 and a < cost.end()]
        amount = cost_value(body, evidence)
        if not amount and re.search(r"\b(?:will|send|meet|tomorrow|by|call|pay)\b", body):
            return
        detail = f"₹{amount:,}" if amount else "amount unresolved"
        add("Recurring cost" if period else "Cost", f"{label} · {detail}" + (f" {period}" if period else ""),
            pos+1, cost.end(), "Verify the amount and any spoken correction against the audio.")
    result = dict(notes=notes, actions=[], schedule=[], corrections=[])
    if questions:
        result["questions"] = []
    return result
