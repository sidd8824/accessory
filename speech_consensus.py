"""Conservative selection of local readings for short, single-channel speech."""
import re
from difflib import SequenceMatcher

from audio_checks import NUMBER_WARNING
from collections import Counter


def text(lines):
    return " ".join(line["text"] for line in lines)


def tokens(value):
    value = re.sub(r"(?<=\d)\.(?=\d\d\s*[ap])", ":", value, flags=re.I)
    value = re.sub(r"\b([ap])\.m\.", r"\1m", value, flags=re.I)
    return re.findall(r"[\w\u0900-\u097f]+|[₹$£€%]", value.casefold())


def witness_model(lines, turbo):
    source, alternate = text(lines), text(turbo)
    if re.search(r"प्रोफेसर|डॉक्टर", source) and re.search(r"नही|actually", source, re.I):
        return "base"
    if not re.search(r"[a-z]", alternate, re.I):
        return
    if re.search(r"[\u0900-\u097f]", source) and not re.search(r"[\u0900-\u097f]", alternate):
        return "small"
    if alternate.count("?") > source.count("?") or re.search(r"\b[A-Z][a-z]+ (?:will|and|are|is)", source):
        return "base"


def reconcile(lines, turbo, witness, model):
    """Require two separate decodes. Keep originals and mark proposals for review."""
    if not witness or not turbo or any(l.get("speaker") for l in lines):
        return
    original = text(lines)
    other = text(witness)
    if re.search(r"प्रोफेसर|डॉक्टर", original):
        # A cross-script surname is a suggestion only, never a learned identity.
        names = re.findall(r"\b(?:Professor|Dr\.?) (?:[A-Z][a-z]+ )?([A-Z][a-z]+)(?='s|[.,]| meeting)", other)
        if len(names) == 1:
            for line in lines:
                if re.search(r"प्रोफेसर|डॉक्टर", line["text"]):
                    original_name = re.search(r"(?:प्रोफेसर |डॉक्टर ){1,2}([\u0900-\u097f]+) के साथ", line["text"])
                    if original_name:
                        line["surname_candidate"] = {"heard": original_name[1], "suggested": names[0]}
                    line["warnings"].append(f"Possible surname from Whisper {model.title()}: {names[0]}. Check spelling.")
                    break
        return
    if any(w != NUMBER_WARNING for l in turbo + witness for w in l.get("warnings", [])):
        return
    a, b, c = tokens(original), tokens(text(turbo)), tokens(other)
    if not a or not b or not c:
        return
    # Never replace a whole passage for a loose similarity match. Ignore only
    # redundant discourse markers between the two independent English readings.
    def content(words):
        return [w for w in words if w not in {"so", "now", "the", "a"}]
    def safeguards(words):
        return [w for w in words if w in {"no","never","not","don","without","unless","except","if","maybe",
                                           "नही","नहीं","मत","cancel","instead","only","before","after","by","am","pm"}]
    def agree(first, second):
        x, y = content(first), content(second)
        if x == y:
            return True
        # Permit one plural ending in introductory context, never in the tasks.
        if "will" not in x or len(x) != len(y):
            return False
        diffs = [(i, u, v) for i, (u, v) in enumerate(zip(x, y)) if u != v]
        return len(diffs) == 1 and all(i < x.index("will") - 1 and u.isalpha()
                                      and (u+"s" == v or v+"s" == u) for i,u,v in diffs)

    chosen = witness if model == "small" else turbo
    if (agree(b, c) and b != a and len(a) >= 8
            and SequenceMatcher(None, a, b).ratio() >= .63
            and Counter(w for w in a if w.isdigit() or w in "₹$£€%") <= Counter(b)
            and Counter(safeguards(a)) <= Counter(safeguards(b))
            and text(chosen).count("?") >= original.count("?")
            and (text(chosen).count("?") > original.count("?") or re.search(r"[\u0900-\u097f]", original))):
        proposed = []
        for segment in chosen:
            warnings = list(segment.get("warnings", []))
            overlaps = [line for line in lines if line["start_ms"] < segment["end_ms"]
                        and line["end_ms"] > segment["start_ms"]]
            # Re-segmentation can split a single primary line. Preserve
            # quality flags even when its wording is otherwise unchanged.
            unchanged = any(segment["text"].casefold() in
                            re.split(r"(?<=[.?!।])\s+", line["text"].casefold())
                            and not any(w != NUMBER_WARNING and not w.startswith("Readings differ.")
                                        for w in line.get("warnings", [])) for line in overlaps)
            if not unchanged:
                warnings.append(f"Whisper Turbo and {model.title()} support this reading. Check against Qwen.")
            proposed.append(dict(segment, warnings=warnings))
        return proposed

    # Two witnesses may agree on one name while disagreeing elsewhere. Require
    # the same two words on each side, and leave other names and punctuation alone.
    for line in lines:
        source = line["text"]
        words = list(re.finditer(r"[A-Za-z]+", source))
        for i in range(len(words)-3, 1, -1):
            hit = words[i]
            if not hit[0].istitle() or words[i-1][0].lower() not in {"and","with","for","by","from"}:
                continue
            left = [m[0].lower() for m in words[i-2:i]]
            right = [m[0].lower() for m in words[i+1:i+3]]
            def alternatives(value):
                seq = re.findall(r"[A-Za-z]+", value)
                low = [w.lower() for w in seq]
                return [seq[j] for j in range(2,len(seq)-2)
                        if low[j-2:j] == left and low[j+1:j+3] == right]
            choices = alternatives(other)
            if len(choices) != 1 or choices != alternatives(text(turbo)):
                continue
            name = choices[0]
            if name == hit[0] or not name.istitle() or name[:2] != hit[0][:2]:
                continue
            line["text"] = line["text"][:hit.start()] + name + line["text"][hit.end():]
            line["warnings"].append(f"Check name. Qwen heard {hit[0]}, two Whisper models heard {name}.")
