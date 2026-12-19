"""Bind a proposed fact to a single event, rather than a bag of tokens."""
import re

from speech_facts import normalize

DAYS = re.compile(r"\b(?:monday|tuesday|wednesday|thursday|friday|saturday|sunday|today|tomorrow|yesterday)\b", re.I)
CLOCK = re.compile(r"(?<!\d)(\d{1,2})(?::([0-5]\d)\s*([ap]\.?m\.?)?|\s*([ap]\.?m\.?))(?!\w)", re.I)
PRICE = re.compile(r"([$₹£€]|\b(?:inr|rs\.?|usd)\s*)\s*(\d[\d,]*(?:\.\d+)?)"
                   r"(?:\s*(?:/|per\s+)\s*(month|year|week|day|hour)\b)?", re.I)
SPLIT = re.compile(r"(?<!\bDr)(?<!\bMr)(?<!\bMs)(?<=[.!?।;。])\s+|\s+(?:but|and|while|whereas|और)\s+|\n+|,(?!\d)", re.I)
STOP = set("a an the at for of in by with from to and is are was on it schedule scheduled "
           "today tomorrow yesterday am pm due per year day month week hour rs inr usd".split())


def details(text):
    text = normalize(text).casefold()
    days = set(DAYS.findall(text))
    clocks = {(int(h), int(m or 0), (p or alt or "").replace(".", "")) for h,m,p,alt in CLOCK.findall(text)}
    prices = set()
    for currency, amount, interval in PRICE.findall(text):
        symbol = currency.strip().rstrip(".")
        symbol = {"rs":"₹", "inr":"₹", "usd":"$"}.get(symbol, symbol)
        prices.add((symbol, amount.replace(",", ""), interval))
    return days, clocks, prices


def anchors(text):
    return set(re.findall(r"[^\W\d_]+", DAYS.sub("", text.casefold()))) - STOP


def mismatch(item, source):
    """A day, time, price and matching subject must coexist in the same clause."""
    claim = " ".join(filter(None, (item.get("text"), item.get("deadline"), item.get("when"))))
    wanted = details(claim)
    if not any(wanted):
        return False
    parts = [part for part in SPLIT.split(source) if part.strip()]
    subjects = anchors(" ".join(filter(None, (item.get("title"), item.get("text"), item.get("owner")))))
    relevant = subjects & anchors(source)
    for part in parts:
        if relevant and not relevant <= anchors(part):
            continue
        if all(a <= b for a,b in zip(wanted, details(part))):
            return False
    return True


def explicit_questions(lines):
    for line in lines:
        for phrase in re.split(r"(?<=[.?!।。])\s+", line["text"].strip()):
            if phrase.endswith("?") and 3 <= len(phrase) <= 500:
                item = dict(text=phrase, line_ids=[line["id"]])
                if line.get("warnings"):
                    item.update(uncertain=True, reason="Check the question against the recording.")
                yield item
