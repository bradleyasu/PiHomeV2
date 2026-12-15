"""Words and numbers for the timer UI. Kivy-free; tested in test_timerview.py."""

from datetime import datetime, timedelta

WARN_S = 60       # under a minute: amber
URGENT_S = 15     # under 15 seconds: coral

QUICK = (("1 min", 60), ("3 min", 180), ("5 min", 300), ("10 min", 600),
         ("15 min", 900), ("20 min", 1200), ("30 min", 1800), ("1 hour", 3600))


def clock(seconds):
    """6:12 / 1:28:30. Rounds up, so a running timer never shows 0:00."""
    s = max(0, int(seconds + 0.999))
    h, rem = divmod(s, 3600)
    m, s = divmod(rem, 60)
    return "%d:%02d:%02d" % (h, m, s) if h else "%d:%02d" % (m, s)


def length(seconds):
    """A duration in words: 45 s, 12 min, 1 h, 1 h 45, 2 h 5."""
    s = int(round(seconds))
    if s < 60:
        return "%d s" % s
    h, rem = divmod(s, 3600)
    m, sec = divmod(rem, 60)
    if not h:
        return "%d min" % m if not sec else "%d:%02d min" % (m, sec)
    return "%d h" % h if not m else "%d h %d" % (h, m)


def auto_label(seconds):
    return length(seconds) + " timer"


def tone(remaining, paused=False):
    if paused:
        return "paused"
    if remaining < URGENT_S:
        return "urgent"
    if remaining < WARN_S:
        return "warn"
    return "normal"


def is_urgent(remaining, paused=False):
    """The last seconds of a running timer: the pill grows to show it."""
    return not paused and remaining < URGENT_S


def short_time(dt):
    h = dt.hour % 12 or 12
    return "%d:%02d %s" % (h, dt.minute, "AM" if dt.hour < 12 else "PM")


def done_at(remaining, now=None):
    now = now or datetime.now()
    return "Done at " + short_time(now + timedelta(seconds=remaining))


def knob_step(seconds, direction):
    """The next duration for one knob click: 30 s steps under 5 min, 1 min up
    to 30 min, then 5 min. Never below 30 s or above 12 h."""
    base = seconds if direction > 0 else seconds - 1
    step = 30 if base < 300 else 60 if base < 1800 else 300
    t = seconds + step * (1 if direction > 0 else -1)
    t = (t // step) * step if direction > 0 else -(-t // step) * step
    return max(30, min(12 * 3600, t))


def when_used(used, now=None):
    """Today / Yesterday / Saturday / Dec 2."""
    now = now or datetime.now()
    days = (now.date() - used.date()).days
    if days <= 0:
        return "Today"
    if days == 1:
        return "Yesterday"
    if days < 7:
        return used.strftime("%A")
    return used.strftime("%b ") + str(used.day)


# ── Home's start button (shown when no timer runs) ───────────────────────────

SHOW_ALWAYS = "Always"
SHOW_HIDDEN = "Hidden"
SHOW_HOURS = "During set hours"
SHOW_MODES = (SHOW_ALWAYS, SHOW_HIDDEN, SHOW_HOURS)
HOME_QUICK = (60, 180, 300, 600, 900, 1800)    # the dropdown's minute buttons


def parse_hours(text):
    """'06:00-09:00, 17:00-20:30' -> [(360, 540), (1020, 1230)] minutes of the day.

    Bad pieces are skipped; a window may wrap past midnight (22:00-02:00).
    """
    out = []
    for piece in str(text or "").replace(";", ",").split(","):
        try:
            start, end = piece.split("-")
            mins = []
            for part in (start, end):
                h, m = part.strip().split(":")
                h, m = int(h), int(m)
                if not (0 <= h < 24 and 0 <= m < 60):
                    raise ValueError
                mins.append(h * 60 + m)
            if mins[0] != mins[1]:
                out.append(tuple(mins))
        except ValueError:
            continue
    return out


def start_button_visible(mode, hours, now=None):
    """Whether Home shows its timer start button, per the Timers settings.

    Unknown modes count as Always; "During set hours" with no valid hours shows
    it always, so a typo never makes the button vanish without a trace.
    """
    mode = (mode or "").strip()
    if mode == SHOW_HIDDEN:
        return False
    if mode != SHOW_HOURS:
        return True
    windows = parse_hours(hours)
    if not windows:
        return True
    now = now or datetime.now()
    minute = now.hour * 60 + now.minute
    for start, end in windows:
        if (start <= minute < end) if start < end else (minute >= start or minute < end):
            return True
    return False


# ── Timers that run an event ──

def is_quiet(on_complete, alert):
    """A timer with an event and no alert runs the event instead of ringing."""
    return bool(on_complete) and not alert


def event_sub(base, on_complete):
    """A row's subtitle, with a note when the timer will run an event."""
    return base + ", then runs an event" if on_complete else base


def event_note(label, action, ok):
    """Title, description and level of the notification a quiet timer posts."""
    title = label or "Timer"
    if ok:
        return title, "Timer finished and ran " + action, "success"
    return title, "Timer finished but could not run " + action, "error"
