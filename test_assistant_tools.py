import io
import json
import unittest
from urllib.error import URLError
from urllib.parse import parse_qs, urlsplit
from unittest.mock import patch

from assistant_tools import DemoSearch, EmailDraft, WebAnswer, WikipediaSearch, draft_email, focused_query


class FocusedQueryTest(unittest.TestCase):
    def test_canonical_query_uses_public_topic(self):
        self.assertEqual(focused_query("What is SQLite?"), "SQLite")
        self.assertEqual(focused_query("What does OpenAI GPT-4o mini cost?"), "gpt-4o-mini API pricing")

    def test_model_pricing_followup_uses_explicit_public_field(self):
        note = {
            "public_model": "GPT-4o-mini",
            "topic": "Private vendor approval",
            "summary": "Rahul negotiated a confidential discount.",
            "full_text": "Private meeting transcript.",
        }
        question = "And what is the current API price for the model we picked?"
        self.assertEqual(focused_query(question, note), "gpt-4o-mini API pricing")

    def test_existing_note_can_mark_one_public_identifier_in_summary(self):
        note = {"summary": "Private budget details.\nPublic model: gpt-4o-mini"}
        self.assertEqual(focused_query("How much does that model cost?", note), "gpt-4o-mini API pricing")
        note["summary"] += "\nPublic model: gpt-4o"
        self.assertIsNone(focused_query("How much does that model cost?", note))

    def test_private_content_and_unmarked_models_stay_local(self):
        note = {
            "topic": "gpt-4o-mini deal",
            "summary": "Use gpt-4o-mini. Rahul's private discount is 20%.",
            "full_text": "Public model: gpt-4o-mini",
        }
        self.assertIsNone(focused_query("How much does that model cost?", note))
        self.assertIsNone(focused_query("What did Rahul tell us about SQLite?", note))
        self.assertIsNone(focused_query("What is private-project.internal?", note))
        self.assertIsNone(focused_query("How much does gpt-4o-mini-secret cost?", note))
        self.assertIsNone(focused_query("What is our server pricing?", {"public_model": "gpt-4o-mini"}))
        self.assertIsNone(focused_query("How much does it cost?", {"public_model": "gpt-4o-mini-secret"}))


class SearchProviderTest(unittest.TestCase):
    def test_demo_is_deterministic_and_pricing_is_labeled(self):
        with patch("assistant_tools.urlopen") as open_url:
            provider = DemoSearch()
            sqlite = provider.search("SQLite")
            self.assertEqual(sqlite, provider.search("  sqlite  "))
            self.assertTrue(sqlite.sources)
            pricing = provider.search("gpt-4o-mini API pricing")
            self.assertIn("fictional", pricing.text)
            self.assertIsNone(provider.search("missing fixture"))
        open_url.assert_not_called()

    @patch("assistant_tools.urlopen")
    def test_wikipedia_returns_an_extract_and_canonical_article_link(self, open_url):
        payload = {
            "query": {"pages": [{
                "title": "Python (programming language)",
                "extract": "Python is a high-level programming language.\n It is dynamically typed.",
            }]}
        }
        open_url.return_value = io.BytesIO(json.dumps(payload).encode())

        result = WikipediaSearch(timeout=1.25).search("Python (programming language)")

        self.assertEqual(result, WebAnswer(
            "Python is a high-level programming language. It is dynamically typed.",
            ("https://en.wikipedia.org/wiki/Python_%28programming_language%29",),
        ))
        request = open_url.call_args.args[0]
        url = urlsplit(request.full_url)
        self.assertEqual((url.scheme, url.netloc), ("https", "en.wikipedia.org"))
        self.assertEqual(parse_qs(url.query)["titles"], ["Python (programming language)"])
        self.assertEqual(open_url.call_args.kwargs["timeout"], 1.25)

    @patch("assistant_tools.urlopen")
    def test_wikipedia_returns_none_for_failures_or_weak_evidence(self, open_url):
        provider = WikipediaSearch()
        for error in (TimeoutError(), URLError("offline")):
            with self.subTest(error=error):
                open_url.side_effect = error
                self.assertIsNone(provider.search("SQLite"))
        open_url.side_effect = None

        responses = (
            b"not JSON",
            b'{"query":{"pages":[{"title":"Missing","missing":true}]}}',
            b'{"query":{"pages":[{"title":"Ambiguous","extract":"Other meanings",'
            b'"pageprops":{"disambiguation":""}}]}}',
            b'{"query":{"pages":[{"title":"Empty","extract":"  "}]}}',
        )
        for response in responses:
            with self.subTest(response=response):
                open_url.return_value = io.BytesIO(response)
                self.assertIsNone(provider.search("SQLite"))

    @patch("assistant_tools.urlopen")
    def test_wikipedia_skips_api_pricing(self, open_url):
        self.assertIsNone(WikipediaSearch().search("gpt-4o-mini API pricing"))
        open_url.assert_not_called()


class DraftEmailTest(unittest.TestCase):
    def test_draft_uses_saved_summary_and_requested_recipient(self):
        note = {
            "topic": "Cloud server budget",
            "summary": "Agreed on ₹90,000 per month with 5% off.",
            "full_text": "Confidential source transcript.",
        }
        with patch("assistant_tools.urlopen") as open_url:
            draft = draft_email("Draft a follow-up email to Rahul", note)
        open_url.assert_not_called()
        self.assertIsInstance(draft, EmailDraft)
        self.assertEqual(draft.recipient, "Rahul")
        self.assertEqual(draft.subject, "Follow-up on Cloud server budget")
        self.assertTrue(draft.body.startswith("Hi Rahul,"))
        self.assertIn(note["summary"], draft.body)
        self.assertNotIn(note["full_text"], draft.body)

    def test_draft_accepts_address_and_optional_topic(self):
        draft = draft_email("Please draft an email to rahul@example.com.", {"summary": "The draft is ready."})
        self.assertEqual(draft.recipient, "rahul@example.com")
        self.assertEqual(draft.subject, "Following up")
        self.assertTrue(draft.body.startswith("Hi,"))

    def test_draft_rejects_unrelated_selected_note(self):
        with self.assertRaisesRegex(ValueError, "matching"):
            draft_email("Draft an email to Rahul about the studio budget",
                        {"topic": "Travel budget", "summary": "Train tickets cost ₹500."})

    def test_draft_asks_for_missing_recipient_or_summary(self):
        for request in ("Draft an email", "Draft an email to him", "Draft an email to Rahul and Priya"):
            with self.subTest(request=request), self.assertRaisesRegex(ValueError, "recipient|receive"):
                draft_email(request, {"summary": "The draft is ready."})

        with self.assertRaisesRegex(ValueError, "Choose a saved note"):
            draft_email("Draft a follow-up email to Rahul", {"full_text": "Transcript only."})


if __name__ == "__main__":
    unittest.main()
