"""Run python3 note_benchmark.py [--category schedule] or --self-check offline.

Each assertion matches one item in its group. All fields and all concepts
within a field are required, with | separating acceptable alternatives.
Only trusted items earn credit. Wrong alternatives are checked even on
flagged items. This is a lexical proxy for meaning, not entailment.
"""
import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
import re
import unicodedata

FIXTURE = Path(__file__).with_name("fixtures") / "note_conversations.json"
FIELDS = {"notes": {"text"}, "questions": {"text"},
          "actions": {"text", "owner", "deadline"}, "schedule": {"text", "when"}}
ALIASES = {}
for row in (
    "monday सोमवार मंडे", "tuesday मंगलवार ट्यूसडे", "wednesday बुधवार वेडनेसडे",
    "thursday गुरुवार थर्सडे", "friday शुक्रवार फ्राइडे", "saturday शनिवार सैटरडे",
    "sunday रविवार संडे", "am एएम", "pm पीएम", "15 fifteen पंद्रह", "30 thirty तीस",
    "45 fortyfive", "1000 thousand हजार हज़ार hazaar", "100000 lakh lac लाख",
):
    value, *aliases = row.split()
    ALIASES.update(dict.fromkeys(aliases, value))
for i, (en, hi) in enumerate(zip(
        "zero one two three four five six seven eight nine ten eleven twelve".split(),
        "शून्य एक दो तीन चार पाँच छह सात आठ नौ दस ग्यारह बारह".split())):
    ALIASES[en] = ALIASES[hi] = str(i)


def normalize(value):
    s = unicodedata.normalize("NFKC", value or "").casefold()
    s = "".join(str(unicodedata.decimal(c)) if c.isdecimal() else c for c in s)
    s = re.sub(r"(?<=\d),(?=\d)", "", s)
    s = re.sub(r"([ap])\.\s*m\.?", r"\1m", s).replace("noon", "12 pm")
    s = re.sub(r"[^\w\u0900-\u0963.:]+", " ", s)
    s = re.sub(r"(?<!\d)[.:]|[.:](?!\d)", " ", s)
    s = " ".join(ALIASES.get(w, w) for w in s.split())
    s = re.sub(r"(\d+) (1000|100000)\b", lambda m: str(int(m[1])*int(m[2])), s)
    s = re.sub(r"(सुबह|शाम|दोपहर) (\d+)(?: बजे)?",
               lambda m: m[2] + (" am" if m[1] == "सुबह" else " pm"), s)

    def clock(m):
        hour, minute, period = int(m[1]), m[2] or "00", m[3]
        if period:
            hour = hour % 12 + (12 if period == "pm" else 0)
        return f"{hour:02}:{minute}"

    s = re.sub(r"\b(\d{1,2})(?:[: ](\d{2}))?\s*(am|pm)\b", clock, s)
    s = re.sub(r"\b(\d):(\d\d)\b", r"0\1:\2", s)
    return " " + s.strip() + " "


def matches(item, rule):
    for field, concepts in rule.items():
        if field == "group":
            continue
        content = normalize(item.get(field))
        for concept in concepts:
            if not any(normalize(word) in content for word in concept.split("|")):
                return False
    return True


def flagged(item):
    return bool(item.get("uncertain") or item.get("untrusted") or item.get("trusted") is False
                or item.get("status") in ("untrusted", "uncertain"))


def score(case, result):
    def found(rule, trusted):
        return any(matches(item, rule) and (not trusted or not flagged(item))
                   for item in result.get(rule["group"], []))

    missing = [r for r in case["expected"] if not found(r, True)]
    wrong = [r for r in case["wrong"] if found(r, False)]
    items = [item for group in FIELDS for item in result.get(group, [])]
    return dict(passed=not missing and not wrong, missing=missing, wrong=wrong,
                flagged=sum(map(flagged, items)), items=len(items))


