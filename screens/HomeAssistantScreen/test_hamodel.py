"""Headless tests for the Home Assistant screen model.

    venv/bin/python -m unittest screens.HomeAssistantScreen.test_hamodel
"""

import unittest

from screens.HomeAssistantScreen import hamodel as hm


def st(state, **attrs):
    return {"state": state, "attributes": attrs}


STATES = {
    "light.living_room_living_room_ceiling": st("on", friendly_name="Living Room Living Room Ceiling", brightness=255),
    "light.couch_lamp_top": st("off", friendly_name="Couch Top Lamp"),
    "climate.t": st("heat", friendly_name="Thermostat", temperature=74, current_temperature=73,
                    min_temp=50, max_temp=90),
    "media_player.office": st("idle", friendly_name="Office Speaker", volume_level=0.1),
    "switch.office_loudness": st("on", friendly_name="Office Loudness"),
    "switch.office_crossfade": st("off", friendly_name="Office Crossfade"),
    "light.office_main_lights": st("off", friendly_name="Office Main Lights"),
    "switch.espresso_machine": st("on", friendly_name="Espresso Machine"),
    "scene.cozy": st("2024-05-21", friendly_name="Cozy Bedroom"),
    "sensor.ignored": st("12", friendly_name="Ignored"),
}
META = {
    "light.living_room_living_room_ceiling": {"area": "Living Room", "device": "d1", "device_name": "Ceiling"},
    "light.couch_lamp_top": {"area": "Living Room", "device": "d2", "device_name": "Couch"},
    "climate.t": {"area": "Living Room", "device": "d3", "device_name": "Thermostat"},
    "media_player.office": {"area": "Office", "device": "sonos", "device_name": "Office"},
    "switch.office_loudness": {"area": "Office", "device": "sonos", "device_name": "Office"},
    "switch.office_crossfade": {"area": "Office", "device": "sonos", "device_name": "Office"},
    "light.office_main_lights": {"area": "Office", "device": "d5", "device_name": "Main"},
    "switch.espresso_machine": {"area": None, "device": "d6", "device_name": "Espresso"},
    "scene.cozy": {"area": None, "device": None, "device_name": None},
}


class TestNames(unittest.TestCase):
    def test_clean_name(self):
        self.assertEqual(hm.clean_name("Living Room Living Room Ceiling", "Living Room"), "Ceiling")
        self.assertEqual(hm.clean_name("Office Main Lights", "Office"), "Main Lights")
        self.assertEqual(hm.clean_name("Cozy Corner", "Cozy Corner"), "Cozy Corner")    # never empty
        self.assertEqual(hm.clean_name("Bedroom Lamps", "Bed"), "Bedroom Lamps")         # whole words only
        self.assertEqual(hm.clean_name("Thermostat", None), "Thermostat")

    def test_parse_meta(self):
        self.assertEqual(hm.parse_meta({"light.a": ["Kitchen", "d", "Lamp"], "bad": 3}),
                         {"light.a": {"area": "Kitchen", "device": "d", "device_name": "Lamp"}})
        self.assertEqual(hm.parse_meta(None), {})


class TestRooms(unittest.TestCase):
    def test_rooms_from_areas_with_settings_folded(self):
        rooms = hm.build_rooms(STATES, META, favorites={"switch.espresso_machine", "light.gone"})
        self.assertEqual([r["name"] for r in rooms], ["Favorites", "Living Room", "Office", "Other"])
        office = rooms[2]
        self.assertEqual(office["entities"], ["light.office_main_lights", "media_player.office"])
        self.assertEqual(office["settings"], {"media_player.office": ["switch.office_crossfade", "switch.office_loudness"]})
        living = rooms[1]
        self.assertEqual(living["entities"], ["light.living_room_living_room_ceiling",
                                              "light.couch_lamp_top", "climate.t"])
        self.assertNotIn("sensor.ignored", sum((r["entities"] for r in rooms), []))

    def test_rooms_without_meta_group_by_kind(self):
        rooms = hm.build_rooms(STATES, None)
        self.assertEqual([r["name"] for r in rooms], ["Lights", "Climate", "Media", "Switches", "Scenes"])
        # No device info, so speaker settings stay visible as switches.
        self.assertIn("switch.office_loudness", rooms[3]["entities"])

    def test_rows_settings_collapse_and_open(self):
        office = hm.build_rooms(STATES, META)[1]
        closed = hm.rows(office, STATES, META)
        self.assertEqual([r["kind"] for r in closed], ["device", "device", "settings"])
        self.assertEqual(closed[2]["title"], "Speaker settings")
        self.assertEqual((closed[2]["count"], closed[2]["on"]), (2, 1))
        opened = hm.rows(office, STATES, META, open_settings={"media_player.office"})
        self.assertEqual([r["model"]["name"] for r in opened if r["kind"] == "device"],
                         ["Main Lights", "Speaker", "Crossfade", "Loudness"])
        self.assertTrue(opened[-1]["indent"])

    def test_row_model_names_and_levels(self):
        living = hm.build_rooms(STATES, META)[0]
        r = {x["entity_id"]: x["model"] for x in hm.rows(living, STATES, META)}
        ceiling = r["light.living_room_living_room_ceiling"]
        self.assertEqual((ceiling["name"], ceiling["state_text"], ceiling["has_level"]), ("Ceiling", "100%", True))
        self.assertTrue(r["climate.t"]["has_level"])
        self.assertTrue(r["light.couch_lamp_top"]["has_level"])     # off lights can still be dimmed up

    def test_favorites_show_their_room(self):
        fav = hm.build_rooms(STATES, META, favorites={"light.office_main_lights"})[0]
        m = hm.rows(fav, STATES, META)[0]["model"]
        self.assertEqual((m["name"], m["sub"]), ("Main Lights", "Office"))

    def test_summary_and_all_off(self):
        living, office, other = hm.build_rooms(STATES, META)
        self.assertEqual(hm.summary(living, STATES), "1 of 2 on")
        self.assertEqual(hm.summary(office, STATES), "All off")
        self.assertEqual(hm.all_off_targets(living, STATES), ["light.living_room_living_room_ceiling"])
        self.assertEqual(hm.all_off_targets(other, STATES), ["switch.espresso_machine"])


class TestLevels(unittest.TestCase):
    def model(self, eid):
        return hm.device_model(eid, STATES[eid], {"id": "x", "name": "x"})

    def test_level_action(self):
        self.assertEqual(hm.level_action(self.model("light.couch_lamp_top"), STATES["light.couch_lamp_top"], 0.42),
                         ("turn_on", {"brightness_pct": 42}))
        self.assertEqual(hm.level_action(self.model("light.couch_lamp_top"), None, 0), ("turn_off", {}))
        self.assertEqual(hm.level_action(self.model("climate.t"), STATES["climate.t"], 0.5),
                         ("set_temperature", {"temperature": 70.0}))
        self.assertEqual(hm.level_action(self.model("media_player.office"), STATES["media_player.office"], 1.4),
                         ("volume_set", {"volume_level": 1.0}))
        self.assertIsNone(hm.level_action(self.model("scene.cozy"), STATES["scene.cozy"], 0.5))

    def test_level_of(self):
        self.assertEqual(hm.level_of(self.model("light.couch_lamp_top")), 0.0)
        self.assertEqual(hm.level_of(self.model("light.living_room_living_room_ceiling")), 1.0)


if __name__ == "__main__":
    unittest.main()
