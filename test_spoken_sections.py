import unittest

from conversation import extract


class SpokenSectionTests(unittest.TestCase):
    def parse(self, *parts):
        return extract([dict(id=i+1, text=part, start_ms=i*2000, end_ms=(i+1)*2000)
                        for i,part in enumerate(parts)], True)

    def test_negated_time_and_relative_deadline(self):
        result, rest = self.parse("हाँ मोहन कल जो डॉक्टर सेन के साथ मीटिंग है वो मंडे को 2 30 पीएम पे नही",
                                  "actually five fifteen pm पे है",
                                  "रिपोर्ट मीटिंग से तीन घंटे पहले रेडी होनी चाहिए",
                                  "Lea will submit forms by Tuesday.")
        self.assertFalse(rest)
        self.assertEqual([e["when"] for e in result["schedule"]], ["Monday 5:15 PM"])
        self.assertEqual(result["actions"][0]["deadline"], "2:15 PM")
        self.assertEqual(result["actions"][0]["line_ids"], [1,2,3])
        self.assertEqual(result["actions"][1]["owner"], "Lea")

    def test_totals_and_rejected_cost(self):
        for total in ("six", "seven"):
            result, rest = self.parse("Initial budget was eight thousand rupees but now final approved budget is",
                                      total + " thousand. Two thousand for travel. Four thousand for supplies.",
                                      "The annual service fee is six hundred rupees, not.", "Six thousand.")
            self.assertFalse(rest)
            self.assertEqual(len(result["notes"]), 4)
            self.assertEqual(result["notes"][-1]["text"], "service fee · ₹600 annual")
            self.assertEqual(bool(result["notes"][0].get("uncertain")), total == "seven")
            self.assertFalse(result["actions"])

    def test_fragments_and_topics(self):
        result, rest = self.parse("Asha and Leo are working on Orbit. Ravi will.", "Review the layout.",
                                  "On Monday at 9 a.m.")
        self.assertFalse(rest)
        self.assertEqual(result["actions"][0]["owner"], "Ravi")
        self.assertEqual(result["actions"][0]["deadline"], "Monday at 9 AM")
        result, rest = self.parse("When is the market?", "Monday at noon.", "And the auction?", "Friday at 2:30 pm.")
        self.assertFalse(rest)
        self.assertEqual([e["text"] for e in result["schedule"]], ["market","auction"])

    def test_reassigned_task_does_not_change_the_next_owner(self):
        result, rest = self.parse("So Sam will design the dashboard by Monday.",
                                  "Joy will only work on photos. Don't send the status email yet.")
        self.assertFalse(rest)
        self.assertEqual([(i["owner"],i["deadline"]) for i in result["actions"]], [("Sam","Monday"),("Joy",None)])
        self.assertEqual(result["notes"][0]["title"], "Do not send")
