import unittest
from unittest.mock import patch
import base64

from speaker_benchmark import score
from test_speech import wav
from voice_match import annotate, enroll, unit


class SpeakerChecks(unittest.TestCase):
    def test_optimal_mapping_and_overlap(self):
        ref = [(0, 100, "A"), (50, 150, "B")]
        equivalent = [(50, 150, "1"), (0, 100, "2")]
        self.assertEqual(score(ref, equivalent, 150)["der"], 0)
        self.assertEqual(score(ref, equivalent[:1], 150)["missed_ms"], 100)
        self.assertEqual(score(ref, [(0, 150, "1")], 150)["confusion_ms"], 50)

    def test_reject_empty_short_and_constant(self):
        for audio in (wav(1), wav(12, 0), wav(12, 3000)):
            with self.assertRaises(ValueError):
                enroll(audio)

    @patch("voice_match.vectors", return_value=[[1, 0], [0, 1]])
    def test_matches_for_review_only(self, extract):
        report = {"segments": [dict(start_ms=0, end_ms=4000, speaker=s)
                               for s in ("Speaker 1", "Speaker 2", "Mixed / unclear", "Unclear")],
                  "notices": []}
        profile = base64.b64encode(unit([1, 0])).decode()
        annotate(report, wav(4), profile)
        self.assertEqual([s.get("possible_owner", False) for s in report["segments"]],
                         [True, False, False, False])
        self.assertEqual([r["voice_check"] for r in report["segments"]],
                         ["possible", "no_match", "unclear", "unclear"])
        self.assertEqual(report["segments"][0]["speaker"], "Speaker 1")
        self.assertEqual(len(extract.call_args.args[0]), 2)

    def test_bad_profile_does_not_break_transcript(self):
        report = {"segments": [], "notices": []}
        annotate(report, wav(5), "bad!")
        self.assertIn("unavailable", report["notices"][0])
