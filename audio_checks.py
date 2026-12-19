"""Select local review clips and compare readings without changing either transcript."""
import re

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
        primary = canonical(" ".join(lines[i]["text"] for i in targets))
        secondary = canonical(" ".join(readings[j]["text"] for j in sorted(hits)))
        # Only retire the generic reminder on literal agreement. Canonical
        # matching alone may hide a sign, punctuation or unit discrepancy.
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
        if primary != secondary:
            # Show the first changed phrase, including nearby context for omissions.
            a, b = primary.split(), secondary.split()
            pos = next((k for k, pair in enumerate(zip(a, b)) if pair[0] != pair[1]), min(len(a), len(b)))
            left = max(0, pos - 2)
            first = " ".join(a[left:pos+5]) or "…"
            second = " ".join(b[left:pos+5]) or "…"
            for i in targets:
                lines[i]["warnings"].append(f"Readings differ. Qwen “{first}” / Whisper Turbo “{second}”")
    return covered
