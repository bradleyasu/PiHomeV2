"""venv/bin/python -m unittest screens.Bus.tests.test_busrules"""
import unittest

from screens.Bus import busrules as br

NOW = 1_800_000_000


def row(rt, d, deps):
    return {"rt": rt, "dir": d, "name": rt, "headsign": "Downtown", "stop": "Penn & Main",
            "deps": [{"t": NOW + m * 60, "vid": vid, "tag": "", "trip": "t-" + vid} for m, vid in deps]}


ROWS = [row("71A", "Inbound", [(4, "v1"), (25, "v2"), (50, "v3")]),
        row("71A", "Outbound", [(6, "v4")]),
        row("75", "Inbound", [(3, "v5")])]
AWAY = {"v1": 2, "v2": 9, "v3": 20, "v4": 1, "v5": 1}


def away(_row, dep):
    return AWAY.get(dep["vid"])


def fired(out):
    return sorted((d["vid"], v["stops"], v["minutes"]) for _r, d, v in out)


def stops_rule(n, direction="", rid="r1"):
    return {"id": rid, "route": "71A", "direction": direction, "by": "stops", "stops": n}


def minutes_rule(n, direction="", rid="m1"):
    return {"id": rid, "route": "71A", "direction": direction, "by": "minutes", "minutes": n}


class StopsTest(unittest.TestCase):
    def test_route_and_direction(self):
        got = br.Tracker().step(stops_rule(3, "INBOUND"), ROWS, NOW, away)
        self.assertEqual(fired(got), [("v1", "2", "4")])
        got = br.Tracker().step(stops_rule(3), ROWS, NOW, away)
        self.assertEqual(fired(got), [("v1", "2", "4"), ("v4", "1", "6")])

    def test_far_buses_and_no_position(self):
        got = br.Tracker().step(stops_rule(30), ROWS, NOW, away)
        self.assertNotIn("v3", [d["vid"] for _r, d, _v in got])       # due in 50 min: not watched
        self.assertEqual(br.Tracker().step(stops_rule(30), ROWS, NOW, lambda r, d: None), [])

    def test_once_per_trip(self):
        tr, rule = br.Tracker(), stops_rule(3, "INBOUND")
        self.assertEqual(len(tr.step(rule, ROWS, NOW, away)), 1)
        self.assertEqual(tr.step(rule, ROWS, NOW + 30, away), [])     # still 2 away: not again
        self.assertEqual(tr.step(rule, ROWS, NOW + 60, lambda r, d: 4 if d["vid"] == "v1" else None), [])
        self.assertEqual(tr.step(rule, ROWS, NOW + 90, away), [])     # GPS jitter back inside

    def test_jumping_past_the_limit_still_runs(self):
        tr, rule = br.Tracker(), stops_rule(3, "INBOUND")
        pos = {"v1": 7}
        self.assertEqual(tr.step(rule, ROWS, NOW, lambda r, d: pos.get(d["vid"])), [])
        pos["v1"] = 1                                                  # 7 -> 1 between checks
        self.assertEqual(fired(tr.step(rule, ROWS, NOW + 60, lambda r, d: pos.get(d["vid"]))),
                         [("v1", "1", "3")])

    def test_going_past_your_stop_between_checks_runs_late(self):
        tr, rule = br.Tracker(), stops_rule(0, "INBOUND")
        rows = [row("71A", "Inbound", [(2, "v1")])]
        self.assertEqual(tr.step(rule, rows, NOW, lambda r, d: 2), [])
        got = tr.step(rule, rows, NOW + 90, lambda r, d: br.PASSED)
        self.assertEqual(fired(got), [("v1", "0", "0")])
        self.assertEqual(tr.step(rule, rows, NOW + 120, lambda r, d: br.PASSED), [])

    def test_passed_needs_a_recent_sighting_and_a_bus_due(self):
        rule = stops_rule(0, "INBOUND")
        rows = [row("71A", "Inbound", [(2, "v1")])]
        tr = br.Tracker()                                              # never seen ahead of the stop
        self.assertEqual(tr.step(rule, rows, NOW, lambda r, d: br.PASSED), [])
        tr = br.Tracker()                                              # last seen 10 minutes ago
        tr.step(rule, [row("71A", "Inbound", [(12, "v1")])], NOW - 600, lambda r, d: 5)
        self.assertEqual(tr.step(rule, rows, NOW, lambda r, d: br.PASSED), [])
        tr = br.Tracker()                                              # a later trip, 20 min out
        late = [row("71A", "Inbound", [(20, "v1")])]
        tr.step(rule, late, NOW, lambda r, d: 6)
        self.assertEqual(tr.step(rule, late, NOW + 60, lambda r, d: br.PASSED), [])

    def test_prediction_gone_after_it_was_due_runs_late(self):
        tr, rule = br.Tracker(), stops_rule(1, "INBOUND")
        tr.step(rule, [row("71A", "Inbound", [(1, "v1")])], NOW, lambda r, d: 3)
        got = tr.step(rule, [row("71A", "Inbound", [])], NOW + 60, lambda r, d: None)
        self.assertEqual(fired(got), [("v1", "0", "0")])

    def test_prediction_gone_early_is_not_an_arrival(self):
        tr, rule = br.Tracker(), stops_rule(1, "INBOUND")
        tr.step(rule, [row("71A", "Inbound", [(10, "v1")])], NOW, lambda r, d: 8)
        self.assertEqual(tr.step(rule, [row("71A", "Inbound", [])], NOW + 60, lambda r, d: None), [])

    def test_the_same_bus_on_its_next_trip_runs_again(self):
        tr, rule = br.Tracker(), stops_rule(3, "INBOUND")
        first = [row("71A", "Inbound", [(4, "v1")])]
        self.assertEqual(len(tr.step(rule, first, NOW, away)), 1)
        later = [{**first[0], "deps": [{"t": NOW + 3600, "vid": "v1", "tag": "", "trip": "t-next"}]}]
        self.assertEqual(len(tr.step(rule, later, NOW + 3480, away)), 1)

    def test_keep_forgets_removed_rules(self):
        tr = br.Tracker()
        tr.step(stops_rule(3, "INBOUND"), ROWS, NOW, away)
        tr.keep(set())
        self.assertEqual(len(tr.step(stops_rule(3, "INBOUND"), ROWS, NOW + 30, away)), 1)


