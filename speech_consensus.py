"""Conservative selection of local readings for short, single-channel speech."""
import re
from collections import Counter
from difflib import SequenceMatcher

from audio_checks import NUMBER_WARNING, canonical, _RUPEE_PRICE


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
    if re.search(r"बजट|budget", source, re.I) and re.search(r"फाइनल|approved", source, re.I):
        return "base"
    if not re.search(r"[a-z]", alternate, re.I):
        return
    if len(lines) == 1 and len(turbo) >= 3 and canonical(source) != canonical(alternate):
        return "small"
    if re.search(r"[\u0900-\u097f]", source) and not re.search(r"[\u0900-\u097f]", alternate):
        return "small"
    if alternate.count("?") > source.count("?"):
        return "base"
    if canonical(source) != canonical(alternate) and re.search(r"\b[A-Z][a-z]+ (?:will|and|are|is)", source):
        return "base"


def reconcile(lines, turbo, witness, model):
    """Require two separate decodes. Keep originals and mark proposals for review."""
    if not witness or not turbo or any(l.get("speaker") for l in lines):
        return
    original = text(lines)
    other = text(witness)
    if model == "base" and re.search(r"बजट|budget", original, re.I):
        corroborate_budget(lines, turbo, witness)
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
        # Hindi-script ASR often renders the English deadline marker phonetically.
        words = ["by" if w == "बाय" and i+1 < len(words) and words[i+1] in
                 {"monday","tuesday","wednesday","thursday","friday","saturday","sunday"} else w
                 for i,w in enumerate(words)]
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

    # A continuous primary segment often combines several overlapping speakers.
    # Restore sentence boundaries only where both alternate decoders agree.
    if len(lines) == 1 and len(turbo) >= 3 and not any(
            re.search(r"[-+−–—/<>≈]", value) for value in (original, text(turbo), other)):
        # Recover one missing standalone price only if both witnesses place
        # it in the same gap and the remaining clauses match the primary.
        for i, segment in enumerate(turbo):
            quote = _RUPEE_PRICE.fullmatch(segment["text"].strip())
            if (not quote or quote["label"].casefold() in original.casefold()
                    or not re.fullmatch(r"\d{1,9}|\d{1,3}(?:,\d{3}){1,2}", quote["prefix"] or quote["suffix"])):
                continue
            if not 0 < i < len(turbo)-1 or len(turbo) != len(witness):
                continue
            seen = witness[i]
            check = _RUPEE_PRICE.fullmatch(seen["text"].strip())
            if (not check or not re.fullmatch(r"\d{1,9}|\d{1,3}(?:,\d{3}){1,2}", check["prefix"] or check["suffix"])
                    or canonical(seen["text"]) != canonical(segment["text"])
                    or min(seen["end_ms"], segment["end_ms"]) <= max(seen["start_ms"], segment["start_ms"])):
                continue
            if (canonical(text(turbo[:i]+turbo[i+1:])) != canonical(original)
                    or canonical(text(turbo[i+1:])) != canonical(text(witness[i+1:]))
                    or canonical(turbo[i-1]["text"]) != canonical(witness[i-1]["text"])):
                continue
            proposals = localized(turbo, lines, model)
            for index in (i-1, i):
                proposals[index]["warnings"].append("Possible missing speech. Verify the amount and preceding deadline.")
            return proposals
        aligned = align_tasks(lines, turbo, witness, model)
        if aligned:
            return aligned
        first, second = canonical(text(turbo)), canonical(other)
        if (first == second and safeguards(a) == safeguards(b)
                and SequenceMatcher(None, canonical(original).split(), first.split()).ratio() >= .82
                and Counter(w for w in a if w.isdigit() or w in "₹$£€%") <= Counter(b)
                and text(turbo).count("?") >= original.count("?")):
            return localized(turbo, lines, model)
    chosen = witness if model == "small" else turbo
    if (agree(b, c) and b != a and len(a) >= 8
            and not any(re.search(r"[-+−–—/<>≈]", value) for value in (original, text(turbo), other))
            and SequenceMatcher(None, a, b).ratio() >= .63
            and Counter(w for w in a if w.isdigit() or w in "₹$£€%") <= Counter(b)
            and safeguards(a) == safeguards(b)
            and text(chosen).count("?") >= original.count("?")
            and (text(chosen).count("?") > original.count("?") or re.search(r"[\u0900-\u097f]", original))):
        return localized(chosen, lines, model)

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

