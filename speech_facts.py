"""Conservative normalization for spoken clocks, rupees and relative deadlines."""
import re

ONES = "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen".split()
NUM = {word: i for i, word in enumerate(ONES)}
NUM.update({word: i*10 for i, word in enumerate("zero ten twenty thirty forty fifty sixty seventy eighty ninety".split())})
ALIASES = dict(zip("वन टू थ्री फोर फाइव सिक्स सेवन एट नाइन टेन इलेवन ट्वेल्व फिफ्टीन थर्टी फिफ्टी".split(),
                   "one two three four five six seven eight nine ten eleven twelve fifteen thirty fifty".split()))
ALIASES.update({"पीएम":"pm", "एएम":"am", "विल":"will", "बाय":"by", "रिजर्व":"reserve",
                "कंप्लीट":"complete", "कम्प्लीट":"complete", "फिनिश":"finish", "सबमिट":"submit",
                "ऑथेंटिकेशन":"authentication", "प्रिपेयर":"prepare", "रिव्यू":"review"})
ALIASES.update({"थाउजेंड": "thousand", "थाउज़ेंड": "thousand", "हंड्रेड": "hundred",
                "रुपीज़": "rupees", "रुपीस": "rupees", "रुपीज": "rupees"})
SCALES = {"hundred":100, "thousand":1000, "lakh":100000, "million":1000000}
WORDS = "|".join([*NUM, *SCALES])
MONEY = re.compile(rf"(?<!\w)(?P<n>(?:(?:{WORDS})[ -]+){{1,12}})(?:rupees?|rupaye)\b", re.I)
CLOCK = re.compile(r"(?<![\w:])([1-9]|1[0-2]|" + "|".join(ONES[1:13]) +
                   r")[: ](\d\d|[a-z]+(?: [a-z]+)?)\s*([ap])\.?m\.?(?!\w)", re.I)


def small(parts):
    if len(parts) == 1:
        return NUM.get(parts[0])
    if len(parts) == 2:
        a, b = (NUM.get(p, -1) for p in parts)
        if a >= 20 and a % 10 == 0 and 0 < b < 10:
            return a+b


def number(parts, limit=10**7):
    for i, word in enumerate(parts):
        if word in SCALES and SCALES[word] >= 1000:
            scale = SCALES[word]
            left = number(parts[:i], 1000)
            right = number(parts[i+1:], scale) if parts[i+1:] else 0
            if scale < limit and left and right is not None and right < scale:
                return left*scale + right
            return
    if len(parts) >= 2 and parts[1] == "hundred":
        first = NUM.get(parts[0], 0)
        last = small(parts[2:]) if len(parts) > 2 else 0
        if 0 < first < 10 and last is not None:
            return first*100 + last
        return
    return small(parts)


def normalize(text):
    def money(match):
        value = number(match['n'].lower().strip().replace('-', ' ').split())
        return f"₹{value:,}" if value is not None else match[0]

    def clock(match):
        hour, minute, period = match.groups()
        hour = int(hour) if hour.isdigit() else NUM[hour.lower()]
        minute = int(minute) if minute.isdigit() else small(minute.lower().split())
        if minute is None or minute >= 60:
            return match[0]
        return f"{hour}:{minute:02d} {period.upper()}M"

    # Only interpret the ordinal sound as a cardinal inside a currency phrase.
    text = re.sub(r"ट्वेल्थ(?= थाउज़?ेंड [^।.]{0,45}रुप)", "twelve", text)
    text = re.sub(r"[^\s,।.?]+", lambda m: ALIASES.get(m[0], m[0]), text)
    text = re.sub(r"(?<![\d,.])(\d{1,3}(?:,\d{3})+|\d+) (?:रुपीस|रुपीज|रुपये|rupees?)(?=\s|$|[।.])",
                  r"₹\1", text, flags=re.I)
    text = re.sub(r"(?<![\d.:])([1-9]|1[0-2])\.([0-5]\d)(?=\s*[ap]\.?m\.?(?!\w))", r"\1:\2", text, flags=re.I)
    # Normalize spoken hour-only clocks ("three. PM", "eleven a.m.") to standard HH:00 AM/PM.
    text = re.sub(
        r"\b(" + "|".join(ONES[1:13]) + r")\.?\s+([ap])\.?m\.?(?!\w)",
        lambda m: f"{NUM[m[1].lower()]}:00 {m[2].upper()}M", text, flags=re.I,
    )
    return MONEY.sub(money, CLOCK.sub(clock, text))


