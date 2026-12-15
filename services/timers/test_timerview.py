"""venv/bin/python -m unittest services.timers.test_timerview"""
import os
import tempfile
import unittest
from datetime import datetime

from services.timers import timerview as tv
from services.timers.recents import TimerRecents

NOW = datetime(2026, 12, 13, 17, 42)


class View(unittest.TestCase):
    def test_clock(self):
        self.assertEqual(tv.clock(372), "6:12")
        self.assertEqual(tv.clock(5310), "1:28:30")
        self.assertEqual(tv.clock(0.2), "0:01")
        self.assertEqual(tv.clock(0), "0:00")

    def test_length(self):
        self.assertEqual(tv.length(45), "45 s")
        self.assertEqual(tv.length(720), "12 min")
        self.assertEqual(tv.length(90), "1:30 min")
        self.assertEqual(tv.length(3600), "1 h")
        self.assertEqual(tv.length(6300), "1 h 45")

    def test_tone(self):
        self.assertEqual(tv.tone(300), "normal")
        self.assertEqual(tv.tone(48), "warn")
        self.assertEqual(tv.tone(10), "urgent")
        self.assertEqual(tv.tone(10, paused=True), "paused")

    def test_urgent_grows_the_pill(self):
        self.assertTrue(tv.is_urgent(10))
        self.assertFalse(tv.is_urgent(48))
        self.assertFalse(tv.is_urgent(10, paused=True))

    def test_done_at(self):
        self.assertEqual(tv.done_at(372, NOW), "Done at 5:48 PM")

    def test_knob_step(self):
        self.assertEqual(tv.knob_step(270, 1), 300)
        self.assertEqual(tv.knob_step(300, 1), 360)
        self.assertEqual(tv.knob_step(300, -1), 270)
        self.assertEqual(tv.knob_step(1800, 1), 2100)
        self.assertEqual(tv.knob_step(1800, -1), 1740)
        self.assertEqual(tv.knob_step(30, -1), 30)
        self.assertEqual(tv.knob_step(95, 1), 120)      # snaps to the step

    def test_when_used(self):
        self.assertEqual(tv.when_used(NOW, NOW), "Today")
        self.assertEqual(tv.when_used(datetime(2026, 12, 12, 9), NOW), "Yesterday")
        self.assertEqual(tv.when_used(datetime(2026, 12, 9, 9), NOW), "Wednesday")
        self.assertEqual(tv.when_used(datetime(2026, 11, 30, 9), NOW), "Nov 30")


class Recents(unittest.TestCase):
    def test_record_dedupe_skip_auto(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "r.json")
            r = TimerRecents(p)
            r.record("Pizza", 720)
            r.record("12 min timer", 720)
            r.record("Eggs", 420)
            r.record("pizza", 780)
            labels = [(e["label"], e["seconds"]) for e in TimerRecents(p).items()]
            self.assertEqual(labels, [("pizza", 780), ("Eggs", 420)])


class EventTimerTest(unittest.TestCase):
    def test_quiet(self):
        ev = {"type": "toast", "message": "hi"}
        self.assertTrue(tv.is_quiet(ev, False))
        self.assertFalse(tv.is_quiet(ev, True))
        self.assertFalse(tv.is_quiet(None, False))
        self.assertFalse(tv.is_quiet({}, False))

    def test_sub(self):
        self.assertEqual(tv.event_sub("of 5:00", None), "of 5:00")
        self.assertEqual(tv.event_sub("of 5:00", {"type": "x"}), "of 5:00, then runs an event")

    def test_note(self):
        self.assertEqual(tv.event_note("Lamp", "toast: hi", True),
                         ("Lamp", "Timer finished and ran toast: hi", "success"))
        self.assertEqual(tv.event_note("", "x", False)[0::2], ("Timer", "error"))


if __name__ == "__main__":
    unittest.main()


class StartButtonTest(unittest.TestCase):
    def at(self, h, m=0):
        return datetime(2026, 12, 13, h, m)

    def test_parse_hours(self):
        self.assertEqual(tv.parse_hours("06:00-09:00, 17:00-20:30"), [(360, 540), (1020, 1230)])
        self.assertEqual(tv.parse_hours("junk, 25:00-01:00, 7:00-7:00, 22:00-02:00"), [(1320, 120)])
        self.assertEqual(tv.parse_hours(""), [])

    def test_modes(self):
        self.assertTrue(tv.start_button_visible("Always", "", self.at(3)))
        self.assertFalse(tv.start_button_visible("Hidden", "06:00-09:00", self.at(7)))
        self.assertTrue(tv.start_button_visible("", None, self.at(3)))

    def test_hours(self):
        hours = "06:00-09:00, 17:00-20:00"
        self.assertTrue(tv.start_button_visible("During set hours", hours, self.at(6)))
        self.assertFalse(tv.start_button_visible("During set hours", hours, self.at(9)))
        self.assertTrue(tv.start_button_visible("During set hours", hours, self.at(19, 59)))
        self.assertTrue(tv.start_button_visible("During set hours", "22:00-02:00", self.at(1)))
        self.assertFalse(tv.start_button_visible("During set hours", "22:00-02:00", self.at(12)))
        self.assertTrue(tv.start_button_visible("During set hours", "nonsense", self.at(12)))
