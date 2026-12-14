"""Regression checks for note provenance and pilot behavior."""

from datetime import date, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from unittest import TestCase

from api.evaluate import evaluate
from assistant_tools import WebAnswer, draft_email
from gating import InterventionGate
from memory import MemoryEngine
from wingman import Wingman


BUDGET = {"topic": "Studio budget", "summary": "Studio budget is ₹90,000."}
QUESTION = "What was the studio budget?"


class RecallBoundaries(TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.memory = MemoryEngine(str(Path(temp.name) / "notes.db"))
        self.app = Wingman(self.memory)
        self.addCleanup(self.app.close)

    def turn(self, question=QUESTION, reply=""):
        turn = self.app.start_turn()
        self.app.update_question(turn, question)
        self.app.finish_question(turn, reply)
        return self.app.take_offer()

    def test_conflicting_notes_stay_quiet_regardless_of_insert_order(self):
        for first, second in (("₹90,000", "₹60,000"), ("₹60,000", "₹90,000")):
            ids = [self.memory.add_note("Studio budget", f"Studio budget is {amount}.", "", tags)
                   for amount, tags in ((first, ["studio"]), (second, []))]
            self.assertIsNone(self.turn(reply="₹60,000"))
            self.assertIsNone(self.app.ask(QUESTION))
            for note_id in ids:
                self.memory.delete_note(note_id)

    def test_yesterday_excludes_today_and_preserves_historical_source(self):
        self.memory.add_note(**BUDGET, full_text="", keywords=[])
        self.assertIsNone(self.turn("What was the studio budget yesterday?"))
        yesterday = date.today() - timedelta(days=1)
        self.memory.add_note("Studio budget", "Studio budget is ₹60,000.", "", [], recorded_on=yesterday)
        offer = self.turn("What was the studio budget yesterday?")
        self.assertIn("₹60,000", offer.text)
        self.assertIn(yesterday.isoformat(), offer.sources[0])

    def test_full_text_fact_is_present_in_spoken_and_text_answers(self):
        self.memory.add_note("Studio budget", "The studio budget was discussed.",
                             "Studio budget finalized at ₹90,000.", [])
        self.assertIn("₹90,000", self.turn().text)
        self.assertIn("₹90,000", self.app.ask(QUESTION).text)

    def test_comparison_distinguishes_periods_and_incomplete_explicit_answers(self):
        gate = InterventionGate()
        note = {"topic": "Studio budget", "summary": "Studio budget is ₹90,000 per month with 5% off."}
        self.assertEqual(gate.evaluate_user_response("₹90,000 per year", note, QUESTION)["action"], "CORRECT")
        self.assertEqual(gate.evaluate_user_response(
            "₹90,000 per month", note, "What was the studio budget and discount?"
        )["action"], "WHISPER")
        deadline = {"topic": "Prototype deadline", "summary": "Friday at 4 PM."}
        self.assertEqual(gate.evaluate_user_response(
            "Friday at 6", deadline, "When is the prototype deadline?"
        )["action"], "WHISPER")
        self.assertEqual(gate.decide("I know what the studio budget was.", note)["decision"], "SILENCE")
        self.assertEqual(gate.decide("Can you tell me the studio budget", note)["decision"], "SPEAK")

    def test_deleting_a_note_invalidates_its_pending_web_answer(self):
        started, release = Event(), Event()

        class Search:
            def search(self, query):
                started.set()
                release.wait(2)
                return WebAnswer("A price.", ("https://example.com",))

        app = Wingman(self.memory, search=Search(), live_web=True)
        self.addCleanup(app.close)
        note_id = self.memory.add_note("Model", "Public model: gpt-4o-mini", "", [])
        app.select_note(note_id)
        turn = app.start_turn()
        app.update_question(turn, "How much does this model cost?")
        app.finish_question(turn, "")
        try:
            self.assertTrue(started.wait(2))
            app.delete_note(note_id)
        finally:
            release.set()
        app.executor.shutdown(wait=True)
        self.assertIsNone(app.take_offer())


class BrowserBoundaries(TestCase):
    def test_hosted_evaluation_uses_sample_notes_and_rejects_uploaded_notes(self):
        result = evaluate({"question": QUESTION})
        self.assertIn("₹90,000", result["offer"]["text"])
        with self.assertRaisesRegex(ValueError, "built-in notes"):
            evaluate({"question": QUESTION, "notes": [BUDGET]})

    def test_undated_browser_notes_stay_undated_and_require_source_selection(self):
        data = {"question": QUESTION, "notes": [BUDGET]}
        result = evaluate(data, allow_custom_notes=True)
        self.assertEqual(result["offer"]["sources"], ("Saved note #1 — Studio budget",))
        self.assertIsNone(evaluate(
            {**data, "question": "What was the studio budget yesterday?"}, allow_custom_notes=True
        )["offer"])
        draft = {**data, "mode": "assistant", "question": "Draft an email to Rahul"}
        self.assertIn("Choose a saved note", evaluate(draft, allow_custom_notes=True)["message"])
        self.assertIn("₹90,000", evaluate({**draft, "context": 1}, allow_custom_notes=True)["draft"]["body"])
        with self.assertRaises(ValueError):
            draft_email("Draft an email to Rahul tomorrow", BUDGET)
