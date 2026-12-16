"""venv/bin/python -m unittest screens.Bus.tests.test_busrules"""
import unittest

from screens.Bus import busrules as br

NOW = 1_800_000_000


def row(rt, d, deps):
    return {"rt": rt, "dir": d, "name": rt, "headsign": "Downtown", "stop": "Penn & Main",
            "deps": [{"t": NOW + m * 60, "vid": vid, "tag": ""} for m, vid in deps]}


ROWS = [row("71A", "Inbound", [(4, "v1"), (25, "v2"), (50, "v3")]),
        row("71A", "Outbound", [(6, "v4")]),
        row("75", "Inbound", [(3, "v5")])]
AWAY = {"v1": 2, "v2": 9, "v3": 20, "v4": 1, "v5": 1}


def away(_row, dep):
    return AWAY.get(dep["vid"])


class BusRulesTest(unittest.TestCase):
    def test_approaching_by_route_and_direction(self):
        rule = {"route": "71A", "direction": "INBOUND", "stops": 3}
        got = br.approaching(rule, ROWS, NOW, away)
        self.assertEqual([(d["vid"], n) for _r, d, n in got], [("v1", 2)])
        either = br.approaching({"route": "71A", "direction": "", "stops": 3}, ROWS, NOW, away)
        self.assertEqual(sorted(d["vid"] for _r, d, _n in either), ["v1", "v4"])

    def test_far_buses_and_no_position(self):
        rule = {"route": "71A", "direction": "", "stops": 30}
        vids = [d["vid"] for _r, d, _n in br.approaching(rule, ROWS, NOW, away)]
        self.assertNotIn("v3", vids)                       # due in 50 min: not watched
        self.assertEqual(br.approaching(rule, ROWS, NOW, lambda r, d: None), [])

    def test_watching(self):
        self.assertTrue(br.watching({"route": "75"}, ROWS, NOW))
        self.assertFalse(br.watching({"route": "87"}, ROWS, NOW))

    def test_describe_validate_values(self):
        self.assertEqual(br.describe({"route": "71A", "direction": "INBOUND", "stops": 3}),
                         "A 71A inbound bus is 3 stops away")
        self.assertEqual(br.describe({"route": "75", "stops": 0}), "A 75 bus is at your stop")
        r = {"route": " 87 ", "stops": "2", "direction": "outbound"}
        self.assertIsNone(br.validate(r))
        self.assertEqual((r["route"], r["stops"], r["direction"]), ("87", 2, "OUTBOUND"))
        self.assertIsNotNone(br.validate({"route": "87", "stops": -1}))
        self.assertIsNotNone(br.validate({"route": "", "stops": 2}))
        v = br.values(ROWS[0], ROWS[0]["deps"][0], 2, NOW)
        self.assertEqual((v["route"], v["stops"], v["minutes"]), ("71A", "2", "4"))


if __name__ == "__main__":
    unittest.main()
