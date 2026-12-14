"""Exercise the pilot's turn lifecycle without using the network or audio."""

import json
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

from assistant_tools import DemoSearch, TavilySearch, WebAnswer
from memory import MemoryEngine
from wingman import Wingman


class PilotTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.memory = MemoryEngine(str(Path(directory.name) / "notes.db"))
        self.add_note("Studio budget", "Studio budget is ₹90,000 with 5% off.")
        self.cues = []
        self.now = 10.0
        self.app = self.make_app()

    def make_app(self, search=None, live_web=False):
        app = Wingman(self.memory, search=search, live_web=live_web,
                      cue=lambda: self.cues.append("ready"), ttl=3, clock=lambda: self.now)
        self.addCleanup(app.close)
        return app

    def add_note(self, topic, summary, **kwargs):
        return self.memory.add_note(topic, summary, summary, [], **kwargs)

    def turn(self, app, question, reply=None):
        turn = app.start_turn()
        app.update_question(turn, question)
        app.finish_question(turn, reply)
        return turn

    def test_correct_reply_and_small_talk_remain_silent(self):
        self.turn(self.app, "Good morning, what was the studio budget?", "90,000")
        self.turn(self.app, "Good morning!")
        self.assertEqual(self.cues, [])
        self.assertIsNone(self.app.take_offer())

    def test_wrong_amount_with_right_discount_yields_correction_once(self):
        turn = self.turn(self.app, "What was the studio budget?", "60,000 with 5% off")
        self.app.finish_question(turn)
        self.assertEqual(self.cues, ["ready"])
        offer = self.app.take_offer()
        self.assertIn("90,000", offer.nudge)
        self.assertTrue(offer.nudge.startswith("No,"))
        self.assertLessEqual(len(offer.nudge.split()), 5)
        self.assertIsNone(self.app.take_offer())

    def test_reply_expiry_and_new_turn_invalidate_offers(self):
        self.turn(self.app, "What was the studio budget?")
        self.app.observe_reply("90,000")
        self.assertIsNone(self.app.take_offer())
        self.turn(self.app, "What was the studio budget?")
        self.now += 3
        self.assertIsNone(self.app.take_offer())
        self.turn(self.app, "What was the studio budget?")
        self.turn(self.app, "Nice weather.")
        self.assertIsNone(self.app.take_offer())

    def test_same_length_speech_revision_replaces_the_staged_note(self):
        self.add_note("Class budget", "Class budget is ₹60,000.")
        turn = self.app.start_turn()
        self.app.update_question(turn, "What was the studio budget?")
        self.assertEqual(self.app.spec.get_staged_memory()["topic"], "Studio budget")
        self.app.update_question(turn, "What was the class budget?")
        self.app.finish_question(turn)
        self.assertIn("60,000", self.app.take_offer().nudge)

    def test_draft_uses_current_note_or_user_selection(self):
        self.turn(self.app, "What was the studio budget?")
        with self.assertRaisesRegex(ValueError, "open a recall answer"):
            self.app.ask("Draft a follow-up email to Rahul")
        self.app.take_offer()
        draft = self.app.ask("Draft a follow-up email to Rahul")
        self.assertEqual(draft.recipient, "Rahul")
        self.assertIn("₹90,000", draft.body)
        self.assertIn("5% off", draft.body)
        note_id = self.add_note("Delivery deadline", "Delivery is Friday at 4 PM.")
        self.app.select_note(note_id)
        self.assertIn("Friday at 4 PM", self.app.ask("Write an email to Ada").body)
        self.assertTrue(self.app.delete_note(note_id))
        self.assertIn("₹90,000", self.app.ask("Draft an email to Rahul").body)

    def test_web_is_opt_in_and_live_answer_has_a_source(self):
        self.add_note("App database", "We chose SQLite over PostgreSQL.")
        self.assertIsNone(self.app.ask("What is SQLite?"))
        offline_live = self.make_app(DemoSearch())
        self.turn(offline_live, "What is SQLite?")
        self.assertEqual(self.cues, [])
        self.assertTrue(offline_live.ask("What is SQLite?").sources)
        app = self.make_app(DemoSearch(), live_web=True)
        self.turn(app, "What is SQLite?")
        app.executor.shutdown(wait=True)
        self.assertIn("sqlite.org", app.take_offer().sources[0])

    def test_live_web_pricing_can_use_only_the_marked_public_model_from_memory(self):
        note_id = self.add_note("AI model", "Private detail\nPublic model: gpt-4o-mini")
        app = self.make_app(DemoSearch(), live_web=True)
        app.select_note(note_id)
        self.turn(app, "What is the current pricing for that model?")
        app.executor.shutdown(wait=True)
        self.assertIn("fictional", app.take_offer().text)

    def test_a_late_old_search_cannot_replace_a_new_offer(self):
        active = threading.Event()
        release = threading.Event()

        class SlowSearch:
            def search(self, query):
                active.set()
                release.wait(3)
                return WebAnswer("An embedded engine.", ("https://www.sqlite.org/about.html",))

        app = self.make_app(SlowSearch(), live_web=True)
        try:
            self.turn(app, "What is SQLite?")
            self.assertTrue(active.wait(3))
            self.turn(app, "What was the studio budget?")
        finally:
            release.set()
        app.executor.shutdown(wait=True)
        self.assertEqual(self.cues, ["ready"])
        self.assertIn("90,000", app.take_offer().text)


class CurrentSearchTests(unittest.TestCase):
    def test_pricing_uses_official_search_sources(self):
        response = {
            "answer": "Illustrative model pricing result.",
            "results": [
                {"url": "https://developers.openai.com/api/docs/models/gpt-4o-mini", "content": "gpt-4o-mini costs $0.15 per million input tokens."},
                {"url": "https://openai.com", "content": "Welcome to OpenAI"},
                {"url": "https://example.com/pricing", "content": "Unofficial pricing"},
            ],
        }
        with patch("assistant_tools._read_json", return_value=response) as read:
            answer = TavilySearch("test").search("gpt-4o-mini API pricing")
        request, _ = read.call_args.args
        self.assertEqual(json.loads(request.data)["include_domains"], ["openai.com"])
        self.assertEqual(answer.sources, (response["results"][0]["url"],))
        with patch("assistant_tools._read_json", return_value={
            **response, "results": response["results"][1:]
        }):
            self.assertIsNone(TavilySearch("test").search("gpt-4o-mini API pricing"))


if __name__ == "__main__":
    unittest.main()