class MinutesTest(unittest.TestCase):
    def test_counts_down_from_the_prediction(self):
        tr, rule = br.Tracker(), minutes_rule(5, "INBOUND")
        self.assertEqual(tr.step(rule, ROWS, NOW - 120, None), [])      # v1 is 6 min out
        got = tr.step(rule, ROWS, NOW - 30, None)                       # 4.5 min: within 5
        self.assertEqual(fired(got), [("v1", "", "4")])
        self.assertEqual(tr.step(rule, ROWS, NOW, None), [])

    def test_prediction_jump_still_runs(self):
        tr, rule = br.Tracker(), minutes_rule(5, "INBOUND")
        tr.step(rule, [row("71A", "Inbound", [(9, "v1")])], NOW, None)
        got = tr.step(rule, [row("71A", "Inbound", [(2, "v1")])], NOW + 60, None)
        self.assertEqual(fired(got), [("v1", "", "1")])

    def test_due_and_gone_between_checks_runs_late(self):
        tr, rule = br.Tracker(), minutes_rule(0, "INBOUND")
        tr.step(rule, [row("71A", "Inbound", [(2, "v1")])], NOW, None)
        got = tr.step(rule, [row("71A", "Inbound", [])], NOW + 120, None)
        self.assertEqual(fired(got), [("v1", "0", "0")])

    def test_window_grows_with_the_limit(self):
        self.assertEqual(br.window(minutes_rule(40)), 45)
        got = br.Tracker().step(minutes_rule(40, "INBOUND"), ROWS, NOW - 300, None)
        self.assertEqual([d["vid"] for _r, d, _v in got], ["v1", "v2"])  # 9 and 30 min out
        self.assertFalse(br.needs_positions(minutes_rule(5)))
        self.assertTrue(br.needs_positions({"route": "71A", "stops": 2}))  # rules before "by"


