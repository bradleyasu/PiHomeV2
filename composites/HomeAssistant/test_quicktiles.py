"""Headless tests: venv/bin/python -m unittest composites.HomeAssistant.test_quicktiles"""
import os
import sys
import unittest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))
from composites.HomeAssistant import quicktiles as qt  # noqa: E402


def st(state, **attrs):
    return {"state": state, "attributes": attrs}


class Tiles(unittest.TestCase):
    def test_light_on_shows_percent_and_level(self):
        t = qt.tile("light.living_room", st("on", friendly_name="Living room", brightness=204))
        self.assertEqual((t["name"], t["state_text"], t["tone"]), ("Living room", "80%", qt.TONE_ON))
        self.assertAlmostEqual(t["level"], 0.8)

    def test_light_off(self):
        t = qt.tile("light.kitchen", st("off"))
        self.assertEqual((t["name"], t["state_text"], t["on"], t["level"]), ("Kitchen", "Off", False, None))

    def test_lock_states(self):
        locked = qt.tile("lock.front", st("locked", friendly_name="Front door"))
        self.assertEqual((locked["state_text"], locked["tone"]), ("Locked", qt.TONE_GOOD))
        unlocked = qt.tile("lock.front", st("unlocked"))
        self.assertEqual(unlocked["tone"], qt.TONE_WARN)
        self.assertEqual(unlocked["glyph"], qt.GLYPH_UNLOCKED)

    def test_climate_sub_and_level(self):
        t = qt.tile("climate.t", st("heat", friendly_name="Thermostat", temperature=68, current_temperature=66,
                                    hvac_action="heating", min_temp=50, max_temp=90))
        self.assertEqual(t["state_text"], "68°")
        self.assertEqual(t["sub"], "Heating · now 66°")
        self.assertAlmostEqual(t["level"], 0.45)

    def test_unavailable_is_offline(self):
        t = qt.tile("switch.x", st("unavailable"))
        self.assertEqual((t["state_text"], t["tone"]), ("Offline", qt.TONE_OFF_LINE))
        self.assertIsNone(qt.tap_action(t))

    def test_scene(self):
        t = qt.tile("scene.movie", st("2026-12-11T10:00:00", friendly_name="Movie night"))
        self.assertEqual(t["state_text"], "Run")
        self.assertEqual(qt.tap_action(t), ("turn_on", {}))


class Actions(unittest.TestCase):
    def test_tap_never_unlocks(self):
        self.assertIsNone(qt.tap_action(qt.tile("lock.front", st("locked"))))
        self.assertEqual(qt.tap_action(qt.tile("lock.front", st("unlocked"))), ("lock", {}))

    def test_tap_toggles(self):
        self.assertEqual(qt.tap_action(qt.tile("switch.s", st("on"))), ("turn_off", {}))
        self.assertEqual(qt.tap_action(qt.tile("light.l", st("off"))), ("turn_on", {}))
        self.assertEqual(qt.tap_action(qt.tile("cover.g", st("closed"))), ("open_cover", {}))

    def test_knob_light(self):
        s = st("on", brightness=128)
        t = qt.tile("light.l", s)
        self.assertEqual(qt.knob_action(t, s, +1), ("turn_on", {"brightness_pct": 55}))
        off = st("off")
        self.assertEqual(qt.knob_action(qt.tile("light.l", off), off, +1), ("turn_on", {"brightness_pct": 5}))
        self.assertIsNone(qt.knob_action(qt.tile("light.l", off), off, -1))
        dim = st("on", brightness=8)
        self.assertEqual(qt.knob_action(qt.tile("light.l", dim), dim, -1), ("turn_off", {}))

    def test_knob_climate_clamps(self):
        s = st("heat", temperature=89.5, min_temp=50, max_temp=90, target_temp_step=0.5)
        self.assertEqual(qt.knob_action(qt.tile("climate.t", s), s, +1), ("set_temperature", {"temperature": 90.0}))
        self.assertEqual(qt.knob_action(qt.tile("climate.t", s), s, +1)[1]["temperature"], 90.0)
        s2 = st("heat", temperature=90, min_temp=50, max_temp=90)
        self.assertEqual(qt.knob_action(qt.tile("climate.t", s2), s2, +1), ("set_temperature", {"temperature": 90}))

    def test_knob_switch_does_nothing(self):
        s = st("on")
        self.assertIsNone(qt.knob_action(qt.tile("switch.s", s), s, 1))

    def test_optimistic_update(self):
        s = st("off", friendly_name="L")
        t = qt.tile("light.l", s)
        new = qt.apply_optimistic(t, s, "turn_on", {"brightness_pct": 50})
        self.assertEqual(new["state"], "on")
        self.assertEqual(qt.tile("light.l", new)["state_text"], "50%")
        self.assertEqual(s["state"], "off")       # original untouched


