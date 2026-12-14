"""Headless tests for the Calendar home widget's next-event logic.

Run:  venv/bin/python -m unittest screens.Calendar.tests.test_next_event
"""

import unittest
from datetime import datetime, timedelta, timezone

from screens.Calendar.widgets.next_event import next_event, today_chip

TZ = timezone(timedelta(hours=-5))
NOW = datetime(2026, 12, 11, 7, 42, tzinfo=TZ)


def ev(title, start, end=None, all_day=False):
    return {"title": title, "start": start, "end": end or start, "all_day": all_day}


class TestNextEvent(unittest.TestCase):
    def test_upcoming_today(self):
        events = [ev("Standup", "2026-12-11T09:00:00-05:00", "2026-12-11T09:15:00-05:00")]
        self.assertEqual(next_event(events, NOW), ("NEXT", "9:00 AM Standup"))

    def test_happening_now_wins(self):
        events = [
            ev("Coffee", "2026-12-11T07:30:00-05:00", "2026-12-11T08:00:00-05:00"),
            ev("Standup", "2026-12-11T09:00:00-05:00", "2026-12-11T09:15:00-05:00"),
        ]
        self.assertEqual(next_event(events, NOW), ("NOW", "Coffee"))

    def test_ended_events_skipped(self):
        events = [
            ev("Gym", "2026-12-11T06:00:00-05:00", "2026-12-11T07:00:00-05:00"),
            ev("Lunch", "2026-12-11T12:00:00-05:00", "2026-12-11T13:00:00-05:00"),
        ]
        self.assertEqual(next_event(events, NOW), ("NEXT", "12:00 PM Lunch"))

    def test_tomorrow_and_weekday_prefixes(self):
        tomorrow = [ev("Dentist", "2026-12-12T10:30:00-05:00", "2026-12-12T11:00:00-05:00")]
        self.assertEqual(next_event(tomorrow, NOW), ("NEXT", "Tomorrow 10:30 AM Dentist"))
        later = [ev("Trip", "2026-12-15T08:00:00-05:00", "2026-12-15T09:00:00-05:00")]
        self.assertEqual(next_event(later, NOW), ("NEXT", "Tue 8:00 AM Trip"))

    def test_beyond_window_is_empty(self):
        events = [ev("Far", "2026-12-25T08:00:00-05:00", "2026-12-25T09:00:00-05:00")]
        self.assertEqual(next_event(events, NOW), (None, None))

    def test_all_day_only_when_no_timed(self):
        events = [ev("Holiday", "2026-12-11", "2026-12-12", all_day=True)]
        self.assertEqual(next_event(events, NOW), ("NEXT", "Today: Holiday"))
        events.append(ev("Standup", "2026-12-11T09:00:00-05:00", "2026-12-11T09:15:00-05:00"))
        self.assertEqual(next_event(events, NOW), ("NEXT", "9:00 AM Standup"))

    def test_bad_rows_ignored(self):
        events = [{"title": "x"}, ev("Standup", "2026-12-11T09:00:00-05:00", "2026-12-11T09:15:00-05:00")]
        self.assertEqual(next_event(events, NOW)[0], "NEXT")



class TestTodayChip(unittest.TestCase):
    def test_rest_of_today(self):
        events = [
            ev("Gym", "2026-12-11T06:00:00-05:00", "2026-12-11T07:00:00-05:00"),
            ev("Coffee", "2026-12-11T07:30:00-05:00", "2026-12-11T08:00:00-05:00"),
            ev("Standup", "2026-12-11T09:00:00-05:00", "2026-12-11T09:15:00-05:00"),
            ev("Lunch", "2026-12-11T12:00:00-05:00", "2026-12-11T13:00:00-05:00"),
            ev("Holiday", "2026-12-11", "2026-12-12", all_day=True),
            ev("Dentist", "2026-12-12T10:30:00-05:00", "2026-12-12T11:00:00-05:00"),
        ]
        c = today_chip(events, NOW)
        self.assertEqual(c["range"], [462.0, 750.0])
        self.assertEqual(c["ticks"], 4)
        self.assertEqual([(m["at"], m["label"], m["tone"]) for m in c["marks"]],
                         [(462.0, "Now", "good"), (540.0, "9:00", "accent"), (720.0, "12:00", "accent")])
        self.assertEqual(c["rows"][1], {"label": "Standup", "value": "9:00 AM"})

    def test_quiet_day(self):
        c = today_chip([], NOW)
        self.assertEqual((c["marks"], c["empty"], c["range"]), ([], "Nothing else today", [462.0, 702.0]))


if __name__ == "__main__":
    unittest.main()
