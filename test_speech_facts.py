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

    def test_transliterated_reserve_and_task(self):
        from speech_facts import structured_facts
        lines = [dict(id=1,text="और उपकरण के लिए"),
                 dict(id=2,text="8,500 रुपीस रिजर्व रखना माया विल कंप्लीट रिपोर्ट बाय फ्राइडे")]
        result = structured_facts(lines, False)
        self.assertEqual(result["notes"][0]["text"], "₹8,500 for उपकरण")
        self.assertEqual(result["actions"][0]["owner"], "माया")

    def test_parallel_disagreement(self):
        from unittest.mock import patch
        import speech
        def analyze(audio, model, **options):
            text = "four fifteen pm" if model != "turbo" else "4:50 PM"
            return dict(segments=[dict(text=text, warnings=[], start_ms=0, end_ms=2000)], notices=[])
        with patch("speech.models", return_value={"turbo":True}), patch("speech.analyze", side_effect=analyze):
            report = speech.transcribe_checked(b"", model="qwen-1.7b", language="auto",
                                                speakers=False, preview=False, verify=True)
        self.assertIn("4:15", report["segments"][0]["warnings"][0])
        self.assertEqual(report["verification"]["segments"][0]["text"], "4:50 PM")
