"""Headless tests: venv/bin/python -m unittest services.taskmanager.test_taskview"""
import os
import sys
import unittest
from datetime import datetime, timedelta
from types import SimpleNamespace as NS

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))
from services.taskmanager import taskview as tv  # noqa: E402

NOW = datetime(2026, 12, 12, 8, 29)        # a Saturday morning


class Words(unittest.TestCase):
    def test_repeat_labels(self):
        self.assertEqual([tv.repeat_label(d) for d in (0, 1, 3, 7, 14)],
                         ["", "Daily", "Every 3 days", "Weekly", "Every 2 weeks"])

    def test_badges_take_enums_or_ints(self):
        self.assertEqual(tv.badge(NS(value=3)), "URGENT")
        self.assertEqual(tv.badge(2), "ACTION NEEDED")
        self.assertEqual(tv.badge(None), "REMINDER")

    def test_clock_and_days(self):
        self.assertEqual(tv.clock(datetime(2026, 12, 12, 8, 53)), "8:53 AM")
        self.assertEqual(tv.day_label(NOW + timedelta(days=1), NOW), "Tomorrow")
        self.assertEqual(tv.day_label(NOW + timedelta(days=7), NOW), "Sat, Dec 19")

    def test_repeat_line_uses_the_original_time_after_a_snooze(self):
        t = NS(start_time=datetime(2026, 12, 12, 9, 23), orig_start=datetime(2026, 12, 12, 8, 53), repeat_days=7)
        self.assertEqual(tv.repeat_line(t, NOW), "Repeats weekly. Next one Sat, Dec 19")
        self.assertEqual(tv.due_line(t, NOW), "Due 8:53 AM")
        self.assertEqual(tv.dismiss_label(t), "Skip this time")

    def test_one_off_and_event_tasks(self):
        once = NS(start_time=datetime(2026, 12, 14, 9, 0), repeat_days=0)
        self.assertEqual(tv.repeat_line(once, NOW), "")
        self.assertEqual(tv.due_line(once, NOW), "Due Mon, Dec 14, 9:00 AM")
        self.assertEqual(tv.dismiss_label(once), "Dismiss")
        ev = NS(state_id="binary_sensor.door", trigger_state="on")
        self.assertEqual(tv.due_line(ev, NOW, "When Front Door is open"), "When Front Door is open")


class Snooze(unittest.TestCase):
    def test_morning_offers_tonight(self):
        labels = [l for l, _ in tv.snooze_choices(NOW)]
        self.assertEqual(labels, ["10 min", "30 min", "1 hour", "Tonight"])
        self.assertEqual(tv.snooze_choices(NOW)[3][1], datetime(2026, 12, 12, 20, 0))

    def test_evening_offers_tomorrow_morning(self):
        late = NOW.replace(hour=21)
        label, until = tv.snooze_choices(late)[3]
        self.assertEqual((label, until), ("Morning", datetime(2026, 12, 13, 8, 0)))


class ListView(unittest.TestCase):
    def test_relative(self):
        self.assertEqual(tv.relative(NOW + timedelta(minutes=24, seconds=30), NOW), "in 24 min")
        self.assertEqual(tv.relative(NOW + timedelta(hours=3), NOW), "in 3 h")
        self.assertEqual(tv.relative(NOW + timedelta(days=2), NOW), "in 2 days")
        self.assertEqual(tv.relative(NOW - timedelta(minutes=5), NOW), "5 min late")
        self.assertEqual(tv.relative(NOW + timedelta(seconds=20), NOW), "now")

    def test_countdown_and_ring(self):
        self.assertEqual(tv.countdown(NOW + timedelta(minutes=24), NOW), ("24", "min"))
        self.assertEqual(tv.countdown(NOW + timedelta(hours=9), NOW), ("9", "h"))
        self.assertEqual(tv.countdown(NOW + timedelta(days=3), NOW), ("3", "days"))
        self.assertAlmostEqual(tv.ring_fraction(NOW + timedelta(minutes=15), NOW), 0.25)
        self.assertEqual(tv.ring_fraction(NOW + timedelta(hours=5), NOW), 1.0)

    def test_groups(self):
        self.assertEqual(tv.group(NOW + timedelta(hours=2), NOW), "Later today")
        self.assertEqual(tv.group(NOW + timedelta(days=1), NOW), "Tomorrow")
        self.assertEqual(tv.group(NOW + timedelta(days=3), NOW), "This week")
        self.assertEqual(tv.group(NOW + timedelta(days=10), NOW), "Later")
        self.assertEqual(tv.group(None, NOW), "When something happens")


class Drawer(unittest.TestCase):
    def test_when_choices_drop_tonight_late(self):
        self.assertIn("Tonight 8 PM", [l for l, _, _ in tv.when_choices(NOW)])
        late = [l for l, _, _ in tv.when_choices(NOW.replace(hour=20))]
        self.assertEqual(late, ["15 min", "1 hour", "Tomorrow 9 AM"])

    def test_phrases_and_labels(self):
        self.assertEqual(tv.at_phrase(NOW.replace(hour=20, minute=0), NOW), "today at 8:00 PM")
        self.assertEqual(tv.pick_label(NOW + timedelta(days=3), NOW), "Tue 8:29 AM")
        self.assertEqual(tv.pick_label(NOW.replace(hour=20, minute=0), NOW), "Today 8 PM")
        tomorrow9 = (NOW + timedelta(days=1)).replace(hour=9, minute=0)
        self.assertEqual(tv.preset_for(tomorrow9, NOW), "Tomorrow 9 AM")
        self.assertIsNone(tv.preset_for(tomorrow9.replace(minute=30), NOW))
        self.assertEqual(tv.pick_label(NOW + timedelta(days=12), NOW), "Dec 24")

    def test_sentence(self):
        self.assertEqual(tv.sentence("Take out the trash", "tonight at 8 PM", 7, 2),
                         "Take out the trash, tonight at 8 PM, repeats weekly. Action needed.")
        self.assertEqual(tv.sentence(" ", "in 15 min", 0, 3), "New task, in 15 min. Urgent.")

    def test_day_options(self):
        days = tv.day_options(NOW)
        self.assertEqual([d[0] for d in days[:3]], ["Today", "Tomorrow", "Monday"])
        self.assertEqual(days[0][1], "Sat 12")


if __name__ == "__main__":
    unittest.main()
