import json
import unittest
from unittest.mock import patch

from recording import propose_notes, transcribe


class RecordingTests(unittest.TestCase):
    def test_non_wav_recording_is_rejected_before_running_whisper(self):
        with patch("recording.subprocess.run") as run:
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
