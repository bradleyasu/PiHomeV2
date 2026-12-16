"""What the Pi-hole screen shows, from what the Pi-hole API returns.

Kivy-free, tested headlessly (tests/test_view.py). Reads the v6 shapes and,
where the old screen did, the v5 ones.
"""

import datetime

PAUSES = [("5 min", 300), ("30 min", 1800), ("1 hr", 3600)]
ADD_SECONDS = 1800
ALLOW_HOUR = 3600


def num(x):
    try:
        return "{:,}".format(int(x))
    except (TypeError, ValueError):
        return "--"


def stats(summary):
    """{total, blocked, percent, cached_pct, clients, listed} from a summary."""
    s = summary or {}
    q = s.get("queries") if isinstance(s.get("queries"), dict) else {}
    total = q.get("total", s.get("dns_queries_today"))
    blocked = q.get("blocked", s.get("ads_blocked_today"))
    pct = q.get("percent_blocked", s.get("ads_percentage_today"))
    cached = q.get("cached")
    clients = (s.get("clients") or {}).get("active") if isinstance(s.get("clients"), dict) \
        else s.get("unique_clients")
    gravity = s.get("gravity") if isinstance(s.get("gravity"), dict) else {}
    listed = gravity.get("domains_being_blocked", s.get("domains_being_blocked"))
    cached_pct = None
    try:
        if cached is not None and total:
            cached_pct = 100.0 * float(cached) / float(total)
    except (TypeError, ValueError):
        cached_pct = None
    return {"total": total, "blocked": blocked, "percent": pct, "cached_pct": cached_pct,
            "clients": clients, "listed": listed}


def stat_tiles(st):
    """[(label, value, sub, tone)] for the four numbers."""
    try:
        pct = "%.1f%%" % float(st["percent"])
    except (TypeError, ValueError):
        pct = "--"
    cached = "--" if st["cached_pct"] is None else "%d%%" % round(st["cached_pct"])
    return [("QUERIES", num(st["total"]), "last 24 h", "text"),
            ("BLOCKED", pct, "%s queries" % num(st["blocked"]), "accent"),
            ("FROM CACHE", cached, "answered here", "text"),
            ("DEVICES", num(st["clients"]), "active", "text")]


def blocking_state(result):
    """(state, seconds_left): state is 'on', 'paused' or 'unknown'."""
    val = (result or {}).get("blocking")
    if isinstance(val, bool):
        state = "on" if val else "paused"
    elif isinstance(val, str):
        state = {"enabled": "on", "disabled": "paused"}.get(val.lower(), "unknown")
    else:
        state = "unknown"
    timer = (result or {}).get("timer")
    try:
        left = max(0, int(round(float(timer)))) if timer is not None else None
    except (TypeError, ValueError):
        left = None
    return state, left


def clock(seconds):
    seconds = max(0, int(seconds))
    h, rest = divmod(seconds, 3600)
    m, s = divmod(rest, 60)
    return "%d:%02d:%02d" % (h, m, s) if h else "%d:%02d" % (m, s)


def length(seconds):
    m = int(round(seconds / 60.0))
    if m < 60:
        return "%d min" % m
    h, m = divmod(m, 60)
    return ("%d hr" % h) if not m else ("%d hr %d min" % (h, m))


def status(state, left, reachable=True):
    """(text, tone) for the header."""
    if not reachable:
        return "Can't reach it", "danger"
    if state == "on":
        return "Blocking", "good"
    if state == "paused":
        return ("Paused, %s left" % clock(left)) if left else "Paused", "warn"
    return "", "muted"


def hourly(history, hours=24):
    """[(hour start datetime, blocked, total)] from 10-minute buckets, oldest first."""
    buckets = {}
    for h in history or []:
        try:
            k = int(h["timestamp"]) // 3600
        except (KeyError, TypeError, ValueError):
            continue
        b = buckets.setdefault(k, [0, 0])
        b[0] += int(h.get("blocked") or 0)
        b[1] += int(h.get("total") or 0)
    keys = sorted(buckets)[-hours:]
    return [(datetime.datetime.fromtimestamp(k * 3600), buckets[k][0], buckets[k][1]) for k in keys]


def hour_name(dt):
    h = dt.hour % 12 or 12
    return "%d%s" % (h, "am" if dt.hour < 12 else "pm")


def busiest(rows):
    if not rows:
        return ""
    best = max(rows, key=lambda r: r[1])
    return "busiest %s at %s" % (num(best[1]), hour_name(best[0]))


def ago(ts, now):
    try:
        d = max(0, int(now - float(ts)))
    except (TypeError, ValueError):
        return ""
    if d < 60:
        return "just now"
    if d < 3600:
        return "%d min ago" % (d // 60)
    if d < 86400:
        return "%d hr ago" % (d // 3600)
    return "%d days ago" % (d // 86400)


def device_name(client):
    """A query or top-list client ({name, ip}) as a short name."""
    c = client or {}
    name = (c.get("name") or "").strip() or (c.get("ip") or "").strip() or "A device"
    for suffix in (".lan", ".local", ".home", ".localdomain"):
        if name.lower().endswith(suffix):
            name = name[: -len(suffix)]
    return name


def recent_rows(queries, now, allowed=(), limit=6):
    """Recently blocked domains, newest first, each once: {domain, sub, allowed}."""
    rows, seen = [], set()
    for q in sorted(queries or [], key=lambda x: -(x.get("time") or 0)):
        d = q.get("domain")
        if not d or d in seen:
            continue
        seen.add(d)
        rows.append({"domain": d, "sub": "%s, %s" % (device_name(q.get("client")), ago(q.get("time"), now)),
                     "allowed": d in allowed})
        if len(rows) >= limit:
            break
    return rows


def top_rows(domains, limit=7):
    rows = [(d.get("domain"), int(d.get("count") or 0)) for d in domains or [] if d.get("domain")]
    rows = rows[:limit]
    top = max([c for _, c in rows] or [1]) or 1
    return [{"domain": d, "count": num(c), "frac": c / float(top)} for d, c in rows]


def device_rows(clients, limit=6):
    """Busiest devices, the same name merged (one device can have two addresses)."""
    merged = {}
    for c in clients or []:
        name = device_name(c)
        merged[name] = merged.get(name, 0) + int(c.get("count") or 0)
    rows = sorted(merged.items(), key=lambda kv: -kv[1])[:limit]
    top = max([c for _, c in rows] or [1]) or 1
    return [{"name": n, "count": num(c), "frac": c / float(top)} for n, c in rows]


def allow_sub(domain, queries, now):
    """Who asked for a blocked domain, and when, for the allow sheet."""
    hits = [q for q in queries or [] if q.get("domain") == domain]
    if not hits:
        return "Blocked recently"
    last = max(hits, key=lambda q: q.get("time") or 0)
    return "Blocked %s, from %s" % (ago(last.get("time"), now), device_name(last.get("client")))


def due(allowed, now):
    """Domains whose 'allow for an hour' has run out: [(domain, until)]."""
    return [(d, t) for d, t in (allowed or {}).items() if t and t <= now]


def is_enabled(value):
    return str(value or "").strip().lower() in ("1", "true", "yes", "on")
