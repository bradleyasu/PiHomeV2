"""Weather automations: rain or snow coming, snow or rain adding up, or a reading
crossing a limit.

Checked each time the forecast updates (every 10 minutes, already fetched for
Home, so no extra API calls). Each rule fires once when its condition becomes
true, and again only after it has been false (an edge, never every update);
PiHome starting up never counts as a change. Kivy-free; tests in
services/weather/test_weatherrules.py.

Rain and snow are told apart hour by hour: tomorrow.io's ``precipitationType``
(1 rain, 2 snow, 3 freezing rain, 4 ice pellets), else the hour's weather code,
else which accumulation it forecasts, else the temperature. Freezing rain counts
as rain and ice pellets as snow. Totals add up each hour's ``snowAccumulation``
or ``rainAccumulation`` (inches with imperial units) over the next few hours.
"""

from datetime import datetime, timezone

from util.phlog import PIHOME_LOGGER
from util.rulestore import RuleStore

WHEN = {"rain": "Rain is coming", "snow": "Snow is coming",
        "snow_total": "Snow adds up to", "rain_total": "Rain adds up to",
        "temp_above": "Temperature goes above", "temp_below": "Temperature goes below",
        "wind_above": "Wind goes above", "uv_above": "UV index goes above"}
CHANCE = ("rain", "snow")                 # a chance within the next few hours
TOTAL = ("snow_total", "rain_total")      # inches over the next few hours
READING = ("temp_above", "temp_below", "wind_above", "uv_above")
HOURS = {"1": "Within the hour", "3": "Within 3 hours", "6": "Within 6 hours",
         "12": "Within 12 hours", "24": "Within 24 hours"}
SPAN = {"6": "In 6 hours", "12": "In 12 hours", "24": "In 24 hours", "48": "In 48 hours"}
DEFAULT_CHANCE = 50
DEFAULT_AMOUNT = {"snow_total": 3, "rain_total": 1}
DEFAULT_SPAN = "24"
_KIND = {"rain": "rain", "snow": "snow", "rain_total": "rain", "snow_total": "snow"}
_ACCUM = {"rain": "rainAccumulation", "snow": "snowAccumulation"}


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


def kind(values):
    """'rain' or 'snow' for one forecast hour's values."""
    t = _num(values.get("precipitationType"))
    if t in (1, 3):
        return "rain"
    if t in (2, 4):
        return "snow"
    code = _num(values.get("weatherCode"))
    if code is not None:
        code = int(code)
        if code >= 10000:
            code //= 10
        if 5000 <= code < 6000 or 7000 <= code < 8000:
            return "snow"
        if 4000 <= code < 5000 or 6000 <= code < 7000 or 8000 <= code < 9000:
            return "rain"
    snow = _num(values.get("snowAccumulation")) or 0
    rain = _num(values.get("rainAccumulation")) or 0
    if snow or rain:
        return "snow" if snow > rain else "rain"
    temp = _num(values.get("temperature"))
    return "snow" if temp is not None and temp <= 32 else "rain"


def _hours(hourly, now, hours):
    """(minutes until, values) for each forecast hour from the current one to
    *hours* ahead."""
    for item in hourly or []:
        start = _time(item.get("startTime"))
        if start is None:
            continue
        mins = (start - now).total_seconds() / 60
        if -60 < mins <= hours * 60:
            yield max(0, int(mins)), item.get("values") or {}


def soon(hourly, now, hours, chance, what=None):
    """(minutes until, chance) of the first hour in the next *hours* with at least
    *chance* % precipitation (of *what*: 'rain', 'snow' or None for either), or None.
    *hourly* are tomorrow.io 1h intervals."""
    for mins, v in _hours(hourly, now, hours):
        p = _num(v.get("precipitationProbability"))
        if p is not None and p >= chance and (what is None or kind(v) == what):
            return mins, p
    return None


rain_soon = soon


def total(hourly, now, hours, what):
    """(inches, minutes until the first hour that adds any) of *what* ('rain' or
    'snow') forecast over the next *hours*."""
    inches, first = 0.0, None
    for mins, v in _hours(hourly, now, hours):
        amount = _num(v.get(_ACCUM[what])) or 0
        if amount > 0:
            inches += amount
            if first is None:
                first = mins
    return inches, first


def _when(mins):
    if mins <= 0:
        return "now"
    if mins < 90:
        return "in %d min" % mins
    return "in %d hours" % round(mins / 60)


def _inches(x):
    return "%g in" % round(x, 1)


def _limit(rule):
    """The rule's threshold: chance %, inches, or the reading's limit."""
    when = rule.get("when")
    if when in CHANCE:
        v = _num(rule.get("chance"))
        return DEFAULT_CHANCE if v is None else v
    if when in TOTAL:
        v = _num(rule.get("amount"))
        return DEFAULT_AMOUNT[when] if v is None else v
    return _num(rule.get("limit"))


