"""Clock times typed by people: parse "7:30 pm" and show 7:30 PM. Kivy-free.
Used by the Schedule and PRT automations; tests in util/test_clocktime.py."""

import re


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


def minutes(text):
    """Minutes after midnight for a typed time, or None."""
    hm = parse_time(text)
    return None if hm is None else hm[0] * 60 + hm[1]
