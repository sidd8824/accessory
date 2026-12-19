import unittest

from note_edit import apply_edit


class NoteEditTests(unittest.TestCase):
    def sample_items(self):
        return [
            {"kind": "Notes", "title": "Remaining allocation", "text": "marketing · ₹12,500 remaining",
             "detail": "", "uncertain": True, "financial": True},
            {"kind": "Action items", "text": "prepare presentation · 19 minutes before 11:00 AM",
             "detail": "10:41 AM", "uncertain": True},
            {"kind": "Action items", "text": "continue working on the mobile application",
             "detail": "Sreens", "uncertain": True},
        ]

    def test_voice_confirm_and_discard(self):
        for phrase in ("confirm", "looks good", "Haan theek hai", "save karo"):
            out = apply_edit({"title": "Budget", "items": self.sample_items(), "command": phrase})
            self.assertEqual(out["action"], "confirm", phrase)
            self.assertTrue(all(not it["uncertain"] and it["status"] == "Confirmed" for it in out["items"]))
        out = apply_edit({"title": "Budget", "items": self.sample_items(), "command": "discard note"})
        self.assertEqual(out["action"], "discard")

    def test_change_minutes_recalculates_deadline(self):
        out = apply_edit({"title": "Meeting", "items": self.sample_items(),
                          "command": "change 19 minutes to 90 minutes"})
        self.assertEqual(out["action"], "edit")
        self.assertIn("90 minutes before 11:00 AM", out["items"][1]["text"])
        self.assertEqual(out["items"][1]["detail"], "9:30 AM")
        self.assertFalse(out["items"][1]["uncertain"])

    def test_change_financial_amount_by_label(self):
        out = apply_edit({"title": "Budget", "items": self.sample_items(),
                          "command": "change marketing to 15000"})
        self.assertEqual(out["action"], "edit")
        self.assertIn("₹15,000", out["items"][0]["text"])
        self.assertFalse(out["items"][0]["uncertain"])

    def test_change_name_returns_learned_pair(self):
        out = apply_edit({"title": "Tasks", "items": self.sample_items(),
                          "command": "change Sreens to Shreyansh"})
        self.assertEqual(out["action"], "edit")
        self.assertEqual(out["items"][2]["detail"], "Shreyansh")
        self.assertEqual(out["learned_pair"], ["Sreens", "Shreyansh"])

    def test_remove_and_add_and_rename(self):
        out = apply_edit({"title": "Draft", "items": self.sample_items(), "command": "remove the second item"})
        self.assertEqual(len(out["items"]), 2)
        out2 = apply_edit({"title": "Draft", "items": out["items"], "command": "rename title to Final Budget"})
        self.assertEqual(out2["title"], "Final Budget")
        out3 = apply_edit({"title": "Final Budget", "items": out2["items"], "command": "add task Email Deepraj"})
        self.assertEqual(out3["items"][-1]["kind"], "Action items")
        self.assertEqual(out3["items"][-1]["text"], "Email Deepraj")


if __name__ == "__main__":
    unittest.main()
