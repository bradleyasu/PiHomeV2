"""venv/bin/python -m unittest screens.Calendar.tests.test_calrules"""
import unittest
from datetime import datetime, timedelta, timezone

from screens.Calendar import calrules as cr

TZ = timezone(timedelta(hours=-5))
NOW = datetime(2026, 12, 16, 9, 50, tzinfo=TZ)


def ev(title, start_h, start_m=0, mins=30, cal="work", uid=None, all_day=False):
    start = datetime(2026, 12, 16, start_h, start_m, tzinfo=TZ)
    return {"uid": uid or title, "title": title, "calendar_id": cal, "calendar_name": cal.title(),
            "start": start.isoformat(), "end": (start + timedelta(minutes=mins)).isoformat(),
            "all_day": all_day, "location": ""}


class CalRulesTest(unittest.TestCase):
    def test_before(self):
        rule = {"id": "r", "when": "before", "minutes": 10}
        events = [ev("Standup", 10), ev("Lunch", 12)]
        got = cr.due(rule, events, NOW, {})
        self.assertEqual([e["title"] for e, _k in got], ["Standup"])
        key = got[0][1]
        self.assertEqual(cr.due(rule, events, NOW, {key: 1}), [])          # once only
        self.assertEqual(cr.due(rule, events, NOW + timedelta(minutes=11), {}), [])   # too late

    def test_starts_ends_and_filters(self):
        events = [ev("Standup", 9, 50), ev("Gym", 9, 20, mins=30, cal="home"), ev("Holiday", 0, all_day=True)]
        self.assertEqual([e["title"] for e, _ in cr.due({"id": "s", "when": "starts"}, events, NOW, {})],
                         ["Standup"])
        self.assertEqual([e["title"] for e, _ in cr.due({"id": "e", "when": "ends"}, events, NOW, {})], ["Gym"])
        rule = {"id": "f", "when": "starts", "match": "STAND", "calendar": "home"}
        self.assertEqual(cr.due(rule, events, NOW, {}), [])
        rule["calendar"] = "work"
        self.assertEqual(len(cr.due(rule, events, NOW, {})), 1)

    def test_same_event_on_two_calendars_runs_once(self):
        events = [ev("Standup", 10, uid="a", cal="work"), ev("Standup", 10, uid="b", cal="home")]
        self.assertEqual(len(cr.due({"id": "r", "when": "before", "minutes": 10}, events, NOW, {})), 1)

    def test_describe_and_validate(self):
        self.assertEqual(cr.describe({"when": "before", "minutes": 10, "match": ""}),
                         "It's 10 min before an event starts")
        self.assertEqual(cr.describe({"when": "before", "minutes": 60, "match": "Standup"}),
                         'It\'s 1 hour before an event called "Standup" starts')
        self.assertEqual(cr.describe({"when": "ends", "match": ""}), "An event ends")
        r = {"when": "starts", "minutes": 5, "match": "  Gym "}
        self.assertIsNone(cr.validate(r))
        self.assertEqual((r.get("minutes"), r["match"]), (None, "Gym"))
        self.assertIsNotNone(cr.validate({"when": "before", "minutes": 0}))
        self.assertEqual(cr.values(ev("Standup", 10), {"minutes": 10})["start"], "10:00 AM")


if __name__ == "__main__":
    unittest.main()
