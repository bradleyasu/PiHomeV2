"""Headless tests for the Power screen's view model.

Run:  venv/bin/python -m unittest screens.EmporiumPower.tests.test_view
"""

import datetime
import unittest

from screens.EmporiumPower import powerview as pv

TZ = datetime.datetime.now().astimezone().tzinfo


class TestNumbers(unittest.TestCase):
    def test_power_and_money(self):
        self.assertEqual(pv.watts_text(797.4), "797 W")
        self.assertEqual(pv.watts_text(1347.5), "1.35 kW")
        self.assertEqual(pv.hero_power(1347.5), ("1.35", "kW"))
        self.assertEqual(pv.hero_power(90), ("90", "W"))
        self.assertEqual(pv.money(5.0647), "$5.06")
        self.assertEqual(pv.money(117.5), "$118")
        self.assertEqual(pv.money(260.19, approx=True), "~$260")
        self.assertEqual(pv.money(None), "$--")
        self.assertEqual(pv.kwh_text(18.42), "18.4 kWh")

    def test_per_hour(self):
        self.assertEqual(pv.per_hour(1347, 27.5), "About 37 cents an hour")
        self.assertEqual(pv.per_hour(5000, 27.5), "About $1.38 an hour")
        self.assertEqual(pv.per_hour(20, 27.5), "Under a cent an hour")
        self.assertEqual(pv.per_hour(1000, 0), "")

    def test_names_and_hours(self):
        self.assertEqual(pv.display_name("Balance"), "Not on a circuit")
        self.assertEqual(pv.display_name(" Fridge "), "Fridge")
        self.assertEqual([pv.hour_name(h) for h in (0, 2, 12, 15)], ["Midnight", "2 AM", "Noon", "3 PM"])


class TestNow(unittest.TestCase):
    ROWS = [{"key": ("g", "12"), "name": "Kitchen", "watts": 797},
            {"key": ("g", "Balance"), "name": "Balance", "watts": 212},
            {"key": ("g", "10"), "name": "Fridge", "watts": 77},
            {"key": ("g", "3"), "name": "Office", "watts": 33},
            {"key": ("g", "1"), "name": "AC", "watts": 0}]

    def test_rows_and_rest(self):
        rows, rest = pv.now_rows(self.ROWS, 1347, limit=3)
        self.assertEqual([r["name"] for r in rows], ["Kitchen", "Not on a circuit", "Fridge"])
        self.assertAlmostEqual(rows[0]["share"], 797 / 1347)
        self.assertEqual(rest, (2, 33))
        self.assertEqual(pv.rest_text(rest), "2 more circuits, 33 W together")
        self.assertEqual(pv.rest_text((0, 0)), "")

    def test_usual_now(self):
        self.assertEqual(pv.usual_now_text(1380, 0.6), "2.3x usual for this hour")
        self.assertEqual(pv.usual_now_text(600, 0.6), "About usual for this hour")
        self.assertEqual(pv.usual_now_text(300, 0.6), "Below usual for this hour")
        self.assertEqual(pv.usual_now_text(300, None), "")


class TestHours(unittest.TestCase):
    def setUp(self):
        self.today = datetime.date(2026, 12, 14)
        self.first = datetime.datetime(2026, 12, 12, 0, 0, tzinfo=TZ)
        # Two whole past days at 1 kWh an hour (2 kWh at 2 AM), then 10 hours today.
        day = [1.0] * 24
        day[2] = 2.0
        self.values = day + day + [0.5] * 10

    def test_group(self):
        today, past = pv.group_hours(self.values, self.first, self.today)
        self.assertEqual(len(today), 10)
        self.assertEqual(sorted(past), [datetime.date(2026, 12, 12), datetime.date(2026, 12, 13)])
        self.assertEqual(pv.group_hours([], None, self.today), ([], {}))

    def test_usual_and_compare(self):
        _today, past = pv.group_hours(self.values, self.first, self.today)
        usual = pv.usual_hours(past)
        self.assertEqual((usual[0], usual[2]), (1.0, 2.0))
        now = datetime.datetime(2026, 12, 14, 3, 30)
        self.assertAlmostEqual(pv.usual_by_now(past, now), 1 + 1 + 2 + 0.5)
        self.assertEqual(pv.compare_text(5.4, 4.5), "Up 20% on a usual day by now")
        self.assertEqual(pv.compare_text(3.6, 4.5), "Down 20% on a usual day by now")
        self.assertEqual(pv.compare_text(4.6, 4.5), "About usual for this time of day")
        self.assertEqual(pv.compare_text(4, None), "")
        self.assertIsNone(pv.usual_by_now({}, now))

    def test_busiest(self):
        self.assertEqual(pv.busiest_hour([1.0, 2.6, 3.9, 1.2]), "Busiest hour: 2 AM, 3.9 kWh")
        self.assertEqual(pv.busiest_hour([]), "")
        self.assertEqual(pv.busiest_hour([0, 0]), "")

    def test_went(self):
        names = {("g", "7"): "Dishwasher", ("g", "Balance"): "Balance"}
        rows = pv.went_rows({("g", "7"): {"kwh": 4.8, "cost": 1.32},
                             ("g", "Balance"): {"kwh": 2.29, "cost": 0.63},
                             ("g", "1"): {"kwh": 0.0, "cost": 0.0}}, names)
        self.assertEqual([r["name"] for r in rows], ["Dishwasher", "Not on a circuit"])
        self.assertEqual((rows[0]["kwh_text"], rows[0]["cost_text"], rows[0]["frac"]),
                         ("4.8 kWh", "$1.32", 1.0))


