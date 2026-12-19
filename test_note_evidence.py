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

    def test_two_people_and_one_due_date(self):
        for text in ["Asha will finish the report and Ben will submit slides by Tuesday.",
                     "Asha report finish karegi aur Ben slides submit karega."]:
            with self.subTest(text):
                from conversation import extract
                result, pending = extract([dict(id=9,text=text)], True)
                self.assertFalse(pending)
                a,b = result["actions"]
                self.assertEqual((a["owner"], b["owner"]), ("Asha", "Ben"))
                self.assertIsNone(a["deadline"])
                self.assertNotIn("slides", a["text"])
                if "Tuesday" in text:
                    self.assertEqual(b["deadline"], "Tuesday")

    def test_non_owner_and_conditional(self):
        from speech_facts import structured_facts
        for text in ["Nobody will finish the paperwork by Friday.", "Maya will finish slides if approved."]:
            self.assertIsNone(structured_facts([dict(id=1,text=text)], True))

    def test_mixed_conversation(self):
        from conversation import extract
        text = "Quick update. Monday meeting with Priya at five thirty pm. Slides due three hours before. Can you bring the projector?"
        result,left = extract([dict(id=2,text=text)], True)
        self.assertEqual(left, [])
        self.assertEqual(result["questions"][0]["text"], "Can you bring the projector?")
        self.assertEqual(result["actions"][0]["deadline"], "2:30 PM")
        self.assertEqual(result["schedule"][0]["when"], "Monday 5:30 PM")
        self.assertNotIn("questions", extract([dict(id=2,text=text)], False)[0])

    def test_hindi_and_mixed_subjects(self):
        from conversation import extract
        text = "Dev crates count karega. Mira files check karegi. मंगलवार सुबह नौ बजे मीटिंग है।"
        result, unused = extract([dict(id=1, text=text)], True)
        self.assertFalse(unused)
        self.assertEqual([i["owner"] for i in result["actions"]], ["Dev", "Mira"])
        self.assertEqual(result["schedule"][0]["when"], "मंगलवार सुबह नौ बजे")

    def test_correction_requires_standalone_phrase(self):
        from conversation import corrected_statement
        for text in ["Tuesday meeting with Joy, sorry, Friday at noon.", "Room 19, sorry, 21."]:
            self.assertFalse(corrected_statement([dict(id=1, text=text)], False))
        result = corrected_statement([dict(id=1, text="Room 19, sorry, Room 21 upstairs.")], False)
        self.assertEqual(result["notes"][0]["text"], "Room 21 upstairs.")

class ReviewerSelectionTests(unittest.TestCase):
    def test_rules_use_larger_reviewer_and_missing_model_falls_back(self):
        from urllib.error import HTTPError
        import note_critic
        calls = []

        def request(path, timeout, body):
            calls.append(body.copy())
            if len(calls) == 1:
                raise HTTPError(path, 404, "model missing", {}, None)
            return dict(done=True, done_reason="stop",
                        message=dict(content='{"supported_0":true,"omission":false}'))

        raw = dict(engine="Speech rules", schedule=[dict(text="Travel", when="Tuesday", line_ids=[1], uncertain=True)])
        result = note_critic.review(raw, [dict(id=1, text="Travel moved to Tuesday")], request)
        self.assertEqual([call["model"] for call in calls], ["qwen3:4b", note_critic.MODEL])
        self.assertFalse(calls[0]["think"])
        self.assertNotIn("think", calls[1])
        self.assertEqual(result["critique"]["model"], note_critic.MODEL)
        self.assertTrue(result["schedule"][0]["uncertain"])

    def test_source_audit_catches_critic_blind_spots(self):
        import note_critic
        raw = dict(notes=[], actions=[], schedule=[dict(text="Class", when="3:30 PM")],
                   critique=dict(state="complete", flagged=0, omission=False))
        lines = [dict(id=1,text="Class 3 30 पीएम पे नही actually four fifteen pm. "
                                "Ben will check invoices by Friday. Monthly hosting is five hundred rupees.")]
        result = note_critic.audit(raw, lines)
        self.assertEqual(len(result["critique"]["checks"]), 3)
        self.assertTrue(result["critique"]["omission"])
        self.assertEqual(result["critique"]["review_count"], 1)
