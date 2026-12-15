"""Headless tests for the Calendar view model.

Run:  venv/bin/python -m unittest screens.Calendar.tests.test_view
"""

import unittest
from datetime import date, datetime, timedelta, timezone

from screens.Calendar import calview as cv

TZ = timezone(timedelta(hours=-5))
NOW = datetime(2026, 12, 14, 13, 45, tzinfo=TZ)          # Monday 1:45 PM


def ev(title, start, end=None, cal="Family", color="7FB5F0", all_day=False, loc="", uid=None, desc=""):
    return {"uid": uid or title, "title": title, "start": start, "end": end or start, "all_day": all_day,
            "calendar_name": cal, "color": color, "location": loc, "description": desc}


def at(day, hh, mm=0):
    return datetime(2026, 12, day, hh, mm, tzinfo=TZ).isoformat()


EVENTS = [
    ev("Standup", at(14, 8, 30), at(14, 9), cal="Work", color="F0A57F"),
    ev("Dentist, Dr. Lee", at(14, 14, 30), at(14, 15, 15), loc="Shadyside Dental, 5500 Walnut St"),
    ev("Piano lesson", at(14, 16), at(14, 17), cal="Kids", color="E9A5C9"),
    ev("Trash night", "2026-12-14", "2026-12-15", all_day=True),
    ev("Design review", at(15, 9), at(15, 10), cal="Work", color="F0A57F"),
    ev("Grandma visiting", "2026-12-16", "2026-12-19", all_day=True),
    ev("Christmas", "2026-12-25", "2026-12-26", cal="Holidays", color="C9B6F2", all_day=True, uid="a"),
    ev("Christmas", "2026-12-25", "2026-12-26", cal="US Holidays", color="4C8BF5", all_day=True, uid="b"),
]
OCCS = cv.occurrences(EVENTS, TZ)


def find(title):
    return next(o for o in OCCS if o["title"] == title)


class TestOccurrences(unittest.TestCase):
    def test_duplicates_merge(self):
        xmas = [o for o in OCCS if o["title"] == "Christmas"]
        self.assertEqual(len(xmas), 1)
        self.assertEqual(xmas[0]["calendars"], ["Holidays", "US Holidays"])
        self.assertEqual(xmas[0]["colors"], ["C9B6F2", "4C8BF5"])
        self.assertEqual(cv.calendars_text(xmas[0]), "Holidays and US Holidays")

    def test_sorted_and_all_day_dates(self):
        self.assertEqual([o["title"] for o in OCCS][:3], ["Trash night", "Standup", "Dentist, Dr. Lee"])
        g = find("Grandma visiting")
        self.assertEqual((g["start"].date(), g["end"].date()), (date(2026, 12, 16), date(2026, 12, 19)))

    def test_bad_rows(self):
        self.assertEqual(cv.occurrences([None, {"title": "x"}, ev("ok", "nope")], TZ), [])
        o = cv.occurrences([ev("x", at(14, 9), color="zz")], TZ)[0]
        self.assertEqual(o["color"], cv.DEFAULT_COLOR)


class TestWords(unittest.TestCase):
    def test_spans(self):
        self.assertEqual(cv.span_text(find("Dentist, Dr. Lee")), "2:30 to 3:15 PM")
        o = cv.occurrences([ev("x", at(14, 11, 30), at(14, 12, 15))], TZ)[0]
        self.assertEqual(cv.span_text(o), "11:30 AM to 12:15 PM")
        self.assertEqual(cv.span_text(find("Trash night")), "All day")
        self.assertEqual(cv.span_text(find("Grandma visiting")), "All day, to Fri")

    def test_until_and_soon(self):
        d = find("Dentist, Dr. Lee")
        self.assertEqual((cv.until_text(d, NOW), cv.soon(d, NOW)), ("in 45 min", "45m"))
        p = find("Piano lesson")
        self.assertEqual((cv.until_text(p, NOW), cv.soon(p, NOW)), ("in 2 hr", "2h"))
        live = NOW.replace(hour=14, minute=40)
        self.assertEqual((cv.until_text(d, live), cv.soon(d, live)), ("now, until 3:15", "Now"))
        r = find("Design review")
        self.assertEqual((cv.until_text(r, NOW), cv.soon(r, NOW)), ("tomorrow", "Tmrw"))
        self.assertEqual(cv.soon(find("Grandma visiting"), NOW), "Wed")
        self.assertEqual(cv.soon(find("Trash night"), NOW), "All")
        for o in OCCS:
            self.assertLessEqual(len(cv.soon(o, NOW)), 4)

    def test_when_text(self):
        self.assertEqual(cv.when_text(find("Dentist, Dr. Lee"), NOW), "Today, 2:30 to 3:15 PM  -  in 45 min")
        self.assertEqual(cv.when_text(find("Standup"), NOW), "Today, 8:30 to 9:00 AM  -  finished")
        self.assertEqual(cv.when_text(find("Grandma visiting"), NOW), "Wed, all day, to Fri  -  Wed")


