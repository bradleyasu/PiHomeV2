"""Headless tests for the Settings model: venv/bin/python -m unittest screens.Settings.tests.test_settingsmodel"""

import glob
import json
import os
import unittest

from screens.Settings.settingsmodel import (
    GROUP_PIHOME, GROUP_SCREENS, Setting, display_value, keypad_accepts, option_value,
    search, section_status, sections_from_manifests,
)

GENERAL = ("Home", {"id": "_home", "label": "Home", "settingsLabel": "General", "settingsIndex": 0,
                    "settingsSplit": True, "settings": [
    {"type": "title", "title": "Display & lock", "icon": "lock"},
    {"type": "string", "title": "PIN", "section": "security", "key": "pin"},
    {"type": "bool", "title": "Dark Mode", "section": "theme", "key": "dark_mode"},
    {"type": "title", "title": "Weather", "icon": "cloud"},
    {"type": "bool", "title": "Enable weather", "section": "weather", "key": "enabled"},
    {"type": "string", "title": "API Key", "section": "weather", "key": "api_key"},
]})
BAMBU = ("BambuLab", {"id": "_bambulab", "label": "BambuLab", "settingsLabel": "Bambu Lab", "settingsIndex": 10,
                      "settingsIcon": "print", "widgets": [{"id": "bambu.print"}], "settings": [
    {"type": "title", "title": "Printer Connection"},
    {"type": "bool", "title": "Enabled", "section": "bambulab", "key": "enabled"},
    {"type": "string", "title": "Printer IP Address", "desc": "Local IP", "section": "bambulab", "key": "ip", "keyboard": "ip"},
    {"type": "string", "title": "Access Code", "section": "bambulab", "key": "access_code"},
    {"type": "title", "title": "Camera"},
    {"type": "numeric", "title": "Camera FPS", "section": "bambulab", "key": "camera_fps"},
]})
SPOTIFY = ("Spotify", {"id": "spotify", "label": "Spotify", "settingsIndex": 4, "settings": [
    {"type": "string", "title": "Client ID", "section": "spotify", "key": "client_id"},
    {"type": "string", "title": "Client Secret", "section": "spotify", "key": "client_secret"},
]})


def getter(values):
    return lambda section, key: values.get((section, key), "")


class SectionsTest(unittest.TestCase):
    def test_split_and_order(self):
        secs = sections_from_manifests([BAMBU, SPOTIFY, GENERAL])
        self.assertEqual([s.label for s in secs], ["Display & lock", "Weather", "Spotify", "Bambu Lab"])
        self.assertEqual(secs[0].group, GROUP_PIHOME)
        self.assertEqual(secs[0].icon, "lock")
        self.assertEqual(secs[2].group, GROUP_SCREENS)

    def test_groups_follow_titles(self):
        bambu = sections_from_manifests([BAMBU])[0]
        self.assertEqual([g.title for g in bambu.groups], ["Printer Connection", "Camera"])
        self.assertEqual(bambu.enable_switch.key, "enabled")
        self.assertEqual(bambu.widgets, ["bambu.print"])

    def test_glyph_wins_over_settings_icon(self):
        self.assertEqual(sections_from_manifests([BAMBU])[0].icon, "print")
        newer = (BAMBU[0], dict(BAMBU[1], glyph="precision_manufacturing"))
        self.assertEqual(sections_from_manifests([newer])[0].icon, "precision_manufacturing")

    def test_hidden_and_empty_skipped(self):
        self.assertEqual(sections_from_manifests([("X", {"hidden": True, "settings": BAMBU[1]["settings"]}),
                                                  ("Y", {"label": "Y"})]), [])

    def test_real_manifests_load(self):
        pairs = []
        for p in glob.glob("screens/*/manifest.json"):
            with open(p) as f:
                pairs.append((os.path.basename(os.path.dirname(p)), json.load(f)))
        secs = sections_from_manifests(pairs)
        self.assertGreater(len(secs), 10)
        self.assertEqual(len({s.id for s in secs}), len(secs))


class StatusTest(unittest.TestCase):
    def setUp(self):
        self.bambu = sections_from_manifests([BAMBU])[0]
        self.spotify = sections_from_manifests([SPOTIFY])[0]

    def test_off(self):
        self.assertEqual(section_status(self.bambu, getter({("bambulab", "enabled"): "0"})), ("Off", "muted"))

    def test_widget_status_wins(self):
        on = getter({("bambulab", "enabled"): "1"})
        self.assertEqual(section_status(self.bambu, on, lambda w: "needs_setup"), ("Needs setup", "warn"))
        self.assertEqual(section_status(self.bambu, on, lambda w: "ok"), ("On", "good"))
        self.assertEqual(section_status(self.bambu, on, lambda w: "offline"), ("Offline", "muted"))

    def test_nothing_filled_in(self):
        self.assertEqual(section_status(self.spotify, getter({})), ("Not set up", "warn"))
        self.assertEqual(section_status(self.spotify, getter({("spotify", "client_id"): "abc"})), ("2 settings", "muted"))


