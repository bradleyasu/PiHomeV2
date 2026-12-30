"""When an automation may run: on which days, and between which times.

Any RuleStore rule (util/rulestore.py) may carry these optional fields:

  ``days``   "" (every day, the default), "weekdays" or "weekends"
  ``hours``  "" (any time, the default) or "between"
  ``start``, ``end``  with "between": typed times ("7:00 am", "17:30"), stored
             as "HH:MM". The window holds from ``start`` up to, not including,
             ``end``, and may cross midnight (22:00 to 01:00).

With both set, the day is the day the window *starts*: "weekdays, 22:00 to
01:00" covers Friday night into 12:59 AM Saturday, not Sunday night.
A rule without them always may run. Kivy-free; tests in util/test_rulewindow.py.
"""

from util.clocktime import clock_text, minutes as clock_minutes

KEYS = ("days", "hours", "start", "end")
DAYS = {"": "Every day", "weekdays": "Weekdays", "weekends": "Weekends"}
HOURS = {"": "Any time", "between": "Between times"}
_ON_DAYS = {"weekdays": "on weekdays", "weekends": "at weekends"}


def mentions(rule):
    """Whether *rule* says anything about its window (a save that doesn't keeps the old one)."""
    return any(k in (rule or {}) for k in KEYS)


def normalize(rule):
    """Check and tidy the window fields of *rule* in place. Returns an error or None.
    Leaves no empty fields behind: every day / any time are stored as absent."""
    days = str(rule.get("days") or "").strip().lower()
    if days in ("daily", "every day", "everyday", "all"):
        days = ""
    if days not in DAYS:
        return "'days' must be weekdays, weekends or empty"
    if days:
        rule["days"] = days
    else:
        rule.pop("days", None)
    hours = str(rule.get("hours") or "").strip().lower()
    if hours not in HOURS:
        return "'hours' must be between or empty"
    if hours != "between":
        for k in ("hours", "start", "end"):
            rule.pop(k, None)
        return None
    for k in ("start", "end"):
        m = clock_minutes(rule.get(k))
        if m is None:
            return "'%s' must be a time like 7:30 am or 17:00" % k
        rule[k] = "%02d:%02d" % divmod(m, 60)
    if rule["start"] == rule["end"]:
        return "'start' and 'end' must differ"
    rule["hours"] = "between"
    return None


def copy_from(previous, rule):
    """Give *rule* the window of *previous* (an update that didn't mention one)."""
    for k in KEYS:
        if k in (previous or {}):
            rule[k] = previous[k]
    return rule


def _span(rule):
    if str(rule.get("hours") or "") != "between":
        return None
    a, b = clock_minutes(rule.get("start")), clock_minutes(rule.get("end"))
    return None if a is None or b is None or a == b else (a, b)


def _day_ok(days, wday):
    if days == "weekdays":
        return wday < 5
    if days == "weekends":
        return wday >= 5
    return True


def in_window(rule, when):
    """Whether *rule* may run at *when* (a time.struct_time or datetime, local time)."""
    wday = when.tm_wday if hasattr(when, "tm_wday") else when.weekday()
    hour = when.tm_hour if hasattr(when, "tm_hour") else when.hour
    minute = when.tm_min if hasattr(when, "tm_min") else when.minute
    now = hour * 60 + minute
    days = str(rule.get("days") or "")
    span = _span(rule)
    if not span:
        return _day_ok(days, wday)
    a, b = span
    if a < b:
        return a <= now < b and _day_ok(days, wday)
    if now >= a:                                   # the evening part: today's window
        return _day_ok(days, wday)
    if now < b:                                    # after midnight: yesterday's window
        return _day_ok(days, (wday - 1) % 7)
    return False


def text(rule):
    """' on weekdays between 7:00 AM and 9:30 AM', or '' for a rule that always may run."""
    parts = []
    days = _ON_DAYS.get(str(rule.get("days") or ""))
    if days:
        parts.append(days)
    span = _span(rule)
    if span:
        parts.append("between %s and %s" % (clock_text(*divmod(span[0], 60)),
                                            clock_text(*divmod(span[1], 60))))
    return (" " + " ".join(parts)) if parts else ""


def definition():
    """The window's fields, as an event's to_definition() gives them (type_def's
    shape), for create forms and HTTP clients."""
    return {
        "days": {"type": "option", "required": False, "label": "Days",
                 "description": "Which days it may run", "options": dict(DAYS), "default": ""},
        "hours": {"type": "option", "required": False, "label": "Times",
                  "description": "Any time, or only between two times of day",
                  "options": dict(HOURS), "default": ""},
        "start": {"type": "string", "required": True, "label": "From", "options": [],
                  "description": "From this time, like 7:00 am or 16:30",
                  "show_if": {"hours": ["between"]}},
        "end": {"type": "string", "required": True, "label": "Until", "options": [],
                "description": "Until this time, like 9:00 am (may be after midnight)",
                "show_if": {"hours": ["between"]}},
    }
