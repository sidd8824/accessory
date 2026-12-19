import unittest

import finance_notes
import note_critic
import recording


class FinanceNotesTests(unittest.TestCase):
    def test_hinglish_budget_with_remaining_balance_and_rejected_subscription(self):
        lines = [
            {"id": 1, "text": "हमने इनिशियली सेवेंटी फाइव thousand रुपीस का बजट डिसाइड किया था"},
            {"id": 2, "text": "लेकिन अब फाइनली बजट सिक्सटी टू थाउजेंड फाइव हंड्रेड है"},
            {"id": 3, "text": "इसमें से thirty thousand hardware के लिए twenty thousand software के लिए और remaining marketing के लिए रखेंगे"},
            {"id": 4, "text": "मंथली सब्सक्रिपशन"},
            {"id": 5, "text": "फィฟ्टीन हंड्रेड है", "turbo_text": "मंतली सब्क्रिप्शन 1500 है 15,000 नहीं"},
            {"id": 6, "text": "फィफ्टीन हं आ फिफ्टीन थाउजेंड नही", "turbo_text": "मंतली सब्क्रिप्शन 1500 है 15,000 नहीं"},
            {"id": 7, "text": "OK।"},
        ]
        result = finance_notes.extract(lines, True)
        self.assertIsNotNone(result)
        texts = [n["text"] for n in result["notes"]]
        self.assertIn("₹62,500 (initially ₹75,000)", texts)
        self.assertIn("hardware · ₹30,000", texts)
        self.assertIn("software · ₹20,000", texts)
        self.assertIn("marketing · ₹12,500 remaining", texts)
        self.assertIn("subscription · ₹1,500 monthly", texts)
        self.assertFalse(any("15,000" in t for t in texts))
        self.assertEqual(result["actions"], [])
        self.assertEqual(result["schedule"], [])
        self.assertEqual(result["questions"], [])
        self.assertTrue(all(n.get("financial") for n in result["notes"]))

    def test_turbo_numeric_hinglish_budget(self):
        lines = [{
            "id": 1,
            "text": "हमने इनीचली 75,000 रुटीज का बजट डिसाइड किया था लेकिन अब फाइनली बजट 62,500 है "
                    "इसमें से 30,000 हार्डवेर के लिए 20,000 सॉफ्ट्वेर के लिए और रिमेनिंग मार्केटिंग के लिए रखेंगे "
                    "मंतली सब्क्रिप्शन 1500 है 15,000 नहीं ओके",
        }]
        result = finance_notes.extract(lines, False)
        self.assertIsNotNone(result)
        texts = [n["text"] for n in result["notes"]]
        self.assertIn("marketing · ₹12,500 remaining", texts)
        self.assertIn("subscription · ₹1,500 monthly", texts)

    def test_unresolved_without_turbo_confirmation_for_corrupted_script(self):
        lines = [
            {"id": 1, "text": "Our initial budget was ₹75,000, but now the final budget is ₹62,500."},
            {"id": 2, "text": "₹30,000 for hardware, ₹20,000 for software, and remaining for marketing."},
            {"id": 3, "text": "Monthly subscription is फィฟ्टीन hundred, fifteen thousand nahi."},
        ]
        result = finance_notes.extract(lines, False)
        self.assertIsNotNone(result)
        self.assertIn("subscription · amount unresolved monthly", [n["text"] for n in result["notes"]])

    def test_critic_flags_rejected_amount_and_invented_financial_claims(self):
        lines = [{"id": 1, "text": "Monthly subscription is ₹1,500, not ₹15,000."}]
        proposal = {
            "notes": [
                {"title": "Subscription", "text": "₹1,500 for the first month and ₹15,000 for the full term", "line_ids": [1]},
            ],
            "actions": [
                {"text": "Confirm allocation with finance team", "owner": None, "deadline": None, "line_ids": [1]},
            ],
            "schedule": [],
            "corrections": [],
        }
        audited = note_critic.audit(proposal, lines)
        self.assertTrue(audited["notes"][0].get("uncertain"))
        self.assertTrue(audited["actions"][0].get("uncertain"))
        self.assertTrue(audited["critique"]["omission"])
        self.assertTrue(any("rejected amount" in c.lower() for c in audited["critique"]["checks"]))
        self.assertTrue(any("finance team" in c.lower() for c in audited["critique"]["checks"]))


if __name__ == "__main__":
    unittest.main()
