"""Home widget: the next calendar event, as a context-strip chip.

Declared in ``screens/Calendar/manifest.json`` (``"widgets"``) and loaded by
``util/homewidgets.py``. Reads the events cache the always-on calendar service
writes, so it never touches the network itself.
"""

import os
from datetime import datetime, timedelta

from screens.Calendar import calstore
from util.configuration import CONFIG
from util.homewidgets import HomeWidgetProvider, STATUS_NEEDS_SETUP, STATUS_OK

LOOKAHEAD_DAYS = 7
EMPTY_TEXT = "No events this week"


def _parse(value, tz):
    dt = calstore.parse_iso(value or "")
    if dt is None:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=tz)
    return dt


def _clock(dt):
    return dt.strftime("%I:%M %p").lstrip("0")


def next_event(events, now):
    """Return ``(key, text)`` for the chip, or ``(None, None)`` when nothing is due.

    Picks the first timed event that hasn't ended within the look-ahead window,
    falling back to the first all-day event. Pure, so it is unit-tested.
    """
    tz = now.tzinfo
    horizon = now + timedelta(days=LOOKAHEAD_DAYS)
    timed, all_day = [], []
    for ev in events:
        start = _parse(ev.get("start"), tz)
        end = _parse(ev.get("end"), tz) or start
        if start is None or start > horizon:
            continue
        if ev.get("all_day"):
            # An all-day DTEND is exclusive (the next day at 00:00).
            if end <= start:
                end = start + timedelta(days=1)
            if end > now:
                all_day.append((start, ev))
        elif end > now:
            timed.append((start, end, ev))

    if timed:
        start, _end, ev = min(timed, key=lambda t: t[0])
        title = (ev.get("title") or "Event").strip()
        if start <= now:
            return "NOW", title
        return "NEXT", f"{_day_prefix(start, now)}{_clock(start)} {title}"
    if all_day:
        start, ev = min(all_day, key=lambda t: t[0])
        title = (ev.get("title") or "Event").strip()
        day = "Today" if start.date() <= now.date() else _day_prefix(start, now).strip()
        return "NEXT", f"{day}: {title}"
    return None, None


def _day_prefix(start, now):
    days = (start.date() - now.date()).days
    if days <= 0:
        return ""
    if days == 1:
        return "Tomorrow "
    return start.strftime("%a ")


TODAY_MIN_HOURS = 4          # the timeline shows at least this far ahead


def _short(dt):
    return dt.strftime("%I:%M").lstrip("0")


def today_chip(events, now):
    """Map cached events to a ``timeline`` payload: the rest of today's timed
    events, from now until the last of them (at least a few hours, never past
    midnight). Positions are minutes since midnight. Pure, unit-tested."""
    tz = now.tzinfo
    midnight = now.replace(hour=0, minute=0, second=0, microsecond=0)
    day_end = midnight + timedelta(days=1)
    todays = []
    for ev in events:
        if ev.get("all_day"):
            continue
        start = _parse(ev.get("start"), tz)
        end = _parse(ev.get("end"), tz) or start
        if start is None or start >= day_end or end <= now or start < midnight:
            continue
        todays.append((start, ev))
    todays.sort(key=lambda t: t[0])
    lo = (now - midnight).total_seconds() / 60.0
    last = max([(s - midnight).total_seconds() / 60.0 for s, _ in todays] + [lo])
    hi = min(24 * 60.0, max(lo + TODAY_MIN_HOURS * 60, last + 30))
    marks, rows = [], []
    for start, ev in todays:
        at = max(lo, (start - midnight).total_seconds() / 60.0)
        if at <= hi:
            marks.append({"at": round(at, 1), "label": "Now" if start <= now else _short(start),
                          "tone": "good" if start <= now else "accent"})
        rows.append({"label": (ev.get("title") or "Event").strip(), "value": _clock(start)})
    return {"key": "TODAY", "range": [lo, hi], "ticks": max(1, min(12, int((hi - lo) // 60))),
            "marks": marks, "rows": rows, "empty": "Nothing else today"}


class NextEventWidget(HomeWidgetProvider):
    def __init__(self):
        self._events = []
        self._mtime = None
        self._listening = False

    def status(self):
        enabled = CONFIG.get("calendar", "enabled", "1").strip().lower() in ("1", "true")
        if not enabled or not calstore.AVAILABLE or not calstore.load_calendars():
            return STATUS_NEEDS_SETUP
        return STATUS_OK

    def _events_now(self):
        """Cached events, reloaded only when the cache file changes."""
        try:
            mtime = os.path.getmtime(calstore.EVENTS_FILE)
        except OSError:
            self._events, self._mtime = [], None
            return self._events
        if mtime != self._mtime:
            self._events = calstore.read_events_cache().get("events", [])
            self._mtime = mtime
        return self._events

    def snapshot(self):
        if self.today:
            return today_chip(self._events_now(), datetime.now().astimezone())
        key, text = next_event(self._events_now(), datetime.now().astimezone())
        if key is None:
            return {"key": "NEXT", "rows": [], "empty": EMPTY_TEXT}
        return {"key": key, "rows": [text], "tone": "accent"}

    today = False

    def sample(self):
        if self.today:
            return {"key": "TODAY", "range": [1050, 1290], "ticks": 4,
                    "marks": [{"at": 1110, "label": "6:30"}, {"at": 1200, "label": "8:00"},
                              {"at": 1260, "label": "9:00"}]}
        return {"key": "NEXT", "rows": ["9:00 AM Standup"]}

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
