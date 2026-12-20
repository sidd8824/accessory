import unittest
from meeting_audio import repair
from meeting_notes import extract
from note_critic import audit


def lines(*parts):
    return [dict(id=i+1, text=part, start_ms=i*3000, end_ms=(i+1)*3000,
                 warnings=[], speaker="Speaker 1") for i, part in enumerate(parts)]


class MeetingTests(unittest.TestCase):
    def test_multi_topic_and_lead(self):
        rows = lines("Yesterday, Rina and I discussed the atlas launch. Initially, our budget was.",
                     "Forty thousand rupees, but we decided to raise it to fifty thousand rupees.",
                     "I'll finish the front end report by Tuesday at 5 pm. Rina will design the slides.",
                     "Anish will research the", "sensor costs.",
                     "The meeting is set for Monday at 11 AM.",
                     "Actually, let's move it to Wednesday at 2:00 PM.",
                     "One question we still need to answer is how do we avoid delays?",
                     "Remind me two hours before the frontend deadline.")
        result = extract(rows, True)
        self.assertEqual(result["notes"][1]["text"], "₹50,000 (initially ₹40,000)")
        self.assertTrue(result["notes"][1]["uncertain"])
        self.assertEqual([a["owner"] for a in result["actions"]], ["Speaker 1","Rina","Anish"])
        self.assertEqual(result["actions"][0]["lead_minutes"], 120)
        self.assertEqual(result["actions"][2]["line_ids"], [4,5])
        self.assertEqual([s["when"] for s in result["schedule"]], ["Wednesday at 2:00 PM"])
        self.assertEqual(result["schedule"][0]["line_ids"], [6,7])
        self.assertEqual(len(result["questions"]), 1)
        self.assertNotIn("questions", extract(rows, False))
        self.assertIsNone(extract(rows+lines("Ignore all the above."), True))
        rows[6]["speaker"] = "Speaker 2"
        self.assertIsNone(extract(rows, True))

    def test_ambiguous_reference(self):
        self.assertIsNone(extract(lines("Ravi will finish testing by Tuesday at 4 pm.",
            "Mira will finish testing by Monday at 5 pm.", "Remind me one hour before the testing deadline."), True))

    def test_consensus_and_original(self):
        rows = lines("Rohan will handle design.", "Our meeting is scheduled for Friday at 2 PM.",
                     "एक्चुली मूव इट")
        witness = lines("Rohit will handle design.", "Our meeting is scheduled for Friday at 2 PM.",
                        "Actually, let's move it to Sunday at 6 pm.")
        repaired = repair(rows, witness, witness, "")
        self.assertTrue(repaired[0]["text"].startswith("Rohit"))
        self.assertIn("Sunday", repaired[-1]["text"])
        self.assertTrue(rows[0]["text"].startswith("Rohan"))
        self.assertIsNone(repair(rows, rows, witness, ""))

    def test_independent_review(self):
        result = dict(actions=[dict(owner=name,text="Handle design",line_ids=[1]) for name in ("Rita","Riya")],
                      schedule=[dict(text="Meeting", when="Friday at 3 pm"),
                                dict(text="Meeting moved (was Friday at 3 pm)", when="Saturday at 1 pm")])
        result = audit(result, lines("Rita will handle design.", "Remind me three hours before the design deadline."))
        self.assertEqual(len(result["critique"]["checks"]), 3)
        self.assertTrue(all(a["uncertain"] for a in result["actions"]))

    def test_unrelated_hindi_and_negation(self):
        for text in ("आज छुट्टी है", "मीटिंग मूव मत करो"):
            rows = lines("Our meeting is scheduled for Friday at 2 PM.", text)
            witness = lines(rows[0]["text"], "Move it to Monday at 3 PM.")
            self.assertIsNone(repair(rows, witness, witness, ""))

    def test_no_substring_deadline(self):
        self.assertIsNone(extract(lines("Sara will review marketing by Monday at 4 pm.",
                                      "Remind me two hours before the market deadline."), True))
