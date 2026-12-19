import unittest
from speech_consensus import reconcile


class ConsensusTests(unittest.TestCase):
    def line(self, text):
        return [dict(text=text, warnings=[], start_ms=0, end_ms=1000)]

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