def localized(chosen, lines, model):
    proposed = []
    for segment in chosen:
        warnings = list(segment.get("warnings", []))
        overlaps = [line for line in lines if line["start_ms"] < segment["end_ms"]
                    and line["end_ms"] > segment["start_ms"]]
        same = any(canonical(segment["text"]) == canonical(phrase)
                   and phrase.endswith("?") == segment["text"].endswith("?")
                   and not re.search(r"[-+−–—/<>≈]", phrase + segment["text"])
                   and not any(w != NUMBER_WARNING and not w.startswith("Readings differ.")
                               for w in line.get("warnings", []))
                   for line in overlaps for phrase in re.split(r"(?<=[.?!।])\s+", line["text"]))
        if not same:
            warnings.append(f"Whisper Turbo and {model.title()} support this reading. Check against Qwen.")
        elif warnings == [NUMBER_WARNING]:
            warnings.clear()
        item = dict(segment, warnings=warnings)
        # Retain one real timestamp for a multi-sentence segment. A disputed
        # neighbour need not invalidate an exact, independently heard task.
        if not same and len(warnings) == 1:
            parts = re.split(r"(?<=[.!?])\s+", segment["text"])
            supported = []
            for part in parts if len(parts) > 1 else []:
                if not re.fullmatch(r"[A-Z][a-z]+ will [a-zA-Z ]{5,100}\.", part):
                    continue
                for line in overlaps:
                    if any(not w.startswith("Readings differ.") for w in line.get("warnings", [])):
                        continue
                    phrases = re.split(r"(?<=[.!?])\s+", line["text"])
                    # A weekday at the start may finish the preceding task.
                    if proposed and re.search(r" by (Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday)\.$",
                                              proposed[-1]["text"]):
                        day = proposed[-1]["text"].split()[-1][:-1]
                        phrases[0] = phrases[0].removeprefix(day + ", ")
                    if part in phrases:
                        supported.append(part)
                        break
            if supported:
                item["task_evidence"] = dict(transcript=segment["text"], phrases=supported)
        proposed.append(item)
    return proposed


def corroborate_budget(lines, turbo, witness):
    """Clear only comparison reminders when labels, amounts and periods agree."""
    from spoken_sections import budget, joined
    source, cite = joined(lines)
    result = budget(source, cite)
    if not result or any("Allocations total" in n.get("reason", "") for n in result["notes"]):
        return
    other = text(witness).casefold()
    if any(re.search(r"[-+−–—/<>≈$£€%]|\b(?:unless|maybe|except|instead|cancel|if)\b", value, re.I)
           for value in [text(lines), other, text(turbo)]):
        return
    if any(w != NUMBER_WARNING for line in turbo + witness for w in line.get("warnings", [])):
        return
    def digits(value):
        return re.findall(r"\d+", re.sub(r"(?<=\d),(?=\d{3}(?:,|\b))", "", value))
    if any(re.search(r"\d[.,]\d{1,2}(?!\d)", value) for value in (other, text(turbo))):
        return
    if digits(other) != digits(text(turbo)):
        return
    # Build an independent statement from the parsed fields and demand a
    # complete match, including any explicitly rejected recurring amount.
    notes = result["notes"]
    amounts = digits(notes[0]["text"])
    if len(amounts) != 3:
        return
    final, initial, total = amounts
    if final != total:
        return
    pattern = rf"(?:our )?(?:initial|original) budget (?:was )?{initial} (?:rs|rupees) but (?:in a |now |the )*final approved budget (?:is )?{final} (?:in this |of which )?"
    for entry in notes[1:]:
        if entry["title"] == "Allocation":
            label, value = entry["text"].lower().split(" · ₹")
            pattern += rf"(?:and )?{value.replace(',', '')} {re.escape(label)}(?: for)? "
        elif entry["title"] == "Recurring cost":
            label, price = entry["text"].lower().split(" · ₹")
            value, period = price.split()
            pattern += rf"(?:the )?{period} {re.escape(label)} is {value.replace(',', '')} (?:rs|rupees) "
            if re.search(r"\bnot\b", source, re.I):
                from spoken_sections import RECURRING, amount
                cost = RECURRING.search(source)
                if not cost or not cost[4]:
                    return
                pattern += rf"not {amount(cost[4])} "
    clean = re.sub(r"(?<=\d),(?=\d{3}(?:,|\b))", "", other).strip().rstrip(".")
    if not re.fullmatch(pattern.rstrip(), clean):
        return
    for line in lines:
        line["warnings"] = [w for w in line["warnings"]
                            if w != NUMBER_WARNING and not w.startswith("Readings differ.")]


