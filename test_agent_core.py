import json
import unittest
from datetime import datetime, timedelta
from unittest.mock import patch

from agent_core import answer


NOW = datetime(2026, 12, 14, 15)  # Monday in the host's timezone.


def source(key, title, text, days=0, kind="note"):
    return dict(id=key, title=title, text=text, kind=kind,
                created=int((NOW - timedelta(days=days)).timestamp() * 1000))


SERVER = source("s", "Server budget", "We agreed on ₹45,000 per month.", 1)
FOOD = source("f", "Catering budget", "Do not exceed $250.", 7)
ACTION = source("a", "Launch", "Mira will check the build by Friday.", kind="Action item")


def ask(query, rows=(SERVER, FOOD, ACTION), context=()):
    reply = answer(dict(query=query, sources=list(rows), context=list(context),
                        now=int(NOW.timestamp() * 1000)))
    json.dumps(reply, allow_nan=False)
    return reply


class AgentTests(unittest.TestCase):
    def test_specific_subject_and_negation(self):
        result = ask("What was the catering cost?")
        self.assertEqual(result["sources"], ["f"])
        self.assertIn("Do not exceed $250.", result["text"])
        self.assertEqual(ask("What was the travel budget?")["state"], "blocked")

    def test_dates(self):
        for phrase, ids in [("today", ["a"]), ("yesterday", ["s"]), ("this week", ["a"]),
                            ("last week", ["s", "f"]), ("last 7 days", ["a", "s"]),
                            ("2026-12-07", ["f"]), ("last Monday", ["f"]),
                            ("7 days ago", ["f"]), ("last month", [])]:
            with self.subTest(phrase):
                self.assertEqual(ask("What did we discuss " + phrase)["sources"], ids)
        self.assertEqual(ask("notes 2026-02-30")["state"], "clarify")
        self.assertEqual(ask("notes today or yesterday")["state"], "clarify")

    def test_restate(self):
        self.assertEqual(ask("Server budget today, actually yesterday")["sources"], ["s"])
        self.assertEqual(ask("Server budget, sorry I meant catering")["sources"], ["f"])

    def test_ambiguity_and_followup(self):
        result = ask("What was the budget?")
        self.assertEqual(result["state"], "clarify")
        self.assertNotIn("$250", result["text"])
        self.assertEqual(ask("second one", context=result["sources"])["sources"], ["f"])
        self.assertEqual(ask("Summarize that", context=["missing"])["state"], "blocked")
        self.assertEqual(ask("Summarize that")["state"], "clarify")
        self.assertEqual(ask("And the budget?", context=["s"])["sources"], ["s"])
        self.assertEqual(ask("Catering budget", context=["s"])["sources"], ["f"])

    def test_revisions(self):
        newer = source("c", "Server budget", "₹52,000.")
        self.assertEqual(ask("Server budget", [newer, SERVER])["state"], "clarify")
        newer["text"] = "Correction: ₹52,000."
        self.assertEqual(ask("Server budget", [newer, SERVER])["sources"], ["c"])
        self.assertEqual(ask("Server budget yesterday", [newer, SERVER])["sources"], ["s"])
        newer["text"] = "Correction: maybe ₹52,000."
        self.assertEqual(ask("Server budget", [newer, SERVER])["state"], "blocked")

    def test_correction_invalidates_old_terms_and_context(self):
        rows = [SERVER, source("c", "Server budget", "Correction: $500.")]
        self.assertEqual(ask("Summarize that", rows, ["s"])["state"], "blocked")
        self.assertEqual(ask("Server monthly", rows)["sources"], [])
        self.assertEqual(ask("Server month", rows)["sources"], [])

    def test_email_scope(self):
        mail = source("e", "Launch", "Could we meet on Friday?", kind="Email")
        result = ask("Summarize my emails", [mail, ACTION])
        self.assertEqual(result["sources"], ["e"])
        self.assertIn(mail["text"], result["text"])

    def test_invalid_evidence(self):
        for row in [None, {}, dict(SERVER, created=True), dict(SERVER, created=float("nan")),
                    dict(SERVER, kind="Question"), dict(SERVER, blocked=True),
                    dict(SERVER, kind="disputed"), dict(SERVER, text="Should we spend $50?"),
                    dict(SERVER, id=""), dict(SERVER, text="   "), dict(SERVER, title=[]),
                    source("future", "Server budget", "$20", -1)]:
            with self.subTest(row):
                self.assertEqual(ask("Server budget", [row])["state"], "blocked")
        self.assertEqual(ask("Server budget", [SERVER, SERVER])["sources"], [])
        for payload in [None, {}, {"query": []}, {"query": "notes", "now": "now"}]:
            self.assertEqual(answer(payload)["state"], "clarify")

    def test_hindi_lookup(self):
        self.assertEqual(ask("सर्वर का बजट कितना था")["sources"], ["s"])
        self.assertEqual(ask("What was the server budget?", [
            source("b", "सर्वर बजट", "बजट ₹45,000 है।")])["sources"], ["b"])

    def test_draft_and_external_requests(self):
        result = ask("Draft a follow-up email to Rahul about that", context=["a"])
        self.assertEqual(result["state"], "draft")
        self.assertEqual(result["sources"], ["a"])
        self.assertIn(ACTION["text"], result["draft"])
        addressed = ask("Draft a follow-up email to Rahul about the server budget")
        self.assertEqual(addressed["state"], "draft")
        self.assertEqual(addressed["sources"], ["s"])
        self.assertTrue(addressed["draft"].startswith("Hi Rahul,"))
        self.assertIn(SERVER["text"], addressed["draft"])
        for query in ["Send it", "Delete my notes", "Draft and send the email"]:
            self.assertEqual(ask(query, context=["a"])["state"], "blocked")

    def test_email_recipient_parity(self):
        from assistant_tools import draft_email
        note = {"summary": SERVER["text"], "topic": SERVER["title"]}
        for target in ("Rahul", "rahul@example.com", "Rahul Dev Sharma"):
            query = f"Draft an email to {target} about the server budget"
            draft = draft_email(query, note)
            response = ask(query)
            self.assertEqual(response["recipient"], draft.recipient)
            self.assertEqual(response["draft"].splitlines()[0], draft.body.splitlines()[0])
            self.assertEqual(response["sources"], ["s"])
        for target in ("", " to him", " to Rahul and Mira", " to the team"):
            query = f"Draft an email{target} about the server budget"
            with self.assertRaises(ValueError) as error:
                draft_email(query, note)
            response = ask(query)
            self.assertEqual(response["text"], str(error.exception))
            self.assertEqual(response["state"], "clarify")
            self.assertNotIn("draft", response)

    def test_actions_and_decisions(self):
        self.assertEqual(ask("List my action items")["sources"], ["a"])
        self.assertEqual(ask("What did we decide yesterday?")["sources"], ["s"])
        self.assertEqual(ask("What did we decide today?")["state"], "blocked")

    @patch("agent_core.HTTPConnection")
    def test_long_note_fallback_and_latest(self, connection):
        connection.return_value.request.side_effect = ConnectionRefusedError
        note = source("recent", "Build", "One.\nTwo.\nThree.\nFour.")
        result = ask("Summarize my latest note", [SERVER, note])
        self.assertEqual(result["sources"], ["recent"])
        self.assertIn("One.\nTwo.\nThree.", result["text"])
        self.assertNotIn("Four.", result["text"])

    @patch("agent_core.HTTPConnection")
    def test_local_extractive_selection(self, connection):
        rows = [source(str(i), "Build", f"Build {i} completed.", i) for i in range(5)]
        ask("List notes", rows)
        ask("Summarize notes", rows[:3])
        connection.assert_not_called()
        response = connection.return_value.getresponse.return_value
        response.status = 200
        for indices in [[4, 1, 2], [0, 1, 99], [True, 2, 3], [1, 1, 1], "invented"]:
            response.read.return_value = json.dumps({"response": json.dumps({"indices": indices})})
            result = ask("Summarize notes", rows)
            expected = ["1", "2", "4"] if indices == [4, 1, 2] else ["0", "1", "2"]
            self.assertEqual(result["sources"], expected)
            self.assertNotIn("invented", result["text"])
        connection.return_value.request.side_effect = TimeoutError
        self.assertEqual(ask("Summarize notes", rows)["sources"], ["0", "1", "2"])
        connection.assert_called_with("127.0.0.1", 11434, timeout=2)


if __name__ == "__main__":
    unittest.main()
