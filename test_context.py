import unittest

from conversation import extract, question_subject


class ContextTests(unittest.TestCase):
    def test_adjacent_schedule(self):
        for phrase, name in [("What time does the workshop start?", "workshop"),
                             ("Rehearsal kab hai?", "Rehearsal"), ("परीक्षा कब होगी?", "परीक्षा")]:
            lines = [dict(id=1, text=phrase, end_ms=2300), dict(id=2, text="Tuesday at 4:15 PM.", start_ms=2400)]
            for enabled in (True, False):
                out, pending = extract(lines, enabled)
                self.assertEqual(out["schedule"], [dict(text=name, when="Tuesday at 4:15 PM", line_ids=[1,2])])
                self.assertFalse(pending)
                self.assertEqual(bool(out.get("questions")), enabled)
            lines[1]["start_ms"] = 12000
            self.assertFalse(extract(lines, True)[0]["schedule"])

    def test_bare_reply_is_not_a_guess(self):
        for phrase in ("Who confirmed the review?", "When is it?", "When is the test or lunch?",
                       "Dinner aur lunch kab hai?", "Is Friday free?"):
            self.assertIsNone(question_subject(phrase))
        lines = [dict(id=5,text="When is the call? I don't know. Friday at 4 PM.")]
        self.assertFalse(extract(lines, True)[0]["schedule"])

    def test_unclear_question_retains_warning(self):
        lines = [dict(id=7,text="When is rehearsal?", end_ms=100, warnings=["unclear"]),
                 dict(id=8,text="Sunday at 3 pm.", start_ms=120)]
        self.assertTrue(extract(lines,True)[0]["schedule"][0]["uncertain"])

    def test_positive_replacement_only(self):
        for text, good, rejected in [
            ("I thought it was copper. The lab identified brass instead.", "brass", "copper"),
            ("Anika won doubles, not June.", "Anika", "June"),
            ("Car gate 13 pe hai, gate 12 pe nahi.", "13", "12"),
            ("Concert starts Sunday 9 PM, not 9 AM.", "9 PM", "9 AM"),
        ]:
            result,pending = extract([dict(id=2,text=text)], True)
            self.assertFalse(pending, text)
            self.assertIn(good, str(result))
            self.assertNotIn(rejected, str(result))

    def test_do_not_strip_qualifiers(self):
        for text in ("Concert starts Tuesday 9 PM, not confirmed.",
                     "We selected the venue, not yet.", "I will review slides. The lab confirmed brass instead."):
            self.assertTrue(extract([dict(id=1,text=text)], True)[1])

    def test_followup_topics_and_hindi_times(self):
        for phrase, names in [
            ("When is the seminar? Monday at 9 am. And the lab? Tuesday at 5 pm.", ["seminar", "lab"]),
            ("Lecture कब है? सोमवार शाम चार बजे। और class कब है? रविवार सुबह नौ बजे।", ["Lecture", "class"]),
            ("Is the exam on Tuesday at noon? No, they moved it to Thursday at 1 PM.", ["exam"]),
        ]:
            out, pending = extract([dict(id=1, text=phrase)], False)
            self.assertFalse(pending)
            self.assertNotIn("questions", out)
            self.assertEqual([s["text"] for s in out["schedule"]], names)
        for phrase in ("Who called? And the class? Friday at 4 pm.",
                       "Is the vote or class on Tuesday at noon? They moved it to Sunday at 5 pm."):
            self.assertFalse(extract([dict(id=1, text=phrase)], True)[0]["schedule"])

    def test_explicit_answer_and_reassignment(self):
        for phrase, names in [
            ("Report kaun likhega? Nahi, Alka report draft karegi. Arun charts check karega.", ["Alka", "Arun"]),
            ("Did we ask Noah? Noah is away. Lea will submit the report by Friday instead.", ["Lea"]),
        ]:
            out, pending = extract([dict(id=1, text=phrase, warnings=["noise"])], True)
            self.assertFalse(pending)
            self.assertEqual([a["owner"] for a in out["actions"]], names)
            self.assertTrue(all(a.get("uncertain") for a in out["actions"]))

    def test_unanswered_question_and_hold(self):
        out, pending = extract([dict(id=1, text="Does it support audio? I don't know yet. Has anyone booked it? No, nobody has. Keep the booking on hold.")], True)
        self.assertEqual(len(out["questions"]), 2)
        self.assertFalse(pending or out["actions"])
        self.assertEqual(out["notes"][-1]["title"], "On hold")

    def test_ambiguous_rate_not_bound(self):
        for topic in ("Cars aur bikes", "Cars ya buses"):
            phrase = topic + " ka daily rent kitna hai? Nahi, vendor ne ₹300 se ₹500 per day bola hai."
            self.assertTrue(extract([dict(id=1, text=phrase)], True)[1])

    def test_no_send_is_a_note_not_an_action(self):
        lines = [dict(id=1,text="When is planning? Tuesday at 4 PM. Alex will finish the draft by Friday. Do not send the email.")]
        result, remaining = extract(lines, True)
        self.assertFalse(remaining)
        self.assertEqual(result["notes"][0]["text"], "Do not send the email.")
        self.assertEqual(result["schedule"][0]["text"], "planning")
        self.assertEqual([a["owner"] for a in result["actions"]], ["Alex"])
        self.assertTrue(extract([dict(id=1,text="Alex will send the email. Do not send the email.")], True)[1])

    def test_spaced_meridiem_keeps_its_event(self):
        for suffix in ("p.m.", "P M.", "PM."):
            result, pending = extract([dict(id=1, text="When is practice? Friday at 5 " + suffix)], True)
            self.assertFalse(pending)
            self.assertEqual(result["schedule"][0]["text"], "practice")
            self.assertEqual(result["schedule"][0]["when"], "Friday at 5 PM")

    def test_name_boundary_and_timed_task(self):
        result, rest = extract([dict(id=1,text="Maya Singh will review slides by Friday. Lena will submit papers by Monday at 3.30pm.")], True)
        self.assertFalse(rest)
        self.assertEqual(result["actions"][0]["owner"], "Maya Singh")
        self.assertTrue(result["actions"][0]["uncertain"])
        self.assertEqual(result["actions"][1]["deadline"], "Monday at 3:30 PM")

    def test_overlap_preserves_day_without_assigning_ambiguous_time(self):
        result, rest = extract([dict(id=1, text="Lena will submit papers by Friday at 6.30am.",
                                     warnings=["Possible missing speech. Verify the amount and preceding deadline."])], True)
        self.assertFalse(rest)
        self.assertEqual(result["actions"][0]["deadline"], "Friday")
        self.assertTrue(result["actions"][0]["uncertain"])
        self.assertFalse(result["schedule"])


