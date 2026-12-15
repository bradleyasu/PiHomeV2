"""Headless tests for direction, branches (87S/87M), reminders and the newer
PRT Home widgets.  venv/bin/python -m unittest screens.Bus.tests.test_payloads"""

import unittest

from screens.Bus import prtboard as b
from screens.Bus.leave import find_trip
from screens.Bus.tests.test_prtboard import HOME, NOW, STOPS, prd
from screens.Bus.widgets import payloads as p

# Two branches of the 87 inbound: S along Stanton (stops s1..s4), M along Jancey
# (j1..j4); both reach stop "2" (shared) and only M serves stop "1".
_S = {"pid": 11306, "dir": "INBOUND", "points": [(40.010 - i * 0.001, -80.0) for i in range(8)],
      "stops": [(40.009, -80.0, "s1", "STANTON AVE + A"), (40.008, -80.0, "s2", "STANTON AVE + B"),
                (40.007, -80.0, "s3", "STANTON AVE + C"), (40.006, -80.0, "2", "JANCEY ST + STANTON")]}
_M = {"pid": 11393, "dir": "INBOUND", "points": [(40.010 - i * 0.001, -80.001) for i in range(8)],
      "stops": [(40.009, -80.001, "j1", "JANCEY ST + A"), (40.008, -80.001, "j2", "JANCEY ST + B"),
                (40.007, -80.001, "1", "JANCEY ST + WELLESLEY"), (40.006, -80.0, "2", "STANTON AVE + JANCEY")]}
PATTERNS = {"87": [_S, _M]}
VARIANTS = "87S=Stanton, 87M=Jancey"


class DirectionTest(unittest.TestCase):
    def test_directions_for(self):
        self.assertIsNone(b.directions_for("Both", 8))
        self.assertIsNone(b.directions_for("", 8))
        self.assertEqual(b.directions_for("Inbound", 20), {"INBOUND"})
        self.assertEqual(b.directions_for("Outbound", 8), {"OUTBOUND"})
        self.assertEqual(b.directions_for("By time of day", 8), {"INBOUND"})
        self.assertEqual(b.directions_for("By time of day", 17), {"OUTBOUND"})

    def test_rows_keep_preferred_direction(self):
        prds = [prd("87", 10, "1"), prd("71A", 9, "2", rtdir="INBOUND")]
        rows = b.leave_rows(prds, STOPS, *HOME, NOW, directions={"INBOUND"})
        self.assertEqual([r["rt"] for r in rows], ["71A"])

    def test_skip_moves_to_next_bus(self):
        prds = [prd("87", 10, "1", vid="a"), prd("87", 25, "1", vid="b")]
        rows = b.leave_rows(prds, STOPS, *HOME, NOW, skip={("87", int(NOW + 600))})
        self.assertEqual(rows[0]["catch"]["vid"], "b")


class VariantTest(unittest.TestCase):
    def test_parse_variants(self):
        self.assertEqual(b.parse_variants(VARIANTS, ["71A", "87"]),
                         [{"tag": "87S", "rt": "87", "street": "STANTON"},
                          {"tag": "87M", "rt": "87", "street": "JANCEY"}])
        self.assertEqual(b.parse_variants("71A=Negley, 99X=Main, junk", ["71A", "87"]), [])
        self.assertEqual(b.parse_variants("", ["87"]), [])

    def test_variant_pids_pick_the_branch_on_its_street(self):
        vs = b.parse_variants(VARIANTS, ["87"])
        self.assertEqual(b.variant_pids(vs, PATTERNS), {11306: "87S", 11393: "87M"})

    def test_tagger_by_bus_then_by_stop(self):
        vs = b.parse_variants(VARIANTS, ["87"])
        tag = b.make_tagger(vs, PATTERNS, [{"vid": "7", "pid": 11306}, {"vid": "8", "pid": 11393}])
        self.assertEqual(tag("87", "INBOUND", "2", "7"), "87S")      # its bus is on Stanton
        self.assertEqual(tag("87", "INBOUND", "2", "8"), "87M")
        self.assertEqual(tag("87", "INBOUND", "1", "99"), "87M")     # only M stops there
        self.assertEqual(tag("87", "INBOUND", "2", "99"), "")        # both do: unknown
        self.assertEqual(tag("71A", "INBOUND", "2", "7"), "")
        self.assertIsNone(b.make_tagger([], PATTERNS, []))

    def test_rows_named_by_branch(self):
        vs = b.parse_variants(VARIANTS, ["87"])
        tag = b.make_tagger(vs, PATTERNS, [{"vid": "7", "pid": 11306}])
        rows = b.leave_rows([prd("87", 12, "2", rtdir="INBOUND", vid="7")], STOPS, *HOME, NOW, tagger=tag)
        self.assertEqual((rows[0]["name"], rows[0]["rt"], rows[0]["deps"][0]["tag"]), ("87S", "87", "87S"))


