import json
import unittest
from unittest.mock import patch

from recording import propose_notes, transcribe


class RecordingTests(unittest.TestCase):
    def test_non_wav_recording_is_rejected_before_running_whisper(self):
        with patch("speech.subprocess.run") as run:
            with self.assertRaisesRegex(ValueError, "could not be read"):
                transcribe(b"invalid audio")
        run.assert_not_called()

    def test_note_proposals_require_known_sources_and_verbatim_correction_fragments(self):
        payload = {"segments": [{"id": 1, "start_ms": 0, "end_ms": 1200,
                                 "text": "A new era of control."}]}
        proposed = {
            "notes": [
                {"title": "Project", "text": "Design project discussed.", "line_ids": [1]},
                {"title": "Unfounded note", "text": "New deadline.", "line_ids": [4]},
            ],
            "actions": [{"text": "Send email", "owner": None, "deadline": None, "line_ids": []}],
            "schedule": [{"text": "Review", "when": "Friday", "line_ids": [1]}],
            "corrections": [
                {"line_id": 1, "original": "era of control", "suggestion": "remote control",
                 "reason": "Context"},
                {"line_id": 1, "original": "Different wording", "suggestion": "Incorrect", "reason": "N/A"},
            ],
        }
        response = {"done": True, "done_reason": "stop",
                    "message": {"content": json.dumps(proposed)}}
        with patch("recording._ollama_json", return_value=response) as send:
            result = propose_notes(payload)
        path, _, body = send.call_args.args
        self.assertEqual(path, "/api/chat")
        self.assertEqual(body["model"], "qwen3:4b")
        self.assertFalse(body["stream"])
        self.assertFalse(body["think"])
        self.assertEqual(body["format"]["type"], "object")
        self.assertEqual(len(result["notes"]), 1)
        self.assertEqual(result["actions"], [])
        self.assertEqual(result["schedule"][0]["when"], "Friday")
        self.assertEqual(len(result["corrections"]), 1)

    def test_questions_are_opt_in_and_require_supporting_lines(self):
        payload = {"segments": [{"id": 1, "text": "When is the review?"}]}
        base = {"notes": [], "actions": [], "schedule": [], "corrections": []}
        for enabled in (False, True):
            questions = [{"text": "When is the review?", "line_ids": [1]},
                         {"text": "What time?", "line_ids": [7]}]
            proposal = dict(base, questions=questions) if enabled else base
            response = {"done": True, "done_reason": "stop",
                        "message": {"content": json.dumps(proposal)}}
            with patch("recording._ollama_json", return_value=response) as send:
                result = propose_notes(dict(payload, questions=enabled))
            schema = send.call_args.args[2]["format"]
            self.assertEqual("questions" in schema["required"], enabled)
            self.assertEqual(result.get("questions", []), questions[:1] if enabled else [])

    def extract(self, segments, **groups):
        proposed = dict(notes=[], actions=[], schedule=[], corrections=[])
        proposed.update(groups)
        response = {"done": True, "done_reason": "stop",
                    "message": {"content": json.dumps(proposed)}}
        with patch("recording._ollama_json", return_value=response):
            return propose_notes({"segments": segments, "questions": "questions" in groups})

    def test_review_checks_only_cited_speech(self):
        segments = [{"id": 1, "text": "Asha will not ship 12 kg on Friday."},
                    {"id": 2, "text": "Ravi will ship 15 lb on Monday."}]
        original = segments[0]["text"]
        claims = [original, original.replace("12", "15"), original.replace("kg", "lb"),
                  original.replace("not ", ""), original.replace("Asha", "Ravi"),
                  original.replace("Friday", "Monday")]
        notes = [{"title": "Schedule", "text": text, "line_ids": [1]} for text in claims]
        result = self.extract(segments, notes=notes)["notes"]
        self.assertEqual(result[0], notes[0])
        self.assertEqual(len(result), len(notes))
        for item, reason in zip(result[1:], ("amount", "unit", "negate", "name", "date")):
            with self.subTest(item=item):
                self.assertIs(item["uncertain"], True)
                self.assertIn(reason, item["reason"])

    def test_review_actions_after_extending_deadlines(self):
        segments = [{"id": 1, "text": "I'll send the report Friday", "end_ms": 1000,
                     "speaker": "Speaker 1"},
                    {"id": 2, "text": "at 3 pm.", "start_ms": 1100, "speaker": "Speaker 1"}]
        action = {"text": "Send the report", "owner": "Speaker 1", "deadline": "Friday",
                  "line_ids": [1]}
        result = self.extract(segments, actions=[action, dict(action, owner="Asha"),
                                                 dict(action, deadline="Friday at 4 pm")])
        good, owner, time = result["actions"]
        self.assertEqual(good, dict(action, deadline="Friday at 3 pm", line_ids=[1, 2]))
        self.assertIn("owner", owner["reason"])
        self.assertIn("time", time["reason"])
        segments[0]["speaker"] = "Mixed / unclear"
        item = self.extract(segments, actions=[action])["actions"][0]
        self.assertTrue(item["uncertain"])
        self.assertIn("speaker", item["reason"])

    def test_suggestions_are_unconfirmed_and_cannot_ground_notes(self):
        segments = [{"id": 1, "text": "Open the mail app."}]
        fix = {"line_id": 1, "original": "mail", "suggestion": "map", "reason": "Directions"}
        fixes = [fix, dict(fix, suggestion=" "), dict(fix, suggestion="mail"),
                 dict(fix, line_id=True), dict(fix, reason="")]
        notes = [{"title": "Action", "text": f"Open the {word} app.", "line_ids": [1]}
                 for word in ("mail", "map")]
        result = self.extract(segments, notes=notes, corrections=fixes)
        self.assertEqual(result["corrections"], [dict(fix, uncertain=True)])
        for item in result["notes"]:
            self.assertTrue(item["uncertain"])
            self.assertIn("correction", item["reason"])

    def test_schedule_questions_and_unrelated_claims_are_reviewed(self):
        segments = [{"id": 1, "text": "Is the review on Friday?"}]
        item = {"text": "Review", "line_ids": [1]}
        result = self.extract(segments, schedule=[dict(item, when="Monday")],
                              questions=[dict(item, text="Is the review at 4 pm?")],
                              notes=[dict(item, title="Project", text="new contract signed"),
                                     dict(item, line_ids=[True]), dict(item, line_ids=[1.0])])
        for group in ("schedule", "questions", "notes"):
            self.assertEqual(len(result[group]), 1)
            self.assertTrue(result[group][0]["uncertain"])
            self.assertTrue(result[group][0]["reason"])

    def test_recipient_and_question_are_not_confirmed_commitments(self):
        segments = [{"id": 1, "text": "Send the report to Ravi."},
                    {"id": 2, "text": "Send the report?"}]
        action = {"text": "Send the report", "owner": "Ravi", "deadline": None, "line_ids": [1]}
        recipient, question = self.extract(segments, actions=[
            action, dict(action, owner=None, line_ids=[2])])["actions"]
        self.assertIn("recipient", recipient["reason"])
        self.assertIn("question", question["reason"])

    def test_bounded_recovery_and_excerpt_fallback(self):
        payload = {"segments": [{"id": 7, "text": "Review the draft."},
                                {"id": 8, "text": "Review the draft."}], "questions": True}
        truncated = {"done": True, "done_reason": "length"}
        note = {"text": "Review the draft.", "title": "Draft", "line_ids": [7]}
        compact = {"done": True, "done_reason": "stop", "message": {
            "content": json.dumps({"notes": [note, note, dict(note, line_ids=[99])]})}}
        invented = dict(compact, message={"content": json.dumps({
            "notes": [dict(note, text="Publish the draft.")]})})
        for retry in (compact, invented, truncated, dict(compact, message={"content": "{"})):
            with patch("recording._ollama_json", side_effect=[truncated, retry]) as send:
                result = propose_notes(payload)
            first, second = [call.args[2] for call in send.call_args_list]
            self.assertGreater(first["options"]["repeat_penalty"], 1)
            self.assertLess(second["options"]["num_predict"], first["options"]["num_predict"])
            self.assertEqual(second["format"]["required"], ["notes"])
            self.assertEqual(len(result["notes"]), 1)
            item = result.pop("notes")[0]
            self.assertEqual(item["line_ids"], [7])
            self.assertEqual(item["text"], note["text"])
            self.assertTrue(item["uncertain"] and item["reason"])
            self.assertEqual("Partial recovery" in item["reason"], retry is compact)
            self.assertEqual(result, dict(actions=[], corrections=[], schedule=[], questions=[]))

    def test_negation_and_owners_are_local_to_the_task(self):
        lines = [{"id": 1, "text": "Asha will not ship the boxes but Ravi will send the report."}]
        action = dict(text="Send the report", owner="Ravi", deadline=None, line_ids=[1])
        good, wrong, denied, invented = self.extract(lines, actions=[
            action, dict(action, owner="Asha"), dict(action, owner="Asha", text="Ship the boxes"),
            dict(action, text="Approve the report")])["actions"]
        self.assertEqual(good, action)
        self.assertIn("owner", wrong["reason"])
        self.assertIn("negate", denied["reason"])
        self.assertTrue(invented["uncertain"])

    def test_spoken_revisions_and_reserved_amount(self):
        lines = [{"id": 1, "text": "Review at 3:30."},
                 {"id": 2, "text": "Correction, review at 4:15."},
                 {"id": 3, "text": "Budget 50000, corrected to 35000, with 12500 reserved."}]
        schedule = [dict(text="Review", when=time, line_ids=[i])
                    for i, time in enumerate(("3:30", "4:15"), 1)]
        notes = [dict(title="Budget", text=text, line_ids=[3]) for text in
                 ("Budget 50000", "Budget 35000", "12500 reserved", "Budget 12500")]
        result = self.extract(lines, schedule=schedule, notes=notes)
        self.assertTrue(result["schedule"][0]["uncertain"])
        self.assertEqual(result["schedule"][1], schedule[1])
        self.assertEqual([bool(n.get("uncertain")) for n in result["notes"]],
                         [True, False, False, True])

    def test_never_publish_invented_calendar_dates(self):
        import recording
        line = {"id": 1, "text": "Focus on backend for two weeks."}
        raw = dict(notes=[], schedule=[], actions=[], corrections=[])
        for group in ("notes", "actions", "schedule"):
            raw[group].append(dict(title="Backend", text="Focus on backend",
                                   when="2024-05-28", line_ids=[1]))
        checked = recording._checked_notes(raw, recording.SCHEMA, [line], {1: line})
        self.assertFalse(any(checked.values()))

    def test_hindi_budget_conversion_preserves_source(self):
        import recording
        line = {"id": 1, "text": "अब बजट पैंतीस हजार है।"}
        raw = dict(notes=[dict(title="Budget", text="₹25,000", line_ids=[1])],
                   schedule=[], actions=[], corrections=[])
        note, = recording._checked_notes(raw, recording.SCHEMA, [line], {1: line})["notes"]
        self.assertEqual(note["text"], line["text"])
        self.assertTrue(note["uncertain"])

    def test_keep_omitted_hindi_decision(self):
        import recording
        line = {"id": 1, "text": "अभी मोबाइल ऐप नहीं बनाना है।"}
        raw = dict(notes=[], schedule=[], actions=[], corrections=[])
        note, = recording._checked_notes(raw, recording.SCHEMA, [line], {1: line})["notes"]
        self.assertEqual(note["text"], line["text"])
        self.assertTrue(note["uncertain"])

    def test_recognition_warnings_require_review(self):
        for warning in ("Weak speech recognition", "Repeated phrase"):
            lines = [{"id": 1, "text": "Review the draft.", "warnings": [warning]}]
            note = dict(title="Draft", text=lines[0]["text"], line_ids=[1])
            self.assertTrue(self.extract(lines, notes=[note])["notes"][0]["uncertain"])


