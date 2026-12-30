"""PRT automations: when a bus on a route is N stops, or N minutes, from your stop.

A rule: ``route`` (as in [prt] routes), ``direction`` ("" either, INBOUND or
OUTBOUND), ``by`` ("stops", the default, or "minutes") and ``stops`` or
``minutes``. It watches every bus due at your stop for that route in the next
``WINDOW`` minutes (not only the one you can still walk to) and runs once per
bus trip when it comes within the limit.

Checks are a minute or so apart, so a bus can jump past the limit, or past
your stop, between two of them. ``Tracker`` remembers each bus's last reading:
a jump to inside the limit still runs the rule (it is "within", not "exactly"),
and a bus last seen outside the limit that has since gone past your stop (its
position says so, or its prediction is gone and it was due) runs it late, with
0 stops and 0 minutes. Days and times a rule may run are the shared rule
window (util/rulewindow.py); the service neither watches nor fetches for a
rule outside its window. Stops rules need live bus positions, which the service
fetches only while one is on and a bus is near; minutes rules use predictions.
Kivy-free; tests in screens/Bus/tests/test_busrules.py.
"""

from util.rulestore import RuleStore

DIRECTIONS = {"": "Either way", "INBOUND": "Inbound", "OUTBOUND": "Outbound"}
MEASURES = {"stops": "Stops away", "minutes": "Minutes away"}
WINDOW = 30          # minutes ahead a bus has to be due to be watched
MAX_MINUTES = 45     # PRT predicts about this far ahead
PASSED = -1          # a reading: the bus is already past your stop
RECENT = 300         # a late run needs the bus seen outside the limit this recently
DUE_SOON = 180       # "past your stop" counts only for a bus due within this
FORGET = 2 * 3600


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


def measure(rule):
    return "minutes" if str(rule.get("by") or "").lower() == "minutes" else "stops"


def limit(rule):
    if measure(rule) == "minutes":
        return _int(rule.get("minutes"), 5)
    return _int(rule.get("stops"), 3)


def window(rule):
    """Minutes ahead a bus has to be due for this rule to watch it."""
    return max(WINDOW, limit(rule) + 5) if measure(rule) == "minutes" else WINDOW


def needs_positions(rule):
    return measure(rule) == "stops"


def rows_for(rule, rows):
    """The board rows (one per route+direction) this rule watches."""
    rt = str(rule.get("route") or "")
    want = str(rule.get("direction") or "").upper()
    return [r for r in rows or [] if str(r.get("rt")) == rt and (not want or str(r.get("dir", "")).upper() == want)]


def watching(rule, rows, now):
    """Whether any bus this rule watches is due within its window."""
    w = window(rule)
    return any(0 <= (d["t"] - now) / 60 <= w for r in rows_for(rule, rows) for d in r.get("deps", []))


def _key(rule, dep):
    return (str(rule.get("id") or ""), str(dep.get("vid")), str(dep.get("trip") or ""))


