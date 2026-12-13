"""Words and times the task screens show, kept free of Kivy and of the task
manager so they can be unit-tested (``test_taskview.py``).

Everything takes plain values or duck-typed tasks (``start_time``,
``repeat_days``, ``priority`` as an int or an Enum with ``.value``), plus an
explicit ``now`` so tests are deterministic.
"""

from datetime import datetime, timedelta

PRIORITY_LOW, PRIORITY_MEDIUM, PRIORITY_HIGH = 1, 2, 3

_BADGES = {PRIORITY_LOW: "REMINDER", PRIORITY_MEDIUM: "ACTION NEEDED", PRIORITY_HIGH: "URGENT"}

TONIGHT_HOUR = 20          # "Tonight" snooze lands at 8 PM
TONIGHT_CUTOFF = (19, 30)  # after this, the fourth choice becomes "Morning"
MORNING_HOUR = 8


def prio(value):
    """Priority as an int, from an int or a TaskPriority enum."""
    return int(getattr(value, "value", value) or PRIORITY_LOW)


def badge(priority):
    return _BADGES.get(prio(priority), _BADGES[PRIORITY_LOW])


def clock(dt):
    """8:53 AM (no leading zero)."""
    return dt.strftime("%I:%M %p").lstrip("0")


def day_label(dt, now):
    """Today / Tomorrow / Sat, Dec 19."""
    delta = (dt.date() - now.date()).days
    if delta == 0:
        return "Today"
    if delta == 1:
        return "Tomorrow"
    return dt.strftime("%a, %b ") + str(dt.day)


