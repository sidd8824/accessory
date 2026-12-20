"""Extract short, grounded recall cues and deliver them to the ear."""

import re
from recall_language import normalize, UNSURE
import subprocess
from dataclasses import dataclass
from decimal import Decimal
from typing import Any, Dict, Optional

MONTHS = "January February March April May June July August September October November December".split()
MONTH = "|".join(f"{month[:3]}(?:{month[3:]})?" if len(month) > 3 else month for month in MONTHS)
WEEKDAY = r"Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday"
DAY = r"(?:[12]?\d|3[01])(?:st|nd|rd|th)?"
DATE = rf"\b(?:{DAY}\s+(?:{MONTH})|(?:{MONTH})\s+{DAY})(?:[ ,]+\d{{4}})?\b"
TIME = r"\b(?:(?:0?[1-9]|1[0-2])(?::[0-5]\d)?\s*[ap]\.?m\.?|(?:[01]?\d|2[0-3]):[0-5]\d)(?!\w)"
NUMBER = r"(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?"
CURRENCY = r"₹|\$|€|£|USD\b|INR\b|EUR\b|GBP\b"
AMOUNT = re.compile(
    rf"(?<![\w.,])(?:({CURRENCY})\s*)?({NUMBER})(?:\s*(thousand|k)\b)?"
    rf"(?:\s*({CURRENCY}))?(?![\w:]|[.,]\d|\s*(?:%|percent\b|[ap]\.?m\b))",
    re.IGNORECASE,
)
BUDGET = r"\b(?:budget|price|pricing|cost|fee|rate|spend|quote|total|pay|paid)\b"
DISCOUNT = r"\b(?:discount|off|savings)\b"
DATABASE = r"\b(?:database|datastore|storage engine|backend)\b"
DUE = r"\b(?:deadline|due|submission|submit|viva|date)\b"
EVENT = r"\b(viva|submission|submit)\b"
TIME_ASK = r"\b(?:what time|start time|starts? at|at what time|which time|what hour|when (?:does|did|will) [^?!.]{1,60} start)\b"
DATE_ASK = r"\b(?:which day|what day|what date|which date)\b"
DECISION = r"(?:decided (?:on|to use)|(?:we )?(?:picked|selected|chose|opted for)|(?:we )?went with)"
CHOICE = re.compile(
    rf"\b(?:{DECISION}|(?:the )?(?:database|datastore|storage engine|backend)(?: (?:is|will be)|\s*[:=]))"
    r"\s+([^\n.;!?,]+)",
    re.IGNORECASE,
)
OPTIONS = re.compile(r"\b(?:or|either|maybe|possibly|tentative|undecided|proposed|considering|pending|unconfirmed)\b", re.IGNORECASE)
NEGATION = re.compile(r"\b(?:no|not|never|nothing|none|isn['’]t|wasn['’]t)\b", re.IGNORECASE)


@dataclass(frozen=True)
class RecallFact:
    kind: str
    value: Any
    text: str


def _clause_prefix(text: str, start: int) -> str:
    return re.split(r"[.!?;\n]|\bbut\b", text[:start], flags=re.IGNORECASE)[-1]


def _is_negated(text: str, start: int) -> bool:
    prefix = _clause_prefix(text, start)
    return bool(re.search(
        r"\b(?:not|never|isn['’]t|wasn['’]t)\s+"
        r"(?:(?:due|at|on|using|approved|a|the|exactly|actually|going|to|be|use)\s+)*$",
        prefix, re.IGNORECASE,
    ))


def _is_tentative(text: str, start: int, end: int) -> bool:
    suffix = re.split(r"[.!?;\n]|\bbut\b", text[end:], maxsplit=1, flags=re.IGNORECASE)[0]
    return bool(OPTIONS.search(_clause_prefix(text, start) + " " + suffix))


def _date_value(text: str) -> tuple[str, ...]:
    day = re.search(r"\d{1,2}", text).group()
    month = re.search(MONTH, text, re.IGNORECASE).group().lower()[:3]
    year = re.search(r"\b\d{4}\b", text)
    return month, str(int(day)), year.group() if year else ""


