import io
from pathlib import Path
import unittest
from unittest.mock import patch
import wave

import speech
from speech_benchmark import words, word_errors


def wav(seconds=1, sample=1000):
    out = io.BytesIO()
    with wave.open(out, "wb") as f:
        f.setparams((1, 2, 16000, 0, "NONE", ""))
        f.writeframes(sample.to_bytes(2, "little") * 16000 * seconds)
    return out.getvalue()


class SpeechTests(unittest.TestCase):
    def test_mixed_windows_cover_every_sample(self):
        pcm = speech.samples(wav(57))
        windows = list(speech.windows(pcm, True))
        self.assertEqual(windows[0][0], 0)
        self.assertEqual(windows[-1][1], len(pcm))
        self.assertTrue(all(a[1] == b[0] for a,b in zip(windows, windows[1:])))
        self.assertTrue(all(0 < b-a <= 16000*16 for a,b in windows))
        self.assertEqual(list(speech.windows(pcm, False)), [(0,len(pcm))])

    def test_language_and_model_allowlist(self):
        for option in ({"language": "--help"}, {"model": "/tmp/model"}, {"preview": True, "speakers": True}):
            with self.assertRaises(ValueError):
                speech.analyze(wav(), **option)

    @patch("speech.models", return_value={"default": Path("base.bin")})
    @patch("speech.recognize")
    def test_silence_never_invokes_decoder(self, recognize, models):
        self.assertFalse(speech.analyze(wav(sample=0))["segments"])
        recognize.assert_not_called()

    def test_repetition_and_script_warnings(self):
        self.assertIn("Repeated phrase", speech.warnings("और " * 15, "hi"))
        self.assertIn("Repeated phrase", speech.warnings("one two " * 6, "en"))
        self.assertTrue(speech.warnings("میں", "hi"))
        self.assertFalse(speech.warnings("میں", "ur"))
        self.assertFalse(speech.warnings("आज हम practice करेंगे", "hi"))

    @patch("speech.models", return_value={"base": Path("base.bin"), "small": Path("small.bin")})
    @patch("speech.recognize")
    def test_retry_only_suspect_section_and_discard_temp_files(self, recognize, models):
        def line(text, issues):
            return [dict(text=text, warnings=issues)]
        recognize.side_effect = [line("bad", ["Repeated phrase"]), line("आज", []), line("tomorrow", [])]
        result = speech.analyze(wav(18), model="base", language="mixed")
        self.assertEqual([s["text"] for s in result["segments"]], ["आज", "tomorrow"])
        self.assertEqual([c.args[1].stem for c in recognize.call_args_list], ["base","small","base"])
        self.assertGreater(recognize.call_args_list[-1].args[3], 0)
        self.assertFalse(recognize.call_args.args[0].exists())
        self.assertEqual(len(result["notices"]), 1)

    def test_overlap_abstains(self):
        turns = [(0,1200,"Speaker 1"),(800,2000,"Speaker 2")]
        self.assertEqual(speech.identify(turns,0,700), "Speaker 1")
        self.assertEqual(speech.identify(turns,0,2000), "Mixed / unclear")
        self.assertEqual(speech.identify(turns,2200,3000), "Unclear")

    def test_score_and_time_offsets(self):
        data = {"result":{"language":"hi"}, "transcription":[
            {"text":" नमस्ते", "offsets":{"from":0,"to":5000},"tokens":[{"text":"x","p":0.2}]}]}
        line = speech.decode(data,5000,3000)[0]
        self.assertEqual((line["start_ms"],line["end_ms"]), (5000,8000))
        self.assertIn("Weak speech recognition",line["warnings"])

    def test_error_metric_keeps_accents_and_script(self):
        self.assertEqual(word_errors(words("कल Friday!"), words("कल friday")), 0)
        self.assertEqual(word_errors(words("कल Friday"), words("कल Thursday")), 1)
        self.assertEqual(word_errors([], words("unexpected speech")), 2)
