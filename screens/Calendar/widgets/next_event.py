"""Home widgets for the calendar: the next event, today's timeline, the panel.

Declared in ``screens/Calendar/manifest.json`` (``"widgets"``) and loaded by
``util/homewidgets.py``. They read the events cache the always-on calendar
service writes, so they never touch the network. The payloads come from the
Kivy-free ``calview`` (``next_chip``, ``panel``) and ``today_chip`` below, all
unit-tested; each provider module subclasses ``NextEventWidget`` and picks one.
"""

import os
from datetime import datetime, timedelta

from screens.Calendar import calstore
from screens.Calendar import calview as cv
from util.configuration import CONFIG
from util.homewidgets import HomeWidgetProvider, STATUS_NEEDS_SETUP, STATUS_OK

TODAY_MIN_HOURS = 4          # the timeline shows at least this far ahead


def today_chip(occs, now):
    """``timeline`` payload: the rest of today's timed events from now until the
    last of them (at least a few hours, never past midnight), each mark in its
    calendar's colour. Positions are minutes since midnight."""
    midnight = now.replace(hour=0, minute=0, second=0, microsecond=0)
    day_end = midnight + timedelta(days=1)
    todays = sorted((o for o in occs if not o["all_day"] and midnight <= o["start"] < day_end
                     and o["end"] > now), key=lambda o: o["start"])
    lo = (now - midnight).total_seconds() / 60.0
    last = max([(o["start"] - midnight).total_seconds() / 60.0 for o in todays] + [lo])
    hi = min(24 * 60.0, max(lo + TODAY_MIN_HOURS * 60, last + 30))
    marks, rows = [], []
    for o in todays:
        at = max(lo, (o["start"] - midnight).total_seconds() / 60.0)
        live = o["start"] <= now
        if at <= hi:
            marks.append({"at": round(at, 1), "label": "Now" if live else cv.clock(o["start"], meridiem=False),
                          "color": "#" + o["color"]})
        rows.append({"lead": {"text": cv.soon(o, now), "color": "#" + o["color"]},
                     "label": o["title"], "value": cv.span_text(o)})
    return {"key": "TODAY", "range": [lo, hi], "ticks": max(1, min(12, int((hi - lo) // 60))),
            "marks": marks, "rows": rows, "empty": "Nothing else today"}


def payload(kind, occs, now):
    if kind == "today":
        return today_chip(occs, now)
    if kind == "panel":
        return cv.panel(occs, now)
    return cv.next_chip(occs, now)


SAMPLES = {
    "next": {"key": "NEXT", "lead": {"text": "45m", "color": "#7FB5F0"},
             "rows": [{"label": "Soccer practice", "value": "in 45 min"},
                      {"lead": {"text": "3h", "color": "#F0A57F"}, "label": "Team sync", "value": "6:30 PM"},
                      {"lead": {"text": "Tmrw", "color": "#E9A5C9"}, "label": "Dentist", "value": "Tomorrow 9:00 AM"}],
             "tone": "accent"},
    "today": {"key": "TODAY", "range": [1050, 1290], "ticks": 4,
              "marks": [{"at": 1110, "label": "6:30", "color": "#7FB5F0"},
                        {"at": 1200, "label": "8:00", "color": "#F0A57F"},
                        {"at": 1260, "label": "9:00", "color": "#E9A5C9"}]},
    "panel": {"key": "UP NEXT", "hero": "45", "hero_unit": "min", "title": "Soccer practice",
              "subtitle": "5:30 to 6:30 PM, Riverside Park", "badge": {"text": "In 45 min", "tone": "good"},
              "rows": [{"lead": {"text": "3h", "color": "#F0A57F"}, "label": "Team sync", "value": "6:30 PM"},
                       {"lead": {"text": "Tmrw", "color": "#E9A5C9"}, "label": "Dentist", "value": "9:00 AM"},
                       {"lead": {"text": "Fri", "color": "#C9B6F2"}, "label": "Book club", "value": "7:00 PM"}]},
}


class NextEventWidget(HomeWidgetProvider):
    kind = "next"

    def __init__(self):
        self._occs = []
        self._mtime = None
        self._listening = False

    def status(self):
        enabled = CONFIG.get("calendar", "enabled", "1").strip().lower() in ("1", "true")
        if not enabled or not calstore.AVAILABLE or not calstore.load_calendars():
            return STATUS_NEEDS_SETUP
        return STATUS_OK

    def _occs_now(self, tz):
        """Occurrences from the cache, re-read only when the file changes."""
        try:
            mtime = os.path.getmtime(calstore.EVENTS_FILE)
        except OSError:
            self._occs, self._mtime = [], None
            return self._occs
        if mtime != self._mtime:
            self._occs = cv.occurrences(calstore.read_events_cache().get("events", []), tz)
            self._mtime = mtime
        return self._occs

    def snapshot(self):
        now = datetime.now().astimezone()
        return payload(self.kind, self._occs_now(now.tzinfo), now)

    def sample(self):
        return SAMPLES[self.kind]

    def on_visible(self):
        from screens.Calendar.services.calendar_service import CALENDAR_SERVICE
        if not self._listening:
            CALENDAR_SERVICE.add_listener(self.publish)
            self._listening = True
        self.publish()

    def on_hidden(self):
        from screens.Calendar.services.calendar_service import CALENDAR_SERVICE
        if self._listening:
            CALENDAR_SERVICE.remove_listener(self.publish)
            self._listening = False
