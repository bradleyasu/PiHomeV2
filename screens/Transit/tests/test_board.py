"""Headless tests for the leave-by board logic.

Run:  venv/bin/python -m unittest screens.Transit.tests.test_board
"""

import unittest

from screens.Transit import board as b

HOME = (40.0, -80.0)
NOW = 1_800_000_000
M = 60


def item(mins, rt=True, late=0, last=False):
    t = NOW + mins * M
    return {"departure_time": t, "scheduled_departure_time": t - late * M,
            "is_real_time": rt, "is_last": last}


def route(name, stop_lat, items, sign="Outbound to Downtown", direction=0, rid=None, alerts=None):
    return {"global_route_id": rid or "R" + name, "route_short_name": name, "alerts": alerts or [],
            "merged_itineraries": [{
                "direction_id": direction,
                "closest_stop": {"stop_lat": stop_lat, "stop_lon": HOME[1], "stop_name": "Stop " + name},
                "schedule_items": items,
                "itineraries": [{"merged_headsign": sign, "schedule_items": []}]}]}


# about 111 m per 0.001 deg of latitude
NEAR, MID, FAR = 40.001, 40.004, 40.02     # ~111 m, ~445 m, ~2.2 km


class WalkTest(unittest.TestCase):
    def test_walk_minutes(self):
        self.assertEqual(b.walk_minutes(111), 2)
        self.assertEqual(b.walk_minutes(0), 1)
        self.assertIsNone(b.walk_minutes(float("inf")))

    def test_destination(self):
        self.assertEqual(b.destination("Outbound to VA Hospital"), "VA Hospital")
        self.assertEqual(b.destination("Downtown"), "Downtown")
        self.assertEqual(b.destination("Côte-des-Neiges"), "Cote-des-Neiges")


class DeparturesTest(unittest.TestCase):
    def test_late_and_status(self):
        deps = b.stop_departures(route("1", NEAR, [item(6, late=8), item(9, rt=False), item(12, late=-3), item(20, late=1)])["merged_itineraries"][0])
        self.assertEqual([b.departure_status(d)[1] for d in deps],
                         ["8 min late", "Scheduled", "3 min early", "On time"])

    def test_cancelled_dropped_and_last_kept(self):
        mi = route("1", NEAR, [item(6, last=True), dict(item(9), is_cancelled=True)])["merged_itineraries"][0]
        deps = b.stop_departures(mi)
        self.assertEqual(len(deps), 1)
        self.assertTrue(deps[0]["last"])


class LeaveRowsTest(unittest.TestCase):
    def test_sorted_by_when_to_leave(self):
        near = route("87", NEAR, [item(10)])          # 2 min walk, leave in 8
        mid = route("71A", MID, [item(9)])            # 7 min walk, leave in 2
        rows = b.leave_rows([near, mid], *HOME, NOW)
        self.assertEqual([(r["name"], r["leave"]) for r in rows], [("71A", 2), ("87", 8)])

    def test_skips_buses_you_cannot_reach(self):
        r = b.leave_rows([route("71B", MID, [item(3), item(18)])], *HOME, NOW)[0]
        self.assertEqual((b.minutes_until(r["catch"]["t"], NOW), r["leave"]), (18, 11))
        self.assertEqual(b.later_text(r, NOW), "")

    def test_unreachable_rows_last(self):
        gone = route("1", MID, [item(3)])
        ok = route("2", NEAR, [item(30)])
        rows = b.leave_rows([gone, ok], *HOME, NOW)
        self.assertEqual([r["name"] for r in rows], ["2", "1"])
        self.assertIsNone(rows[1]["catch"])

    def test_picks_the_stop_you_can_leave_for_soonest(self):
        a = route("87", NEAR, [item(37)], rid="R87")
        c = route("87", MID, [item(16)], rid="R87")
        rows = b.leave_rows([a, c], *HOME, NOW)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["stop_lat"], MID)

    def test_max_walk(self):
        rows = b.leave_rows([route("1", NEAR, [item(30)]), route("2", FAR, [item(60)])], *HOME, NOW, max_walk=15)
        self.assertEqual([r["name"] for r in rows], ["1"])

    def test_later_text(self):
        r = b.leave_rows([route("1", NEAR, [item(6), item(43), item(77), item(90)])], *HOME, NOW)[0]
        self.assertEqual(b.later_text(r, NOW), "43, 77 min")


class AlertsTest(unittest.TestCase):
    def test_alerts(self):
        alerts = [{"effect": "UNKNOWN_EFFECT", "title": "New stations", "description": "Multiple\nNew stops open", "created_at": NOW},
                  {"effect": "DETOUR", "title": "Closure: 5th @ Negley", "description": "71B\nClosure: 5th @ Negley\n8/7: Until Further Notice", "created_at": NOW - 86400 * 30}]
        r = b.leave_rows([route("71B", NEAR, [item(10)], alerts=alerts)], *HOME, NOW)[0]
        self.assertEqual([a["tag"] for a in r["alerts"]], ["DETOUR", "NOTICE"])
        self.assertEqual(r["alerts"][0]["text"], "71B\n8/7: Until Further Notice")
        self.assertEqual(b.alerts_summary(r), "Detour on the 71B: Closure: 5th @ Negley")
        self.assertEqual(b.posted_text(NOW, NOW), "Posted today")

    def test_label_lines_join(self):
        r = b.leave_rows([route("1", NEAR, [item(10)], alerts=[{"title": "71B OS", "description": "71B OS\n\nIB:\n4:34p - 5:23p\n\nOB:\n5:23p - 6:21p"}])], *HOME, NOW)[0]
        self.assertEqual(r["alerts"][0]["text"], "IB: 4:34p - 5:23p\nOB: 5:23p - 6:21p")

    def test_count_summary(self):
        r = b.leave_rows([route("1", NEAR, [item(10)], alerts=[{"effect": "X", "title": "a"}, {"title": "b"}])], *HOME, NOW)[0]
        self.assertEqual(b.alerts_summary(r), "2 service alerts on the 1")


class ShapeTest(unittest.TestCase):
    def test_pick_shape_and_fit(self):
        dirs = [{"direction_id": 0, "points": [(40.0, -80.0), (40.01, -80.0)]},
                {"direction_id": 0, "points": [(40.1, -80.1), (40.2, -80.1)]},
                {"direction_id": 1, "points": [(40.0, -80.0), (40.0, -79.9)]}]
        self.assertIs(b.pick_shape(dirs, 0, 40.005, -80.0), dirs[0])
        self.assertIs(b.pick_shape(dirs, 1, 40.005, -80.0), dirs[2])
        self.assertIsNone(b.pick_shape([], 0, 40, -80))
        f = b.fit_points(dirs[0]["points"], 100, 100, 10)
        x0, y0 = f(40.0, -80.0)
        x1, y1 = f(40.01, -80.0)
        self.assertAlmostEqual(y0, 10)
        self.assertAlmostEqual(y1, 90)
        self.assertAlmostEqual(x0, 50, places=3)


if __name__ == "__main__":
    unittest.main()
