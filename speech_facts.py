"""Conservative normalization for spoken clocks, rupees and relative deadlines."""
import re

ONES = "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen".split()
NUM = {word: i for i, word in enumerate(ONES)}
NUM.update({word: i*10 for i, word in enumerate("zero ten twenty thirty forty fifty sixty seventy eighty ninety".split())})
ALIASES = dict(zip("वन टू थ्री फोर फाइव सिक्स सेवन एट नाइन टेन इलेवन ट्वेल्व फिफ्टीन थर्टी फिफ्टी".split(),
                   "one two three four five six seven eight nine ten eleven twelve fifteen thirty fifty".split()))
ALIASES.update({"पीएम":"pm", "एएम":"am"})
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

    text = re.sub(r"[^\s,।.?]+", lambda m: ALIASES.get(m[0], m[0]), text)
    return MONEY.sub(money, CLOCK.sub(clock, text))


def before(clock, hours):
    h, m, period = re.fullmatch(r"(\d+):(\d\d) ([AP]M)", clock).groups()
    day, hour = divmod(int(h)%12 + (12 if period == "PM" else 0) - hours, 24)
    return f"{hour%12 or 12}:{m} {'PM' if hour >= 12 else 'AM'}" + (" (previous day)" if day == -1 else "")


def values(text):
    text = normalize(text)
    return set(re.findall(r"\b\d{1,2}:\d\d\b|\b\d{4,}\b", re.sub(r"(?<=\d),(?=\d)", "", text)))
