"""Calendar automations: before an event starts, when it starts, when it ends.

Checked every minute by the calendar service against its cached events, so they
cost nothing extra. A rule can match events by words in the title and by
calendar. Each event occurrence runs a rule once (remembered in
cache/calendar_rule_state.json, so a restart doesn't repeat it); an event more
than ``LATE`` past its moment is skipped rather than replayed. All-day events
have no clock time and never match. Kivy-free; tests in
screens/Calendar/tests/test_calrules.py.
"""

import json
import os
import threading
from datetime import timedelta

from screens.Calendar import calstore
from util.phlog import PIHOME_LOGGER
from util.rulestore import RuleStore

WHEN = {"before": "Before it starts", "starts": "When it starts", "ends": "When it ends"}
STATE_FILE = "cache/calendar_rule_state.json"
LATE = timedelta(minutes=10)
KEEP = timedelta(days=2)


def _int(v, default):
    try:
        return int(float(v))
    except (TypeError, ValueError):
        return default


def calendar_options():
    """{"": "Any calendar", id: name} for the form."""
    out = {"": "Any calendar"}
    for c in calstore.load_calendars():
        if isinstance(c, dict) and c.get("id"):
            out[str(c["id"])] = c.get("name") or "Calendar"
    return out


def moment(rule, ev):
    """When *rule* should run for event *ev* (aware datetime), or None."""
    if ev.get("all_day"):
        return None
    when = rule.get("when") or "before"
    stamp = calstore.parse_iso(ev.get("end" if when == "ends" else "start", ""))
    if stamp is None or stamp.tzinfo is None:
        return None
    if when == "before":
        stamp -= timedelta(minutes=max(0, _int(rule.get("minutes"), 10)))
    return stamp


def wants(rule, ev):
    """Whether *rule* is about event *ev* (title words, calendar)."""
    words = str(rule.get("match") or "").strip().casefold()
    if words and words not in str(ev.get("title") or "").casefold():
        return False
    cal = str(rule.get("calendar") or "")
    return not cal or cal == str(ev.get("calendar_id") or "")


def due(rule, events, now, done):
    """[(event, key)] that *rule* should run for now. *done*: keys already run."""
    out, seen = [], set()
    for ev in events or []:
        if not wants(rule, ev):
            continue
        at = moment(rule, ev)
        if at is None or not (at <= now < at + LATE):
            continue
        same = (" ".join(str(ev.get("title") or "").split()).casefold(), ev.get("start"))
        if same in seen:            # two calendars listing the same event
            continue
        seen.add(same)
        key = "%s|%s|%s" % (rule.get("id"), ev.get("uid", ""), ev.get("start", ""))
        if key not in done:
            out.append((ev, key))
    return out


def values(ev, rule):
    start = calstore.parse_iso(ev.get("start", ""))
    clock = start.strftime("%I:%M %p").lstrip("0") if start else ""
    return {"title": ev.get("title", ""), "location": ev.get("location", ""),
            "calendar": ev.get("calendar_name", ""), "start": clock,
            "minutes": str(_int(rule.get("minutes"), 10))}


def describe(rule):
    words = str(rule.get("match") or "").strip()
    what = 'an event called "%s"' % words if words else "an event"
    cal = str(rule.get("calendar") or "")
    if cal:
        name = calendar_options().get(cal)
        if name:
            what += " on %s" % name
    when = rule.get("when") or "before"
    if when == "starts":
        return "%s%s starts" % (what[0].upper(), what[1:])
    if when == "ends":
        return "%s%s ends" % (what[0].upper(), what[1:])
    mins = _int(rule.get("minutes"), 10)
    lead = ("%d hour" % (mins // 60) + ("s" if mins >= 120 else "")) if mins and mins % 60 == 0 else "%d min" % mins
    return "It's %s before %s starts" % (lead, what)


def validate(rule):
    if (rule.get("when") or "before") not in WHEN:
        return "'when' must be before, starts or ends"
    rule["when"] = rule.get("when") or "before"
    if rule["when"] == "before":
        mins = _int(rule.get("minutes"), None)
        if mins is None or mins < 1:
            return "'minutes' must be at least 1"
        rule["minutes"] = mins
    else:
        rule.pop("minutes", None)
    rule["match"] = str(rule.get("match") or "").strip()
    rule["calendar"] = str(rule.get("calendar") or "")
    return None


RULES = RuleStore(
    key="calendar", label="Calendar", path="cache/calendar_rules.json",
    describe=describe, create_event="calendar_alert",
    examples=[{"when": "before", "minutes": 10, "match": "",
               "event": {"type": "sfx", "name": "alert"}}],
)

_lock = threading.Lock()


def _load_state(path=STATE_FILE):
    try:
        with open(path) as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _save_state(state, path=STATE_FILE):
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as f:
            json.dump(state, f)
    except Exception as e:
        PIHOME_LOGGER.error(f"Calendar rules: could not save state: {e}")


def check(events, now):
    """Run rules due now against *events*. Returns how many fired."""
    rules = [r for r in RULES.list()["body"]["rules"] if r.get("enabled", True)]
    if not rules:
        return 0
    with _lock:
        state = _load_state()
        fired, changed = 0, False
        for rule in rules:
            for ev, key in due(rule, events, now, state):
                state[key] = now.timestamp()
                changed = True
                if RULES.fire(rule, values(ev, rule)):
                    fired += 1
        cutoff = (now - KEEP).timestamp()
        for key in [k for k, t in state.items() if t < cutoff]:
            state.pop(key)
            changed = True
        if changed:
            _save_state(state)
    return fired