def _reading(rule, row, dep, now, away_fn):
    """This bus's value for the rule: stops or whole minutes away, PASSED, or None."""
    if measure(rule) == "minutes":
        return max(0, int((dep["t"] - now) // 60))
    return away_fn(row, dep) if away_fn else None


class Tracker:
    """The last reading of every bus each rule watches, so a limit (or your stop)
    crossed between two checks is still caught. One per service; not thread-safe."""

    def __init__(self):
        self._buses = {}   # (rule id, vid, trip) -> {"v", "seen", "t", "fired", "row", "dep"}

    def step(self, rule, rows, now, away_fn=None):
        """[(row, dep, values)] to run *rule* for now. *away_fn(row, dep)* gives a
        bus's stops away, PASSED, or None without a position (stops rules only)."""
        lim, w, rid = limit(rule), window(rule), str(rule.get("id") or "")
        out, present = [], set()
        for row in rows_for(rule, rows):
            for dep in row.get("deps", []):
                mins = (dep["t"] - now) / 60
                if mins < -1 or not dep.get("vid"):
                    continue
                key = _key(rule, dep)
                present.add(key)
                s = self._buses.setdefault(key, {"v": None, "seen": 0, "fired": False})
                s.update(t=dep["t"], row=row, dep=dep)
                if mins > w or s["fired"]:
                    continue
                v = _reading(rule, row, dep, now, away_fn)
                if v is None:
                    continue
                if v == PASSED:
                    if dep["t"] - now <= DUE_SOON and self._was_outside(s, lim, now):
                        s["fired"] = True
                        out.append((row, dep, values(row, dep, 0, now, minutes=0)))
                    continue
                if v <= lim:
                    s["fired"] = True
                    stops = v if measure(rule) == "stops" else None
                    out.append((row, dep, values(row, dep, stops, now)))
                s["v"], s["seen"] = v, now
        for key in [k for k in self._buses if k[0] == rid and k not in present]:
            s = self._buses[key]
            # Its prediction is gone: it reached your stop if it was due by now.
            if not s["fired"] and s["t"] <= now + 60 and self._was_outside(s, lim, now):
                s["fired"] = True
                out.append((s["row"], s["dep"], values(s["row"], s["dep"], 0, now, minutes=0)))
            if now - max(s["seen"], s["t"]) > FORGET:
                del self._buses[key]
        return out

    @staticmethod
    def _was_outside(s, lim, now):
        return s["v"] is not None and s["v"] != PASSED and s["v"] > lim and now - s["seen"] <= RECENT

    def keep(self, rule_ids):
        """Forget the buses of rules that were deleted or turned off."""
        for key in [k for k in self._buses if k[0] not in rule_ids]:
            del self._buses[key]


def values(row, dep, away, now, minutes=None):
    mins = max(0, int((dep["t"] - now) // 60)) if minutes is None else minutes
    return {"route": dep.get("tag") or row.get("name") or row.get("rt", ""),
            "stops": "" if away is None else str(away), "minutes": str(mins),
            "headsign": row.get("headsign", ""), "stop": row.get("stop", "")}


def describe(rule):
    n = limit(rule)
    way = {"INBOUND": " inbound", "OUTBOUND": " outbound"}.get(str(rule.get("direction") or "").upper(), "")
    if measure(rule) == "minutes":
        where = "due at your stop" if n == 0 else ("1 minute away" if n == 1 else "%d minutes away" % n)
    else:
        where = "at your stop" if n == 0 else ("1 stop away" if n == 1 else "%d stops away" % n)
    return "A %s%s bus is %s" % (rule.get("route") or "?", way, where)


def validate(rule):
    if not str(rule.get("route") or "").strip():
        return "'route' is required"
    rule["route"] = str(rule["route"]).strip()
    by = str(rule.get("by") or "stops").lower()
    if by not in MEASURES:
        return "'by' must be stops or minutes"
    rule["by"] = by
    if by == "minutes":
        n = _int(rule.get("minutes"), None)
        if n is None or n < 0 or n > MAX_MINUTES:
            return "'minutes' must be 0 to %d" % MAX_MINUTES
        rule["minutes"] = n
        rule.pop("stops", None)
    else:
        n = _int(rule.get("stops"), None)
        if n is None or n < 0 or n > 30:
            return "'stops' must be 0 to 30"
        rule["stops"] = n
        rule.pop("minutes", None)
    d = str(rule.get("direction") or "").upper()
    if d not in DIRECTIONS:
        return "'direction' must be INBOUND, OUTBOUND or empty"
    rule["direction"] = d
    return None


def _examples():
    first = next(iter(route_options()), None)
    if not first:
        return []
    return [{"route": first, "direction": "", "by": "stops", "stops": 3,
             "event": {"type": "toast", "title": "PRT", "message": "The $route is $stops stops away",
                       "level": "info", "timeout": 20}},
            {"route": first, "direction": "", "by": "minutes", "minutes": 5,
             "event": {"type": "toast", "title": "PRT", "message": "The $route is $minutes min away",
                       "level": "info", "timeout": 20}}]


RULES = RuleStore(
    key="prt", label="PRT", path="cache/prt_rules.json", describe=describe,
    create_event="prt_bus_alert", examples=_examples(),
)
