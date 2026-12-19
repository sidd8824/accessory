import io
import json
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


class SelectiveChecks(unittest.TestCase):
    @staticmethod
    def line(text, start=0, end=1000):
        return dict(text=text, start_ms=start, end_ms=end, warnings=[])

    def checked(self, seconds, primary, *secondary):
        with patch("speech.models", return_value={"turbo": Path("turbo.bin")}), \
             patch("speech.analyze") as analyze:
            analyze.side_effect = [dict(segments=primary, duration_ms=seconds*1000, notices=[]),
                                   *[dict(segments=s) if isinstance(s, list) else s for s in secondary]]
            result = speech.transcribe_checked(wav(seconds), model="qwen-1.7b", language="mixed",
                                               speakers=True, preview=False, verify=True)
        return result, analyze.call_args_list[1:]

    def test_literal_agreement_only_retires_generic_reminder(self):
        from audio_checks import NUMBER_WARNING
        text = "₹500 at 4:15 PM"
        for reading, issues, clear in [
            (text, [], True), (text, ["Weak speech recognition"], False),
            ("₹500 at 4:15 AM", [], False), ("₹900 at 4:15 PM", [], False),
            ("$500 at 4:15 PM", [], False), ("-₹500 at 4:15 PM", [], False),
        ]:
            line = dict(self.line(text), warnings=[NUMBER_WARNING])
            other = dict(self.line(reading), warnings=[NUMBER_WARNING, *issues])
            result, _ = self.checked(1, [line], [other])
            self.assertEqual(not line["warnings"], clear)
            self.assertIn(NUMBER_WARNING, other["warnings"])
            self.assertNotIn("Other lines", result["notices"][-1])

    def test_short_gap_reuses_verifier_and_includes_context(self):
        lines = [self.line("₹90", 0, 1000), self.line("for supplies", 1000, 2900),
                 self.line("Friday", 2900, 4000)]
        report, calls = self.checked(4, lines, [self.line("₹90 for supplies Friday", 0, 4000)])
        self.assertEqual(len(calls), 1)
        self.assertEqual(report["verification"]["checked_ids"], [1, 2, 3])
        self.assertFalse(any(l["warnings"] for l in lines))

    def test_skip_clean(self):
        report, calls = self.checked(2, [self.line("This is a clean sentence."),
                                         self.line("We can go now.", 1000, 2000)])
        self.assertFalse(calls)
        self.assertNotIn("verification", report)
        self.assertIn("skipped", report["notices"][0])

    def test_group_context_offsets_and_preserve_both(self):
        lines = [self.line("Thanks."), self.line("Meet Asha", 3000, 4000),
                 self.line("at four fifteen pm", 4000, 5000)]
        result, calls = self.checked(9, lines, [self.line("Meet Usha at 4:15 AM", 750, 2750)])
        self.assertEqual(len(calls), 1)
        self.assertEqual(len(speech.samples(calls[0].args[0])), 3500*16)
        self.assertFalse(calls[0].kwargs["retry"])
        self.assertEqual(result["verification"]["checked_ids"], [2, 3])
        other = result["verification"]["segments"][0]
        self.assertEqual((other["start_ms"], other["end_ms"]), (3000, 5000))
        self.assertEqual(other["text"], "Meet Usha at 4:15 AM")
        self.assertEqual(lines[2]["text"], "at four fifteen pm")
        self.assertTrue(lines[2]["warnings"])
        self.assertFalse(lines[0]["warnings"])

    def test_disagreement_and_equivalent_forms(self):
        from audio_checks import compare, priority
        for a, b, differs in [
            ("4:15 pm", "4:15 am", True), ("₹9", "₹8", True),
            ("Billed monthly", "Billed annually", True),
            ("Asha will send it", "Usha will send it", True),
            ("Call Dr. Bose", "Call", True), ("Pay $5", "Pay $5 per year", True),
            ("five rupees monthly", "₹5/month", False),
            ("four fifteen pm", "4:15 P.M.", False),
        ]:
            with self.subTest(a=a, b=b):
                line = self.line(a)
                self.assertTrue(priority(line))
                compare([line], [0], [self.line(b)])
                self.assertEqual(bool(line["warnings"]), differs)

    @patch("speech.subprocess.run", side_effect=OSError)
    def test_partial_failure_empty_and_budget(self, run):
        from audio_checks import MAX_CLIPS
        lines = [self.line("Pay $9", i*4000, i*4000+1000) for i in range(MAX_CLIPS+1)]
        result, calls = self.checked(4*len(lines), lines, RuntimeError(), [],
                                     *[[self.line("Pay $9", 750, 1750)] for _ in lines])
        self.assertEqual(run.call_args.args[0].count("-f"), MAX_CLIPS)
        self.assertEqual(len(calls), MAX_CLIPS)
        self.assertEqual(len({c.kwargs["deadline"] for c in calls}), 1)
        self.assertIn("2 of 5", result["notices"][0])
        self.assertEqual([bool(s["warnings"]) for s in lines], [True, True, False, False, True])

    def test_no_overlap_is_not_coverage(self):
        report, _ = self.checked(4, [self.line("Call Dr. Shah", 2000, 3000)],
                                 [self.line("Okay", 0, 500)])
        self.assertNotIn("verification", report)
        self.assertIn("0 of 1", report["notices"][0])

    @staticmethod
    def write_result(path, start):
        data = {"result": {"language": "en"}, "transcription": [
            {"text": "Pay $9", "offsets": {"from": start, "to": start + 1000}}]}
        Path(path + ".json").write_text(json.dumps(data))

    @patch("speech.subprocess.run")
    def test_one_process_for_separate_clips(self, run):
        def decode(args, **kwargs):
            paths = [args[i+1] for i, arg in enumerate(args) if arg == "-of"]
            self.assertEqual(len(paths), 2)
            self.assertEqual(args[args.index("-l")+1], "auto")
            self.assertNotIn("-nf", args)
            for path, start in zip(paths, (0, 750)):
                self.write_result(path, start)

        run.side_effect = decode
        lines = [self.line("Pay $9"), self.line("Pay $9", 5000, 6000)]
        report, calls = self.checked(7, lines)
        run.assert_called_once()
        self.assertFalse(calls)
        self.assertFalse(Path(run.call_args.args[0][-1]).parent.exists())
        other = report["verification"]["segments"]
        self.assertEqual([(s["id"], s["start_ms"]) for s in other], [(1, 0), (2, 5000)])
        self.assertTrue(all("Verify numbers and times against audio" in s["warnings"] for s in other))

    @patch("speech.subprocess.run")
    def test_expired_budget_keeps_finished_clips(self, run):
        def timeout(args, **kwargs):
            self.write_result(args[args.index("-of")+1], 0)
            self.assertEqual(kwargs["timeout"], 29)
            raise speech.subprocess.TimeoutExpired(args, 29)

        run.side_effect = timeout
        lines = [self.line("Pay $9"), self.line("Pay $9", 5000, 6000)]
        with patch("speech.time.monotonic", side_effect=[0, 1, 1, 1, 2, 40, 40]):
            report, calls = self.checked(7, lines)
        self.assertFalse(calls)
        self.assertEqual(report["verification"]["checked_ids"], [1])
        self.assertIn("1 of 2", report["notices"][0])
        self.assertTrue(lines[1]["warnings"])