class ReplyAuditTests(unittest.TestCase):
    def test_reply_survives_and_omission_is_detected(self):
        from conversation import preserve_replies
        from note_critic import audit
        lines = [dict(id=1, text="Is the license approved?", end_ms=200),
                 dict(id=2, text="I don't know yet. Can we ask tomorrow?", start_ms=300)]
        result, _ = extract(lines, True)
        self.assertTrue(audit(result, lines)["critique"]["omission"])
        preserve_replies(result, lines)
        self.assertEqual(result["questions"][0]["answer"], "I don't know yet.")
        self.assertEqual(result["questions"][0]["line_ids"], [1,2])
        self.assertNotIn("answer", result["questions"][1])
        self.assertFalse(audit(result, lines)["critique"]["checks"])
        lines[1]["start_ms"] = 5000
        empty = dict(questions=[])
        preserve_replies(empty, lines)
        self.assertFalse(empty["questions"])

    def test_unresolved_hinglish_and_questions_disabled(self):
        from conversation import preserve_replies
        for reply in ["Pata nahi.", "अभी पता नहीं।", "Not sure yet.", "I don’t know."]:
            lines = [dict(id=1, text="Approval mila? " + reply, warnings=["noise"])]
            result = {}
            preserve_replies(result, lines)
            self.assertEqual(result, {})
            result["questions"] = []
            preserve_replies(result, lines)
            self.assertTrue(result["questions"][0]["uncertain"])
            self.assertEqual(result["questions"][0]["answer"], reply)
