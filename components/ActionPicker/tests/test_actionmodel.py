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


class FollowUpTest(unittest.TestCase):
    DEF = {"type": "timer", "label": {"type": "string", "required": True},
           "duration": {"type": "integer", "required": True},
           "on_complete": {"type": "event", "required": False, "label": "When it ends"},
           "on_error": {"type": "event", "required": False},
           "alert": {"type": "boolean", "required": False, "label": "Ring too"},
           "quiet": {"type": "boolean", "required": False},
           "hidden_one": {"type": "event", "required": False, "hidden": True},
           "event": {"type": "event", "required": True}}

    def test_extras_from_a_definition(self):
        extras = m.extras_of(self.DEF)
        self.assertEqual([(e["field"], e["kind"], e["label"]) for e in extras],
                         [("on_complete", "event", "When it ends"),
                          ("on_error", "event", "If it fails"),
                          ("alert", "bool", "Ring too")])
        self.assertEqual(m.extras_of({"x": {"type": "event", "required": False}})[0]["label"], "X")
        self.assertEqual(m.extras_of(None), [])

    def test_compose_and_describe(self):
        item = m.timer_choices()[2]
        scene = {"type": "sfx", "name": "pop"}
        out = m.compose(item, {"on_complete": scene, "alert": True})
        self.assertEqual(out["event"]["on_complete"], scene)
        self.assertTrue(out["event"]["alert"])
        self.assertEqual(out["description"], "Start a 5 min timer; when it ends, play the pop sound")
        self.assertNotIn("alert", m.compose(item, {"alert": False})["event"])
        self.assertIs(m.compose(item, {}), item)

    def test_custom_value(self):
        choices = m.timer_choices()
        custom = choices[-1]
        self.assertEqual(custom["ask"]["field"], "duration")
        filled = m.apply_ask(custom, 25)
        self.assertEqual(filled["event"], {"type": "timer", "label": "25 min timer", "duration": 1500})
        self.assertEqual((filled["label"], filled["verb"]), ("25 min", "Custom"))
        self.assertEqual(filled["description"], "Start a 25 min timer")
        self.assertFalse(m.ask_ok(custom["ask"], 0))
        self.assertFalse(m.ask_ok(custom["ask"], 5000))
        self.assertEqual(m.apply_ask(custom, 1.5)["event"]["duration"], 90)

    def test_match_a_stored_event(self):
        choices = m.timer_choices()
        five = dict(choices[2]["event"], on_complete={"type": "sfx", "name": "pop"})
        self.assertEqual(m.match_event(choices, five),
                         (2, {"on_complete": {"type": "sfx", "name": "pop"}}, None))
        self.assertEqual(m.match_event(choices, choices[2]["event"]), (2, {}, None))
        custom = {"type": "timer", "label": "25 min timer", "duration": 1500, "alert": True}
        self.assertEqual(m.match_event(choices, custom), (len(choices) - 1, {"alert": True}, 25))
        self.assertEqual(m.match_event(choices, {"type": "timer", "duration": 0})[0], -1)
        self.assertEqual(m.match_event(choices, {"type": "sfx"})[0], -1)
        self.assertEqual(m.match_event(choices, None)[0], -1)

    def test_screen_choices_keep_ask(self):
        from util import screenactions
        screenactions.reset(loaded=True)

        class P:
            def choices(self):
                return [{"label": "Custom", "event": {"type": "x_set", "level": 0},
                         "ask": {"field": "level", "min": 0, "max": 100, "title": "Level"}},
                        {"label": "Bad ask", "event": {"type": "x_set"}, "ask": {"min": 1}}]
        screenactions.register("_x", "X", "bolt", "fun", ["x_set"], P())
        try:
            out = screenactions.choices("_x")
            self.assertEqual(out[0]["ask"]["field"], "level")
            self.assertNotIn("ask", out[1])
        finally:
            screenactions.reset()

