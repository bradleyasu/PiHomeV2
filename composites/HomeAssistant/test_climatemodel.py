"""Tests for climatemodel (thermostat and hot water on Home). Run:
venv/bin/python -m unittest composites.HomeAssistant.test_climatemodel"""

import json
import unittest

from composites.HomeAssistant import climatemodel as cm

MODES = ["off", "heat", "cool", "heat_cool"]


def stat(mode="heat", current=74, target=74, action=None, **extra):
    a = {"hvac_modes": MODES, "min_temp": 59, "max_temp": 87, "current_temperature": current,
         "temperature": target, "target_temp_high": None, "target_temp_low": None,
         "friendly_name": "Thermostat"}
    if action:
        a["hvac_action"] = action
    a.update(extra)
    return {"state": mode, "attributes": a}


def heater(mode="heat_pump", state=None):
    return {"state": state or mode, "attributes": {
        "min_temp": 110, "max_temp": 140, "temperature": 124, "operation_mode": mode,
        "operation_list": ["off", "eco", "heat_pump", "high_demand", "electric", "off"],
        "friendly_name": "Heat Pump Water Heater"}}


class PickTest(unittest.TestCase):
    def test_setting_then_first_online(self):
        states = {"water_heater.b": heater(), "water_heater.a": {"state": "unavailable", "attributes": {}},
                  "climate.x": stat()}
        self.assertEqual(cm.pick(states, "water_heater"), "water_heater.b")
        self.assertEqual(cm.pick(states, "water_heater", "water_heater.a"), "water_heater.a")
        self.assertEqual(cm.pick(states, "water_heater", "water_heater.gone"), "water_heater.b")
        self.assertEqual(cm.pick(states, "climate"), "climate.x")
        self.assertIsNone(cm.pick({}, "climate"))


class ThermostatTest(unittest.TestCase):
    def test_chip(self):
        c = cm.thermostat_chip(stat(), "Thermostat")
        self.assertEqual((c["key"], c["value"], c["unit"]), ("THERMOSTAT", "74", "set to 74"))
        self.assertEqual([a["id"] for a in c["actions"]], ["down", "up", "mode"])
        self.assertEqual(c["rows"][0], {"label": "Inside", "value": "74 F"})
        heating = cm.thermostat_chip(stat(current=70, action="heating"))
        self.assertEqual((heating["unit"], heating["tone"]), ("heating to 74", "accent"))

    def test_off_and_offline(self):
        c = cm.thermostat_chip(stat(mode="off"))
        self.assertEqual(c["unit"], "off")
        self.assertEqual([(a["id"], a["primary"]) for a in c["actions"]], [("mode", True)])
        self.assertEqual(cm.thermostat_chip({"state": "unavailable"})["value"], "Offline")

    def test_range(self):
        t = stat(mode="heat_cool", target=None, target_temp_low=68, target_temp_high=74)
        self.assertEqual((cm.thermostat_chip(t)["unit"], cm.thermostat_panel(t)["title"]), ("set to 68-74", "Auto 68-74"))
        self.assertEqual(cm.step(cm.thermostat(t), 1), {"target_temp_low": 69, "target_temp_high": 75})

    def test_step_clamps(self):
        self.assertEqual(cm.step(cm.thermostat(stat()), -1), {"temperature": 73})
        self.assertIsNone(cm.step(cm.thermostat(stat(target=87)), 1))
        self.assertIsNone(cm.step(cm.thermostat(stat(mode="off")), 1))
        celsius = cm.thermostat(stat(target=21, max_temp=30, min_temp=7))
        self.assertEqual((celsius["unit"], cm.step(celsius, 1)), ("C", {"temperature": 21.5}))

    def test_mode_cycles_and_guess(self):
        t = cm.thermostat(stat(mode="heat_cool"))
        self.assertEqual(cm.next_mode(t), "off")
        guess = cm.apply_guess(stat(action="heating"), "set_hvac_mode", {"hvac_mode": "cool"})
        self.assertEqual(guess["state"], "cool")
        self.assertNotIn("hvac_action", guess["attributes"])
        self.assertEqual(cm.apply_guess(stat(), "set_temperature", {"temperature": 76})["attributes"]["temperature"], 76)

    def test_panel(self):
        p = cm.thermostat_panel(stat(current=70, action="heating"))
        self.assertEqual((p["hero"], p["subtitle"], p["title"], p["badge"]["text"]),
                         ("70", "Degrees F inside", "Heating to 74", "Heating"))
        self.assertEqual([a.get("label") for a in p["actions"]], [None, None, "Heat"])


class WaterTest(unittest.TestCase):
    def test_chip(self):
        c = cm.water_chip(heater(), {"state": "84"}, {"state": "on"})
        self.assertEqual((c["value"], c["unit"], c["tone"]), ("84%", "left, heat pump", "accent"))
        self.assertEqual([a["id"] for a in c["actions"]], ["mode:eco", "mode:high_demand"])
        self.assertIn({"label": "Hot water left", "value": "84%"}, c["rows"])
        low = cm.water_chip(heater("eco"), {"state": "10"}, {"state": "off"})
        self.assertEqual((low["tone"], [a["id"] for a in low["actions"]]), ("warn", ["mode:heat_pump", "mode:high_demand"]))

    def test_without_sensors(self):
        c = cm.water_chip(heater(), {"state": "unavailable"})
        self.assertEqual((c["value"], c["unit"]), ("124", "F, heat pump"))
        self.assertEqual(cm.water_chip({"state": "unavailable", "attributes": {}})["value"], "Offline")
        self.assertEqual(cm.water_sensors("water_heater.tank"),
                         ("sensor.tank_available_hot_water", "binary_sensor.tank_running"))


class ChoicesTest(unittest.TestCase):
    def test_choices_and_sentences(self):
        states = {"climate.t": stat(), "water_heater.w": heater()}
        out = cm.choices(states, "climate.t", "water_heater.w")
        verbs = [c[1] for c in out]
        self.assertEqual(verbs[:5], ["Set to", "Off", "Heat", "Cool", "Auto"])
        self.assertEqual(verbs.count("Off"), 2)          # thermostat + water heater, the repeat dropped
        ask = out[0][5]
        self.assertEqual((ask["field"], ask["min"], ask["max"]), ("temperature", 59, 87))
        names = {"climate.t": "Thermostat", "water_heater.w": "Water heater"}
        set_to = dict(out[0][3], temperature=66)
        self.assertEqual(cm.describe(set_to, names), "Set Thermostat to 66")
        self.assertEqual(cm.describe(out[2][3], names), "Switch Thermostat to heat")
        eco = next(c for c in out if c[1] == "Eco")
        self.assertEqual(json.loads(eco[3]["data"]), {"operation_mode": "eco"})
        self.assertEqual(cm.describe(eco[3], names), "Switch Water heater to eco")
        self.assertIsNone(cm.describe({"type": "homeassistant", "state": "toggle"}))


class PickerTest(unittest.TestCase):
    def test_picker_round_trip(self):
        from components.ActionPicker import actionmodel as am
        states = {"climate.t": stat()}
        tiles = [am.choice(*c) for c in cm.choices(states, "climate.t")]
        picked = am.apply_ask(tiles[0], 66)
        self.assertEqual(picked["label"], "66 F")
        event = picked["event"]
        self.assertEqual(event["temperature"], 66)
        self.assertEqual(am.describe_action(event, {"climate.t": "Thermostat"}), "Set Thermostat to 66")
        i, _v, n = am.match_event(tiles, event)
        self.assertEqual((i, n), (0, 66))


if __name__ == "__main__":
    unittest.main()