class ReminderTest(unittest.TestCase):
    def test_find_trip(self):
        deps = [{"t": NOW + 600, "vid": "a"}, {"t": NOW + 1500, "vid": "b"}]
        self.assertEqual(find_trip(deps, {"t": NOW + 1400, "vid": "b"})["vid"], "b")
        self.assertEqual(find_trip(deps, {"t": NOW + 700, "vid": "zz"})["vid"], "a")
        self.assertIsNone(find_trip(deps, {"t": NOW + 5000, "vid": "zz"}))


def _rows(prds, **kw):
    return b.leave_rows(prds, STOPS, *HOME, NOW, **kw)


class ChipPayloadTest(unittest.TestCase):
    def test_stops_chip(self):
        pat = {"pid": 1, "dir": "OUTBOUND", "points": [(40.0 - i * 0.0005, -80.0) for i in range(6)] + [(40.001, -80.0)],
               "stops": [(39.999, -80.0, "x", ""), (39.998, -80.0, "1", "")]}
        rows = _rows([prd("71A", 10, "1", vid="7")])
        c = p.stops_chip(rows, NOW, NOW - 30, {}, [{"vid": "7", "lat": "40.0", "lon": "-80.0"}], {"71A": [pat]})
        self.assertEqual((c["value"], c["total"], c["done"], c["active"]), ("2 stops away", 6, 4, True))
        c = p.stops_chip(rows, NOW, NOW - 30, {}, None, {"71A": [pat]})
        self.assertEqual((c["value"], c["done"]), ("Not live yet", 0))
        self.assertEqual(p.stops_chip([], NOW, None, {}, None, {})["value"], "--")

    def test_track_chip(self):
        pat = {"pid": 1, "dir": "OUTBOUND", "points": [(40.0 - i * 0.0005, -80.0) for i in range(6)] + [(40.001, -80.0)],
               "stops": [(39.999, -80.0, "x", ""), (39.998, -80.0, "1", "")]}
        rows = _rows([prd("71A", 10, "1", vid="7")])
        c = p.track_chip(rows, NOW, NOW - 30, {}, [{"vid": "7", "lat": "40.0", "lon": "-80.0"}], {"71A": [pat]})
        self.assertEqual((c["key"], c["track"], c["lead"]["text"]), ("2 STOPS AWAY", {"stops": 7, "at": 4.5}, "71A"))
        self.assertTrue(c["note"].startswith("Leave"))
        c = p.track_chip(rows, NOW, NOW - 30, {}, None, {"71A": [pat]})
        self.assertNotIn("track", c)                    # no position: the text fallback
        self.assertTrue(c["value"].startswith("Not live yet - leave"))
        self.assertEqual(p.track_chip([], NOW, None, {}, None, {})["value"], "--")

    def test_notice_chip(self):
        sb = [{"sbj": "Detour on Ellsworth", "efct": "Detour", "srvc": [{"rt": "75"}]},
              {"sbj": "Holiday service", "srvc": []}]
        c = p.notice_chip(sb, ["75", "87"], {"75": "#669933"}, NOW)
        self.assertEqual((c["key"], c["value"], c["tone"], c["lead"]["text"]),
                         ("2 PRT NOTICES", "Detour on Ellsworth", "warn", "75"))
        self.assertEqual([r["label"] for r in c["rows"]], ["Detour on Ellsworth", "Holiday service"])
        self.assertNotIn("lead", c["rows"][1])          # applies to every route
        self.assertEqual(p.notice_chip([], ["75"], {}, NOW)["value"], "No notices")

    def test_next_route_and_seats(self):
        rows = _rows([prd("71A", 6, "1"), prd("71A", 21, "1", vid="2", load="FULL"), prd("71A", 36, "1", vid="3")])
        c = p.next_route_chip(rows, NOW, NOW - 30, {})
        self.assertEqual((c["key"], c["value"], len(c["rows"])), ("LEAVE FOR THE 71A", "4, 19, 34 min", 3))
        s = p.seats_chip(rows, NOW, NOW - 30, {})
        self.assertEqual((s["key"], s["percent"], s["caption"], s["tone"]), ("SEATS ON THE 71A", 20, "Plenty of seats", "good"))

    def test_pair_both_directions(self):
        rows = _rows([prd("71A", 6, "1", rtdir="INBOUND", des="DOWNTOWN"), prd("71A", 21, "1", rtdir="INBOUND", vid="2"),
                      prd("75", 13, "1", rtdir="OUTBOUND", des="SOUTH SIDE WORKS")])
        c = p.pair_chip(rows, NOW, NOW - 30, {})
        self.assertEqual([(h["key"], h["value"], h.get("sub")) for h in c["halves"]],
                         [("TO DOWNTOWN", "4 min", "then 19"), ("TO SOUTH SIDE WORKS", "11 min", None)])