class TestAgenda(unittest.TestCase):
    def test_agenda(self):
        ag = cv.agenda(OCCS, NOW)
        self.assertEqual(ag["next"]["title"], "Dentist, Dr. Lee")
        self.assertEqual([o["title"] for o in ag["later"]], ["Piano lesson"])
        self.assertEqual(ag["done"], ["Standup"])
        self.assertEqual([o["title"] for o in ag["all_day"]], ["Trash night"])
        self.assertEqual([(d["name"], d["date_text"]) for d in ag["days"]][:2],
                         [("TOMORROW", "Tue 15"), ("WEDNESDAY", "Dec 16")])
        self.assertEqual(cv.later_line(ag), "Done: Standup  -  All day: Trash night")
        self.assertEqual(cv.hero_text(ag["next"], NOW), ("NEXT UP", "45", "min"))

    def test_next_moves_to_tomorrow(self):
        evening = NOW.replace(hour=20)
        ag = cv.agenda(OCCS, evening)
        self.assertEqual(ag["next"]["title"], "Design review")
        self.assertEqual(cv.hero_text(ag["next"], evening), ("NEXT UP", "Tmrw", "9:00 AM"))
        self.assertNotIn("Design review", [o["title"] for d in ag["days"] for o in d["rows"]])

    def test_empty(self):
        ag = cv.agenda([], NOW)
        self.assertIsNone(ag["next"])
        self.assertEqual(cv.hero_text(None, NOW)[0], "NOTHING COMING UP")


class TestWeekMonth(unittest.TestCase):
    def test_week(self):
        start = cv.week_start(NOW.date())
        self.assertEqual(start, date(2026, 12, 13))
        self.assertEqual(cv.week_label(start), "Dec 13 to 19")
        self.assertEqual(cv.week_label(date(2026, 12, 27)), "Dec 27 to Jan 2")
        cols, bars = cv.week(OCCS, start, NOW)
        mon = cols[1]
        self.assertTrue(mon["today"])
        self.assertEqual([o["title"] for o in mon["events"]], ["Standup", "Dentist, Dr. Lee", "Piano lesson"])
        self.assertEqual(mon["now_at"], 1)
        self.assertTrue(cols[0]["past"])
        g = next(b for b in bars if b["occ"]["title"] == "Grandma visiting")
        self.assertEqual((g["col"], g["span"]), (3, 3))
        rows, hidden = cv.bar_rows(bars)
        self.assertEqual(len(rows), 1)
        self.assertEqual(hidden, {})

    def test_bar_overflow(self):
        bars = [{"occ": None, "col": 1, "span": 2}, {"occ": None, "col": 1, "span": 1},
                {"occ": None, "col": 1, "span": 1}]
        rows, hidden = cv.bar_rows(bars, lanes=2)
        self.assertEqual(sum(len(r) for r in rows), 2)
        self.assertEqual(hidden, {1: 1})

    def test_month(self):
        cells = cv.month(OCCS, date(2026, 12, 1), NOW.date(), date(2026, 12, 16))
        self.assertEqual(len(cells), 35)
        self.assertEqual(cells[0]["date"], date(2026, 11, 29))
        c14 = next(c for c in cells if c["date"] == date(2026, 12, 14))
        self.assertEqual((c14["today"], c14["count"], c14["more"]), (True, 4, 1))
        c17 = next(c for c in cells if c["date"] == date(2026, 12, 17))
        self.assertTrue(c17["multi"])
        self.assertTrue(next(c for c in cells if c["date"] == date(2026, 12, 16))["selected"])
        self.assertEqual(len(cv.month([], date(2026, 8, 1), NOW.date(), None)), 42)
        self.assertEqual(cv.shift_month(date(2026, 12, 1), 1), date(2027, 1, 1))
        self.assertEqual(cv.day_kicker(date(2026, 12, 16), NOW.date()), "IN 2 DAYS")
        self.assertEqual(cv.day_title(date(2026, 12, 16)), "Wednesday, Dec 16")
        all_day, timed = cv.day_list(OCCS, date(2026, 12, 17))
        self.assertEqual(([o["title"] for o in all_day], timed), (["Grandma visiting"], []))