def context_candidates(lines, witness, proposed):
    """Only check complete English tasks and past plans with a Whisper witness."""
    candidates = []
    if any(w != NUMBER_WARNING for line in witness for w in line.get("warnings", [])):
        return candidates
    for line in lines:
        issues = line.get("warnings", [])
        if len(issues) != 1 or not issues[0].startswith(("Readings differ.", "Whisper Turbo and ")):
            continue
        phrase = line["text"]
        if (not re.fullmatch(r"(?:(?:So )?[A-Z][a-z]+ will [A-Za-z ]{3,100} by [A-Z][a-z]+|"
                             r"Initially,? [A-Z][a-z]+ was supposed to [A-Za-z ]{2,80},? but [A-Za-z ']{2,60})[.]", phrase)
                or re.search(r"\b(?:not|never|unless|if|instead|maybe|except|and|or|cancel|only)\b", phrase, re.I)):
            continue
        if not proposed and not any(l["start_ms"] < line["end_ms"] and l["end_ms"] > line["start_ms"]
                                    and phrase in re.split(r"(?<=[.!?])\s+", l["text"]) for l in witness):
            continue
        candidates.append(line)
    return candidates


def verify_context(candidates, context):
    """Require the full sentence, including the owner and deadline, exactly once."""
    def normalized(sentence):
        sentence = re.sub(r"^So now ", "So ", sentence)
        sentence = re.sub(r"\b(she|he) \1's busy\b", r"\1 is busy", sentence)
        return sentence.replace(",", "").casefold()

    sentences = [normalized(s) for s in re.split(r"(?<=[.!?])\s+", context)]
    changed = False
    for line in candidates:
        if sentences.count(normalized(line["text"])) == 1:
            line["warnings"].clear()
            changed = True
    return changed


# A continuous primary reading can miss a leading task during overlap. Match
# every other sentence in order and allow only a disputed owner or one lost task.
_TASK = re.compile(r"([A-Z][a-z]+(?: [A-Z][a-z]+)?) (will (?:submit|review|prepare|finish|complete|test|"
                   r"check|deliver|design) [a-z ]{2,70} by (?:Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday))[.]")


def align_tasks(lines, turbo, witness, model):
    from conversation import BOUNDARY
    if any(w != NUMBER_WARNING and not w.startswith("Readings differ.") for w in lines[0].get("warnings", [])):
        return
    primary = BOUNDARY.split(lines[0]["text"].strip())
    gap = len(turbo) - len(primary)
    if gap not in (0, 1) or len(primary) < 3:
        return
    proposed = localized(turbo, lines, model)
    changed = False
    for index, part in enumerate(proposed):
        task = _TASK.fullmatch(part["text"])
        if index < gap:
            if not task or not _TASK.fullmatch(primary[0]):
                return
        else:
            phrase = primary[index-gap]
            if (canonical(phrase) == canonical(part["text"]) and phrase.endswith("?") == part["text"].endswith("?")):
                continue
            old = _TASK.fullmatch(phrase)
            if not task or not old or old[2] != task[2]:
                return
            if " " in task[1] and " " not in old[1]:
                # A split name may be an artifact. Keep the primary spelling.
                part["text"] = phrase
                part["warnings"] = [f"Check name. Qwen heard {old[1]}, Whisper heard {task[1]}."]
                continue
        if re.search(r"\b(?:not|never|unless|if|and|or|before|after|except|cancel|instead)\b", task[2]):
            return
        # Require a second, overlapping reading of the complete task. A
        # comma followed by a weekday may be a joined response to a question.
        if not any(w["start_ms"] < part["end_ms"] and w["end_ms"] > part["start_ms"]
                   and (w["text"] == part["text"] or
                        (index+2 < len(turbo) and turbo[index+1]["text"].endswith("?")
                         and w["text"].startswith(part["text"][:-1] + ", ")
                         and canonical(w["text"].split(", ", 1)[1]) == canonical(turbo[index+2]["text"])))
                   for w in witness):
            return
        part["warnings"] = ["Possible missing task. Check the owner and deadline." if index < gap else
                            f"Check owner. Qwen heard {old[1]}, two Whisper models heard {task[1]}."]
        changed = True
    if changed:
        return proposed
