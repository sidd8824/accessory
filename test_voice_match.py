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

    @patch("voice_match.vectors", return_value=[[1, 0]])
    def test_contiguous_short_passages_share_one_check(self, extract):
        report = {"segments": [dict(start_ms=a, end_ms=b, speaker=s) for a,b,s in [
            (0,1800,"Speaker 1"), (1900,4200,"Speaker 1"), (4200,5600,"Speaker 2"),
            (5600,7500,"Speaker 1"), (7500,9000,"Unclear")]], "notices":[]}
        annotate(report, wav(9), base64.b64encode(unit([1, 0])).decode())
        self.assertEqual([s["voice_check"] for s in report["segments"]],
                         ["possible", "possible", "duration", "duration", "unclear"])
        self.assertEqual([s.get("voice_group") for s in report["segments"]], [1, 1, None, None, None])
        self.assertEqual(len(extract.call_args.args[0][0]), 4100*16)

    def test_speaker_boundary_and_padding(self):
        from speech import speaker_evidence, samples
        row = dict(start_ms=0, end_ms=4000)
        speaker_evidence(row, [(0,3900,"Speaker 1"),(3700,4000,"Speaker 2")], samples(wav(4)))
        self.assertEqual(row["voice_spans"], [[0,3700]])
        for sample, expected in [(0, "Speaker 1"), (1500, "Mixed / unclear")]:
            row = dict(start_ms=0, end_ms=4000)
            speaker_evidence(row, [(0,2300,"Speaker 1")], samples(wav(4,sample)))
            self.assertEqual(row["speaker"], expected)

    @patch("voice_match.vectors", return_value=[[1,0],[0,1]])
    def test_long_passage_requires_consistent_windows(self, extract):
        row = dict(start_ms=0, end_ms=23000, speaker="Speaker 1")
        annotate({"segments":[row],"notices":[]}, wav(23), base64.b64encode(unit([1,0])).decode())
        self.assertEqual(row["voice_check"], "no_match")
