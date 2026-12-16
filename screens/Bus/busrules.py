"""PRT automations: when a bus on a route is N stops from your stop.

A rule: ``route`` (as in [prt] routes), ``direction`` ("" either, INBOUND or
OUTBOUND) and ``stops``. It watches every bus due at your stop for that route
in the next ``WINDOW`` minutes (not only the one you can still walk to) and runs
once per bus when it comes within ``stops`` stops. Needs live bus positions,
which the service fetches only while a rule is on and a bus is near.
Kivy-free; tests in screens/Bus/tests/test_busrules.py.
"""

from util.rulestore import RuleStore

DIRECTIONS = {"": "Either way", "INBOUND": "Inbound", "OUTBOUND": "Outbound"}
WINDOW = 30          # minutes ahead a bus has to be due to be watched


def _int(v, default=None):
    try:
        return int(float(v))
    except (TypeError, ValueError):
        return default


def route_options():
    """{route: route} from [prt] routes, for the form."""
    try:
        from screens.Bus.prtapi import settings
        from util.configuration import CONFIG
        routes = settings(CONFIG)[1]
    except Exception:
        routes = []
    return {r: r for r in routes}


def rows_for(rule, rows):
    """The board rows (one per route+direction) this rule watches."""
    rt = str(rule.get("route") or "")
    want = str(rule.get("direction") or "").upper()
    return [r for r in rows or [] if str(r.get("rt")) == rt and (not want or str(r.get("dir", "")).upper() == want)]


def watching(rule, rows, now):
    """Whether any bus this rule watches is due within WINDOW minutes."""
    return any(0 <= (d["t"] - now) / 60 <= WINDOW for r in rows_for(rule, rows) for d in r.get("deps", []))


def approaching(rule, rows, now, away_fn):
    """[(row, dep, stops away)] of buses within the rule's stops of your stop.
    *away_fn(row, dep)* gives a bus's stops away, or None without a position."""
    limit = _int(rule.get("stops"), 3)
    out = []
    for row in rows_for(rule, rows):
        for dep in row.get("deps", []):
            mins = (dep["t"] - now) / 60
            if mins < -1 or mins > WINDOW or not dep.get("vid"):
                continue
            away = away_fn(row, dep)
            if away is not None and away <= limit:
                out.append((row, dep, away))
    return out


def values(row, dep, away, now):
    mins = max(0, int((dep["t"] - now) // 60))
    return {"route": dep.get("tag") or row.get("name") or row.get("rt", ""),
            "stops": str(away), "minutes": str(mins), "headsign": row.get("headsign", ""),
            "stop": row.get("stop", "")}


def describe(rule):
    n = _int(rule.get("stops"), 3)
    way = {"INBOUND": " inbound", "OUTBOUND": " outbound"}.get(str(rule.get("direction") or "").upper(), "")
    where = "at your stop" if n == 0 else ("1 stop away" if n == 1 else "%d stops away" % n)
    return "A %s%s bus is %s" % (rule.get("route") or "?", way, where)


def validate(rule):
    if not str(rule.get("route") or "").strip():
        return "'route' is required"
    rule["route"] = str(rule["route"]).strip()
    n = _int(rule.get("stops"), None)
    if n is None or n < 0 or n > 30:
        return "'stops' must be 0 to 30"
    rule["stops"] = n
    d = str(rule.get("direction") or "").upper()
    if d not in DIRECTIONS:
        return "'direction' must be INBOUND, OUTBOUND or empty"
    rule["direction"] = d
    return None


def _examples():
    first = next(iter(route_options()), None)
    if not first:
        return []
    return [{"route": first, "direction": "", "stops": 3,
             "event": {"type": "toast", "title": "PRT", "message": "The $route is $stops stops away",
                       "level": "info", "timeout": 20}}]


RULES = RuleStore(
    key="prt", label="PRT", path="cache/prt_rules.json", describe=describe,
    create_event="prt_bus_alert", examples=_examples(),
)
