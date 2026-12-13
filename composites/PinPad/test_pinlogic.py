import unittest

from composites.PinPad.pinlogic import (
    MORE, OK, WRONG, PinEntry, UnlockWindow, grace_seconds, knob_focus,
)


class PinEntryTest(unittest.TestCase):
    def test_checks_on_last_digit(self):
        e = PinEntry("2580")
        self.assertEqual([e.add(d) for d in "258"], [MORE, MORE, MORE])
        self.assertEqual(e.add("0"), OK)

    def test_wrong_clears(self):
        e = PinEntry("2580")
        for d in "111":
            e.add(d)
        self.assertEqual(e.add("1"), WRONG)
        self.assertEqual(e.code, "")
        self.assertEqual(e.wrong_count, 1)

    def test_no_fifth_digit(self):
        e = PinEntry("12345")
        self.assertEqual(e.length, 5)
        for d in "1234":
            self.assertEqual(e.add(d), MORE)
        self.assertEqual(e.add("5"), OK)

    def test_delete_and_junk(self):
        e = PinEntry("1234")
        e.add("1"); e.add("x"); e.delete(); e.delete()
        self.assertEqual(e.code, "")

    def test_knob(self):
        self.assertEqual(knob_focus(None, 1), 0)
        self.assertEqual(knob_focus(0, -1), 0)
        self.assertEqual(knob_focus(10, 1), 11)
        self.assertEqual(knob_focus(11, 1), 11)


class UnlockWindowTest(unittest.TestCase):
    def test_grace_options(self):
        self.assertEqual(grace_seconds("5 minutes"), 300)
        self.assertEqual(grace_seconds("Off"), 0)
        self.assertEqual(grace_seconds(""), 0)
        self.assertEqual(grace_seconds("nonsense"), 0)

    def test_window(self):
        w = UnlockWindow()
        self.assertFalse(w.unlocked("2580", 0))
        w.start("2580", 60, 100)
        self.assertTrue(w.unlocked("2580", 159))
        self.assertFalse(w.unlocked("2580", 160))

    def test_off_never_unlocks(self):
        w = UnlockWindow()
        w.start("2580", 0, 100)
        self.assertFalse(w.unlocked("2580", 100))

    def test_changed_pin_ends_window(self):
        w = UnlockWindow()
        w.start("2580", 300, 100)
        self.assertFalse(w.unlocked("1234", 101))

    def test_end(self):
        w = UnlockWindow()
        w.start("2580", 300, 100)
        w.end()
        self.assertFalse(w.unlocked("2580", 101))


if __name__ == "__main__":
    unittest.main()