def evaluate(rule, snap, now, was=False):
    """(true?, values for $placeholders) for *rule* on a weather snapshot:
    {temperature, wind_speed, uv_index, hourly}. *was*: true at the last check.
    A total that has fired stays true until the forecast drops below half the
    amount, so a forecast wavering around it doesn't run the rule again."""
    when = rule.get("when")
    limit = _limit(rule)
    if when in CHANCE:
        hours = int(_num(rule.get("within")) or 1)
        hit = soon(snap.get("hourly"), now, hours, limit, _KIND[when])
        if hit is None:
            return False, {}
        mins, p = hit
        return True, {"chance": "%d%%" % p, "when": _when(mins)}
    if when in TOTAL:
        hours = int(_num(rule.get("span")) or int(DEFAULT_SPAN))
        inches, first = total(snap.get("hourly"), now, hours, _KIND[when])
        need = limit / 2 if was else limit
        if inches <= 0 or inches < need:
            return False, {}
        return True, {"amount": _inches(inches), "when": _when(first or 0), "hours": str(hours)}
    field = {"temp_above": "temperature", "temp_below": "temperature",
             "wind_above": "wind_speed", "uv_above": "uv_index"}.get(when)
    value = _num(snap.get(field)) if field else None
    if value is None or limit is None:
        return False, {}
    true = value < limit if when == "temp_below" else value > limit
    return true, {"value": "%g" % round(value, 1), "temp": "%g" % round(_num(snap.get("temperature")) or 0)}


def describe(rule):
    when = rule.get("when")
    limit = _limit(rule)
    if when in CHANCE:
        window = {"1": "within the hour", "3": "within 3 hours", "6": "within 6 hours",
                  "12": "within 12 hours", "24": "within 24 hours"}.get(str(rule.get("within") or 1), "soon")
        return "It's likely to %s %s (%g%%+)" % (_KIND[when], window, limit)
    if when in TOTAL:
        span = str(rule.get("span") or DEFAULT_SPAN)
        return "%s or more of %s is forecast over the next %s hours" % (
            _inches(limit), _KIND[when], span)
    what = {"temp_above": "The temperature goes above", "temp_below": "The temperature drops below",
            "wind_above": "The wind goes above", "uv_above": "The UV index goes above"}.get(when, "The weather")
    unit = {"temp_above": "F", "temp_below": "F", "wind_above": " mph"}.get(when, "")
    return "%s %g%s" % (what, limit or 0, unit)


def validate(rule):
    when = rule.get("when")
    if when not in WHEN:
        return "'when' must be one of: " + ", ".join(WHEN)
    keep = {"chance", "within"} if when in CHANCE else {"amount", "span"} if when in TOTAL else {"limit"}
    for key in ("chance", "within", "amount", "span", "limit"):
        if key not in keep:
            rule.pop(key, None)
    if when in CHANCE:
        if rule.get("chance") in (None, ""):
            rule["chance"] = DEFAULT_CHANCE
        rule["chance"] = _num(rule["chance"])
        if rule["chance"] is None or not 0 < rule["chance"] <= 100:
            return "'chance' must be a percentage from 1 to 100"
        rule["within"] = str(rule.get("within") or "1")
        if rule["within"] not in HOURS:
            return "'within' must be one of: " + ", ".join(HOURS)
    elif when in TOTAL:
        if rule.get("amount") in (None, ""):
            rule["amount"] = DEFAULT_AMOUNT[when]
        rule["amount"] = _num(rule["amount"])
        if rule["amount"] is None or rule["amount"] <= 0:
            return "'amount' must be more than 0 inches"
        rule["span"] = str(rule.get("span") or DEFAULT_SPAN)
        if rule["span"] not in SPAN:
            return "'span' must be one of: " + ", ".join(SPAN)
    else:
        if rule.get("limit") in (None, ""):
            return "'limit' is required"
        rule["limit"] = _num(rule["limit"])
        if rule["limit"] is None:
            return "'limit' must be a number"
    return None


RULES = RuleStore(
    key="weather", label="Weather", path="cache/weather_rules.json",
    describe=describe, create_event="weather_alert", icon="wb_cloudy", category="plan",
    examples=[
        {"when": "rain", "chance": 60, "within": "1",
         "event": {"type": "toast", "title": "Weather", "message": "Rain $when - close the windows",
                   "level": "warning", "timeout": 15}},
        {"when": "snow_total", "amount": 3, "span": "24",
         "event": {"type": "toast", "title": "Weather", "message": "$amount of snow on the way, starting $when",
                   "level": "warning", "timeout": 0}},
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
            true, values = evaluate(rule, snap, now, bool(_latched.get(rid)))
        except Exception as e:
            PIHOME_LOGGER.error(f"Weather rule {rid}: {e}")
            continue
        was = _latched.get(rid)
        _latched[rid] = true
        if true and was is False and RULES.fire(rule, values):
            fired += 1
    return fired
