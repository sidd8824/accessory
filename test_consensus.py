import unittest
from speech_consensus import reconcile


class ConsensusTests(unittest.TestCase):
    def line(self, text):
        return [dict(id=1, text=text, warnings=[], start_ms=0, end_ms=1000)]

    def test_clock_needs_two_readings(self):
        source = self.line("And the class. Saturday to 30 pm. Are you attending?")
        alternate = self.line("And the class? Saturday at 2:30 pm. Are you attending?")
        self.assertFalse(reconcile(source, alternate, self.line("And the class? Saturday at 3:30 pm. Are you attending?"), "base"))
        self.assertTrue(reconcile(source, alternate, alternate, "base")[0]["warnings"])
        source[0]["text"] += " Do not send."
        self.assertFalse(reconcile(source, alternate, alternate, "base"))

    def test_anchored_name_leaves_other_edits_alone(self):
        source = self.line("Ask Lee and Maren about the lab. Eli will visit.")
        other = self.line("Ask Lee and Marin about the lab. Ella will visit.")
        reconcile(source, other, other, "base")
        self.assertEqual(source[0]["text"], "Ask Lee and Marin about the lab. Eli will visit.")
        self.assertTrue(source[0]["warnings"])

    def test_only_changed_lines_get_new_disagreement_warnings(self):
        source = self.line("And the lecture. Saturday to 30 pm. Is lunch included?")
        other = self.line("And the lecture? Saturday at 2:30 pm.") + self.line("Is lunch included?")
        chosen = reconcile(source, other, other, "base")
        self.assertTrue(chosen[0]["warnings"])
        self.assertFalse(chosen[1]["warnings"])

    def test_lost_negation_prevents_whole_passage_replacement(self):
        source = self.line("When is the talk. Do not send the file before Friday at 5 pm.")
        other = self.line("When is the talk? Do send the file before Friday at 5 pm.")
        self.assertFalse(reconcile(source, other, other, "base"))

    def test_budget_requires_label_agreement(self):
        from speech_consensus import corroborate_budget
        source = self.line("Initial budget was nine thousand rupees but now final approved budget is seven thousand. Two thousand for travel. Five thousand for equipment.")
        base = "Initial budget 9,000 Rs but final approved budget 7,000 in this 2,000 travel for 5,000 equipment"
        turbo = self.line("9000 7000 2000 5000")
        source[0]["warnings"] = ["Readings differ. sample"]
        corroborate_budget(source, turbo, self.line(base.replace("travel", "rent")))
        self.assertTrue(source[0]["warnings"])
        corroborate_budget(source, turbo, self.line(base))
        self.assertFalse(source[0]["warnings"])

    def test_insert_only_corroborated_price_with_neighbor_warning(self):
        source = self.line("Dora will submit drawings by Monday at 4 pm. Do not send the email.")
        other = self.line("Dora will submit drawings by Monday at 4 pm.") + self.line(
            "The budget for materials is 12,000 rupees.") + self.line("Do not send the email.")
        result = reconcile(source, other, other, "small")
        self.assertIn("12,000", result[1]["text"])
        self.assertIn("Possible missing speech", str(result[0]["warnings"]))
        conflicting = other.copy()
        conflicting[1] = self.line("The budget for materials is 13,000 rupees.")[0]
        self.assertFalse(reconcile(source, other, conflicting, "small"))

    def test_equivalent_price_and_clock_not_currency_or_sign_changes(self):
        from audio_checks import NUMBER_WARNING, compare
        for first, second, expected in [
            ("Tuesday at 9:30 AM", "Tuesday at 9.30am", False),
            ("Cost is five thousand rupees", "Cost is 5,000 rupees", False),
            ("Cost is ₹500", "Cost is -₹500", True),
            ("Cost is ₹500", "Cost is $500", True),
            ("Tuesday at 9:30 AM", "Tuesday at 9.30pm", True),
        ]:
            source, other = self.line(first), self.line(second)
            source[0]["warnings"] = [NUMBER_WARNING]
            compare(source,[0],other)
            self.assertEqual(bool(source[0]["warnings"]), expected, first)

    def test_supported_task_scoped_to_unedited_sentence(self):
        from speech_consensus import localized
        from conversation import extract
        source = self.line("Mira will only work on logo. John will handle backend by Monday.")
        other = self.line("Mira will only work on logo. Joan will handle backend by Monday.")
        proposed = localized(other, source, "small")
        tasks = extract(proposed, True)[0]["actions"]
        self.assertFalse(tasks[0].get("uncertain"))
        self.assertTrue(tasks[1].get("uncertain"))
        proposed[0]["text"] += " Thanks."
        self.assertTrue(extract(proposed, True)[0]["actions"][0]["uncertain"])

    def test_no_signed_or_negation_override(self):
        for first, second in [("-₹500", "₹500"), ("send", "not send")]:
            source = self.line(f"When is the meeting. We will {first} the file by Monday.")
            other = self.line(f"When is the meeting? We will {second} the file by Monday.")
            self.assertFalse(reconcile(source, other, other, "base"))

    def test_transliterated_deadline_keeps_its_marker(self):
        source = self.line("Mira will complete the website बाय Monday. Do not send the email.")
        other = self.line("Mira will complete the website by Monday. Do not send the email.")
        self.assertTrue(reconcile(source, other, other, "small"))
        other[0]["text"] = other[0]["text"].replace("by Monday", "after Monday")
        self.assertFalse(reconcile(source, other, other, "small"))

    def test_context_requires_exact_assignment_and_clean_evidence(self):
        from speech_consensus import context_candidates, verify_context
        source = self.line("Ada will submit the slides by Wednesday.")
        source[0]["warnings"] = ["Readings differ. example"]
        witness = self.line("Earlier discussion. Ada will submit the slides by Wednesday.")
        self.assertFalse(context_candidates(source, self.line("Una will submit the slides by Wednesday."), False))
        matches = context_candidates(source, witness, False)
        for bad in ["Ada will submit the slides by Friday.", "Unless canceled, Ada will submit the slides by Wednesday.",
                    "Ada will not submit the slides by Wednesday.", source[0]["text"] + " " + source[0]["text"]]:
            self.assertFalse(verify_context(matches, bad))
        self.assertTrue(verify_context(matches, witness[0]["text"]))
        self.assertFalse(source[0]["warnings"])
        source[0]["warnings"] = ["Weak speech recognition"]
        self.assertFalse(context_candidates(source, witness, True))

    def test_missing_leading_task_needs_two_readings_and_exact_tail(self):
        phrases = ["Ada will prepare reports by Thursday.", "Mira will submit slides by Friday.",
                   "When is the meeting?", "Tuesday at 9:30 am."]
        other = [self.line(s)[0] for s in phrases]
        source = self.line(" ".join(phrases[1:]))
        result = reconcile(source, other, other, "small")
        self.assertIn("Possible missing task", str(result[0]["warnings"]))
        self.assertFalse(result[2]["warnings"])
        self.assertFalse(reconcile(source, other, other[1:], "small"))
        source[0]["text"] = source[0]["text"].replace("Friday", "Monday")
        self.assertFalse(reconcile(source, other, other, "small"))

    def test_aligned_tasks_keep_single_name_and_mark_disputed_owner(self):
        other = [self.line(s)[0] for s in ["Nick Hall will review notes by Monday.",
                 "Maya will check drawings by Tuesday.", "When is lunch?", "Friday at noon."]]
        source = self.line("Nikhil will review notes by Monday. Maria will check drawings by Tuesday. When is lunch? Friday at noon.")
        result = reconcile(source, other, other, "small")
        self.assertTrue(result[0]["text"].startswith("Nikhil "))
        self.assertIn("Maria", str(result[1]["warnings"]))
