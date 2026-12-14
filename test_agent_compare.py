from unittest import TestCase
from test_agent_core import ask, source


class CompareTests(TestCase):
    def test_roles(self):
        rows = [source("a","Studio","The supplier quoted ₹52,000. Our approved budget is still ₹45,000.")]
        result = ask("Compare the studio quote with the budget", rows)
        self.assertIn("₹7,000 above budget", result["text"])
        self.assertEqual(result["sources"], ["a"])
        self.assertIn("below budget", ask("Compare quote and budget",
            [source("a","Studio","Quote $1.20/month. Budget $2.50/month.")])["text"])

    def test_abstains(self):
        for text in ["Quote $10/month. Budget $12/year.", "Quote ₹10. Budget $12.",
                     "Quote ₹10. Budget ₹12. Quote ₹15.", "Quote ₹10 per seat. Budget ₹20.",
                     "Quote ₹10k. Budget ₹20.", "Quote ₹10. Old budget ₹12."]:
            with self.subTest(text):
                self.assertEqual(ask("Compare quote and budget", [source("a","Studio",text)])["state"],"clarify")
        self.assertEqual(ask("Compare quote and budget",[
            source("a","Lab","Quote $10."),source("b","Kitchen","Budget $20.")])["state"], "clarify")
