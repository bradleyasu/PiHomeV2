"""Headless tests for the PRT leave-by board logic.

Run:  venv/bin/python -m unittest screens.Bus.tests.test_prtboard
"""

import time
import unittest

from screens.Bus import prtboard as b

HOME = (40.0, -80.0)
NOW = time.mktime(time.strptime("20261213 16:00", "%Y%m%d %H:%M"))
STOPS = {"1": (40.001, -80.0),     # ~111 m: 2 min walk
         "2": (40.004, -80.0)}     # ~445 m: 7 min walk


def prd(rt, mins, stop="1", rtdir="OUTBOUND", des="DOWNTOWN", dly=False, load="EMPTY", vid="1"):
    t = time.strftime("%Y%m%d %H:%M", time.localtime(NOW + mins * 60))
    return {"rt": rt, "rtdir": rtdir, "stpid": stop, "stpnm": "JANCEY ST + WELLESLEY", "prdtm": t,
            "des": des, "dly": dly, "psgld": load, "vid": vid}


class TextTest(unittest.TestCase):
    def test_nice_name(self):
        self.assertEqual(b.nice_name("JANCEY ST + WELLESLEY"), "Jancey St / Wellesley")
        self.assertEqual(b.nice_name("LAWRENCEVILLE SHOPPING CENTER (BOARDING STOP-SHELTER)"),
                         "Lawrenceville Shopping Center (Boarding Stop-Shelter)")
        self.assertEqual(b.nice_name("FIFTH AVE AT 71A STOP"), "Fifth Ave at 71A Stop")
        self.assertEqual(b.nice_name("VA HOSPITAL"), "VA Hospital")
        self.assertEqual(b.nice_name("UPMC SHADYSIDE (PNC)"), "UPMC Shadyside (PNC)")
        self.assertEqual(b.nice_name("FIFTH ST + PENN"), "Fifth St / Penn")

    def test_parse_prdtm(self):
        self.assertEqual(b.parse_prdtm("20261213 16:00"), NOW)
        self.assertIsNone(b.parse_prdtm("soon"))


class RowsTest(unittest.TestCase):
    def test_sorted_by_when_to_leave(self):
        rows = b.leave_rows([prd("87", 10, "1"), prd("71A", 9, "2", rtdir="INBOUND")], STOPS, *HOME, NOW)
        self.assertEqual([(r["name"], r["leave"]) for r in rows], [("71A", 2), ("87", 8)])
        self.assertEqual(rows[0]["dir"], "Inbound")
        self.assertEqual(rows[0]["stop"], "Jancey St / Wellesley")

    def test_skips_buses_you_cannot_reach(self):
        r = b.leave_rows([prd("71B", 3, "2", vid="a"), prd("71B", 18, "2", vid="b")], STOPS, *HOME, NOW)[0]
        self.assertEqual((b.minutes_until(r["catch"]["t"], NOW), r["leave"]), (18, 11))

    def test_unreachable_last_and_old_dropped(self):
        rows = b.leave_rows([prd("1", 3, "2"), prd("2", 30, "1"), prd("3", -5, "1")], STOPS, *HOME, NOW)
        self.assertEqual([r["name"] for r in rows], ["2", "1"])
        self.assertIsNone(rows[1]["catch"])
        self.assertEqual(b.later_text(rows[1], NOW), "")          # the uncatchable bus isn't "later"

    def test_best_stop_per_direction(self):
        rows = b.leave_rows([prd("87", 37, "1", vid="a"), prd("87", 16, "2", vid="b")], STOPS, *HOME, NOW)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["stop_id"], "2")

    def test_unknown_stop_has_no_walk(self):
        r = b.leave_rows([prd("87", 5, "99")], STOPS, *HOME, NOW)[0]
        self.assertIsNone(r["walk"])
        self.assertEqual(r["leave"], 5)

    def test_status_load_later(self):
        r = b.leave_rows([prd("87", 6, dly=True, load="HALF_EMPTY", vid="a"), prd("87", 20, vid="b"),
                          prd("87", 40, vid="c")], STOPS, *HOME, NOW)[0]
        self.assertEqual(b.departure_status(r["catch"]), ("late", "Delayed"))
        self.assertEqual(r["catch"]["load"], "Half full")
        self.assertEqual(b.later_text(r, NOW), "20, 40 min")
        self.assertEqual(r["headsign"], "Downtown")


