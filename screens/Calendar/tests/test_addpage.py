"""Headless tests for adding a calendar from a phone.

Run:  venv/bin/python -m unittest screens.Calendar.tests.test_addpage
"""

import unittest

from screens.Calendar import addpage as ap

ICS = "BEGIN:VCALENDAR\nVERSION:2.0\nEND:VCALENDAR\n"


def ok(url):
    return ICS


def boom(url):
    raise IOError("no")


class TestAddPage(unittest.TestCase):
    def test_token_required(self):
        html, added = ap.handle({"k": ["wrong"]}, "tok", ok, "POST")
        self.assertIsNone(added)
        self.assertIn("expired", html)
        html, added = ap.handle({}, None, ok)
        self.assertIn("expired", html)

    def test_get_shows_form_and_never_adds(self):
        html, added = ap.handle({"k": ["tok"], "url": ["https://x.example/a.ics"]}, "tok", ok, "GET")
        self.assertIsNone(added)
        self.assertIn('method="post"', html)
        self.assertIn("/calendar/add?k=tok", html)

    def test_post_adds(self):
        html, added = ap.handle({"k": ["tok"], "name": ["Family"], "url": ["webcal://x.example/a.ics"]},
                                "tok", ok, "POST")
        self.assertEqual(added, ("Family", "https://x.example/a.ics"))
        self.assertIn("Added Family", html)

    def test_post_errors(self):
        for url, fetch, words in [("ftp://x", ok, "doesn't look like"), ("https://x.example/a", boom, "couldn't open"),
                                  ("https://x.example/a", lambda u: "<html>", "didn't return")]:
            html, added = ap.handle({"k": ["tok"], "url": [url]}, "tok", fetch, "POST")
            self.assertIsNone(added)
            self.assertIn(words, html.replace("&#x27;", "'"))

    def test_escaping(self):
        html, _ = ap.handle({"k": ["tok"], "name": ["<b>x</b>"], "url": ["nope"]}, "tok", ok, "POST")
        self.assertNotIn("<b>x</b>", html)
        self.assertEqual(ap.normalize_url(" https://a.example/x.ics "), "https://a.example/x.ics")
        self.assertIsNone(ap.normalize_url("https://a b"))


if __name__ == "__main__":
    unittest.main()