class FragmentTests(unittest.TestCase):
    def test_join_budget_but_preserve_tasks_and_original_ids(self):
        from recording import split_decisions
        from conversation import paired_commitments
        lines = [
            dict(id=1, text="Yesterday we met. We decided to raise the budget to sixty.", end_ms=7000),
            dict(id=2, text="Thousand rupees. I'll. I will. Uh, finish the API by Friday, and the Ravi will handle the.",
                 start_ms=7100, end_ms=13500),
            dict(id=3, text="New design.", start_ms=13600)]
        decisions, rest = split_decisions(lines)
        self.assertEqual(decisions[0]["line_ids"], [1, 2])
        self.assertTrue(decisions[0]["uncertain"])
        self.assertIn("₹60,000", decisions[0]["text"])
        actions, rest = paired_commitments(rest)
        self.assertEqual([a["deadline"] for a in actions], ["Friday", None])
        self.assertEqual(actions[1]["line_ids"], [2, 3])
        self.assertTrue(actions[1]["uncertain"])
        self.assertEqual(rest[0]["text"], "Yesterday we met.")
        self.assertTrue(lines[1]["text"].startswith("Thousand"))

    def test_do_not_join_changes_of_speaker_or_context(self):
        from recording import split_decisions
        from conversation import paired_commitments
        left = dict(id=1, text="We decided to increase the budget to ninety.", end_ms=4000, speaker="Speaker 1")
        right = dict(id=2, text="Thousand rupees.", start_ms=4050)
        for edit in (dict(start_ms=7500), dict(speaker="Speaker 2"), dict(id=3),
                     dict(text="Thousand rupees. Actually ignore that.")):
            self.assertFalse(split_decisions([left, dict(right, **edit)])[0])
        self.assertFalse(paired_commitments([dict(left, text="I will finish the tests by Friday and Mira will not finish testing.")])[0])