class TestReminders(unittest.TestCase):
    def test_leads_and_overrides(self):
        d = find("Dentist, Dr. Lee")
        self.assertEqual(cv.leads_for(d, [15, 5], None), [15, 5])
        self.assertEqual(cv.leads_for(d, [15, 5], {d["key"]: 30}), [30])
        self.assertEqual(cv.leads_for(d, [15, 5], {d["key"]: 0}), [])
        self.assertEqual(cv.leads_for(find("Trash night"), [15], None), [])
        self.assertEqual(cv.remind_index(d, {d["key"]: 30}), 4)
        self.assertEqual(cv.remind_index(d, {d["key"]: 0}), 1)
        self.assertEqual(cv.remind_index(d, {}), 0)
        self.assertEqual(cv.usual_text([15, 5]), "Usual is 15 and 5 minutes before. A choice here is for this event only.")
        self.assertTrue(cv.usual_text([]).startswith("Usual is no reminder"))

    def test_lines(self):
        d = find("Dentist, Dr. Lee")
        self.assertEqual(cv.reminder_line(d, NOW, [15, 5]), "Next reminder at 2:15 PM")
        self.assertEqual(cv.reminder_line(d, NOW, [15], {d["key"]: 0}), "No reminder for this one")
        self.assertEqual(cv.reminder_line(find("Design review"), NOW, [15]),
                         "Next reminder tomorrow at 8:45 AM")
        self.assertEqual(cv.reminder_line(find("Standup"), NOW, [15]), "Already started")

    def test_card(self):
        card = cv.reminder_card(EVENTS[1], 15, NOW.replace(hour=14, minute=20))
        self.assertEqual(card["minutes"], 10)
        self.assertEqual(card["title"], "Dentist, Dr. Lee")
        self.assertEqual(card["line"], "2:30 to 3:15 PM  -  Shadyside Dental")
        self.assertEqual(card["kicker"], "COMING UP  -  FAMILY")
        self.assertAlmostEqual(card["frac"], 10 / 15.0)


class TestHome(unittest.TestCase):
    def test_next_chip(self):
        c = cv.next_chip(OCCS, NOW)
        self.assertEqual(c["key"], "NEXT")
        self.assertEqual(c["lead"], {"text": "45m", "color": "#7FB5F0"})
        self.assertEqual(c["rows"][0], {"label": "Dentist, Dr. Lee", "value": "in 45 min"})
        self.assertEqual(c["rows"][1]["label"], "Piano lesson")
        self.assertEqual(c["rows"][1]["value"], "4:00 PM")
        self.assertIn({"text": "Tmrw", "color": "#F0A57F"}, [r.get("lead") for r in c["rows"]])
        self.assertEqual(cv.next_chip([], NOW)["empty"], "Nothing this week")

    def test_panel(self):
        p = cv.panel(OCCS, NOW)
        self.assertEqual((p["hero"], p["hero_unit"], p["title"]), ("45", "min", "Dentist, Dr. Lee"))
        self.assertEqual(p["subtitle"], "2:30 to 3:15 PM, Shadyside Dental")
        self.assertEqual(p["badge"], {"text": "In 45 min", "tone": "good"})
        self.assertEqual([r["label"] for r in p["rows"]], ["Piano lesson", "Trash night", "Design review"])
        self.assertNotIn("sub", p["rows"][2])
        late = cv.panel(OCCS, NOW.replace(hour=20))
        self.assertEqual((late["hero"], late["title"]), ("Tmrw", "Design review"))
        self.assertEqual(late["subtitle"], "Tomorrow, 9:00 to 10:00 AM")
        self.assertTrue(cv.panel([], NOW)["hide"])


if __name__ == "__main__":
    unittest.main()