def validate(cases, minimum=50):
    assert len({c["id"] for c in cases}) == len({c["text"] for c in cases}) == len(cases) >= minimum
    for case in cases:
        assert case["category"] and 0 < len(case["text"]) <= 4000
        for kind in ("expected", "wrong"):
            assert case[kind]
            for rule in case[kind]:
                fields = set(rule) - {"group"}
                assert "text" in fields and fields <= FIELDS[rule["group"]]
                example = {}
                for field in fields:
                    assert rule[field] and all(w.strip() for c in rule[field] for w in c.split("|"))
                    example[field] = " ".join(c.split("|")[0] for c in rule[field])
                assert matches(example, rule), rule


def self_check(cases):
    validate(cases)
    assert normalize("₹३,५०,०००") == normalize("350000")
    assert normalize("तीस हजार रुपये") == normalize("30,000 रुपये")
    assert normalize("मंगलवार दोपहर तीन बजे") == normalize("Tuesday 15:00")
    assert normalize("six thirty a.m.") == normalize("06:30")
    assert normalize("1.5") != normalize("15")
    by_id = {c["id"]: c for c in cases}
    actions = [dict(owner="Jaya", text="book loom"), dict(owner="Nikhil", text="email dye chart")]
    check = lambda: score(by_id["loom"], {"actions": actions})
    assert check()["passed"]
    actions[0]["uncertain"] = True
    assert check()["flagged"] == len(check()["missing"]) == 1
    actions[0]["owner"], actions[1]["owner"] = "Nikhil", "Jaya"
    assert len(check()["wrong"]) == len(check()["missing"]) == 2
    swapped = [dict(text="inspection", when="Wednesday 6:30 am"),
               dict(text="unloading", when="Wednesday 8 am")]
    assert len(score(by_id["dock"], {"schedule": swapped})["wrong"]) == 2
    question = dict(text="Who brings reef maps?")
    assert not score(by_id["reef"], {"notes": [question]})["passed"]
    assert score(by_id["reef"], {"questions": [question]})["passed"]
    assert not score(by_id["pier"], {"notes": [dict(title="Pier 19", text="Pier 199")]})["passed"]


def main():
    cases = json.loads(FIXTURE.read_text(encoding="utf8"))
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--self-check", action="store_true")
    holdout = json.loads(FIXTURE.with_name("note_holdout.json").read_text(encoding="utf8"))
    parser.add_argument("--holdout", action="store_true", help="run the additional bilingual cases")
    parser.add_argument("--category", choices=sorted({c["category"] for c in cases + holdout}))
    parser.add_argument("--verbose", action="store_true", help="include raw proposals")
    args = parser.parse_args()
    self_check(cases)
    validate(holdout, minimum=12)
    if args.holdout:
        cases = holdout
    if args.category and not any(c["category"] == args.category for c in cases):
        parser.error("category unavailable for this suite")
    if args.self_check:
        print(f"Offline checks passed for {len(cases)} cases")
        return
    import recording
    totals = defaultdict(Counter)
    for case in cases:
        category = case["category"]
        if args.category and category != args.category:
            continue
        counts = totals[category]
        counts.update(cases=1, expected=len(case["expected"]))
        try:
            result = recording.reviewed_notes({"segments": [{"id": 1, "text": case["text"]}],
                                              "questions": True})
            row = score(case, result)
            counts.update(passed=int(row["passed"]), hits=len(case["expected"])-len(row["missing"]),
                          wrong=len(row["wrong"]), flagged=row["flagged"], items=row["items"])
            if args.verbose:
                row["proposal"] = result
        except Exception as exc:
            counts.update(errors=1)
            row = dict(passed=False, error=str(exc))
        print(json.dumps(dict(id=case["id"], category=category, **row), ensure_ascii=False), flush=True)
    totals["overall"] = sum(totals.values(), Counter())
    for category, c in totals.items():
        print(f"{category}: {c['passed']}/{c['cases']} passed, {c['hits']}/{c['expected']} facts, "
              f"{c['wrong']} wrong alternatives, {c['flagged']}/{c['items']} uncertain/untrusted, "
              f"{c['errors']} errors")
    return int(totals["overall"]["passed"] != totals["overall"]["cases"])


if __name__ == "__main__":
    raise SystemExit(main())