class TestBill(unittest.TestCase):
    def test_cycle(self):
        self.assertEqual(pv.billing_cycle(datetime.date(2026, 12, 14), 1),
                         (datetime.date(2026, 12, 1), 31, 14))
        self.assertEqual(pv.billing_cycle(datetime.date(2026, 12, 3), 15),
                         (datetime.date(2026, 11, 15), 30, 19))
        self.assertEqual(pv.billing_cycle(datetime.date(2026, 2, 10), 31)[0], datetime.date(2026, 1, 28))

    def test_bill(self):
        b = pv.bill({"month": 117.5, "projected": 260.19}, datetime.date(2026, 12, 14), 1)
        self.assertEqual((b["text"], b["day_text"], b["end_text"]), ("$118 of ~$260", "Day 14 of 31", "Dec 31"))
        self.assertAlmostEqual(b["frac"], 14 / 31)
        self.assertEqual(pv.bill({}, datetime.date(2026, 12, 14))["text"], "$--")


class TestHistory(unittest.TestCase):
    def test_stats(self):
        today = datetime.date(2026, 12, 14)
        dates = [today - datetime.timedelta(days=3 - i) for i in range(4)]
        s = pv.history_stats([30, 45, 30, 10], dates, today, 27.5)
        self.assertEqual((s["total_text"], s["usual_text"]), ("115 kWh", "35.0 kWh"))
        self.assertEqual(s["big_date"], dates[1])
        self.assertTrue(s["big_sub"].endswith("1.3x a usual day"))
        self.assertEqual(s["usual_sub"], "About $9.62 a day")
        self.assertEqual(pv.day_label(today, today), "Today")
        self.assertEqual(pv.day_label(datetime.date(2026, 12, 11), today), "Fr")
        self.assertEqual(pv.history_stats([], [], today, 0)["usual_text"], "--")


class TestCircuit(unittest.TestCase):
    def test_share(self):
        self.assertEqual(pv.share_text(23.34, 117.55), "20% of the bill")
        self.assertEqual(pv.share_text(0.15, 117.55), "Under 1% of the bill")
        self.assertEqual(pv.share_text(0, 117.55), "")

    def test_run_text(self):
        base = datetime.datetime(2026, 12, 14, 1, 4).timestamp()
        now = datetime.datetime(2026, 12, 14, 11, 0).timestamp()
        self.assertEqual(pv.run_text({"start": base, "end": base + 107 * 60}, now), "Last ran 1:04 to 2:51 AM")
        self.assertEqual(pv.run_text({"start": now - 25 * 60, "end": None}, now), "Running for 25 min")
        self.assertTrue(pv.run_text({"start": base - 86400, "end": base - 80000}, now).endswith("yesterday"))
        self.assertEqual(pv.run_text(None, now), "")
        self.assertEqual(pv.minutes_text(107), "1h 47m")


class TestRuns(unittest.TestCase):
    def feed(self, readings, **kw):
        state, done = {}, []
        for t, w in readings:
            state, fin = pv.run_step(state, w, t, **kw)
            if fin:
                done.append(fin)
        return state, done

    def test_run_with_a_pause_finishes_once(self):
        r = [(0, 0), (60, 900), (600, 900), (700, 5), (800, 900),     # a 100 s pause: same run
             (2000, 900), (2060, 2), (2300, 2), (2360, 2), (2400, 1), (3000, 0)]
        _state, done = self.feed(r)
        self.assertEqual(len(done), 1)
        self.assertEqual((done[0]["start"], done[0]["end"], done[0]["minutes"]), (60, 2060, 33))

    def test_short_blip_is_ignored(self):
        _state, done = self.feed([(0, 900), (30, 0), (400, 0)])
        self.assertEqual(done, [])

    def test_still_quiet_waits(self):
        state, done = self.feed([(0, 900), (600, 0), (700, 0)])
        self.assertEqual(done, [])
        self.assertEqual((state["start"], state["quiet_from"]), (0, 600))

    def test_limit(self):
        _state, done = self.feed([(0, 50), (600, 50), (700, 10), (1100, 10)], limit=100)
        self.assertEqual(done, [])


if __name__ == "__main__":
    unittest.main()