def before_minutes(clock, minutes):
    h, m, period = re.fullmatch(r"(\d+):(\d\d) ([AP]M)", clock).groups()
    total = (int(h) % 12 + (12 if period == "PM" else 0)) * 60 + int(m) - int(minutes)
    day, mins = divmod(total, 24 * 60)
    hour, minute = divmod(mins, 60)
    return f"{hour % 12 or 12}:{minute:02d} {'PM' if hour >= 12 else 'AM'}" + (" (previous day)" if day == -1 else "")


def before(clock, hours):
    return before_minutes(clock, hours * 60)


def values(text):
    text = normalize(text)
    return set(re.findall(r"\b\d{1,2}:\d\d\b|\b\d{4,}\b", re.sub(r"(?<=\d),(?=\d)", "", text)))

# Narrow, fully consumed clauses only. Other speech stays on the normal model path.
DAYS = dict(zip("मंडे ट्यूसडे वेंसडे वेडनेसडे थर्सडे फ्राइडे सैटरडे संडे".split(),
                "Monday Tuesday Wednesday Wednesday Thursday Friday Saturday Sunday".split()))
DAY = "|".join([*DAYS, *DAYS.values()])
HOURS = {"एक":1, "दो":2, "तीन":3, "चार":4, **{k:v for k,v in NUM.items() if 0 < v <= 12}}
MEETING = re.compile(
    rf"(?:(?:हाँ|haan|hey|hi) [^, ]+(?: आज)?[, ]+)?(?P<day>{DAY}) (?:को )?(?:जो )?"
    r"(?P<person>(?:प्रोफेसर|Professor|Dr\.?) [^ ,]+) के साथ मीटिंग है[, ]+"
    r"(?:(?P<old>[^, ]+(?: [^, ]+)?) नहीं[, ]+)?(?P<time>\d{1,2}:\d\d [AP]M)"
    r"(?:[ ,।.]+(?P<work>प्रेजेंटेशन|presentation|रिपोर्ट|report|slides) "
    r"(?P<hours>[^ ]+) (?:घंटे पहले|hours before) (?:रेडी करनी है|ready करनी है|ready))?", re.I)
RESERVE = re.compile(r"(?:और )?(?P<topic>[^ ,]+(?: [^ ,]+)?) के लिए (?P<amount>₹[\d,]+) reserve रखना", re.I)
TASK = re.compile(
    rf"(?P<owner>[^ ,.!?]+) will (?P<work>(?:complete|finish|deliver|submit|review|prepare|send|draft|"
    rf"update|check|book|call|build|test|share|write|handle|publish|upload|order|collect|design|fix|"
    rf"email|drive|renew|map|print|translate|arrange|organize|edit|record|pay|clean|pick|patch|transpose) "
    rf"[\w \u0900-\u097F-]{{1,100}}?)"
    rf"(?: by (?P<day>{DAY})(?=$|[ ,।.])|(?=$|[.,;।。]| and [^ ,]+ will ))", re.I)
INVALID_OWNER = {"who","when","what","how","why","nobody","nothing","none","someone","anyone",
                 "everyone","somebody","maybe","probably","perhaps","it","this","that","they","i","we",
                 "you","he","she","which","neither","not","never"}