class QuestionTest(unittest.TestCase):

    def test_question_choice(self):
        out = m.message_choices([("Print done", "Says what happened")])
        q = out[-1]
        self.assertEqual(q["label"], "Ask a question")
        self.assertEqual(q["ask"]["kind"], m.ASK_TEXT)
        filled = m.apply_ask(q, "  Turn the amp off?  ")
        self.assertEqual(filled["event"]["message"], "Turn the amp off?")
        self.assertEqual(filled["event"]["buttons"], 1)
        self.assertEqual(filled["label"], "Turn the amp off?")
        self.assertEqual(filled["description"], 'Ask "Turn the amp off?"')
        long = m.apply_ask(q, "Should I turn the amp off now that the record has ended")
        self.assertTrue(long["label"].endswith("..."))
        self.assertTrue(long["event"]["message"].endswith("ended"))

    def test_text_ask_limits(self):
        ask = m.question_choice()["ask"]
        self.assertTrue(m.ask_ok(ask, "Hi?"))
        self.assertFalse(m.ask_ok(ask, "   "))
        self.assertFalse(m.ask_ok(ask, "x" * 81))
        self.assertFalse(m.ask_ok(ask, 5))
        self.assertEqual(m.ask_hint(ask), "Up to 80 characters")
        self.assertEqual(m.ask_hint(m.TIMER_ASK and m.timer_choices()[-1]["ask"]), "From 1 to 1440")

    def test_answers_and_reopen(self):
        choices = m.message_choices([])
        stored = dict(m.apply_ask(choices[-1], "Amp off?")["event"],
                      on_yes={"type": "sfx", "name": "pop"})
        self.assertEqual(m.kind_of_event(stored), m.KIND_MESSAGE)
        index, values, n = m.match_event(choices, stored)
        self.assertEqual((index, n), (len(choices) - 1, "Amp off?"))
        self.assertEqual(values, {"on_yes": {"type": "sfx", "name": "pop"}})
        self.assertEqual(m.describe_action(stored), 'Ask "Amp off?"; if yes, play the pop sound')
        self.assertEqual(m.extras_of({"on_yes": {"type": "event", "required": False, "label": "If yes"},
                                      "on_no": {"type": "event", "required": False, "label": "If no"}})[1]["label"],
                         "If no")


class TimerNameTest(unittest.TestCase):
    def test_sentences(self):
        self.assertEqual(m.describe_action({"type": "timer", "label": "25 min timer", "duration": 1500}),
                         "Start a 25 min timer")
        self.assertEqual(m.describe_action({"type": "timer", "label": "Pasta", "duration": 600}),
                         'Start a 10 min timer called "Pasta"')
        self.assertEqual(m.describe_action({"type": "timer", "label": "", "duration": 90}),
                         "Start a 1.5 min timer")

    def test_named_choice_round_trip(self):
        choices = m.timer_choices()
        ten = next(i for i, c in enumerate(choices) if c["event"].get("duration") == 600)
        self.assertEqual(m.default_name(choices[ten]), "10 min timer")
        picked = m.compose(choices[ten], {"label": "Pasta"})
        self.assertEqual(picked["event"]["label"], "Pasta")
        index, values, n = m.match_event(choices, picked["event"])
        self.assertEqual((index, values, n), (ten, {"label": "Pasta"}, None))
        # An unnamed preset still matches exactly, with no name carried.
        self.assertEqual(m.match_event(choices, choices[ten]["event"])[:2], (ten, {}))

    def test_named_custom_length(self):
        choices = m.timer_choices()
        custom = next(i for i, c in enumerate(choices) if c.get("ask"))
        event = {"type": "timer", "label": "Tea", "duration": 240}
        index, values, n = m.match_event(choices, event)
        self.assertEqual((index, values, n), (custom, {"label": "Tea"}, 4))
        plain = {"type": "timer", "label": "4 min timer", "duration": 240}
        self.assertEqual(m.match_event(choices, plain), (custom, {}, 4))

    def test_name_ask_allows_blank(self):
        spec = m.name_ask(m.timer_choices()[0]["name"])
        self.assertTrue(m.ask_ok(spec, ""))
        self.assertFalse(m.ask_ok(spec, "x" * 41))


if __name__ == "__main__":
    unittest.main()