class BulletinTest(unittest.TestCase):
    SB = [{"sbj": "Emergency Closure: 5th @ Negley", "efct": "Detour", "prty": "Medium",
           "brf": "28X 71B 71D\nStop Closure : Fifth @ Negley\nrideprt.org/detours",
           "srvc": [{"rt": "71B"}, {"rt": "71D"}]},
          {"sbj": "New Prtx Stations", "prty": "Medium",
           "dtl": "Multiple \nNew stops open \n<a href=https://x.y>New Prtx Stations Open</a>",
           "srvc": [{"rt": "71B"}, {"rt": "71C"}]},
          {"sbj": "71B OS", "brf": "71B OS\n\nIB:\n4:34p - 5:23p", "srvc": []}]

    def test_grouping(self):
        by = b.bulletins_by_route(self.SB, ["71B", "87"])
        self.assertEqual([a["tag"] for a in by["71B"]], ["DETOUR", "NOTICE", "NOTICE"])
        self.assertEqual([a["title"] for a in by["87"]], ["71B OS"])       # names no route: everyone
        self.assertEqual(by["71B"][0]["text"], "28X 71B 71D\nStop Closure : Fifth @ Negley")
        self.assertEqual(by["71B"][1]["text"], "Multiple\nNew stops open\nNew Prtx Stations Open")
        self.assertEqual(by["87"][0]["text"], "IB: 4:34p - 5:23p")

    def test_summary(self):
        row = {"name": "71B", "alerts": b.bulletins_by_route(self.SB, ["71B"])["71B"]}
        self.assertEqual(b.alerts_summary(row), "Detour on the 71B: Emergency Closure: 5th @ Negley")
        row = {"name": "87", "alerts": b.bulletins_by_route(self.SB, ["87"])["87"]}
        self.assertEqual(b.alerts_summary(row), "1 service notice on the 87")


class PatternTest(unittest.TestCase):
    PTR = [{"pid": 1, "rtdir": "OUTBOUND", "pt": [
                {"seq": 2, "lat": 40.01, "lon": -80.0, "typ": "S", "stpid": "1", "stpnm": "A"},
                {"seq": 1, "lat": 40.0, "lon": -80.0, "typ": "W"}]},
           {"pid": 2, "rtdir": "INBOUND", "pt": [
                {"seq": 1, "lat": 40.0, "lon": -80.0, "typ": "S", "stpid": "2", "stpnm": "B"}]}]

    def test_parse_and_pick(self):
        pats = b.parse_patterns(self.PTR)
        self.assertEqual(pats[0]["points"], [(40.0, -80.0), (40.01, -80.0)])
        self.assertEqual(b.stop_locations(pats), {"1": (40.01, -80.0), "2": (40.0, -80.0)})
        self.assertEqual(b.pick_pattern(pats, "Inbound", "2")["pid"], 2)
        self.assertEqual(b.pick_pattern(pats, "OUTBOUND", "9")["pid"], 1)
        self.assertIsNone(b.pick_pattern([], "OUTBOUND", "1"))

    def test_fit(self):
        f = b.fit_points([(40.0, -80.0), (40.01, -80.0)], 100, 100, 10)
        self.assertAlmostEqual(f(40.0, -80.0)[1], 10)
        self.assertAlmostEqual(f(40.01, -80.0)[1], 90)

    def test_vehicles_and_colours(self):
        v = [{"lat": "40.1", "lon": "-80.1", "hdg": "90", "rtdir": "OUTBOUND", "vid": "7"}, {"lat": "x", "rtdir": "OUTBOUND"},
             {"lat": "40.2", "lon": "-80.2", "rtdir": "INBOUND"}]
        self.assertEqual(b.vehicles_for(v, "Outbound"), [(40.1, -80.1, 90.0, "7")])
        self.assertEqual(b.hex_rgba("#ff0000", None), (1.0, 0.0, 0.0, 1.0))
        dark = b.badge_color((1.0, 1.0, 0.0, 1.0))
        self.assertLess(0.2126 * dark[0] + 0.7152 * dark[1] + 0.0722 * dark[2], 0.56)



class StopsAwayTest(unittest.TestCase):
    # A straight north-south pattern: points every 0.001 deg, stops at 2, 4, 6 and 8.
    PAT = {"pid": 1, "dir": "OUTBOUND", "points": [(40.0 + i * 0.001, -80.0) for i in range(10)],
           "stops": [(40.002, -80.0, "a", ""), (40.004, -80.0, "b", ""),
                     (40.006, -80.0, "c", ""), (40.008, -80.0, "mine", "")]}

    def test_counts_stops_to_yours(self):
        self.assertEqual(b.stops_away(self.PAT, "mine", 40.0031, -80.0), 3)   # b, c, mine
        self.assertEqual(b.stops_away(self.PAT, "mine", 40.0001, -80.0), 4)
        self.assertEqual(b.stops_away(self.PAT, "mine", 40.008, -80.0), 0)

    def test_past_or_unknown(self):
        self.assertIsNone(b.stops_away(self.PAT, "mine", 40.0091, -80.0))
        self.assertEqual(b.stops_away(self.PAT, "mine", 40.0091, -80.0, passed=-1), -1)
        self.assertIsNone(b.stops_away(self.PAT, "zzz", 40.003, -80.0, passed=-1))
        self.assertIsNone(b.stops_away(self.PAT, "zzz", 40.003, -80.0))
        self.assertIsNone(b.stops_away(None, "mine", 40.0, -80.0))

    def test_vehicle_lookup(self):
        vs = [{"vid": "12", "lat": "40.1", "lon": "-80.2"}, {"vid": "13", "lat": "x", "lon": "1"}]
        self.assertEqual(b.vehicle(vs, 12), (40.1, -80.2))
        self.assertIsNone(b.vehicle(vs, "13"))
        self.assertIsNone(b.vehicle(vs, "99"))


if __name__ == "__main__":
    unittest.main()
