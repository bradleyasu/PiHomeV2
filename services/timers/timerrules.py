"""Timer automations: when a timer finishes, run an event.

Any timer, or only ones whose name contains some words. A timer one of these
rules started never sets them off again (no loops). Cancelled timers don't
count. Kivy-free; tests in services/timers/test_timerrules.py.
"""

from util.phlog import PIHOME_LOGGER
from util.rulestore import RuleStore, timer_id

KEY = "timers"


def wants(rule, label, tid=None):
    if tid and str(tid).startswith(timer_id(KEY, "")):
        return False
    words = str(rule.get("match") or "").strip().casefold()
    return not words or words in str(label or "").casefold()


def describe(rule):
    words = str(rule.get("match") or "").strip()
    return 'A timer called "%s" finishes' % words if words else "Any timer finishes"


def validate(rule):
    rule["match"] = str(rule.get("match") or "").strip()
    return None


RULES = RuleStore(
    key=KEY, label="Timers", path="cache/timer_rules.json", describe=describe,
    create_event="timer_alert", owner="screens.Timers.TimerScreen",
    examples=[{"match": "", "event": {"type": "sfx", "name": "success"}}],
)


def on_finished(label, duration, tid=None):
    """Called when a timer really finishes. Returns how many rules fired."""
    fired = 0
    for rule in RULES.list()["body"]["rules"]:
        if wants(rule, label, tid) and RULES.fire(rule, {"label": label or "Timer",
                                                         "minutes": "%g" % round((duration or 0) / 60, 1)}):
            fired += 1
    if fired:
        PIHOME_LOGGER.info(f"Timers: {fired} automation(s) for '{label}'")
    return fired