EN_MEETING = re.compile(
    rf"(?P<day>{DAY}) meeting with (?P<person>[a-z.]+(?: [a-z.]+)?) at "
    r"(?:not [0-9:]+(?: [AP]M)?[, ]+)?(?P<time>\d{1,2}:\d\d [AP]M)"
    r"(?:[ ,.]+(?P<work>[a-z]+) (?:due|ready) (?P<hours>[a-z]+) hours? before)?", re.I)
EN_RESERVE = re.compile(r"reserve (?P<amount>₹[\d,]+) for (?P<topic>[a-z-]+)(?=[,.]|$)", re.I)


def structured_facts(lines, questions):
    if len(lines) > 20 or any("?" in l["text"] for l in lines):
        return
    text = ""
    ranges = []
    for line in lines:
        part = normalize(line["text"].strip())
        ranges.append((len(text), len(text)+len(part), line))
        text += part + " "
    text = text.rstrip()
    out = dict(notes=[], schedule=[], actions=[], corrections=[])
    if questions:
        out["questions"] = []
    pos = 0
    separators = re.compile(r"[ ,।。.]+")
    while pos < len(text):
        gap = separators.match(text, pos)
        if gap:
            pos = gap.end()
        if pos == len(text):
            break
        match = (MEETING.match(text, pos) or EN_MEETING.match(text, pos)
                 or RESERVE.match(text, pos) or EN_RESERVE.match(text, pos) or TASK.match(text, pos))
        if not match:
            return
        source = [l for a,b,l in ranges if a < match.end() and b > pos]
        if len({l.get("speaker") for l in source}) > 1:
            return
        ids = [l["id"] for l in source]
        pos = match.end()
        if match.re in (RESERVE, EN_RESERVE):
            if not re.fullmatch(r"₹(?:\d{1,3}(?:,\d{3})+|\d+)", match["amount"]):
                return
            out["notes"].append(dict(title="Reserve", text=f'{match["amount"]} for {match["topic"]}',
                line_ids=ids, uncertain=True, reason="Confirm the spoken reserve and purpose."))
            continue
        day = match["day"]
        if day:
            day = DAYS.get(day, day.title())
        if match.re is TASK:
            if (match["owner"].casefold() in INVALID_OWNER
                    or re.search(r"\b(?:will|by|unless|if|maybe|not|never|instead|except|but|until|because|before|after|tomorrow|today)\b", match["work"], re.I)
                    or not re.fullmatch(r"[^\W\d_][\w\u0900-\u097F'-]*", match["owner"])):
                return
            if text[pos:].lower().startswith(" and "):
                pos += 5
                if not TASK.match(text, pos):
                    return
            action = dict(text=match["work"], owner=match["owner"], deadline=day, line_ids=ids)
            if any(l.get("warnings") or l.get("speaker") in ("Mixed / unclear", "Unclear") for l in source):
                action.update(uncertain=True, reason="Confirm the speaker’s assignment and deadline.")
            out["actions"].append(action)
            continue
        clock = match["time"].upper()
        if not re.fullmatch(r"(?:[1-9]|1[0-2]):[0-5]\d [AP]M", clock):
            return
        reason = "Confirm the weekday, time and name against the audio."
        if match.start("day") > match.start():
            reason += " Check opening words: " + match[0][:match.start("day")-match.start()].strip()
        out["schedule"].append(dict(text="Meeting with " + match["person"], when=day + " " + clock,
                                    line_ids=ids, uncertain=True, reason=reason))
        if match["work"]:
            h = HOURS.get(match["hours"].lower())
            if not h:
                return
            out["actions"].append(dict(text=f'{match["work"]} ready · {h} hour{"s" if h != 1 else ""} before {clock}',
                owner=None, deadline=before(clock,h), line_ids=ids, uncertain=True,
                reason="Calculated from the meeting time. Confirm the time first."))
    if any(out.values()):
        out["engine"] = "Speech rules"
        return out
