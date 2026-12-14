"""Headless tests for the PRT Home chip.  venv/bin/python -m unittest screens.Bus.tests.test_widget"""

import unittest

from screens.Bus.tests.test_prtboard import HOME, NOW, STOPS, prd
from screens.Bus import prtboard as board
from screens.Bus.widgets.departures_widget import departures_chip, panel_chip, should_fetch, timeline_chip, track_for


class ChipTest(unittest.TestCase):
    def test_leave_in(self):
        c = departures_chip([prd("87", 10, "1", des="LAWRENCEVILLE")], STOPS, *HOME, NOW, NOW - 30,
                            {"87": "#ff69b4"})
        self.assertEqual((c["key"], c["value"], c["tone"]), ("LEAVE IN", "Lawrenceville", "good"))
        self.assertEqual(c["lead"], {"text": "87", "color": "#FB67B1"})
        self.assertEqual(c["ring"]["text"], "8")
        self.assertAlmostEqual(c["ring"]["frac"], 1 - 8 / 15.0)
        self.assertEqual(c["rows"], [{"lead": {"text": "87", "color": "#FB67B1"},
                                      "label": "Lawrenceville", "value": "8 min"}])

    def test_leave_now_delayed_and_stale(self):
        c = departures_chip([prd("71A", 2, "1", dly=True)], STOPS, *HOME, NOW, NOW - 30)
        self.assertEqual((c["key"], c["ring"], c["tone"]), ("LEAVE NOW", {"frac": 1.0, "text": "Go"}, "warn"))
        c = departures_chip([prd("71A", 9, "1")], STOPS, *HOME, NOW, NOW - 900)
        self.assertEqual(c["tone"], "default")

    def test_nothing_catchable_or_no_data(self):
        c = departures_chip([prd("1", 3, "2")], STOPS, *HOME, NOW, NOW)
        self.assertEqual((c["value"], c["rows"][0]["value"]), ("No buses soon", "too soon"))
        self.assertEqual(departures_chip([], STOPS, *HOME, NOW, None)["value"], "--")

    def test_timeline_marks_next_hour(self):
        prds = [prd("87", 10, "1"), prd("71A", 2, "1"), prd("87", 75, "1")]
        c = timeline_chip(prds, STOPS, *HOME, NOW, NOW - 30, {"87": "#ff69b4"})
        self.assertEqual(sorted((m["label"], round(m["at"])) for m in c["marks"]), [("71A", 2), ("87", 10)])
        self.assertEqual([m["color"] for m in c["marks"] if m["label"] == "87"], ["#FB67B1"])
        walk = min(r["walk"] for r in board.leave_rows(prds, STOPS, *HOME, NOW))
        self.assertEqual((c["shade"], c["note"], c["range"], c["tone"]), (walk, "shaded: your walk", [0, 60], "good"))
        self.assertEqual(len(c["rows"]), 2)

    def test_timeline_empty(self):
        c = timeline_chip([], STOPS, *HOME, NOW, NOW)
        self.assertEqual((c["marks"], c["empty"]), ([], "No buses in the next hour"))
        self.assertNotIn("shade", c)
        self.assertEqual(timeline_chip([], STOPS, *HOME, NOW, None)["value"], "--")

    def test_panel(self):
        prds = [prd("75", 10, "1", des="SOUTH SIDE WORKS", vid="7"), prd("87", 25, "2"), prd("71A", 1, "1")]
        c = panel_chip(prds, STOPS, *HOME, NOW, NOW - 30, {"75": "#5E9732"})
        self.assertEqual((c["key"], c["hero"], c["hero_unit"], c["title"], c["badge"]["text"], c["tone"]),
                         ("PRT - LEAVE IN", "8", "min", "South Side Works", "Live", "good"))
        self.assertEqual(c["subtitle"], "2 min walk - bus empty")
        self.assertEqual([(r["label"], r["value"], r["sub"]) for r in c["rows"]],
                         [("Downtown", "18 min", "leave in"), ("Downtown", "too soon", "")])
        self.assertNotIn("track", c)

    def test_panel_track_and_empty(self):
        pat = {"pid": 1, "dir": "OUTBOUND", "points": [(40.0 - i * 0.0005, -80.0) for i in range(6)] + [(40.001, -80.0)],
               "stops": [(39.999, -80.0, "x", ""), (39.998, -80.0, "y", "")]}
        row = {"dir": "OUTBOUND", "stop_id": "y", "catch": {"vid": "7"}}
        t = track_for(row, [{"vid": "7", "lat": "40.0", "lon": "-80.0"}], [pat])
        self.assertEqual(t, {"stops": 3, "at": 0.5, "left": "Bus is 2 stops away", "right": "Your stop"})
        self.assertIsNone(track_for(row, [], [pat]))
        c = panel_chip([prd("1", 1, "1")], STOPS, *HOME, NOW, NOW - 900)
        self.assertEqual((c["title"], "badge" in c), ("No buses you can make soon", False))
        self.assertEqual(panel_chip([], STOPS, *HOME, NOW, None)["title"], "Waiting for PRT")

    def test_should_fetch(self):
        self.assertTrue(should_fetch(200, 8))
        self.assertFalse(should_fetch(60, 8))
        self.assertFalse(should_fetch(9999, 3))


if __name__ == "__main__":
    unittest.main()