class SettingTest(unittest.TestCase):
    def test_secret_by_key(self):
        self.assertTrue(Setting({"type": "string", "key": "access_code"}).secret)
        self.assertTrue(Setting({"type": "string", "key": "api_key"}).secret)
        self.assertTrue(Setting({"type": "string", "key": "pin"}).secret)
        self.assertFalse(Setting({"type": "string", "key": "pin_hint", "title": ""}).secret)
        self.assertFalse(Setting({"type": "string", "key": "host"}).secret)
        self.assertFalse(Setting({"type": "string", "key": "token_1", "secret": False}).secret)
        self.assertTrue(Setting({"type": "string", "key": "token_1"}).secret)

    def test_keypad(self):
        self.assertEqual(Setting({"type": "numeric", "key": "port"}).keypad, "number")
        self.assertEqual(Setting({"type": "string", "key": "ip", "keyboard": "ip"}).keypad, "ip")
        self.assertEqual(Setting({"type": "string", "key": "host"}).keypad, "")

    def test_segmented(self):
        self.assertTrue(Setting({"type": "options", "options": ["Low", "Medium", "High"]}).segmented)
        self.assertFalse(Setting({"type": "options", "options": ["a", "b", "c", "d", "e"]}).segmented)
        self.assertFalse(Setting({"type": "options", "options": ["PiHome CDN", "Wallhaven", "Custom", "My Uploads"]}).segmented)

    def test_display_value(self):
        s = Setting({"type": "string", "key": "access_code"})
        self.assertEqual(display_value(s, "1a2b3c4d5e"), "********")
        self.assertEqual(display_value(s, ""), "Not set")
        plain = Setting({"type": "string", "key": "routes"})
        self.assertEqual(display_value(plain, "71A,75"), "71A,75")
        self.assertTrue(display_value(plain, "x" * 40).endswith("..."))

    def test_option_value(self):
        s = Setting({"type": "options", "options": ["Off", "On"]})
        self.assertEqual(option_value(s, "On"), "On")
        self.assertEqual(option_value(s, "bogus"), "Off")


class PresentationTest(unittest.TestCase):
    def test_bool_labels(self):
        s = Setting({"type": "bool", "key": "dark_mode", "labels": ["Dark", "Light"]})
        self.assertEqual(s.bool_labels, ["Dark", "Light"])
        self.assertTrue(s.segmented)
        self.assertIsNone(Setting({"type": "bool", "key": "x", "labels": ["One"]}).bool_labels)
        self.assertIsNone(Setting({"type": "string", "key": "x", "labels": ["A", "B"]}).bool_labels)
        self.assertFalse(Setting({"type": "bool", "key": "x"}).segmented)

    def test_swatches(self):
        s = Setting({"type": "options", "key": "source", "options": ["A", "B", "C"],
                     "style": "swatches", "swatches": ["#112233", "nope"]})
        self.assertEqual(s.style, "swatches")
        self.assertFalse(s.segmented)
        self.assertEqual(s.swatch_colors, ["#112233", None, None])
        self.assertEqual(Setting({"type": "string", "key": "x", "style": "swatches"}).style, "")

    def test_pin_keypad(self):
        s = Setting({"type": "string", "key": "pin", "keyboard": "pin"})
        self.assertEqual(s.keypad, "pin")
        self.assertTrue(s.secret)
        self.assertTrue(keypad_accepts("pin", "123", "4"))
        self.assertFalse(keypad_accepts("pin", "123", "."))
        self.assertFalse(keypad_accepts("pin", "", "-"))
        self.assertFalse(keypad_accepts("pin", "12345678", "9"))


class KeypadTest(unittest.TestCase):
    def test_ip(self):
        self.assertTrue(keypad_accepts("ip", "192", "."))
        self.assertFalse(keypad_accepts("ip", "", "."))
        self.assertFalse(keypad_accepts("ip", "192.", "."))
        self.assertFalse(keypad_accepts("ip", "1.2.3.4", "."))
        self.assertFalse(keypad_accepts("ip", "", "-"))

    def test_number(self):
        self.assertTrue(keypad_accepts("number", "", "-"))
        self.assertFalse(keypad_accepts("number", "4", "-"))
        self.assertTrue(keypad_accepts("number", "40", "."))
        self.assertFalse(keypad_accepts("number", "40.4", "."))


class SearchTest(unittest.TestCase):
    def test_title_matches_first(self):
        secs = sections_from_manifests([GENERAL, BAMBU, SPOTIFY])
        hits = [(sec.label, s.title) for sec, s in search(secs, "key")]
        self.assertEqual(hits[0], ("Weather", "API Key"))

    def test_section_name_and_all_words(self):
        secs = sections_from_manifests([GENERAL, BAMBU, SPOTIFY])
        self.assertEqual([s.title for _, s in search(secs, "bambu code")], ["Access Code"])
        self.assertEqual(search(secs, "   "), [])
        self.assertEqual(search(secs, "nothing matches this"), [])


if __name__ == "__main__":
    unittest.main()
