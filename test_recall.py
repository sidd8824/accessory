import sqlite3
import unittest
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from copilot import CopilotDispatcher, generate_micro_nudge
from gating import InterventionGate
from memory import DB_PATH, MemoryEngine, seed_sample_data
from speculative_engine import SpeculativeEngine


class RecallTests(unittest.TestCase):
    def setUp(self):
        vault = TemporaryDirectory()
        self.addCleanup(vault.cleanup)
        self.path = Path(vault.name) / "notes.db"
        self.memory = MemoryEngine(self.path)
        self.stream = SpeculativeEngine(self.memory)
        self.gate = InterventionGate()

    def feed(self, words):
        return [self.stream.process_incoming_token(word) for word in words.split()]

    def note_for(self, question):
        self.stream.reset_stream()
        self.feed(question)
        return self.stream.get_staged_memory()

    def test_bilingual_recall_and_spoken_amounts(self):
        self.memory.add_note("Studio budget", "Studio budget is ₹90,000 with 5% off.", "", [])
        for q in ("स्टूडियो का बजट कितना था", "बजट कितना था?", "Studio ka budget kitna final hua tha"):
            note = self.note_for(q)
            self.assertEqual(self.gate.decide(q, note)["decision"], "SPEAK")
            self.assertIn("₹90,000", generate_micro_nudge(q, note))
            for reply in ("90 hazaar", "९० हज़ार रुपये", "९००००"):
                self.assertEqual(self.gate.evaluate_user_response(reply, note, q)["action"], "SILENCE")
            self.assertEqual(self.gate.evaluate_user_response("६० हजार", note, q)["action"], "CORRECT")
        self.assertIsNone(self.note_for("अस्पताल का बजट कितना था"))
        self.memory.add_note("स्टूडियो बजट", "स्टूडियो बजट ₹60,000 है।", "", [])
        self.assertIsNone(self.note_for("स्टूडियो का बजट कितना था"))
        self.assertTrue(self.stream.conflicting_matches)

    def test_hindi_note_preserves_original(self):
        summary = "स्टूडियो बजट ₹९०,००० है।"
        self.memory.add_note("स्टूडियो बजट", summary, "", [])
        for q in ("What was the studio budget?", "स्टूडियो का बजट कितना था"):
            note = self.note_for(q)
            self.assertEqual(note["summary"], summary)
            self.assertIn("₹90,000", generate_micro_nudge(q, note))
            self.assertFalse(generate_micro_nudge(q, dict(note, summary="बजट ₹९०,००० नहीं है।")))

    def test_default_vault_path_is_compatible(self):
        self.assertEqual(DB_PATH, "wingman_memory.db")
        self.assertEqual(MemoryEngine.__init__.__defaults__, (DB_PATH,))

    def test_migrates_existing_note_and_keeps_fts_consistent_on_delete(self):
        legacy = self.path.with_name("legacy.db")
        with closing(sqlite3.connect(legacy)) as conn, conn:
            conn.executescript("""
                CREATE TABLE notes (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    created_at TIMESTAMP, category TEXT, topic TEXT,
                    summary TEXT, full_text TEXT, keywords TEXT
                );
                CREATE VIRTUAL TABLE notes_fts USING fts5(
                    topic, summary, full_text, keywords, content='notes', content_rowid='id'
                );
                INSERT INTO notes VALUES (
                    7, '2026-01-01', 'general', 'Newsletter',
                    'Newsletter goes out Friday.', 'Newsletter goes out Friday.', 'newsletter'
                );
                INSERT INTO notes_fts(notes_fts) VALUES ('rebuild');
            """)
        migrated = MemoryEngine(legacy)
        self.assertIsNone(migrated.speculative_query(["newsletter"])[0]["source"])
        note_id = migrated.add_note(
            "Operations", "Send the files Friday.", "", ["files"], source="Meeting notes"
        )
        self.assertEqual(migrated.list_notes()[0]["source"], "Meeting notes")
        self.assertTrue(migrated.delete_note(7))
        self.assertFalse(migrated.delete_note(7))
        self.assertEqual(migrated.speculative_query(["newsletter"]), [])
        self.assertEqual(migrated.speculative_query(["files"])[0]["id"], note_id)
        with closing(sqlite3.connect(legacy)) as conn, conn:
            conn.execute("INSERT INTO notes_fts(notes_fts, rank) VALUES ('integrity-check', 1)")

    def test_temporal_filter_invalidates_prefetch_on_final_token(self):
        note_id = self.memory.add_note(
            "Cloud Server Pricing", "Server budget is $1,300/mo.", "", ["server"], days_ago=7
        )
        self.assertTrue(any(event["prefetched"] for event in self.feed("What was the server budget")))
        self.assertEqual(self.stream.staged_memory["id"], note_id)
        self.feed("yesterday?")
        self.assertIsNone(self.stream.staged_memory)
        self.assertIsNone(self.stream.prefetch_timestamp)
        self.assertIsNone(self.stream.get_staged_memory())

    def test_updated_temporal_phrase_uses_latest_constraint(self):
        note_id = self.memory.add_note(
            "Cloud Server Pricing", "Server budget is $1,300/mo.", "", ["server"], days_ago=7
        )
        self.feed("What was the server budget yesterday")
        self.assertIsNone(self.stream.staged_memory)
        self.feed("actually last week")
        self.assertEqual(self.stream.get_staged_memory()["id"], note_id)

    def test_final_revalidation_after_delete_and_transcript_replay(self):
        self.memory.add_note("Catering Budget", "Catering budget is $250.", "", ["catering"])
        seed_sample_data(self.memory)
        cloud_id = self.memory.add_note(
            "Server Budget", "Server budget is $1,300/mo.", "", ["server"]
        )
        self.feed("What was the server budget?")
        self.assertEqual(self.stream.staged_memory["id"], cloud_id)
        self.memory.delete_note(cloud_id)
        self.assertIsNone(self.stream.get_staged_memory())
        note = self.note_for("What was the catering budget?")
        self.assertEqual(note["topic"], "Catering Budget")

    def test_shared_terms_cannot_override_a_specific_subject(self):
        self.memory.add_note("Server Budget", "Server budget is $1,300/mo.", "", ["server"])
        self.assertIsNone(self.note_for("What was the catering budget?"))
        self.memory.add_note("Catering Budget", "Catering budget is $250.", "", ["catering"])
        self.assertIsNone(self.note_for("What was the budget?"))
        self.assertEqual(self.note_for("What was the catering budget?")["topic"], "Catering Budget")

    def test_demo_facts_use_note_content(self):
        seed_sample_data(self.memory)
        cases = (
            ("Remember what we decided last week about the server pricing did we say 45k or 60k?",
             "₹45,000/mo, 10% discount"),
            ("Hey do you remember when is the compiler lab viva deadline?", "2:30 PM"),
            ("Which database did we pick for the mobile app?", "SQLite + LanceDB"),
        )
        for question, cue in cases:
            with self.subTest(question=question):
                note = self.note_for(question)
                self.assertEqual(self.gate.decide(question, note)["decision"], "SPEAK")
                self.assertEqual(generate_micro_nudge(question, note), cue)
                self.assertLessEqual(len(cue.split()), 5)
                self.assertGreaterEqual(len(cue.split()), 2)

    def test_new_notes_and_question_specific_cues(self):
        self.memory.add_note("Render Server Pricing", "Budget: $38,200/mo with 12% off.", "", [])
        self.memory.add_note("Robotics Lab Viva", "Submission by 21st January. Viva at 11:15 AM.", "", [])
        self.memory.add_note("Photo App Database", "We chose DuckDB over MySQL.", "", [])
        for question, expected in (
            ("What was the render server discount?", "12% discount"),
            ("What time is the robotics lab viva?", "11:15 AM"),
            ("Which database did we choose for the photo app?", "Use DuckDB"),
        ):
            with self.subTest(question=question):
                self.assertEqual(generate_micro_nudge(question, self.note_for(question)), expected)

    def test_silence_for_small_talk_and_unclear_notes(self):
        note = {"topic": "Render Server Pricing", "summary": "Budget: $38,200/mo."}
        for speech in ("How are you?", "Good morning!", "Do you want to grab coffee?", "Kya haal hai"):
            self.assertEqual(self.gate.decide(speech, note)["decision"], "SILENCE")
        self.assertEqual(self.gate.decide("Good morning! What was the server budget?", note)["decision"], "SPEAK")
        self.assertEqual(self.gate.decide("Server ka budget kitna final hua tha", note)["decision"], "SPEAK")
        self.assertEqual(self.gate.decide("Namaste, server budget kitna tha", note)["decision"], "SPEAK")

        unresolved = {
            "topic": "Server Budget",
            "summary": "Still considering $30,000 or $45,000.",
        }
        self.assertEqual(generate_micro_nudge("What was the budget?", unresolved), "")
        self.assertEqual(generate_micro_nudge("What was the budget?", None), "")
        with patch("copilot.subprocess.run") as run:
            CopilotDispatcher().whisper_to_ear("")
            run.assert_not_called()

    def test_budget_comparison_uses_its_own_field(self):
        note = {"topic": "Server Budget", "summary": "Agreed to ₹38,200/mo with 12% off."}
        question = "What was our budget and discount?"
        for reply, action in (
            ("45k with 12% discount", "CORRECT"),
            ("12k at 12% off", "CORRECT"),
            ("38.2k, 12 percent off", "SILENCE"),
            ("Um, 38200", "WHISPER"),
            ("Maybe 38.2k", "WHISPER"),
            ("38.2k or 45k", "WHISPER"),
            ("12% off", "WHISPER"),
            ("", "WHISPER"),
        ):
            with self.subTest(reply=reply):
                self.assertEqual(self.gate.evaluate_user_response(reply, note, question)["action"], action)
        self.assertEqual(self.gate.evaluate_user_response("₹38,200/month", note)["action"], "SILENCE")
        self.assertEqual(self.gate.evaluate_user_response("12%", note, "How much was the discount?")["action"], "SILENCE")

    def test_date_time_and_technology_comparison(self):
        note = {"topic": "Robotics Lab Viva", "summary": "Submission by 21st January. Viva at 11:15 AM."}
        question = "What time is the robotics viva?"
        self.assertEqual(self.gate.evaluate_user_response("11:15 PM", note, question)["action"], "CORRECT")
        self.assertEqual(self.gate.evaluate_user_response("11:15", note, question)["action"], "WHISPER")
        self.assertEqual(self.gate.evaluate_user_response("11:15 AM", note, question)["action"], "SILENCE")
        note = {"topic": "Photo App Database", "summary": "We chose DuckDB over MySQL."}
        question = "Which database did we pick?"
        self.assertEqual(self.gate.evaluate_user_response("MySQL", note, question)["action"], "CORRECT")
        self.assertEqual(self.gate.evaluate_user_response("DuckDB", note, question)["action"], "SILENCE")
        self.assertEqual(self.gate.evaluate_user_response("Uh", note, question)["action"], "WHISPER")


if __name__ == "__main__":
    unittest.main()