def _time_value(text: str) -> tuple[int, int, str]:
    parts = re.findall(r"\d+", text)
    hour = int(parts[0])
    minute = int(parts[1]) if len(parts) > 1 else 0
    period = re.search(r"[ap]m", re.sub(r"[\s.]", "", text.lower()))
    if period:
        return hour % 12, minute, period.group()
    if hour == 0 or hour > 12:
        return hour % 12, minute, "pm" if hour >= 12 else "am"
    return hour % 12, minute, ""


def _numeric_fact(kind: str, text: str, *, answer: bool = False, topic: str = "") -> list[RecallFact]:
    if kind == "amount":
        # Other fields must never count as the budget, even when their numbers overlap.
        text = re.sub(rf"{DATE}|{TIME}|\b(?:{WEEKDAY})\b", " ", text, flags=re.IGNORECASE)
        budget_note = re.search(BUDGET, f"{topic} {text}", re.IGNORECASE)
        facts = []
        for match in AMOUNT.finditer(text):
            prefix = _clause_prefix(text, match.start())
            suffix = text[match.end():]
            if re.match(r"\s*(?:लाख|करोड़|करोड|(?:lakh|crore|million|billion)s?\b)", suffix, re.I):
                continue
            if re.match(r"\s*(?:days?|months?|weeks?|years?|hours?|mins?|ms|people|users)\b", suffix, re.IGNORECASE):
                continue
            currency, number, scale, trailing_currency = match.groups()
            if not (answer or currency or trailing_currency or scale or budget_note):
                continue
            if re.search(r"\b(?:discount|reduction|savings)\s+(?:of\s+)?$", prefix, re.IGNORECASE):
                continue
            currency = (currency or trailing_currency or "").upper()
            currency = {"₹": "INR", "$": "USD", "€": "EUR", "£": "GBP"}.get(currency, currency)
            value = Decimal(number.replace(",", "")) * (1000 if scale else 1)
            if _is_negated(text, match.start()) or (not answer and _is_tentative(text, *match.span())):
                continue
            display = match.group().strip()
            interval = re.match(
                r"\s*(?:/\s*(mo(?:nth)?|yr|year)|per\s+(month|year))\b", suffix, re.IGNORECASE
            )
            period = ""
            if interval:
                display += interval.group()
                period = "month" if (interval[1] or interval[2]).lower().startswith("mo") else "year"
            facts.append(RecallFact(kind, (value, currency, period), display))
        return facts

    patterns = {
        "discount": rf"\b({NUMBER})\s*(?:%|percent\b)",
        "date": DATE,
        "weekday": rf"\b(?:{WEEKDAY})\b",
        "time": TIME,
    }
    facts = []
    for match in re.finditer(patterns[kind], text, re.IGNORECASE):
        if _is_negated(text, match.start()) or (not answer and _is_tentative(text, *match.span())):
            continue
        display = match.group().rstrip(".")
        if kind == "discount":
            if not answer and not (
                re.search(DISCOUNT, topic, re.IGNORECASE)
                or re.search(DISCOUNT, _clause_prefix(text, match.start()), re.IGNORECASE)
                or re.match(r"\s*(?:discount|off|savings)\b", text[match.end():], re.IGNORECASE)
            ):
                continue
            value = Decimal(match.group(1).replace(",", ""))
            display = f"{match.group(1)}% discount"
        elif kind == "date":
            value = _date_value(display)
        elif kind == "time":
            value = _time_value(display)
        else:
            value = display.lower()
        facts.append(RecallFact(kind, value, display))
    return facts


def _decision_fact(text: str) -> list[RecallFact]:
    choices = []
    for match in CHOICE.finditer(text):
        if _is_negated(text, match.start()) or _is_tentative(text, *match.span()):
            continue
        choice = re.split(r"\b(?:over|instead of|rather than|for|because|to|but)\b", match.group(1), maxsplit=1,
                          flags=re.IGNORECASE)[0].strip(" :")
        if choice and len(choice.split()) <= 5 and not (OPTIONS.search(choice) or NEGATION.search(choice)):
            choices.append(RecallFact("choice", _choice_value(choice), choice))
    return choices


