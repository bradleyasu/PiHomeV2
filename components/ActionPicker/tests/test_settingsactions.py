"""venv/bin/python -m unittest components.ActionPicker.tests.test_settingsactions"""
import unittest

from components.ActionPicker import actionmodel as am
from components.ActionPicker import settingsactions as sa

MANIFESTS = [
    {"label": "PiHome", "settingsLabel": "General", "settingsIndex": 0, "settings": [
        {"type": "title", "title": "Look"},
        {"type": "bool", "title": "Theme", "section": "theme", "key": "dark_mode", "labels": ["Dark", "Light"]},
        {"type": "options", "title": "Wallpaper Source", "section": "wallpaper", "key": "source",
         "options": ["PiHome CDN", "Wallhaven"]},
        {"type": "string", "title": "Wallhaven Search", "section": "wallpaper", "key": "whsearch", "automate": True},
        {"type": "string", "title": "Latitude", "section": "weather", "key": "latitude"},
        {"type": "string", "title": "Require PIN", "section": "security", "key": "pin", "automate": True},
        {"type": "options", "title": "Stay unlocked", "section": "security", "key": "stay_unlocked",
         "options": ["Off", "1 minute"]},
        {"type": "bool", "title": "Enable Weather", "section": "weather", "key": "enabled"},
        {"type": "bool", "title": "Hidden", "section": "x", "key": "y", "automate": False},
    ]},
    {"label": "LIFX", "settingsIndex": 5, "settings": [
        {"type": "bool", "title": "Enabled", "section": "lifx", "key": "enabled"},
        {"type": "string", "title": "Cloud token", "section": "lifx", "key": "cloud_token", "automate": True},
    ]},
    {"label": "Off", "disabled": True, "settings": [
        {"type": "bool", "title": "Enabled", "section": "off", "key": "enabled"}]},
]


class SettingsActionsTest(unittest.TestCase):
    def setUp(self):
        self.rows = sa.settings(MANIFESTS)

    def test_what_is_offered(self):
        keys = [(r["section"], r["key"]) for r in self.rows]
        self.assertEqual(keys, [("theme", "dark_mode"), ("wallpaper", "source"), ("wallpaper", "whsearch"),
                                ("weather", "enabled"), ("lifx", "enabled")])

    def test_choice_asks_for_a_value(self):
        source = sa.choice_for(self.rows[1])
        self.assertEqual(source["label"], "Wallpaper Source")
        self.assertEqual(source["ask"]["kind"], am.ASK_OPTION)
        filled = am.apply_ask(source, "Wallhaven")
        self.assertEqual(filled["event"], {"type": "settings", "section": "wallpaper", "key": "source",
                                           "value": "Wallhaven"})
        self.assertEqual((filled["label"], filled["verb"]), ("Wallpaper Source", "Wallhaven"))
        self.assertFalse(am.ask_ok(source["ask"], "Bing"))

    def test_reopen_matches_the_setting_and_value(self):
        choices = [sa.choice_for(r) for r in self.rows]
        event = {"type": "settings", "section": "theme", "key": "dark_mode", "value": "0"}
        index, values, n = am.match_event(choices, event)
        self.assertEqual((choices[index]["label"], values, n), ("Theme", {}, "0"))
        self.assertEqual(am.kind_of_event(event), am.KIND_SETTINGS)

    def test_sentences(self):
        d = lambda e: sa.describe(dict(e, type="settings"), self.rows)
        self.assertEqual(d({"section": "theme", "key": "dark_mode", "value": "1"}), "Set Theme to Dark")
        self.assertEqual(d({"section": "wallpaper", "key": "source", "value": "Wallhaven"}),
                         "Set Wallpaper Source to Wallhaven")
        self.assertEqual(d({"section": "weather", "key": "enabled", "value": "0"}), "Turn Weather off")
        self.assertEqual(d({"section": "lifx", "key": "enabled", "value": True}), "Turn LIFX on")
        self.assertEqual(d({"section": "wallpaper", "key": "whsearch", "value": "night city"}),
                         'Set Wallhaven Search to "night city"')
        self.assertEqual(d({"section": "mqtt", "key": "port", "value": "1883"}), "Set mqtt.port to 1883")


if __name__ == "__main__":
    unittest.main()
