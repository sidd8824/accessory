"""Select local review clips and compare readings without changing either transcript."""
import re
from difflib import SequenceMatcher

from speech_facts import DAY, NUM, WORDS, normalize

NUMBER_WARNING = "Verify numbers and times against audio"
CONTEXT_MS = 750
MERGE_GAP_MS = 500
MAX_CLIPS = 4
MAX_CLIP_MS = 30_000
CHECK_SECONDS = 30

FACT = re.compile(
    rf"\d|[₹$€£%]|\b(?:{DAY}|{WORDS}|rupees?|dollars?|rs|inr|usd|cents?|"
    r"daily|weekly|monthly|quarterly|yearly|annually|annual|per|billed|billing|"
    r"renewal|subscription|every|today|tomorrow|noon|midnight|deadline|due|"
    r"professor|prof|dr|mr|mrs|ms|name[ds]?|assigned|owner|meeting|"
    r"not|never|except|instead|cancel|correction)\b|"
    r"रुप|हजार|हज़ार|लाख|बजे|घंटे|महीन|साल|प्रोफेसर|डॉक्टर|नहीं|विल", re.I)
NAME = re.compile(
    r"\b[A-Z]{2,}\b|\b[A-Z][a-z]+\s+[A-Z][a-z]+\b|"
    r"(?<!^)(?<![.?!] )\b[A-Z][a-z]+\b|"
    r"(?i:\b(?!i\b|we\b|they\b|you\b|it\b|he\b|she\b)\w+\s+will\b)|"
    r"^(?!(?:This|That|We|You|They|It|He|She|There|What|Who|How|Everyone|Everything)\b)"
    r"[A-Z][a-z]+\s+(?:can|should|must|has|is|needs|said|sent|owns)\b")


def priority(line):
    text = normalize(line["text"])
    if line.get("warnings") or FACT.search(text):
        return 2
    return int(bool(NAME.search(text)))


def review_clips(lines, duration):
    """Merge close targets, prioritizing flagged speech when the budget runs out."""
    groups = []
    for index, line in enumerate(lines):
        score = priority(line)
        if not score:
            continue
        start = max(0, line["start_ms"] - CONTEXT_MS)
        end = min(duration, line["end_ms"] + CONTEXT_MS)
        # Loading Turbo for another clip costs more than retaining a short pause.
        if groups and start <= groups[-1][1] + MERGE_GAP_MS and end - groups[-1][0] <= MAX_CLIP_MS:
            left, right, indices, rank = groups[-1]
            # The intermediate speech is also in the new clip. Compare it in order
            # so that it is not mistaken for additional speech from the verifier.
            indices.extend(range(indices[-1] + 1, index + 1))
            groups[-1] = left, max(right, end), indices, max(rank, score)
        else:
            groups.append((start, end, [index], score))
    return sorted(groups, key=lambda g: -g[3])


def canonical(text):
    text = re.sub(r"(?<![\d.:])([01]?\d)\.([0-5]\d)(?=\s*[ap]\.?m\.?(?!\w))", r"\1:\2", text, flags=re.I)
    text = normalize(text).casefold()
    text = re.sub(r"(?<=\d),(?=\d)", "", text)
    text = re.sub(r"(?:\bper |\ba |/\s*)(month|year|week|day)\b",
                  lambda m: " " + {"month": "monthly", "year": "yearly", "week": "weekly", "day": "daily"}[m[1]], text)
    text = re.sub(r"\bannually\b", "yearly", text)
    text = text.replace("।", " ")

    # Keep the meridiem attached so a change cannot disappear among other clocks.
    def clock(match):
        hour, minute, period = match.groups()
        return f"{NUM.get(hour, hour)}:{minute or '00'} {period}m"

    text = re.sub(r"(?<![\w:])(\d{1,2}|" + "|".join(NUM) +
                  r")(?::(\d\d))?\s*([ap])\.?\s*m\.?(?!\w)", clock, text)
    return " ".join(re.findall(r"\d+[:.]\d+|[₹$€£%]|[\w\u0900-\u097f]+", text))


