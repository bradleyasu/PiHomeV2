"""The Schedule trigger's rules: when each one is due, and how it reads.

A rule: ``at`` ("time" | "sunrise" | "sunset"), ``time`` ("22:00", "7:30 am"),
``offset`` (minutes, for sunrise/sunset; negative = before) and ``days``
("daily", "weekdays", "weekends" or "mon".."sun"). Kivy-free; tests in
screens/Automations/tests/test_schedulemodel.py.
"""

import re
from datetime import datetime, timedelta

from util.suntimes import sun_time

DAY_NAMES = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
DAYS = {"daily": "Every day", "weekdays": "Weekdays", "weekends": "Weekends",
        "mon": "Mondays", "tue": "Tuesdays", "wed": "Wednesdays", "thu": "Thursdays",
        "fri": "Fridays", "sat": "Saturdays", "sun": "Sundays"}
AT = {"time": "A set time", "sunrise": "Sunrise", "sunset": "Sunset"}
OFFSETS = {"-60": "1 hour before", "-30": "30 min before", "-15": "15 min before", "0": "Right at it",
           "15": "15 min after", "30": "30 min after", "60": "1 hour after"}

# A rule fires if PiHome is up within this long after it was due (a restart or
# a slow tick shouldn't skip it; a long outage shouldn't replay it hours late).
GRACE = timedelta(minutes=5)


def parse_time(text):
    """'22:00', '7:30', '7:30 pm', '7pm', '0730' -> (hour, minute), or None."""
    s = str(text or "").strip().lower().replace(".", "")
    m = re.fullmatch(r"(\d{1,2})(?::?(\d{2}))?\s*(am|pm|a|p)?", s)
    if not m:
        return None
    hour, minute, half = int(m.group(1)), int(m.group(2) or 0), m.group(3)
    if half:
        if not 1 <= hour <= 12:
            return None
        hour = hour % 12 + (12 if half.startswith("p") else 0)
    if not (0 <= hour <= 23 and 0 <= minute <= 59):
        return None
    return hour, minute


def clock_text(hour, minute):
    suffix = "AM" if hour < 12 else "PM"
    return "%d:%02d %s" % (hour % 12 or 12, minute, suffix)


def runs_on(days, day):
    """Whether a rule with *days* runs on date *day*."""
    wd = day.weekday()
    days = str(days or "daily").lower()
    if days == "daily":
        return True
    if days == "weekdays":
        return wd < 5
    if days == "weekends":
        return wd >= 5
    return days in DAY_NAMES and DAY_NAMES.index(days) == wd


def due_on(rule, day, lat=None, lon=None):
    """When *rule* is due on date *day*, as an aware local datetime, or None."""
    if not runs_on(rule.get("days"), day):
        return None
    at = str(rule.get("at") or "time")
    if at == "time":
        hm = parse_time(rule.get("time"))
        if hm is None:
            return None
        return datetime(day.year, day.month, day.day, hm[0], hm[1]).astimezone()
    if at in ("sunrise", "sunset"):
        sun = sun_time(day, lat, lon, rising=(at == "sunrise"))
        if sun is None:
            return None
        try:
            offset = int(float(rule.get("offset") or 0))
        except (TypeError, ValueError):
            offset = 0
        return (sun + timedelta(minutes=offset)).replace(second=0, microsecond=0)
    return None


def is_due(rule, now, lat=None, lon=None):
    """The due time *rule* should fire for at *now*, or None.

    Due when ``due <= now < due + GRACE`` and it hasn't fired since ``due``.
    Checks yesterday too, for a sunset-plus-offset that crosses midnight.
    """
    last = rule.get("last_fired") or 0
    for back in (0, 1):
        due = due_on(rule, (now - timedelta(days=back)).date(), lat, lon)
        if due is not None and due <= now < due + GRACE and last < due.timestamp():
            return due
    return None


def next_due(rule, now, lat=None, lon=None, horizon=8):
    """The next time *rule* will run after *now*, or None."""
    for ahead in range(horizon):
        due = due_on(rule, (now + timedelta(days=ahead)).date(), lat, lon)
        if due is not None and due > now:
            return due
    return None


def _offset_text(offset, what):
    try:
        mins = int(float(offset or 0))
    except (TypeError, ValueError):
        mins = 0
    if mins == 0:
        return "at " + what
    amount = ("%d hour" % (abs(mins) // 60) + ("s" if abs(mins) >= 120 else "")) \
        if abs(mins) % 60 == 0 else "%d min" % abs(mins)
    return "%s %s %s" % (amount, "before" if mins < 0 else "after", what)


ON_DAYS = {"daily": "", "weekdays": " on a weekday", "weekends": " at the weekend",
           "mon": " on a Monday", "tue": " on a Tuesday", "wed": " on a Wednesday", "thu": " on a Thursday",
           "fri": " on a Friday", "sat": " on a Saturday", "sun": " on a Sunday"}


def describe(rule):
    """"It's 10:00 PM on a weekday", "It's 30 min before sunset" (reads after "When")."""
    days = ON_DAYS.get(str(rule.get("days") or "daily"), "")
    at = str(rule.get("at") or "time")
    if at == "time":
        hm = parse_time(rule.get("time"))
        return "It's %s%s" % (clock_text(*hm) if hm else "?", days)
    what = _offset_text(rule.get("offset"), at)
    if what.startswith("at "):
        what = what[3:]
    return "It's %s%s" % (what, days)


def validate(rule):
    """Error text, or None; normalises the rule in place."""
    at = str(rule.get("at") or "time").lower()
    if at not in AT:
        return "'at' must be time, sunrise or sunset"
    rule["at"] = at
    days = str(rule.get("days") or "daily").lower()
    if days not in DAYS:
        return "'days' must be daily, weekdays, weekends or mon..sun"
    rule["days"] = days
    if at == "time":
        hm = parse_time(rule.get("time"))
        if hm is None:
            return "'time' must be a time of day, like 22:00 or 7:30 am"
        rule["time"] = "%02d:%02d" % hm
    else:
        try:
            rule["offset"] = int(float(rule.get("offset") or 0))
        except (TypeError, ValueError):
            return "'offset' must be a number of minutes"
    return None
