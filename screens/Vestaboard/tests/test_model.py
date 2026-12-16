"""Kivy-free tests for the Vestaboard model: venv/bin/python -m unittest screens.Vestaboard.tests.test_model"""

import unittest

from screens.Vestaboard import vbmodel as m


class TestCodes(unittest.TestCase):
    def test_letters_digits_punctuation(self):
        self.assertEqual(m.tokens("Hi 1 0!"), [8, 9, 0, 27, 0, 36, 37])
        self.assertEqual(m.tokens("a-b/c?"), [1, 44, 2, 59, 3, 60])
        self.assertEqual(m.tokens("café ~"), [3, 1, 6, 0, 44])   # unknown dropped, ~ -> -

    def test_colours_and_breaks(self):
        self.assertEqual(m.tokens("{red}{G}x|y"), [63, 66, 24, "\n", 25])
        self.assertEqual(m.tokens("{nope}A"), [1])
        self.assertEqual(m.color_code("purple"), 68)
        self.assertIsNone(m.color_code(True))

    def test_degree_and_heart_by_board(self):
        self.assertEqual(m.tokens("38°", cols=22), [29, 34, 62])
        self.assertEqual(m.tokens("38°", cols=15), [29, 34])           # Note: 62 is a heart
        self.assertEqual(m.tokens("♥", cols=15), [62])


class TestLayout(unittest.TestCase):
    def test_wraps_and_centres(self):
        grid, info = m.layout("Dinner is ready come down", 3, 15)
        self.assertEqual(m.lines(grid), ["DINNER IS READY", "COME DOWN"])
        self.assertTrue(info["fits"])
        self.assertEqual(len(grid), 3)
        self.assertTrue(all(len(r) == 15 for r in grid))
        # Two lines in three rows: the first row stays blank (top margin of 0) or centred.
        self.assertEqual(info["lines"], 2)

    def test_single_line_centred_vertically(self):
        grid, _ = m.layout("Hi", 3, 15)
        self.assertEqual(m.line_text(grid[1]), "HI")
        self.assertEqual(grid[1][6:9], [8, 9, 0])

    def test_left_align(self):
        grid, _ = m.layout("Hi", 3, 15, align="left")
        self.assertEqual(grid[1][:2], [8, 9])

    def test_too_long_is_cut_and_says_so(self):
        grid, info = m.layout("one two three four five six seven eight nine ten eleven", 3, 15)
        self.assertFalse(info["fits"])
        self.assertEqual(len(grid), 3)

    def test_long_word_is_split(self):
        grid, _ = m.layout("Supercalifragilistic", 3, 15)
        self.assertEqual(m.lines(grid), ["SUPERCALIFRAGIL", "ISTIC"])

    def test_explicit_break(self):
        grid, _ = m.layout("Happy|birthday", 3, 15)
        self.assertEqual(m.lines(grid), ["HAPPY", "BIRTHDAY"])

    def test_borders(self):
        grid, info = m.layout("Hi", 3, 15, border="edge", color="green")
        self.assertEqual([r[0] for r in grid], [66, 66, 66])
        self.assertEqual([r[14] for r in grid], [66, 66, 66])
        self.assertEqual(info["used"], 8)
        grid, _ = m.layout("Hi", 3, 15, border="rainbow")
        self.assertEqual([r[0] for r in grid], [63, 64, 65])
        # Text keeps clear of the edges.
        grid, _ = m.layout("ABCDEFGHIJKLMNO", 3, 15, border="edge")
        self.assertEqual(m.lines(grid), ["ABCDEFGHIJKLM", "NO"])

    def test_flagship(self):
        grid, info = m.layout("Hello", 6, 22)
        self.assertEqual((len(grid), len(grid[0])), (6, 22))
        self.assertEqual(info["total"], 132)


