import unittest

from components.Msgbox import alertmodel as am


class AlertModelTest(unittest.TestCase):
    def test_news_drops_in_and_questions_rise(self):
        self.assertEqual(am.style_for(am.INFO, am.OK), am.BANNER)
        self.assertEqual(am.style_for(am.SUCCESS, am.OK), am.BANNER)
        self.assertEqual(am.style_for(am.ERROR, am.OK), am.SHEET)
        self.assertEqual(am.style_for(am.WARNING, am.OK), am.SHEET)
        self.assertEqual(am.style_for(am.INFO, am.YES_NO), am.SHEET)

    def test_levels_and_buttons_by_name_or_number(self):
        self.assertEqual(am.level_of("warning"), am.WARNING)
        self.assertEqual(am.level_of("0"), am.ERROR)
        self.assertEqual(am.level_of(9), am.INFO)
        self.assertEqual(am.level_of(None), am.INFO)
        self.assertEqual(am.buttons_of("1"), am.YES_NO)
        self.assertEqual(am.buttons_of("yes_no"), am.YES_NO)
        self.assertEqual(am.buttons_of(None), am.OK)

    def test_own_button_words(self):
        self.assertEqual(am.button_labels(am.YES_NO, "Turn it off", "Leave it on"),
                         [("no", "Leave it on"), ("yes", "Turn it off")])
        self.assertEqual(am.button_labels(am.YES_NO), [("no", "No"), ("yes", "Yes")])
        self.assertEqual(am.button_labels(am.OK, "Got it"), [("ok", "Got it")])
        self.assertEqual(am.button_labels(am.OK, "  "), [("ok", "OK")])

    def test_countdown_says_what_happens(self):
        self.assertEqual(am.countdown_text(12, am.OK), "Closes in 0:12")
        labels = am.button_labels(am.YES_NO, None, "Leave it on")
        self.assertEqual(am.countdown_text(72.4, am.YES_NO, "no", labels),
                         "Closes in 1:12, then Leave it on")
        self.assertEqual(am.countdown_text(3900, am.YES_NO, ""), "Closes in 1 hr 5 min")

    def test_timeout_answer_only_for_questions(self):
        self.assertEqual(am.normalize("t", "m", buttons=am.OK, timeout_answer="yes")["answer"], "")
        self.assertEqual(am.normalize("t", "m", buttons=1, timeout_answer="NO")["answer"], "no")
        self.assertEqual(am.normalize("t", "m", buttons=1, timeout_answer="maybe")["answer"], "")

    def test_text_is_ascii_and_clipped(self):
        n = am.normalize("Print — done", "x" * 500, source="Bambu Lab")
        self.assertEqual(n["title"], "Print - done")
        self.assertEqual(len(n["message"]), am.MAX_MESSAGE)
        self.assertTrue(n["message"].endswith("..."))
        self.assertEqual(n["kicker"], "BAMBU LAB")

    def test_bad_timeout_is_none(self):
        self.assertEqual(am.normalize("t", "m", timeout="soon")["timeout"], 0)

    def test_focus_stays_in_range(self):
        self.assertEqual(am.move_focus(0, 1, 2), 1)
        self.assertEqual(am.move_focus(1, 1, 2), 1)
        self.assertEqual(am.move_focus(0, -1, 2), 0)
        self.assertEqual(am.more_text(0), "")
        self.assertEqual(am.more_text(2), "+2 more")


if __name__ == "__main__":
    unittest.main()
