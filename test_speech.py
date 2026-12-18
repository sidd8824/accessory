import io
from pathlib import Path
import unittest
from unittest.mock import patch
import wave

from recording import preserve_deadlines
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

    def test_pause_split_keeps_every_frame(self):
        from asr_worker import spans
        pcm = [3000]*32000 + [0]*6400 + [3000]*32000
        self.assertEqual(list(spans(pcm)), [(0,35200), (35200,len(pcm))])
        self.assertEqual(list(spans([2000]*64000)), [(0,64000)])

    @patch("speech.models", return_value={"qwen-1.7b": Path("big"), "base": Path("base.bin")})
    @patch("speech.recognize", return_value=[])
    @patch("speech.recognize_qwen")
    def test_qwen_final_whisper_preview(self, qwen, whisper, models):
        qwen.return_value = [dict(text="पैंतीस हजार", warnings=[])]
        result = speech.analyze(wav(), model="qwen-1.7b")
        self.assertTrue(result["segments"][0]["warnings"])
        self.assertEqual(result["duration_ms"], 1000)
        self.assertFalse(qwen.call_args.args[0].exists())
        speech.analyze(wav(), model="qwen-1.7b", preview=True)
        whisper.assert_called_once()
        qwen.assert_called_once()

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

    def test_restore_split_deadline_only_when_supported(self):
        for second, expected in [
            ({"text":"at 2pm. Other matters."}, "Thursday at 2pm"),
            ({"text":"at 2pm", "speaker":"Speaker 2"}, "Thursday"),
            ({"text":"at 2pm", "start_ms":9500}, "Thursday"),
            ({"text":"at 2pm and again Thursday at 8pm"}, "Thursday"),
            ({"text":"Friday at 2pm"}, "Thursday"),
            ({"text":"at 2pm", "id":3}, "Thursday"),
        ]:
            with self.subTest(second=second):
                segments = [{"id":1,"text":"Slides due Thursday","end_ms":1000},
                            {"id":2,"start_ms":1000, **second}]
                notes = {"actions":[{"deadline":"Thursday","line_ids":[1]}],
                         "schedule":[{"when":"Thursday","line_ids":[1]}]}
                preserve_deadlines(notes, segments)
                self.assertEqual(notes["actions"][0]["deadline"], expected)
                self.assertEqual(notes["schedule"][0]["when"], expected)
                self.assertEqual(notes["actions"][0]["line_ids"], [1,2] if "2pm" in expected else [1])