def compare(lines, indices, readings):
    """Compare connected spans together when the two decoders split speech differently."""
    covered = set()
    spans = []
    for i in indices:
        line = lines[i]
        hits = {j for j, other in enumerate(readings)
                if other["start_ms"] < line["end_ms"] and other["end_ms"] > line["start_ms"]}
        if not hits:
            continue
        covered.add(i)
        if spans and hits & spans[-1][1]:
            spans[-1][0].append(i)
            spans[-1][1].update(hits)
        else:
            spans.append(([i], hits))
    for targets, hits in spans:
        turbo_joined = " ".join(readings[j]["text"] for j in sorted(hits))
        for i in targets:
            lines[i]["turbo_text"] = turbo_joined
        primary = canonical(" ".join(lines[i]["text"] for i in targets))
        secondary = canonical(turbo_joined)
        # Literal agreement permits even a very short standalone number.
        if len(targets) == len(hits) == 1:
            line, other = lines[targets[0]], readings[next(iter(hits))]
            literal = line["text"].strip()
            if (literal and literal == other["text"].strip()
                    and line["warnings"] == [NUMBER_WARNING]
                    and other.get("warnings") == [NUMBER_WARNING]
                    and line.get("speaker") not in ("Mixed / unclear", "Unclear")
                    and abs(line["start_ms"] - other["start_ms"]) <= CONTEXT_MS
                    and abs(line["end_ms"] - other["end_ms"]) <= CONTEXT_MS):
                line["warnings"].clear()
        # Dots in clocks and words in prices are common formatting differences.
        # Require the complete passage and its units to agree. Preserve all
        # warnings on signs, ranges, weak speech and ambiguous speakers.
        if (primary and primary == secondary and len(primary.split()) >= 3
                and all(not (set(l.get("warnings", [])) - {NUMBER_WARNING})
                        and l.get("speaker") not in ("Unclear", "Mixed / unclear")
                        and not re.search(r"[-+−–—/<>≈]|\d,\d{1,2}(?!\d)", l["text"])
                        for l in [*(lines[i] for i in targets), *(readings[j] for j in hits)])
                and abs(lines[targets[0]]["start_ms"] - min(readings[j]["start_ms"] for j in hits)) <= CONTEXT_MS
                and abs(lines[targets[-1]]["end_ms"] - max(readings[j]["end_ms"] for j in hits)) <= CONTEXT_MS):
            for i in targets:
                if lines[i]["warnings"] == [NUMBER_WARNING]:
                    lines[i]["warnings"].clear()
        if primary != secondary:
            # One Turbo passage can cover several Qwen lines. Attribute each
            # difference to the affected line, including both sides of insertions.
            a, b = primary.split(), secondary.split()
            chunks = [canonical(lines[i]["text"]).split() for i in targets]
            aligned = [token for chunk in chunks for token in chunk] == a
            changes = [(x, y, u, v) for tag, x, y, u, v in
                       SequenceMatcher(None, a, b, autojunk=False).get_opcodes() if tag != "equal"]
            offset = 0
            for i, chunk in zip(targets, chunks):
                end = offset + len(chunk)
                change = next(((x, y, u, v) for x, y, u, v in changes
                               if (x < end and y > offset) or (x == y and offset <= x <= end)), None)
                offset = end
                if not aligned or not chunk:
                    change = changes[0]
                if change is None:
                    continue
                x, y, u, v = change
                first = " ".join(a[max(0, x-2):x+5]) or "…"
                second = " ".join(b[max(0, u-2):u+5]) or "…"
                lines[i]["warnings"].append(f"Readings differ. Qwen “{first}” / Whisper Turbo “{second}”")
    return covered


# A clipped, unitless amount can be a fragment of a much longer spoken price.
# Only compare a complete, named money statement against the same named statement.
PRICE_LABEL = r"(?P<label>(?:the )?(?:budget|price|cost|fee|rent|quote) for [a-z]+(?: [a-z]+){0,4} is) "
_SHORT_PRICE = re.compile(r"(?:^|(?<=[.!?])\s+)" + PRICE_LABEL +
                          rf"(?P<amount>\d{{1,3}}|{'|'.join(NUM)})(?=[.!?]?(?:\s*$))", re.I)
_RUPEE_PRICE = re.compile(PRICE_LABEL + r"(?:(?:₹|rs\.?|inr)\s*(?P<prefix>[\d,]+)|"
                           r"(?P<suffix>[\d,]+)\s+rupees?)[.!?]?", re.I)


def price_reading(segments, line, label):
    matches = []
    for segment in segments:
        if segment["start_ms"] >= line["end_ms"] or segment["end_ms"] <= line["start_ms"]:
            continue
        if label not in segment["text"].casefold():
            continue
        hit = _RUPEE_PRICE.fullmatch(segment["text"].strip())
        if (not hit or hit["label"].casefold() != label
                or any(w != NUMBER_WARNING for w in segment.get("warnings", []))):
            return
        digits = hit["prefix"] or hit["suffix"]
        if not re.fullmatch(r"\d{4,9}|\d{1,3}(?:,\d{3}){1,2}", digits):
            return
        matches.append((int(digits.replace(",", "")), segment))
    if len(matches) == 1:
        return matches[0]


def price_candidates(lines, readings):
    for line in lines:
        match = _SHORT_PRICE.search(line["text"])
        if not match or line.get("speaker") in ("Unclear", "Mixed / unclear"):
            continue
        label = match["label"].casefold()
        if sum(l["text"].casefold().count(label) for l in lines) != 1:
            continue
        reading = price_reading(readings, line, label)
        if reading:
            yield line, match, reading


def compare_price(candidate, segments):
    line, match, (amount, turbo) = candidate
    other = price_reading(segments, line, match["label"].casefold())
    if not other or other[0] != amount:
        return False
    small = other[1]
    if max(turbo["start_ms"], small["start_ms"]) >= min(turbo["end_ms"], small["end_ms"]):
        return False
    start, end = match.span("amount")
    raw = line["text"]
    line["original_text"] = raw
    line["text"] = raw[:start] + f"₹{amount:,}" + raw[end:]
    line["warnings"].append(
        f"Check {match['label']} ₹{amount:,}. Qwen heard “{match['amount']}”. "
        "Whisper Turbo and Small agree on the rupee amount.")
    return True
