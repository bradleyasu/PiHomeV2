"""Weather automations: when rain is coming or a reading crosses a limit.

Checked each time the forecast updates (every 10 minutes, already fetched for
Home, so no extra API calls). Each rule fires once when its condition becomes
true, and again only after it has been false (an edge, never every update);
PiHome starting up never counts as a change. Kivy-free; tests in
services/weather/test_weatherrules.py.
"""

from datetime import datetime, timezone

from util.phlog import PIHOME_LOGGER
from util.rulestore import RuleStore

WHEN = {"rain": "Rain or snow is coming", "temp_above": "Temperature goes above",
        "temp_below": "Temperature goes below", "wind_above": "Wind goes above",
        "uv_above": "UV index goes above"}
HOURS = {"1": "Within the hour", "3": "Within 3 hours", "6": "Within 6 hours", "12": "Within 12 hours"}
UNITS = {"rain": "%", "temp_above": "F", "temp_below": "F", "wind_above": " mph", "uv_above": ""}
DEFAULT_LIMIT = {"rain": 50}


def _num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _time(text):
    try:
        return datetime.strptime(str(text), "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    except (TypeError, ValueError):
        return None


def rain_soon(hourly, now, hours, chance):
    """(minutes until, chance) of the first hour in the next *hours* with at least
    *chance* % precipitation, or None. *hourly* are tomorrow.io 1h intervals."""
    for item in hourly or []:
        start = _time(item.get("startTime"))
        p = _num((item.get("values") or {}).get("precipitationProbability"))
        if start is None or p is None:
            continue
        mins = (start - now).total_seconds() / 60
        if mins < -60 or mins > hours * 60:
            continue
        if p >= chance:
            return max(0, int(mins)), p
    return None


def evaluate(rule, snap, now):
    """(true?, values for $placeholders) for *rule* on a weather snapshot:
    {temperature, wind_speed, uv_index, hourly}."""
    when = rule.get("when")
    limit = _num(rule.get("limit"))
    if limit is None:
        limit = DEFAULT_LIMIT.get(when)
    if when == "rain":
        hours = int(_num(rule.get("hours")) or 1)
        hit = rain_soon(snap.get("hourly"), now, hours, limit)
        if hit is None:
            return False, {}
        mins, p = hit
        return True, {"chance": "%d%%" % p, "when": "now" if mins <= 0 else "in %d min" % mins}
    field = {"temp_above": "temperature", "temp_below": "temperature",
             "wind_above": "wind_speed", "uv_above": "uv_index"}.get(when)
    value = _num(snap.get(field)) if field else None
    if value is None or limit is None:
        return False, {}
    true = value < limit if when == "temp_below" else value > limit
    return true, {"value": "%g" % round(value, 1), "temp": "%g" % round(_num(snap.get("temperature")) or 0)}


def describe(rule):
    when = rule.get("when")
    limit = _num(rule.get("limit"))
    if limit is None:
        limit = DEFAULT_LIMIT.get(when, 0)
    if when == "rain":
        window = {"1": "within the hour", "3": "within 3 hours", "6": "within 6 hours",
                  "12": "within 12 hours"}.get(str(rule.get("hours") or 1), "soon")
        return "It's likely to rain or snow %s (%g%%+)" % (window, limit)
    what = {"temp_above": "The temperature goes above", "temp_below": "The temperature drops below",
            "wind_above": "The wind goes above", "uv_above": "The UV index goes above"}.get(when, "The weather")
    unit = {"temp_above": "F", "temp_below": "F", "wind_above": " mph"}.get(when, "")
    return "%s %g%s" % (what, limit, unit)


def validate(rule):
    if rule.get("when") not in WHEN:
        return "'when' must be one of: " + ", ".join(WHEN)
    if rule.get("limit") in (None, ""):
        if rule["when"] not in DEFAULT_LIMIT:
            return "'limit' is required"
        rule["limit"] = DEFAULT_LIMIT[rule["when"]]
    if _num(rule.get("limit")) is None:
        return "'limit' must be a number"
    rule["limit"] = _num(rule["limit"])
    if rule["when"] == "rain":
        rule["hours"] = str(rule.get("hours") or "1")
        if rule["hours"] not in HOURS:
            return "'hours' must be 1, 3, 6 or 12"
    else:
        rule.pop("hours", None)
    return None


RULES = RuleStore(
    key="weather", label="Weather", path="cache/weather_rules.json",
    describe=describe, create_event="weather_alert", icon="wb_cloudy", category="plan",
    examples=[
        {"when": "rain", "limit": 60, "hours": "1",
         "event": {"type": "toast", "title": "Weather", "message": "Rain $when - close the windows",
                   "level": "warning", "timeout": 15}},
        {"when": "temp_below", "limit": 32,
         "event": {"type": "toast", "title": "Weather", "message": "Below freezing tonight",
                   "level": "info", "timeout": 15}},
    ],
)

_latched = {}          # rule id -> was true at the last check


def check(snap, now=None):
    """Run rules whose condition just became true. Returns how many fired."""
    now = now or datetime.now(timezone.utc)
    fired = 0
    for rule in RULES.list()["body"]["rules"]:
        rid = rule.get("id")
        try:
            true, values = evaluate(rule, snap, now)
        except Exception as e:
            PIHOME_LOGGER.error(f"Weather rule {rid}: {e}")
            continue
        was = _latched.get(rid)
        _latched[rid] = true
        if true and was is False and RULES.fire(rule, values):
            fired += 1
    return fired
