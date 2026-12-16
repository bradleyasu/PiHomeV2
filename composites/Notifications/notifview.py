"""Kivy-free display logic for the notification popover and arrival banner.

The notification centre stores plain dicts (title, description, level, icon,
event, action, id, ts). Everything that turns that list into what the popover
and banner show lives here so it can be unit-tested headlessly
(``test_notifview.py``).
"""

import time
from datetime import datetime

LEVELS = ("info", "warning", "error", "success")

# MaterialIcons glyph per level, used when a notification has no icon URL.
LEVEL_GLYPHS = {
    "info":    "",   # info
    "warning": "",   # warning
    "error":   "",   # error
    "success": "",   # check_circle
}
DEFAULT_GLYPH = ""   # notifications (bell)

MAX_ROWS = 3               # one-line rows under the popover's front card


def level_of(n):
    lvl = (n or {}).get("level")
    return lvl if lvl in LEVELS else "info"


def glyph_of(n):
    return LEVEL_GLYPHS.get(level_of(n), DEFAULT_GLYPH)


def rel_time(ts, now=None):
    """Short ASCII age: 'now', '5m', '3h', '2d', or 'Jun 15' past a week."""
    try:
        ts = float(ts)
    except (TypeError, ValueError):
        return ""
    now = time.time() if now is None else now
    delta = max(0.0, now - ts)
    if delta < 60:
        return "now"
    if delta < 3600:
        return "%dm" % (delta // 60)
    if delta < 86400:
        return "%dh" % (delta // 3600)
    if delta < 7 * 86400:
        return "%dd" % (delta // 86400)
    return datetime.fromtimestamp(ts).strftime("%b %d")


def action_label(n):
    """Button text for a notification's tap event, or '' when it has none."""
    n = n or {}
    if not n.get("event"):
        return ""
    label = str(n.get("action") or "").strip()
    return label[:18] if label else "Open"


def newest_first(notes):
    return list(reversed(list(notes or [])))


def _front_index(ordered, front_id):
    for i, n in enumerate(ordered):
        if n.get("id") == front_id:
            return i
    return 0


def stack_view(notes, front_id=None, max_rows=MAX_ROWS):
    """What the popover shows: (front, rows, more).

    ``front`` is the selected notification (newest when ``front_id`` is unknown),
    ``rows`` the next ``max_rows`` others in newest-first order, and ``more`` how
    many are left over. Every notification stays reachable: tapping a row (or
    turning the knob) makes it the front.
    """
    ordered = newest_first(notes)
    if not ordered:
        return None, [], 0
    i = _front_index(ordered, front_id)
    front = ordered[i]
    others = ordered[:i] + ordered[i + 1:]
    return front, others[:max_rows], max(0, len(others) - max_rows)


def step_front(notes, front_id, direction):
    """The id that becomes the front after a knob turn (wraps around)."""
    ordered = newest_first(notes)
    if not ordered:
        return None
    i = (_front_index(ordered, front_id) + (1 if direction > 0 else -1)) % len(ordered)
    return ordered[i].get("id")


def more_label(more):
    return "+%d more" % more if more > 0 else ""


# ── the list panel ──────────────────────────────────────────────────────────

COLLAPSED = 3              # notifications shown before "Show N earlier"


def list_view(notes, front_id=None, show_all=False, collapsed=COLLAPSED):
    """What the panel lists: ([(notification, open), ...], hidden).

    Newest first. The selected one (``front_id``, else the newest) is drawn
    open with its buttons; the rest are one-line rows. Only the first
    ``collapsed`` are listed until ``show_all``; ``hidden`` counts the rest.
    A selection past the fold lists everything, so it is never hidden.
    """
    ordered = newest_first(notes)
    if not ordered:
        return [], 0
    i = _front_index(ordered, front_id)
    if i >= collapsed:
        show_all = True
    shown = ordered if show_all else ordered[:collapsed]
    return [(n, k == i) for k, n in enumerate(shown)], len(ordered) - len(shown)


def earlier_label(hidden):
    return "Show %d earlier" % hidden if hidden > 0 else ""


def kicker_of(n):
    """Small capitals line above an open notification's title: who sent it."""
    src = str((n or {}).get("source") or "").strip()
    return src.upper()[:28]
