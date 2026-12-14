"""Headless tests for the Bluetooth screen's model.

Run: venv/bin/python -m unittest screens/BluetoothConnect/tests/test_btmodel.py
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "..")))

from screens.BluetoothConnect import btmodel as m  # noqa: E402

NOW = 1_000_000.0


class ScreenStateTest(unittest.TestCase):
    def test_installing_beats_everything(self):
        self.assertEqual(m.screen_state({"available": False, "enabled": True})[0], m.VIEW_INSTALLING)

    def test_off(self):
        self.assertEqual(m.screen_state({"available": True, "enabled": False})[0], m.VIEW_OFF)

    def test_empty(self):
        view, pill, _ = m.screen_state({"available": True, "enabled": True, "devices": []})
        self.assertEqual((view, pill), (m.VIEW_EMPTY, "No devices yet"))

    def test_counts_connected(self):
        snap = {"available": True, "enabled": True,
                "devices": [{"connected": True}, {"connected": False}]}
        self.assertEqual(m.screen_state(snap), (m.VIEW_DEVICES, "1 of 2 connected", m.TONE_OK))

    def test_none_connected_warns(self):
        snap = {"available": True, "enabled": True, "devices": [{"connected": False}]}
        self.assertEqual(m.screen_state(snap)[2], m.TONE_WARN)


class DeviceCardTest(unittest.TestCase):
    def test_connected_with_last_command(self):
        card = m.device_card({"name": "Desk", "connected": True, "last_command": "btn_a",
                              "last_command_ts": NOW - 12}, NOW)
        self.assertEqual(card["state"], "Connected")
        self.assertEqual(card["sub"], "Last: btn_a, 12 s ago")

    def test_disconnected_shows_last_seen(self):
        card = m.device_card({"name": "Nano", "connected": False, "last_seen": NOW - 7200}, NOW)
        self.assertEqual(card["tone"], m.TONE_WARN)
        self.assertEqual(card["sub"], "Last seen 2 h ago")

    def test_error_replaces_state(self):
        card = m.device_card({"name": "Nano", "connected": False, "error": "Out of range"}, NOW)
        self.assertEqual(card["state"], "Out of range")

    def test_bluez_errors_read_plainly(self):
        f = m.friendly_error
        self.assertEqual(f("[org.bluez.Error.InProgress] Operation already in progress"), "Connecting...")
        self.assertEqual(f("[org.bluez.Error.Failed] le-connection-abort-by-local"), "Couldn't connect, retrying")
        self.assertEqual(f("[org.bluez.Error.NotPermitted] Not allowed"), "Not allowed")
        self.assertEqual(f("Device not found -- out of range or powered off"),
                         "Device not found -- out of range or powered off")

    def test_non_ascii_name_is_safe(self):
        self.assertEqual(m.device_card({"name": "Café"}, NOW)["name"], "Caf?")


class BindingTest(unittest.TestCase):
    BINDINGS = [
        {"command": "btn_a", "device": None, "event": {"type": "toast", "message": "any"}},
        {"command": "btn_a", "device": "AA", "description": "Lamp",
         "event": {"type": "homeassistant", "entity_id": "light.x"}},
    ]

    def test_device_binding_wins(self):
        self.assertEqual(m.find_binding(self.BINDINGS, "BTN_A", "AA")["description"], "Lamp")

    def test_wildcard_for_other_devices(self):
        self.assertIsNone(m.find_binding(self.BINDINGS, "btn_a", "BB").get("device"))

    def test_unknown(self):
        self.assertIsNone(m.find_binding(self.BINDINGS, "btn_z", "AA"))

    def test_describe_falls_back_to_event(self):
        self.assertEqual(m.describe_action(self.BINDINGS[0]), "toast: any")
        self.assertEqual(m.describe_action(None), "Not bound")


class FeedTest(unittest.TestCase):
    def test_rows(self):
        recent = [
            {"ts": NOW - 2, "address": "AA", "name": "Desk", "command": "btn_c", "value": None, "result": "unbound"},
            {"ts": NOW - 60, "address": "AA", "name": "Desk", "command": "knob", "value": "42", "result": "fired brightness"},
            {"ts": NOW - 90, "address": "BB", "name": "Door", "command": "x", "value": None,
             "result": "ignored -- device has not answered 'AUTH ok'"},
        ]
        bindings = [{"command": "knob", "device": None, "description": "Brightness",
                     "event": {"type": "brightness"}}]
        rows = m.feed_rows(recent, bindings, NOW)
        self.assertTrue(rows[0]["unbound"] and rows[0]["fresh"])
        self.assertEqual(rows[1]["token"], "knob 42")
        self.assertEqual(rows[1]["action"], "Brightness")
        self.assertFalse(rows[1]["fresh"])
        self.assertEqual(rows[1]["meta"], "Desk - 1 min ago")
        self.assertFalse(rows[2]["unbound"])
        self.assertEqual(rows[2]["tone"], m.TONE_WARN)

    def test_disabled_binding_is_marked(self):
        rows = m.feed_rows([{"ts": NOW, "command": "a", "result": "disabled"}],
                           [{"command": "a", "enabled": False, "description": "Lamp"}], NOW)
        self.assertEqual(rows[0]["action"], "Lamp (off)")


class CatalogueTest(unittest.TestCase):
    def test_ha_uses_names_and_skips_odd_domains(self):
        states = [{"entity_id": "light.desk", "attributes": {"friendly_name": "Desk lamp"}}]
        out = m.ha_choices(["light.desk", "sensor.temp", "scene.movie_night"], states)
        self.assertEqual([c["label"] for c in out], ["Desk lamp", "Movie Night"])
        self.assertEqual(out[0]["event"], {"type": "homeassistant", "entity_id": "light.desk",
                                           "state": "toggle", "data": "{}"})
        self.assertEqual(out[1]["event"]["state"], "turn_on")

    def test_ha_states_by_id(self):
        states = {"light.desk": {"entity_id": "light.desk",
                                 "attributes": {"friendly_name": "Desk lamp"}}, "x": "junk"}
        self.assertEqual(m.ha_choices(["light.desk"], states)[0]["label"], "Desk lamp")

    def test_timer_in_seconds(self):
        self.assertEqual(m.timer_choices()[0]["event"]["duration"], 60)

    def test_screen_has_value_brightness(self):
        self.assertEqual(m.screen_choices()[0]["event"]["level"], "$1")

    def test_round_trip_kind_and_index(self):
        choices = m.timer_choices()
        event = dict(choices[2]["event"])
        self.assertEqual(m.kind_of_event(event), m.KIND_TIMER)
        self.assertEqual(m.index_of_event(choices, event), 2)
        self.assertEqual(m.index_of_event(choices, {"type": "timer"}), -1)

    def test_apps(self):
        out = m.app_choices([("_calendar", "Calendar", "event")])
        self.assertEqual(out[0]["event"], {"type": "app", "app": "_calendar"})


class PairingTest(unittest.TestCase):
    def test_bars(self):
        self.assertEqual([m.signal_bars(r) for r in (-50, -70, -90, None)], [3, 2, 1, 0])

    def test_split(self):
        found = {
            "a": {"address": "a", "compatible": True, "rssi": -80},
            "b": {"address": "b", "compatible": True, "rssi": -50},
            "c": {"address": "c", "compatible": False, "rssi": -60},
            "d": {"address": "d", "compatible": True, "rssi": -40, "paired": True},
        }
        ours, others = m.split_found(found)
        self.assertEqual([d["address"] for d in ours], ["b", "a"])
        self.assertEqual([d["address"] for d in others], ["c"])


class AgoTest(unittest.TestCase):
    def test_steps(self):
        self.assertEqual([m.ago(NOW - s, NOW) for s in (1, 30, 300, 7200, 200000)],
                         ["just now", "30 s ago", "5 min ago", "2 h ago", "2 d ago"])
        self.assertEqual(m.ago(0, NOW), "")


if __name__ == "__main__":
    unittest.main()