class RuleTest(unittest.TestCase):
    def test_watching(self):
        self.assertTrue(br.watching({"route": "75"}, ROWS, NOW))
        self.assertFalse(br.watching({"route": "87"}, ROWS, NOW))
        far = [row("71A", "Inbound", [(40, "v9")])]
        self.assertFalse(br.watching(stops_rule(3), far, NOW))          # 40 min: past 30
        self.assertTrue(br.watching(minutes_rule(40), far, NOW))        # window 45

    def test_describe(self):
        self.assertEqual(br.describe({"route": "71A", "direction": "INBOUND", "stops": 3}),
                         "A 71A inbound bus is 3 stops away")
        self.assertEqual(br.describe({"route": "75", "stops": 0}), "A 75 bus is at your stop")
        self.assertEqual(br.describe(minutes_rule(5)), "A 71A bus is 5 minutes away")
        self.assertEqual(br.describe(minutes_rule(1)), "A 71A bus is 1 minute away")
        self.assertEqual(br.describe(minutes_rule(0)), "A 71A bus is due at your stop")

    def test_validate(self):
        r = {"route": " 87 ", "stops": "2", "direction": "outbound"}
        self.assertIsNone(br.validate(r))
        self.assertEqual((r["route"], r["stops"], r["direction"], r["by"]), ("87", 2, "OUTBOUND", "stops"))
        self.assertIsNotNone(br.validate({"route": "87", "stops": -1}))
        self.assertIsNotNone(br.validate({"route": "", "stops": 2}))
        m = {"route": "87", "by": "minutes", "minutes": "7", "stops": 3}
        self.assertIsNone(br.validate(m))
        self.assertEqual((m["minutes"], "stops" in m), (7, False))
        self.assertIsNotNone(br.validate({"route": "87", "by": "minutes", "minutes": 99}))
        self.assertIsNotNone(br.validate({"route": "87", "by": "minutes"}))
        self.assertIsNotNone(br.validate({"route": "87", "by": "miles", "stops": 2}))

    def test_between_times(self):
        morning = dict(stops_rule(3), hours="between", start="07:00", end="09:30")
        self.assertTrue(br.in_hours(morning, 7 * 60))
        self.assertTrue(br.in_hours(morning, 9 * 60 + 29))
        self.assertFalse(br.in_hours(morning, 9 * 60 + 30))
        self.assertFalse(br.in_hours(morning, 6 * 60 + 59))
        late = dict(stops_rule(3), hours="between", start="22:00", end="01:00")   # past midnight
        self.assertTrue(br.in_hours(late, 23 * 60))
        self.assertTrue(br.in_hours(late, 30))
        self.assertFalse(br.in_hours(late, 12 * 60))
        self.assertTrue(br.in_hours(stops_rule(3), 3 * 60))                       # no times: always
        self.assertTrue(br.in_hours(dict(stops_rule(3), start="07:00", end="08:00"), 12 * 60))
        self.assertEqual(br.describe(morning), "A 71A bus is 3 stops away between 7:00 AM and 9:30 AM")

    def test_validate_times(self):
        r = {"route": "87", "stops": 2, "hours": "between", "start": "7am", "end": "5:30 pm"}
        self.assertIsNone(br.validate(r))
        self.assertEqual((r["start"], r["end"]), ("07:00", "17:30"))
        self.assertIsNotNone(br.validate({"route": "87", "stops": 2, "hours": "between", "start": "soon",
                                          "end": "9am"}))
        self.assertIsNotNone(br.validate({"route": "87", "stops": 2, "hours": "between", "start": "9am"}))
        self.assertIsNotNone(br.validate({"route": "87", "stops": 2, "hours": "between", "start": "9am",
                                          "end": "09:00"}))
        any_time = {"route": "87", "stops": 2, "start": "7am", "end": "9am"}
        self.assertIsNone(br.validate(any_time))
        self.assertEqual((any_time["hours"], "start" in any_time), ("", False))

    def test_values(self):
        v = br.values(ROWS[0], ROWS[0]["deps"][0], 2, NOW)
        self.assertEqual((v["route"], v["stops"], v["minutes"]), ("71A", "2", "4"))


if __name__ == "__main__":
    unittest.main()
