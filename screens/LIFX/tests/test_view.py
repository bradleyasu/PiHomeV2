"""Headless tests for the LIFX screen's view model.

    python3 screens/LIFX/tests/test_view.py
"""

import os
import sys
import unittest

sys.path.insert(
    0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
)

from screens.LIFX import lifxview as v  # noqa: E402
from screens.LIFX.protocol import U16  # noqa: E402
from screens.LIFX.targeting import group_index  # noqa: E402


def bulb(serial, label, group, power=True, bri=80, hue=0, sat=0, kelvin=2700,
         color=True, online=True):
    return {"serial": serial, "label": label, "group": group, "power": power,
            "brightness": int(bri / 100.0 * U16), "hue": int(hue / 360.0 * U16),
            "saturation": int(sat / 100.0 * U16), "kelvin": kelvin, "color": color,
            "kelvin_range": [1500, 9000] if color else [2700, 6500], "online": online}


def snap(bulbs, scenes=()):
    reg = {b["serial"]: b for b in bulbs}
    return {"enabled": True, "scanning": False, "error": None, "bulbs": reg,
            "rooms": group_index(reg), "scenes": list(scenes)}


HOUSE = [bulb("a1", "Sink", "Kitchen"), bulb("a2", "Island", "Kitchen"),
         bulb("a3", "Pendant", "Kitchen", power=False),
         bulb("b1", "Floor lamp", "Living Room", hue=280, sat=70, bri=55),
         bulb("b2", "Reading", "Living Room", power=False, color=False),
         bulb("c1", "Bedside L", "Bedroom", power=False),
         bulb("c2", "Bedside R", "Bedroom", power=False, online=False)]


class TestRail(unittest.TestCase):
    def test_all_first_then_rooms(self):
        items = v.rail(snap(HOUSE))
        self.assertEqual([i["name"] for i in items], ["All lights", "Bedroom", "Kitchen", "Living Room"])
        self.assertEqual(items[0]["sub"], "3 of 7 on, 1 offline")
        self.assertEqual(items[1]["sub"], "Off, 1 offline")
        self.assertEqual(items[2]["sub"], "2 of 3 on")
        self.assertFalse(items[1]["on"])

    def test_on_text(self):
        self.assertEqual(v.on_text(1, 1), "On")
        self.assertEqual(v.on_text(3, 3), "All on")
        self.assertEqual(v.on_text(0, 0), "No lights")


class TestRoom(unittest.TestCase):
    def test_room_view(self):
        room = v.room_view(snap(HOUSE), "Living Room")
        self.assertEqual(room["title"], "Living Room")
        self.assertEqual(room["sub"], "1 of 2 on")
        self.assertAlmostEqual(room["brightness"], 55, delta=1)   # lit lights only
        names = [t["name"] for t in room["tiles"]]
        self.assertEqual(names, ["Floor lamp", "Reading"])
        self.assertTrue(room["tiles"][1]["white_only"])

    def test_gone_room_falls_back_to_all(self):
        room = v.room_view(snap(HOUSE), "Garage")
        self.assertIs(room["key"], v.ALL)
        self.assertEqual(len(room["tiles"]), 7)

    def test_offline_tile(self):
        tiles = v.room_view(snap(HOUSE), "Bedroom")["tiles"]
        right = [t for t in tiles if t["name"] == "Bedside R"][0]
        self.assertEqual(right["sub"], "Not responding")
        self.assertFalse(right["on"])
        self.assertTrue(right["warn"])

    def test_glow_ignores_brightness(self):
        dim = bulb("d", "Dim", "X", bri=3, hue=0, sat=100)
        self.assertGreater(v.light_rgb(dim)[0], 0.9)


class TestSheet(unittest.TestCase):
    def test_white_only_never_offers_colour(self):
        t = v.sheet_target(snap(HOUSE), ["b2"], "Reading")
        self.assertFalse(t["supports_color"])
        self.assertEqual(t["mode"], "white")
        self.assertEqual(t["sub"], "Off")

    def test_coloured_light_opens_on_colour(self):
        t = v.sheet_target(snap(HOUSE), ["b1"], "Floor lamp")
        self.assertEqual(t["mode"], "color")
        self.assertAlmostEqual(t["hue"], 280, delta=1)
        self.assertEqual(t["sub"], "55%")

    def test_white_light_opens_on_white(self):
        self.assertEqual(v.sheet_target(snap(HOUSE), ["a1", "a2"], "Kitchen")["mode"], "white")

    def test_to_switch_on_skips_offline_and_lit(self):
        self.assertEqual(v.to_switch_on(snap(HOUSE), ["a1", "a3", "c1", "c2"]), ["a3", "c1"])

    def test_kelvin_name(self):
        self.assertEqual(v.kelvin_name(2700), "Warm")
        self.assertEqual(v.kelvin_name(6000), "Daylight")


def state(serial, hue=0, sat=0, bri=80, kelvin=2700, power=True):
    return {"selector": "id:" + serial, "hue": hue, "saturation": sat, "brightness": bri,
            "kelvin": kelvin, "power": power}


class TestScenes(unittest.TestCase):
    def test_card_rooms_and_live(self):
        movie = {"id": "m", "name": "Movie", "source": "local",
                 "states": [state("b1", 280, 70, 55), state("b2", power=False)]}
        card = v.scene_card(movie, snap(HOUSE))
        self.assertEqual(card["sub"], "Living Room, 2 lights")
        self.assertTrue(card["live"])
        dinner = {"id": "d", "name": "Dinner", "source": "local", "states": [state("a1", bri=20)]}
        self.assertFalse(v.scene_card(dinner, snap(HOUSE))["live"])

    def test_dim_scene_colour_is_not_black(self):
        night = {"id": "n", "name": "Night", "source": "local", "states": [state("c1", bri=3)]}
        rgb = v.scene_card(night, snap(HOUSE))["colors"][0]
        self.assertGreater(sum(rgb[:3]), 1.5)

    def test_cloud_and_unresolved(self):
        cloud = {"id": "c", "name": "Sunset", "source": "cloud", "states": [state("a1")]}
        self.assertEqual(v.scene_card(cloud, snap(HOUSE))["sub"], "From the LIFX app")
        lost = {"id": "x", "name": "Old", "source": "local", "states": [state("zz")]}
        self.assertEqual(v.scene_card(lost, snap(HOUSE))["sub"], "No lights found")

    def test_room_scenes_only_inside(self):
        cards = [{"serials": ["b1"]}, {"serials": ["b1", "a1"]}, {"serials": []}]
        self.assertEqual(v.room_scenes(cards, ["b1", "b2"]), [cards[0]])

    def test_suggest_name(self):
        self.assertEqual(v.suggest_name("Kitchen", ["Dinner"]), "Kitchen")
        self.assertEqual(v.suggest_name("Kitchen", ["kitchen", "Kitchen 2"]), "Kitchen 3")
        self.assertEqual(v.suggest_name("All lights", []), "Scene")


class TestStatus(unittest.TestCase):
    def test_status(self):
        self.assertEqual(v.status(snap(HOUSE)), ("3 of 7 on", "good"))
        off = snap(HOUSE)
        off["enabled"] = False
        self.assertEqual(v.status(off)[0], "Off in Settings")
        self.assertEqual(v.status(snap([])), ("No lights found", "muted"))


if __name__ == "__main__":
    unittest.main()
