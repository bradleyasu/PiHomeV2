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


if __name__ == "__main__":
    unittest.main()
