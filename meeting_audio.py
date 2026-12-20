"""Local second readings for fragmented English turns. Preserve original timings."""
import re
from speech_facts import DAY, normalize

NAME = r"[A-Z][a-zA-Z'-]{2,30}"
ROLE = re.compile(rf"\b({NAME}) (and I discussed|will (?:handle|prepare|finish|research|review|build))\b")
MOVE = re.compile(rf"\b(?:actually[, ]+)?(?:let['’]s |please )?(?:move|shift|reschedule) (?:it|the meeting) to ({DAY}) at (\d{{1,2}}(?::\d\d)? [AP]M)", re.I)
WORK = re.compile(rf"\b({NAME}) will (research|review|prepare|build|design|handle|test) (?:the )?([\w -]{{3,65}}?)(?=[.,!?]|$)")


def words(text):
    return " ".join(re.findall(r"\w+", text.casefold()))


def eligible(lines, duration):
    return (30000 < duration <= 60000 and len(lines) >= 4
            and sum(l.get("language", "").lower() in ("en", "english") for l in lines) >= .8*len(lines)
            and any(ROLE.search(l["text"]) for l in lines)
            and any(re.search(r"\b(?:meeting|deadline|budget)\b", l["text"], re.I) for l in lines))


def moves_in(text):
    text = re.sub(r"(?<![:\d])(\d{1,2})\s*([ap])\.?m\.?", r"\1:00 \2M", text, flags=re.I)
    return MOVE.findall(normalize(text))


def repair(lines, turbo, small, continuous):
    """Only propose changes supported by aligned audio and a second reading."""
    result = [dict(l, warnings=list(l["warnings"])) for l in lines]
    changed = False

    def nearby(reading, line):
        return " ".join(s["text"] for s in reading
                        if s["start_ms"] < line["end_ms"]+400 and s["end_ms"] > line["start_ms"]-400)

    for i, line in enumerate(result):
        a, b = nearby(turbo, line), nearby(small, line)
        for match in list(ROLE.finditer(line["text"]))[::-1]:
            old, role = match.groups()
            def candidates(text):
                return {m[1] for m in ROLE.finditer(text) if m[2] == role}
            names = candidates(a)
            if len(names) != 1 or names != candidates(b) or old in names:
                continue
            name = next(iter(names))
            if old[0] != name[0] or name in line["text"].split():
                continue
            line["text"] = line["text"][:match.start()] + name + line["text"][match.end(1):]
            line["warnings"].append(f"Check name: both Whisper readings suggest {name} instead of {old}.")
            changed = True
        if not i or line.get("speaker") != result[i-1].get("speaker") or not (line.get("speaker") or "").startswith("Speaker "):
            continue
        previous = result[i-1]
        if line["start_ms"] - previous["end_ms"] > 1500:
            continue
        if (re.search(r"\bmeeting\b", previous["text"], re.I) and re.search(r"मूव|शिफ्ट|रीशेड्यूल", line["text"])
                and not re.search(r"नहीं|मत |रद्द|अगर|शायद|\d|\b(?:cancel|never|not)\b", line["text"], re.I)):
            moves = moves_in(a)
            if len(moves) == 1 and moves == moves_in(b) and not re.search(
                    r"\b(?:not|cancel|don['’]t|never|unless|maybe|if)\b", a+" "+b, re.I):
                day, clock = moves[0]
                line.update(text=f"Actually, let's move it to {day.title()} at {clock}.", language="en")
                line["warnings"].append("Both Whisper readings suggest a schedule change. Check the replacement.")
                changed = True
        # Restore a fragmented assignment only when the object is still
        # present and two decoders agree on both the verb and the object.
        if not re.fullmatch(r"(?:And )?[\w'-]+ will[, ]+(?:[au]h[, ]+)?\w+[.]?", previous["text"], re.I):
            continue
        if re.search(r"\b(?:not|never|cancel|unless|if|no|except)\b", previous["text"]+" "+line["text"], re.I):
            continue
        joined = " ".join(s["text"] for s in turbo if s["start_ms"] < line["end_ms"]
                          and s["end_ms"] > previous["start_ms"])
        for owner, verb, obj in WORK.findall(continuous):
            if not words(line["text"]).endswith(words(obj)) or len(words(obj).split()) < 2:
                continue
            if not re.fullmatch(r"(?:(?:it says|the|on|of|about) )*(?:the )?"+re.escape(words(obj)), words(line["text"])):
                continue
            if not re.search(r"\bwill "+verb+r" (?:the )?"+re.escape(words(obj))+r"\b", words(joined)):
                continue
            previous["text"] = f"{owner} will {verb} the"
            line["text"] = obj + "."
            previous["warnings"].append(f"Check owner spelling ({owner}). The longer readings agree on the work only.")
            changed = True
            break
    return result if changed else None
