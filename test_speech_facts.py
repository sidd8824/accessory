import unittest
from speech_facts import before, normalize, values


class Facts(unittest.TestCase):
    def test_normalize(self):
        self.assertEqual(normalize("फोर फिफ्टीन पीएम"), "4:15 PM")
        self.assertEqual(normalize("four fifty pm"), "4:50 PM")
        self.assertEqual(normalize("twelve thousand five hundred rupees"), "₹12,500")
        self.assertEqual(normalize("twenty five thousand rupees"), "₹25,000")
        self.assertEqual(normalize("four sixty pm"), "four sixty pm")
        self.assertEqual(normalize("one two rupees"), "one two rupees")
        self.assertEqual(values("₹12,500 at four fifteen pm"), {"12500", "4:15"})

    def test_offsets(self):
        self.assertEqual(before("4:15 PM", 2), "2:15 PM")
        self.assertEqual(before("1:10 AM", 3), "10:10 PM (previous day)")
