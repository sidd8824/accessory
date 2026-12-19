import unittest
import recording
from note_evidence import mismatch


class EvidenceTests(unittest.TestCase):
    def test_swapped_details_are_never_trusted(self):
        for text, claim in [
            ("Review tomorrow at 4:15 PM. Demo today at 6:30 PM.", "Review today at 6:30 PM"),
            ("Budget ₹50,000. Travel ₹12,500.", "Budget ₹12,500"),
            ("Plan ₹500 per month.", "Plan ₹500 per year"),
            ("Meeting Tuesday at 7:30 AM.", "Meeting Tuesday at 7:30 PM"),
            ("Presentation tomorrow.", "Presentation today"),
        ]:
            with self.subTest(claim):
                item = dict(text=claim, title="Update", line_ids=[1])
                self.assertTrue(mismatch(item, text))
                line = dict(id=1,text=text)
                raw = dict(notes=[item], actions=[], schedule=[], corrections=[])
                result = recording._checked_notes(raw, recording.SCHEMA, [line], {1:line})
                self.assertTrue(all(i.get("uncertain") for i in result["notes"]))

    def test_right_event_remains_supported(self):
        self.assertFalse(mismatch(dict(text="Travel ₹12,500"), "Budget ₹50,000. Travel ₹12,500."))

    def test_critic_can_only_flag(self):
        import json
        import note_critic
        def check(decision):
            def request(path, timeout, body):
                self.assertNotEqual(body["model"], recording.MODEL)
                return dict(done=True, done_reason="stop", message=dict(content=json.dumps(decision)))
            lines = [dict(id=1, text="Review at noon.")]
            raw = dict(notes=[dict(text="Review at noon.", line_ids=[1]),
                              dict(text="Review at five.", line_ids=[1], uncertain=True, reason="Clock")])
            return note_critic.review(raw, lines, request)
        result = check(dict(supported_0=False, supported_1=True, omission=True))
        self.assertTrue(result["notes"][0]["uncertain"])
        self.assertEqual(result["notes"][1]["reason"], "Clock")
        self.assertEqual(result["critique"]["state"], "complete")
        self.assertEqual(check({"supported_0":"yes"})["critique"]["state"], "unavailable")
