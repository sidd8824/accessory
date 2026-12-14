import base64
import unittest
from unittest.mock import patch
from agent_api import run_agent


class SkillTests(unittest.TestCase):
    def test_isolation(self):
        with patch("agent_api.WikipediaSearch.search") as search:
            with self.assertRaises(ValueError):
                run_agent(dict(skill="wikipedia", query="SQLite", sources=[{"text":"private"}]))
            with self.assertRaises(ValueError):
                run_agent(dict(skill="send-email", query="Send now"))
            search.assert_not_called()

    def test_mail_plain_text_only(self):
        raw = b"""From: Dev <dev@example.org>
Subject: Milestone
Date: Fri, 11 Dec 2026 10:00:00 +0530
Content-Type: multipart/alternative; boundary=x

--x
Content-Type: text/plain

Review on Friday
--x
Content-Type: text/html

<img src="https://example.org/pixel">
--x--
"""
        item = run_agent(dict(skill="import-email", message=base64.b64encode(raw).decode()))
        self.assertEqual(item["text"], "Review on Friday")
        self.assertIn("Dev", item["title"])
        self.assertGreater(item["created"], 0)

    def test_no_automatic_web_fallback(self):
        with patch("agent_api.WikipediaSearch.search") as search:
            self.assertEqual(run_agent(dict(query="What is SQLite?", sources=[]))["state"], "blocked")
            search.assert_not_called()
