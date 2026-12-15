"""Headless tests for the calendar's Home widget payloads.

Run:  venv/bin/python -m unittest screens.Calendar.tests.test_next_event
"""

import unittest
from datetime import datetime, timedelta, timezone

from screens.Calendar import calview as cv
from screens.Calendar.widgets.next_event import SAMPLES, payload, today_chip

TZ = timezone(timedelta(hours=-5))
NOW = datetime(2026, 12, 14, 17, 0, tzinfo=TZ)        # Monday 5:00 PM


def ev(title, start, end=None, color="7FB5F0", all_day=False, uid=None, cal="Family"):
    return {"uid": uid or title, "title": title, "start": start.isoformat(),
            "end": (end or start + timedelta(hours=1)).isoformat(), "all_day": all_day,
            "color": color, "calendar_name": cal}


def occs(*events):
    return cv.occurrences(list(events), TZ)


class TestTodayChip(unittest.TestCase):
    def test_rest_of_today_in_calendar_colours(self):
        o = occs(ev("Done", NOW - timedelta(hours=3)),
                 ev("Coffee", NOW - timedelta(minutes=10), NOW + timedelta(minutes=20), color="F0A57F"),
                 ev("Dinner", NOW + timedelta(hours=2)),
                 ev("Tomorrow", NOW + timedelta(days=1)))
        c = today_chip(o, NOW)
        self.assertEqual(c["key"], "TODAY")
        self.assertEqual([m["label"] for m in c["marks"]], ["Now", "7:00"])
        self.assertEqual([m["color"] for m in c["marks"]], ["#F0A57F", "#7FB5F0"])
        self.assertEqual([r["label"] for r in c["rows"]], ["Coffee", "Dinner"])
        self.assertEqual(c["rows"][1]["lead"]["text"], "2h")
        lo, hi = c["range"]
        self.assertEqual(lo, 17 * 60)
        self.assertEqual(hi, 21 * 60)       # at least four hours ahead

    def test_never_past_midnight(self):
        c = today_chip(occs(ev("Late", NOW.replace(hour=23, minute=30))), NOW)
        self.assertEqual(c["range"][1], 24 * 60)

    def test_quiet_day(self):
        c = today_chip([], NOW)
        self.assertEqual(c["marks"], [])
        self.assertEqual(c["empty"], "Nothing else today")


class TestPayloads(unittest.TestCase):
    def test_kinds(self):
        o = occs(ev("Soccer", NOW + timedelta(minutes=45)))
        nxt = payload("next", o, NOW)
        self.assertEqual(nxt["key"], "NEXT")
        self.assertEqual(nxt["lead"]["text"], "45m")
        self.assertEqual(nxt["rows"][0]["label"], "Soccer")
        pan = payload("panel", o, NOW)
        self.assertEqual((pan["hero"], pan["hero_unit"]), ("45", "min"))
        self.assertFalse(pan.get("hide"))
        self.assertTrue(payload("panel", [], NOW)["hide"])
        self.assertEqual(payload("today", o, NOW)["key"], "TODAY")

    def test_samples_fit_the_templates(self):
        for kind, s in SAMPLES.items():
            for row in s.get("rows", []):
                lead = row.get("lead") if isinstance(row, dict) else None
                if lead:
                    self.assertLessEqual(len(lead["text"]), 4, kind)
            if kind == "panel":
                self.assertLessEqual(len(s["hero"]), 4)
                self.assertLessEqual(len(s["rows"]), 3)


if __name__ == "__main__":
    unittest.main()