class SharedPassageTests(unittest.TestCase):
    def test_warning_uses_local_disagreement(self):
        from audio_checks import compare
        line = SelectiveChecks.line
        lines = [line("Call Mira"), line("Finish the report", 1000,2000), line("Pay ₹500",2000,3000)]
        compare(lines, [0,1,2], [line("Call Meera Finish the report Pay ₹900",0,3000)])
        self.assertIn("meera", lines[0]["warnings"][0])
        self.assertFalse(lines[1]["warnings"])
        self.assertIn("900", lines[2]["warnings"][0])
        self.assertNotIn("meera", lines[2]["warnings"][0])

    def test_boundary_negation_warns_both_sides(self):
        from audio_checks import compare
        line = SelectiveChecks.line
        lines = [line("Please"), line("send this", 1000,2000)]
        compare(lines,[0,1],[line("Please do not send this",0,2000)])
        self.assertTrue(all(l["warnings"] for l in lines))


class PriceRecoveryTests(unittest.TestCase):
    def test_two_matching_prices_keep_original_and_warning(self):
        from audio_checks import price_candidates, compare_price
        line = SelectiveChecks.line
        raw = "When is lunch? The budget for travel is sixty."
        source = line(raw)
        turbo = line("The budget for travel is Rs. 23,000.")
        candidate, = price_candidates([source], [turbo])
        self.assertTrue(compare_price(candidate, [line("The budget for travel is 23000 rupees.")]))
        self.assertEqual(source["text"], "When is lunch? The budget for travel is ₹23,000.")
        self.assertEqual(source["original_text"], raw)
        self.assertIn("sixty", source["warnings"][-1])

    def test_no_price_override_on_conflicts(self):
        from audio_checks import price_candidates, compare_price
        line = SelectiveChecks.line
        raw = "The cost for tiles is fifty."
        source = line(raw)
        turbo = line("The cost for tiles is ₹15,000.")
        candidate, = price_candidates([source], [turbo])
        for other in (line("The cost for tiles is $15,000."), line("The cost for tiles is ₹16,000."),
                      line("The cost for paint is ₹15,000."), line(turbo["text"], 1000, 2200),
                      dict(turbo, warnings=["Weak speech recognition"])):
            self.assertFalse(compare_price(candidate, [other]))
            self.assertEqual(source["text"], raw)
        for lines in ([source,source], [line("The cost for tiles is fifty dollars.")],
                      [line("The cost for tiles is ₹50.")], [line("The cost for tiles is not fifty.")]):
            self.assertFalse(list(price_candidates(lines, [turbo])))