def _choice_value(text: str) -> frozenset[str]:
    parts = re.split(r"\s*(?:\+|&|\band\b|\bwith\b)\s*", text.lower())
    return frozenset(re.sub(r"[^a-z0-9]+", "", part) for part in parts if part)


def _asked_kinds(question: str, topic: str, summary: str) -> tuple[str, ...]:
    if re.search(r"\b(?:who|where|why)\b", question, re.IGNORECASE):
        return ()
    if re.search(TIME_ASK, question, re.IGNORECASE):
        return ("time",)
    if re.search(DATE_ASK, question, re.IGNORECASE):
        return ("date", "weekday")
    budget = re.search(BUDGET, question, re.IGNORECASE)
    discount = re.search(DISCOUNT, question, re.IGNORECASE)
    deadline = re.search(DUE, question, re.IGNORECASE)
    if budget or discount:
        if discount and (
            not budget or re.search(r"\bdiscount (?:on|for|did|was)\b", question, re.IGNORECASE)
        ):
            return ("discount",)
        if budget and not discount and re.search(r"\b(?:how much|what amount|what price)\b", question, re.IGNORECASE):
            return ("amount",)
        return ("amount", "discount")
    if deadline:
        if (
            re.search(r"\b(?:submission|submit|due)\b", question, re.IGNORECASE)
            and re.search(r"\bviva\b", summary, re.IGNORECASE)
            and not re.search(r"\bviva\b", question, re.IGNORECASE)
        ):
            return ("date", "weekday")
        return ("date", "weekday", "time")
    if re.search(r"\bwhen\b", question, re.IGNORECASE):
        return ("date", "weekday", "time")
    if re.search(DATABASE, question, re.IGNORECASE):
        return ("choice",)
    if re.search(BUDGET, topic, re.IGNORECASE):
        return ("amount", "discount")
    if re.search(DUE, topic, re.IGNORECASE):
        return ("date", "weekday", "time")
    if not question and re.search(BUDGET, summary, re.IGNORECASE):
        return ("amount", "discount")
    return ("choice",)


def _unique_fact(facts: list[RecallFact]) -> Optional[RecallFact]:
    if facts and len({fact.value for fact in facts}) == 1:
        return facts[0]
    return None


def recall_facts(question: str, staged_memory: Optional[Dict[str, Any]]) -> list[RecallFact]:
    """Choose facts from the note that answer the question."""
    if not staged_memory:
        return []
    topic = staged_memory.get("topic") or ""
    summary = staged_memory.get("summary") or ""
    full_text = staged_memory.get("full_text") or ""
    if UNSURE.search(summary) or UNSURE.search(full_text):
        return []
    question, topic, summary, full_text = map(normalize, (question, topic, summary, full_text))
    kinds = _asked_kinds(question, topic, summary)
    event = re.search(EVENT, question, re.IGNORECASE)
    for text in dict.fromkeys((summary, full_text)):
        if event and re.search(EVENT, text, re.IGNORECASE):
            event_name = "viva" if event[1].lower() == "viva" else r"submission|submit"
            clauses = re.split(r"[;\n]|(?<=[.?!])\s+|,\s*(?=(?:the\s+)?(?:viva|submission|submit)\b)", text,
                               flags=re.IGNORECASE)
            text = " ".join(clause for clause in clauses if re.search(
                rf"\b(?:{event_name})\b", clause, re.IGNORECASE
            ) and not re.search(
                r"\b(?:submission|submit)\b" if event_name == "viva" else r"\bviva\b",
                clause, re.IGNORECASE,
            ))
        facts = []
        for kind in kinds:
            if kind == "weekday" and any(fact.kind == "date" for fact in facts):
                continue
            candidates = _decision_fact(text) if kind == "choice" else _numeric_fact(kind, text, topic=topic)
            fact = _unique_fact(candidates)
            if fact:
                facts.append(fact)
        if kinds and kinds[0] == "amount" and not any(fact.kind == "amount" for fact in facts):
            facts = []
        if facts:
            return facts
        if OPTIONS.search(text):
            return []
    return []