class PanelPayloadTest(unittest.TestCase):
    def test_leaveby(self):
        rows = _rows([prd("71A", 10, "1"), prd("71A", 25, "1", vid="2"), prd("75", 15, "2", vid="3")])
        c = p.leaveby_panel(rows, NOW, NOW - 30, {}, armed=False)
        self.assertEqual((c["hero"], c["title"], c["subtitle"]), ("4:08", "Downtown", "Bus 4:10, 2 min walk"))
        self.assertEqual([r["value"] for r in c["rows"]], ["Leave 4:08", "Leave 4:23"])
        self.assertEqual([a["label"] for a in c["actions"]], ["Remind me", "Later bus"])
        armed = p.leaveby_panel(rows, NOW, NOW - 30, {}, armed=True)
        self.assertEqual((armed["actions"][0]["label"], armed["actions"][0]["primary"]), ("Reminder on", False))

    def test_map_panel(self):
        pat = {"pid": 1, "dir": "OUTBOUND", "points": [(40.010 - i * 0.001, -80.0) for i in range(12)],
               "stops": [(40.010 - i * 0.001, -80.0, "s%d" % i, "") for i in range(1, 9)] + [(40.001, -80.0, "1", "")]}
        rows = _rows([prd("71A", 10, "1", vid="7"), prd("71A", 24, "1", vid="8")])
        veh = [{"vid": "7", "lat": "40.0055", "lon": "-80.0", "rtdir": "OUTBOUND"},
               {"vid": "8", "lat": "40.0095", "lon": "-80.0", "rtdir": "OUTBOUND"}]
        c = p.map_panel(rows, NOW, NOW - 30, {"71A": "#dc143c"}, veh, {"71A": [pat]})
        self.assertEqual((c["hero"], c["subtitle"]), ("8", "5 stops away, next in 22"))
        kinds = [m["kind"] for m in c["map"]["marks"]]
        self.assertEqual(kinds.count("place"), 1)
        mine = [m for m in c["map"]["marks"] if m["kind"] == "vehicle" and not m.get("dim")]
        self.assertEqual(mine[0]["label"], "71A")
        self.assertTrue(any(m.get("dim") for m in c["map"]["marks"]))     # the bus behind it
        c = p.map_panel(rows, NOW, NOW - 30, {}, None, {"71A": [pat]})
        self.assertEqual(c["subtitle"], "No live position yet, next in 22")
        self.assertFalse([m for m in c["map"]["marks"] if m["kind"] == "vehicle"])


if __name__ == "__main__":
    unittest.main()