def repeat_label(days):
    """'' / Daily / Weekly / Every 2 weeks / Every 3 days."""
    days = int(days or 0)
    if days <= 0:
        return ""
    if days == 1:
        return "Daily"
    if days == 7:
        return "Weekly"
    if days % 7 == 0:
        return "Every %d weeks" % (days // 7)
    return "Every %d days" % days


def base_start(task):
    """The time a task was originally due, before any snooze moved it."""
    return getattr(task, "orig_start", None) or getattr(task, "start_time", None)


def next_occurrence(task):
    """When a repeating task comes round again, or None."""
    days = int(getattr(task, "repeat_days", 0) or 0)
    start = base_start(task)
    if days <= 0 or start is None:
        return None
    return start + timedelta(days=days)


def repeat_line(task, now):
    """'Repeats weekly. Next one Sat, Dec 19', or '' for a one-off."""
    label = repeat_label(getattr(task, "repeat_days", 0))
    nxt = next_occurrence(task)
    if not label or nxt is None:
        return ""
    return "Repeats %s. Next one %s" % (label.lower(), day_label(nxt, now))


def due_line(task, now, trigger_text=""):
    """'Due 8:53 AM' (or 'Due Sat, Dec 19, 8:53 AM'); event tasks say what fired them."""
    start = base_start(task)
    if start is None:
        return trigger_text or "Triggered just now"
    if start.date() == now.date():
        return "Due " + clock(start)
    return "Due %s, %s" % (day_label(start, now), clock(start))


def dismiss_label(task):
    return "Skip this time" if int(getattr(task, "repeat_days", 0) or 0) > 0 else "Dismiss"


def snooze_choices(now):
    """[(label, until)] for the prompt's four snooze buttons."""
    out = [("10 min", now + timedelta(minutes=10)),
           ("30 min", now + timedelta(minutes=30)),
           ("1 hour", now + timedelta(hours=1))]
    if (now.hour, now.minute) < TONIGHT_CUTOFF:
        out.append(("Tonight", now.replace(hour=TONIGHT_HOUR, minute=0, second=0, microsecond=0)))
    else:
        tomorrow = (now + timedelta(days=1)).replace(hour=MORNING_HOUR, minute=0, second=0, microsecond=0)
        out.append(("Morning", tomorrow))
    return out


# ── Task list (board B) ──────────────────────────────────────────────────────

def relative(start, now):
    """'now' / 'in 24 min' / 'in 3 h' / 'in 2 days' / '5 min late'."""
    secs = (start - now).total_seconds()
    if secs < -60:
        late = -secs
        if late < 3600:
            return "%d min late" % int(late // 60)
        return "%d h late" % int(late // 3600)
    if secs < 60:
        return "now"
    if secs < 3600:
        return "in %d min" % int(secs // 60)
    if start.date() == now.date() or secs < 6 * 3600:
        return "in %d h" % int(round(secs / 3600.0))
    days = (start.date() - now.date()).days
    return "in %d day%s" % (days, "" if days == 1 else "s")


def countdown(start, now):
    """(number, unit) for the Up next ring: ('24', 'min'), ('3', 'h'), ('2', 'days')."""
    secs = max(0.0, (start - now).total_seconds())
    if secs < 3600:
        return str(max(0, int(secs // 60))), "min"
    if secs < 48 * 3600:
        return str(int(round(secs / 3600.0))), "h"
    days = (start.date() - now.date()).days
    return str(days), "days"


def ring_fraction(start, now):
    """How full the Up next ring is: it drains over the final hour before due."""
    secs = (start - now).total_seconds()
    return max(0.0, min(1.0, secs / 3600.0))


def group(start, now):
    """Section header for a timed task."""
    if start is None:
        return "When something happens"
    days = (start.date() - now.date()).days
    if days <= 0:
        return "Later today"
    if days == 1:
        return "Tomorrow"
    if days < 7:
        return "This week"
    return "Later"


GROUP_ORDER = ("Later today", "Tomorrow", "This week", "Later", "When something happens")


# ── New-task drawer ─────────────────────────────────────────────────────────

ALERTS = ((PRIORITY_LOW, "Reminder", "Prompt, no sound"),
          (PRIORITY_MEDIUM, "Action needed", "Prompt and a chime"),
          (PRIORITY_HIGH, "Urgent", "Alarm until handled"))

TONIGHT_LAST = (19, 45)    # after this "Tonight 8 PM" is no longer offered


def when_choices(now):
    """[(label, time, phrase)] for the drawer's When chips (Pick... is separate)."""
    out = [("15 min", now + timedelta(minutes=15), "in 15 min"),
           ("1 hour", now + timedelta(hours=1), "in 1 hour")]
    if (now.hour, now.minute) < TONIGHT_LAST:
        out.append(("Tonight 8 PM", now.replace(hour=20, minute=0, second=0, microsecond=0), "tonight at 8 PM"))
    tomorrow9 = (now + timedelta(days=1)).replace(hour=9, minute=0, second=0, microsecond=0)
    out.append(("Tomorrow 9 AM", tomorrow9, "tomorrow at 9 AM"))
    return out


def at_phrase(dt, now):
    """'today at 8:00 PM' / 'tomorrow at 9:00 AM' / 'Sat, Dec 19 at 8:00 PM'."""
    day = day_label(dt, now)
    day = day.lower() if day in ("Today", "Tomorrow") else day
    return "%s at %s" % (day, clock(dt))


def short_clock(dt):
    """9 AM / 9:30 AM."""
    return clock(dt).replace(":00 ", " ")


def pick_label(dt, now):
    """Short chip text for a picked time: 'Today 8 PM', 'Tue 9:30 AM', 'Dec 28'."""
    days = (dt.date() - now.date()).days
    if days == 0:
        return "Today " + short_clock(dt)
    if days < 7:
        return dt.strftime("%a ") + short_clock(dt)
    return dt.strftime("%b ") + str(dt.day)


def preset_for(dt, now):
    """The When chip label whose time is *dt*, if one matches."""
    for label, t, _phrase in when_choices(now):
        if label not in ("15 min", "1 hour") and t == dt:
            return label
    return None


def alert_label(priority):
    p = prio(priority)
    for value, label, _hint in ALERTS:
        if value == p:
            return label
    return ALERTS[0][1]


def sentence(name, when_phrase, repeat_days, priority):
    """'Take out the trash, tonight at 8 PM, repeats weekly. Action needed.'"""
    parts = [name.strip() or "New task", when_phrase]
    rep = repeat_label(repeat_days)
    if rep:
        parts.append("repeats " + rep.lower())
    return ", ".join(p for p in parts if p) + ". " + alert_label(priority) + "."


def day_options(now, count=7):
    """[(label, sub, date)] for the time picker's day list."""
    out = []
    for i in range(count):
        d = (now + timedelta(days=i)).date()
        label = "Today" if i == 0 else ("Tomorrow" if i == 1 else d.strftime("%A"))
        out.append((label, d.strftime("%a ") + str(d.day) if i < 2 else d.strftime("%b ") + str(d.day), d))
    return out


QUICK_TIMES = (("Morning 7 AM", 7 * 60), ("9 AM", 9 * 60), ("Noon", 12 * 60),
               ("Evening 6 PM", 18 * 60), ("Tonight 8 PM", 20 * 60), ("Bedtime 10 PM", 22 * 60))
