"""venv/bin/python -m unittest services.timers.test_timerrules"""
import unittest

from services.timers import timerrules as tr


class TimerRulesTest(unittest.TestCase):
    def test_wants(self):
        self.assertTrue(tr.wants({"match": ""}, "Pasta"))
        self.assertTrue(tr.wants({"match": "pasta"}, "Pasta water"))
        self.assertFalse(tr.wants({"match": "tea"}, "Pasta"))
        self.assertFalse(tr.wants({"match": ""}, "Pasta", "rule:timers:abc"))    # its own timer
        self.assertTrue(tr.wants({"match": ""}, "Amp", "rule:speakers:x"))

    def test_describe(self):
        self.assertEqual(tr.describe({"match": ""}), "Any timer finishes")
        self.assertEqual(tr.describe({"match": "Tea"}), 'A timer called "Tea" finishes')


if __name__ == "__main__":
    unittest.main()