class FavouriteWidgets(unittest.TestCase):
    def test_plan_adds_and_removes_only_ha_ids(self):
        from composites.HomeAssistant import favwidgets as fw
        add, remove = fw.plan({"light.a", "lock.b"}, ["ha.fav.light.a", "ha.fav.switch.old", "power.now"])
        self.assertEqual(add, ["lock.b"])
        self.assertEqual(remove, ["ha.fav.switch.old"])

    def test_payload(self):
        from composites.HomeAssistant import favwidgets as fw
        p = fw.payload("light.living_room", st("on", friendly_name="Living room", brightness=255))
        self.assertEqual(p, {"key": "LIVING ROOM", "value": "100%", "tone": "accent"})
        self.assertEqual(fw.payload("lock.f", st("locked"))["tone"], "good")
        self.assertEqual(fw.payload("switch.x", None)["value"], "Offline")

    def test_sync_against_registry(self):
        from composites.HomeAssistant import favwidgets as fw
        from util.homewidgets import HomeWidgetRegistry
        reg = HomeWidgetRegistry(scheduler=lambda fn: fn())
        events = []
        reg.add_listener(lambda kind, ids: events.append((kind, ids)))
        fw.sync({"light.a", "switch.b"}, registry=reg)
        self.assertEqual(sorted(e.id for e in reg.list()), ["ha.fav.light.a", "ha.fav.switch.b"])
        fw.sync({"light.a"}, registry=reg)
        self.assertEqual([e.id for e in reg.list()], ["ha.fav.light.a"])
        self.assertIn(("unregistered", ["ha.fav.switch.b"]), events)

    def test_tap_plan_toggles_a_light_and_guesses_the_new_state(self):
        from composites.HomeAssistant import favwidgets as fw
        domain, service, data, guess = fw.tap_plan("light.lamp", st("off", friendly_name="Lamp"))
        self.assertEqual((domain, service, data, guess["state"]), ("light", "turn_on", {}, "on"))
        self.assertEqual(fw.payload("light.lamp", guess)["value"], "On")
        _, service, _, guess = fw.tap_plan("switch.fan", st("on"))
        self.assertEqual((service, guess["state"]), ("turn_off", "off"))

    def test_tap_plan_declines_read_only_and_locked(self):
        from composites.HomeAssistant import favwidgets as fw
        self.assertIsNone(fw.tap_plan("sensor.temp", st("21", unit_of_measurement="C")))
        self.assertIsNone(fw.tap_plan("lock.front_door", st("locked")))
        self.assertIsNone(fw.tap_plan("light.gone", None))
        self.assertEqual(fw.tap_plan("lock.front_door", st("unlocked"))[1], "lock")

    def test_tap_plan_runs_scenes(self):
        from composites.HomeAssistant import favwidgets as fw
        self.assertEqual(fw.tap_plan("scene.movie", st("scening"))[:2], ("scene", "turn_on"))


if __name__ == "__main__":
    unittest.main()
