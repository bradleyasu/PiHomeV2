"""venv/bin/python -m unittest components.ActionPicker.tests.test_actionmodel"""

import unittest

from components.ActionPicker import actionmodel as m


class DescribeTest(unittest.TestCase):

    def test_sentences(self):
        self.assertEqual(m.describe_action({"type": "toast", "message": "Hi"}), 'Show "Hi"')
        self.assertEqual(m.describe_action({"type": "sfx", "name": "long_notify"}),
                         "Play the long notify sound")
        self.assertEqual(m.describe_action({"type": "brightness", "level": 0}),
                         "Turn the screen off")
        self.assertEqual(m.describe_action({"type": "brightness", "level": "$1"}),
                         "Set brightness to the value")
        self.assertEqual(m.describe_action({"type": "homeassistant", "entity_id": "light.desk",
                                            "state": "toggle"}, {"light.desk": "Desk lamp"}),
                         "Toggle Desk lamp")
        self.assertEqual(m.describe_action({"type": "app", "app": "_timers"}), "Open Timers")
        self.assertEqual(m.describe_action(None), "Nothing")

    def test_unknown_falls_back(self):
        self.assertEqual(m.describe_action({"type": "notify", "title": "Hi"}), "notify: Hi")

    def test_multi_shell_favorite(self):
        two = {"type": "multi", "events": [{"type": "sfx", "name": "pop"},
                                            {"type": "toast", "message": "Hi"}]}
        self.assertEqual(m.describe_action(two), 'Play the pop sound, then show "Hi"')
        three = {"type": "multi", "events": [{"type": "sfx", "name": "pop"}] * 3}
        self.assertEqual(m.describe_action(three), "Run 3 actions")
        self.assertEqual(m.describe_action({"type": "shell", "command": "/home/pi/ir_blast.sh"}),
                         "Run ir_blast.sh")
        self.assertEqual(m.describe_action({"type": "favorite", "name": "Lamp"}),
                         "Run the Lamp favorite")

    def test_screen_choices_value_optional(self):
        self.assertEqual(len(m.screen_choices(False)), len(m.BRIGHTNESS_LEVELS))
        self.assertEqual(len(m.screen_choices()), len(m.BRIGHTNESS_LEVELS) + 1)

    def test_message_choices(self):
        out = m.message_choices([("Printer finished", "Says what happened")])
        self.assertEqual(out[0]["event"]["message"], "Printer finished")
        self.assertEqual(out[0]["verb"], "Says what happened")


class FakeProvider:
    def choices(self):
        return [
            {"label": "Vinyl", "verb": "Run scene", "glyph": "album",
             "event": {"type": "fake_scene", "scene": "vinyl"},
             "description": "Run the Vinyl scene"},
            {"label": "No event"},                              # dropped
            {"label": "Amp off", "event": {"type": "fake_set", "power": "off"}},
        ]

    def describe(self, event):
        if event.get("type") == "fake_scene":
            return "Run the %s scene" % event.get("scene")
        return None


class BrokenProvider:
    def choices(self):
        raise RuntimeError("no service")

    def describe(self, event):
        raise RuntimeError("no service")


class ScreenActionsTest(unittest.TestCase):

    def setUp(self):
        from util import screenactions
        self.sa = screenactions
        screenactions.reset(loaded=True)
        screenactions.register("_fake", "Fake", "speaker", "media",
                               ["fake_scene", "fake_set"], FakeProvider())
        screenactions.register("_broken", "Broken", "bolt", "nonsense",
                               ["broken_go"], BrokenProvider())

    def tearDown(self):
        self.sa.reset()

    def test_kinds_follow_the_builtins(self):
        kinds = m.all_kinds()
        self.assertEqual(kinds[:len(m.KINDS)], m.KINDS)
        self.assertIn(("_fake", "Fake", "speaker", "media"), kinds)
        self.assertEqual(m.kind_label("_fake"), "Fake")
        self.assertEqual(m.kind_hue("_fake"), "media")
        self.assertEqual(m.kind_hue("_broken"), "system")    # unknown category
        self.assertEqual(m.kind_glyph("_fake"), "speaker")

    def test_choices_are_cleaned(self):
        out = self.sa.choices("_fake")
        self.assertEqual([c["label"] for c in out], ["Vinyl", "Amp off"])
        self.assertEqual(out[1]["glyph"], "speaker")           # the kind's glyph
        self.assertEqual(out[1]["description"], "Amp off")
        self.assertEqual(self.sa.choices("_broken"), [])
        self.assertEqual(self.sa.choices("_nope"), [])

    def test_events_map_back(self):
        self.assertEqual(m.kind_of_event({"type": "fake_set"}), "_fake")
        self.assertEqual(m.kind_of_event({"type": "sfx"}), m.KIND_SOUND)
        self.assertEqual(m.kind_of_event({"type": "other"}), m.KIND_HA)
        self.assertEqual(m.describe_action({"type": "fake_scene", "scene": "vinyl"}),
                         "Run the vinyl scene")
        # No sentence from the provider (or it fails): the generic text.
        self.assertEqual(m.describe_action({"type": "fake_set", "power": "off"}), "fake_set")
        self.assertEqual(m.describe_action({"type": "broken_go"}), "broken_go")

    def test_manifest_declaration(self):
        import json, os, tempfile
        root = tempfile.mkdtemp()
        for name, manifest in (
            ("Good", {"id": "_good", "label": "Good", "glyph": "speaker", "category": "media",
                      "actions": {"provider": "acts", "types": ["good_go"]}}),
            ("Off", {"id": "_off", "disabled": True, "actions": {"provider": "acts"}}),
            ("Bad", {"id": "_bad", "actions": "acts"}),
            ("None", {"id": "_none"}),
        ):
            os.makedirs(os.path.join(root, name))
            with open(os.path.join(root, name, "manifest.json"), "w") as f:
                json.dump(manifest, f)
        self.sa.reset()
        self.sa.load(os.path.join(root, "*", "manifest.json"))
        self.assertEqual(self.sa.kinds(), [("_good", "Good", "speaker", "media")])
        self.assertEqual(self.sa.kind_for_event({"type": "good_go"}), "_good")
        self.assertEqual(self.sa.choices("_good"), [])          # module doesn't import


if __name__ == "__main__":
    unittest.main()