class TestGrids(unittest.TestCase):
    def test_clean_grid(self):
        self.assertIsNone(m.clean_grid("x"))
        self.assertIsNone(m.clean_grid([[1, 2], [3]]))
        self.assertEqual(m.clean_grid({"message": [[1, 99, True]]}), [[1, 0, 0]])
        self.assertEqual(m.clean_grid([[1]], 2, 3), [[1, 0, 0], [0, 0, 0]])
        self.assertEqual(m.size_of(m.clean_grid([[0] * 15] * 3)), (3, 15))

    def test_text_back_out(self):
        grid, _ = m.layout("{red} Hello {red}|world", 3, 15)
        self.assertEqual(m.lines(grid), ["HELLO", "WORLD"])
        self.assertEqual(m.summary(grid), "HELLO WORLD")
        self.assertEqual(m.summary([[63, 0]]), "Colour tiles")
        self.assertEqual(m.summary(m.blank()), "Blank")
        self.assertTrue(m.is_blank(m.blank()))
        self.assertTrue(m.same(grid, [list(r) for r in grid]))


class TestQuickAndWords(unittest.TestCase):
    def test_clean_quick(self):
        q = m.clean_quick([{"text": "Dinner's ready"}, {"text": " "}, {"id": "Q1", "text": "Hi",
                                                                         "border": "rainbow"}])
        self.assertEqual([x["id"] for x in q], ["q1", "q2"])
        self.assertEqual(q[0]["name"], "Dinner's ready")
        self.assertEqual(q[1]["border"], "rainbow")
        self.assertEqual(m.find_quick(q, "dinner's ready")["id"], "q1")
        self.assertEqual(m.new_quick_id(q), "q3")

    def test_spec(self):
        self.assertIsNone(m.clean_spec({"text": ""}))
        s = m.clean_spec({"text": "x", "align": "Centre", "border": "edge", "color": "R"})
        self.assertEqual((s["align"], s["border"], s["color"]), ("center", "edge", "red"))

    def test_describe(self):
        self.assertEqual(m.describe_message({"type": "vestaboard_message", "text": "Print done",
                                             "minutes": 15}),
                         'Show "Print done" on the Vestaboard for 15 min')
        self.assertEqual(m.describe_message({"type": "vestaboard_clear"}), "Clear the Vestaboard")
        self.assertIsNone(m.describe_message({"type": "toast"}))

    def test_minutes(self):
        self.assertIsNone(m.parse_minutes(""))
        self.assertEqual(m.parse_minutes("15"), 900)
        with self.assertRaises(ValueError):
            m.parse_minutes("-1")
        with self.assertRaises(ValueError):
            m.parse_minutes("soon")

    def test_payloads(self):
        grid, _ = m.layout("Dinner at 7", 3, 15)
        chip = m.chip_payload(grid, "pihome", 100, now=220)
        self.assertEqual(chip["value"], "Dinner At 7")
        self.assertEqual(chip["rows"][-1], {"label": "Sent from PiHome", "value": "2 min ago"})
        self.assertEqual(m.chip_payload(None, "", 0, configured=False)["value"], "Set up in Settings")
        q = m.clean_quick([{"text": "Dinner's ready"}])
        panel = m.panel_payload(grid, "elsewhere", 100, q, now=220)
        self.assertEqual(panel["badge"]["text"], "From the app")
        self.assertEqual(panel["actions"][0]["id"], "quick:q1")
        self.assertEqual(panel["actions"][-1]["id"], "clear")


class ActionsTest(unittest.TestCase):
    def test_choices_include_each_quick_message(self):
        from screens.Vestaboard import actions
        quick = [{"id": "q1", "name": "Dinner's ready", "text": "Dinner's ready|come down"}]
        got = actions.build_choices(quick)
        labels = [c["label"] for c in got]
        self.assertIn("Dinner's ready", labels)
        self.assertEqual(got[0]["ask"]["field"], "text")
        events = [c["event"]["type"] for c in got]
        self.assertIn("vestaboard_clear", events)
        quick_events = [c["event"] for c in got if c["event"]["type"] == "vestaboard_quick"]
        self.assertEqual(quick_events[0]["id"], "q1")

    def test_quick_names_use_the_first_line(self):
        self.assertEqual(m.quick_name("{red} Leave now {red}|bus in 6 min"), "Leave now")


if __name__ == "__main__":
    unittest.main()
