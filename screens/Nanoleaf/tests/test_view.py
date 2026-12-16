"""Headless tests for the Nanoleaf view model: python3 screens/Nanoleaf/tests/test_view.py"""

import os
import sys
import unittest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "..")))

from screens.Nanoleaf import nlview as v  # noqa: E402


def state(on=True, bri=50, fx="Sundown", mode="effect", hue=0, sat=0, ct=4000, n=3):
    pos = [{"panelId": 10 + i, "shapeType": 8, "x": i * 100, "y": 0, "o": 0} for i in range(n)]
    pos.append({"panelId": 0, "shapeType": 12, "x": 0, "y": 0, "o": 0})
    return {"state": {"on": {"value": on}, "brightness": {"value": bri}, "colorMode": mode,
                      "hue": {"value": hue}, "sat": {"value": sat}, "ct": {"value": ct}},
            "effects": {"select": fx},
            "panelLayout": {"layout": {"positionData": pos}}}


class ViewTest(unittest.TestCase):
    def test_panels_skip_controller(self):
        self.assertEqual([p["panelId"] for p in v.panels(state())], [10, 11, 12])

    def test_effect_name(self):
        self.assertEqual(v.effect_name(state()), "Sundown")
        self.assertIsNone(v.effect_name(state(fx="*Solid*")))
        self.assertIsNone(v.effect_name(state(fx="*Static*")))

    def test_wall_effect_spreads_palette(self):
        pal = {"Sundown": [(255, 0, 0), (0, 0, 255)]}
        self.assertEqual(v.wall_colors(state(), pal),
                         {10: (255, 0, 0), 11: (0, 0, 255), 12: (255, 0, 0)})

    def test_wall_effect_without_palette_is_unlit(self):
        self.assertEqual(v.wall_colors(state(), {}), {})

    def test_wall_solid_and_white(self):
        solid = v.wall_colors(state(fx="*Solid*", mode="hs", hue=120, sat=100))
        self.assertEqual(set(solid.values()), {(0, 255, 0)})
        white = v.wall_colors(state(fx="*Solid*", mode="ct", ct=2700))
        self.assertEqual(set(white.values()), {v.kelvin_rgb(2700)})

    def test_wall_static_per_panel_wins(self):
        out = v.wall_colors(state(fx="*Static*", mode="effect"), {}, {11: (1, 2, 3)})
        self.assertEqual(out[11], (1, 2, 3))
        self.assertEqual(len(out), 1)

    def test_status(self):
        ctrl = {"token": "x"}
        self.assertEqual(v.status(ctrl, state()), ("On, Sundown", "good"))
        self.assertEqual(v.status(ctrl, state(fx="*Solid*")), ("On", "good"))
        self.assertEqual(v.status(ctrl, state(on=False)), ("Off", "muted"))
        self.assertEqual(v.status({"token": ""}, None)[1], "warn")
        self.assertEqual(v.status(ctrl, None, reachable=False)[1], "danger")
        long = v.status(ctrl, state(fx="A very long effect name"))[0]
        self.assertTrue(long.endswith("...") and len(long) <= 4 + v.STATUS_EFFECT_CHARS)

    def test_off_text(self):
        self.assertEqual(v.off_text("Wall", state(on=False)),
                         "Wall is off. It was playing Sundown at 50%.")

    def test_send_plan_all(self):
        self.assertEqual(v.send_plan([], {10: (1, 1, 1)}, (9, 9, 9)), ("all", (9, 9, 9)))

    def test_send_plan_some_keeps_rest(self):
        kind, colors = v.send_plan([11], {10: (1, 1, 1), 11: (2, 2, 2)}, (9, 9, 9))
        self.assertEqual(kind, "panels")
        self.assertEqual(colors, {10: (1, 1, 1), 11: (9, 9, 9)})

    def test_toggle_and_text(self):
        s = v.toggle([], 4)
        self.assertEqual(s, [4])
        self.assertEqual(v.toggle(s, 4), [])
        self.assertEqual(v.selection_text(0), "All panels")
        self.assertEqual(v.selection_text(3), "3 panels picked")

    def test_palettes_and_rows(self):
        pal = v.palettes_from([{"animName": "Fire", "palette": [{"hue": 0, "saturation": 100,
                                                                   "brightness": 40}]}])
        self.assertEqual(pal, {"Fire": [(255, 0, 0)]})
        rows = v.effect_rows(["Fire", "Cozy "], pal, "Fire")
        self.assertTrue(rows[0]["playing"])
        self.assertEqual(rows[1]["label"], "Cozy")

    def test_slots_and_found(self):
        ctrls = [{"slot": 1, "ip": "1.1.1.1"}, {"slot": 3, "ip": "2.2.2.2"}]
        self.assertEqual(v.next_slot(ctrls), 2)
        rows = v.found_rows([{"name": "A", "ip": "1.1.1.1"}, {"ip": "3.3.3.3"}], ctrls)
        self.assertEqual([r["added"] for r in rows], [True, False])
        self.assertEqual(rows[1]["name"], "3.3.3.3")

    def test_kelvin_and_hs(self):
        self.assertEqual(v.kelvin_rgb(6600)[0], 255)
        h, s = v.rgb_hs((0, 255, 0))
        self.assertAlmostEqual(h, 120)
        self.assertAlmostEqual(s, 100)


if __name__ == "__main__":
    unittest.main()