def _reply_values(kind: str, speech: str) -> set:
    speech = normalize(speech)
    if kind != "choice":
        return {fact.value for fact in _numeric_fact(kind, speech, answer=True)}
    choices = _decision_fact(speech)
    if choices:
        return {fact.value for fact in choices}

    reply = re.sub(
        r"^\s*(?:(?:um+|uh+|hmm+|yes|no|it was|it is|we used|we use)\b[\s,.]*)+",
        "", speech, flags=re.IGNORECASE,
    ).strip(" .!")
    if (
        reply
        and len(reply.split()) <= 5
        and not (NEGATION.search(reply) or OPTIONS.search(reply))
        and re.fullmatch(r"[\w.+&/-]+(?:\s+[\w.+&/-]+){0,4}", reply)
        and not re.search(r"\b(?:wait|hmm+|um+|uh+|err+|think|know|remember|forgot|week)\b", reply, re.IGNORECASE)
    ):
        return {_choice_value(reply)}
    return set()


def _compare_value(kind: str, spoken: Any, stored: Any) -> str:
    if kind == "amount":
        if spoken[0] != stored[0] or any(
            left and right and left != right for left, right in zip(spoken[1:], stored[1:])
        ):
            return "different"
        return "same"
    if kind in {"date", "time"}:
        *spoken_parts, spoken_context = spoken
        *stored_parts, stored_context = stored
        if spoken_parts != stored_parts or (spoken_context and stored_context and spoken_context != stored_context):
            return "different"
        if kind == "time" and stored_context and not spoken_context:
            return "unclear"
        return "same"
    if kind == "choice" and spoken < stored:
        return "unclear"
    return "same" if spoken == stored else "different"


def compare_recall_reply(speech: str, facts: list[RecallFact], *, require_all: bool = False) -> str:
    """Compare like fields. A correct secondary fact cannot conceal a wrong primary fact."""
    results = []
    for fact in facts:
        values = _reply_values(fact.kind, speech)
        if len(values) == 1:
            results.append(_compare_value(fact.kind, next(iter(values)), fact.value))
        else:
            results.append("unclear")
    if "different" in results:
        return "different"
    if require_all and "unclear" in results:
        return "unclear"
    return results[0] if results else "unclear"


def generate_micro_nudge(question: str, staged_memory: Optional[Dict[str, Any]]) -> str:
    """Return a 2–5 word cue supported by the staged note, or an empty string."""
    facts = recall_facts(question, staged_memory)
    if not facts:
        return ""
    cue = ", ".join(fact.text for fact in facts)
    if len(cue.split()) > 5:
        if facts[0].kind in {"date", "weekday"} and len(facts) > 1:
            cue = f"{facts[0].text} {facts[1].text}"
        if len(cue.split()) > 5:
            cue = facts[0].text
    if len(cue.split()) == 1:
        label = {"amount": "Budget", "weekday": "On", "time": "At", "choice": "Use"}.get(facts[0].kind)
        cue = f"{label} {cue}" if label else ""
    return cue if 2 <= len(cue.split()) <= 5 else ""


class CopilotDispatcher:
    def __init__(self, enable_audio: bool = True):
        self.enable_audio = enable_audio

    def generate_micro_nudge(self, question: str, staged_memory: Optional[Dict[str, Any]]) -> str:
        return generate_micro_nudge(question, staged_memory)

    def whisper_to_ear(self, text: str):
        """Deliver a whisper using the macOS speech synthesizer."""
        if not text.strip():
            return
        print(f'\n🎧 [IN-EAR WHISPER]: "{text}"')
        if self.enable_audio:
            try:
                subprocess.run(["say", "-r", "200"], input=text, text=True, check=False)
            except OSError as e:
                print(f"⚠️  Audio whisper error: {e}")
