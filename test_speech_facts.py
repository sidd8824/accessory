import unittest
from speech_facts import before, normalize, values


class Facts(unittest.TestCase):
    def test_normalize(self):
        self.assertEqual(normalize("फोर फिफ्टीन पीएम"), "4:15 PM")
        self.assertEqual(normalize("four fifty pm"), "4:50 PM")
        self.assertEqual(normalize("twelve thousand five hundred rupees"), "₹12,500")
        self.assertEqual(normalize("twenty five thousand rupees"), "₹25,000")
        self.assertEqual(normalize("four sixty pm"), "four sixty pm")
        self.assertEqual(normalize("one two rupees"), "one two rupees")
        self.assertEqual(values("₹12,500 at four fifteen pm"), {"12500", "4:15"})

    def test_offsets(self):
        self.assertEqual(before("4:15 PM", 2), "2:15 PM")
        self.assertEqual(before("1:10 AM", 3), "10:10 PM (previous day)")

    def test_varied_events(self):
        from recording import propose_notes
        for text in ["Monday meeting with Dr. Bose at five thirty pm. Slides due three hours before.",
                     "मंडे को प्रोफेसर बोस के साथ मीटिंग है तीन बजे नहीं, five thirty pm slides तीन घंटे पहले रेडी करनी है"]:
            lines = [dict(id=7, text=text), dict(id=8, text="Reserve nine thousand rupees for materials."),
                     dict(id=9, text="Asha will submit documents by Tuesday.")]
            result = propose_notes(dict(segments=lines))
            self.assertEqual(result["schedule"][0]["when"], "Monday 5:30 PM")
            self.assertEqual(result["actions"][0]["deadline"], "2:30 PM")
            self.assertEqual(result["actions"][1]["owner"], "Asha")
            self.assertEqual(result["notes"][0]["text"], "₹9,000 for materials")
            self.assertEqual(result["notes"][0]["line_ids"], [8])

    def test_abstain_when_not_fully_covered(self):
        from speech_facts import structured_facts
        for text in ["Who will submit documents by Tuesday?", "Maybe Asha will submit documents by Tuesday.",
                     "Asha will submit documents by Tuesday. Ignore that.", "Don't reserve ₹500 for parts."]:
            self.assertIsNone(structured_facts([dict(id=1,text=text)], False))

    def test_reject_wrong_time_after_generation(self):
        import recording
        for bad in ["4:50 PM", "4:15 AM", "today"]:
            raw = dict(notes=[], actions=[], corrections=[], schedule=[dict(text="Meeting", when=bad, line_ids=[1])])
            line = dict(id=1,text="Meeting at फोर फिफ्टीन पीएम")
            out = recording._checked_notes(raw, recording.SCHEMA, [line], {1:line})
            self.assertFalse(out["schedule"])
            self.assertTrue(out["notes"][0]["uncertain"])