class OverlapReviewTests(unittest.TestCase):
    def report(self):
        return dict(duration_ms=1000, notices=[], segments=[dict(id=1, start_ms=0, end_ms=800,
                    text="Submit by Friday.", warnings=["Possible missing speech. Check deadline."])])

    def test_optional_runtime_absent(self):
        from tempfile import TemporaryDirectory
        with TemporaryDirectory() as folder, patch.object(speech, "CACHE", Path(folder)):
            report = self.report()
            speech._overlap_review(report, wav(), "turbo", 0)
            self.assertIn("unavailable", report["notices"][0])
            self.assertEqual(len(report["segments"]), 1)

    def test_only_one_new_question_and_no_inferred_reply(self):
        from tempfile import TemporaryDirectory
        import time
        def fake_run(args, **options):
            if len(args) == 4:
                for index in (0,1):
                    (Path(args[2]) / f"track{index}.wav").touch()
        with TemporaryDirectory() as folder, patch.object(speech, "CACHE", Path(folder)):
            root = Path(folder) / "separation"
            (root / "env/bin").mkdir(parents=True)
            (root / "env/bin/python").touch()
            (root / "conv_tasnet_base_libri2mix.pt").touch()
            report = self.report()
            def part(text, start=100, warnings=None):
                return dict(start_ms=start, end_ms=950, text=text, warnings=warnings or [])
            parts = [part("When is lunch?", 900), part("Send the report."), part("When is it?", 100, ["Weak"]),
                     part("When is the workshop?"), part("When is the review?")]
            with patch.object(speech.subprocess, "run", fake_run), patch.object(speech, "_read_whisper", return_value=parts):
                speech._overlap_review(report, wav(), "turbo", time.monotonic()+5)
            self.assertEqual(len(report["segments"]), 2)
            question = report["segments"][-1]
            self.assertEqual(question["text"], "When is the workshop?")
            self.assertTrue(question["warnings"])
            self.assertEqual(question["id"], 2)


class WorkerQueueTests(unittest.TestCase):
    @patch("speech._worker_lock")
    @patch("speech._worker")
    @patch("speech.select.select")
    def test_wait_counts_against_inference_budget(self, select_ready, worker, lock):
        worker.poll.return_value = None
        worker.stdout.readline.return_value = b"[]"
        select_ready.return_value = ([worker.stdout], [], [])
        with patch("speech.time.monotonic", side_effect=[10, 22]):
            self.assertEqual(speech._decode_qwen("sample.wav", speech.ASR_MODELS["qwen-1.7b"], "auto"), b"[]")
        self.assertEqual(select_ready.call_args.args[-1], 138)
        lock.release.assert_called_once()
        lock.acquire.return_value = False
        with self.assertRaisesRegex(RuntimeError, "busy"):
            speech._decode_qwen("sample.wav", speech.ASR_MODELS["qwen-1.7b"], "auto")
        lock.release.assert_called_once()


class TaskVerificationTests(unittest.TestCase):
    def test_independent_task_clip_needs_exact_match(self):
        task = "Mira will prepare slides by Thursday."
        def line(text, start, end):
            return dict(text=text, start_ms=start, end_ms=end, warnings=[])
        for extra, flagged in [(task, False), (task.replace("Mira", "Maya"), True)]:
            report = dict(duration_ms=4000, notices=[], segments=[
                line("Project update.", 0, 2000), line(task, 2000, 4000)])
            responses = [report, dict(segments=[line("Project update. Maya will prepare slides by Thursday.", 0, 4000)]),
                         dict(segments=[line("Project update. " + task, 0, 4000)]),
                         dict(segments=[line(extra, 0, 2000)])]
            with patch.object(speech, "models", return_value=dict(turbo="turbo", base="base", small="small")), \
                    patch.object(speech, "analyze", side_effect=responses) as analyze:
                result = speech.transcribe_checked(wav(4), model="qwen-1.7b", language="auto",
                                                    speakers=False, preview=False, verify=True)
            self.assertEqual(analyze.call_args.kwargs["model"], "small")
            self.assertEqual(len(speech.samples(analyze.call_args.args[0])), 32000)
            self.assertEqual(bool(result["segments"][1]["warnings"]), flagged)

    @patch("speech_consensus.witness_model", return_value="small")
    @patch("audio_checks.price_candidates", return_value=[object()])
    @patch("audio_checks.compare_price")
    def test_reuse_price_pass(self, price, candidates, witness):
        def report():
            return dict(duration_ms=7000, notices=[], segments=[
                dict(text="The price for tiles is 12.", start_ms=0, end_ms=7000, warnings=[])])
        with patch.object(speech, "models", return_value=dict(turbo="turbo", small="small")), \
                patch.object(speech, "analyze", side_effect=[report(), report(), report()]) as analyze:
            speech.transcribe_checked(wav(7), model="qwen-1.7b", language="auto",
                                      speakers=False, preview=False, verify=True)
        self.assertEqual([c.kwargs["model"] for c in analyze.call_args_list], ["qwen-1.7b", "turbo", "small"])
        price.assert_called_once()
