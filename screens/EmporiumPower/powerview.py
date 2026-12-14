"""What the Power screen and its Home widgets say, from the Emporia service's data.

Kivy-free and pure, so it is unit-tested (tests/test_view.py). Nunito covers ASCII
only, so every string here is plain ASCII (cents, not the cent sign).
"""

import datetime

BALANCE_NAME = "Not on a circuit"     # Emporia's "Balance": mains minus every circuit
MAIN_NAMES = ("main", "")


# ── Numbers ─────────────────────────────────────────────────────────────────

def _num(value, default=0.0):
    try:
        f = float(value)
    except (TypeError, ValueError):
        return default
    return f if f == f else default


def watts_text(watts):
    w = _num(watts)
    return "{:.2f} kW".format(w / 1000.0) if w >= 1000 else "{:.0f} W".format(w)


def hero_power(watts):
    """('1.35', 'kW') or ('797', 'W') for the big number."""
    w = _num(watts)
    if w >= 1000:
        return "{:.2f}".format(w / 1000.0), "kW"
    return "{:.0f}".format(w), "W"


def money(value, approx=False):
    if value is None:
        return "$--"
    v = _num(value)
    text = "${:,.2f}".format(v) if v < 100 else "${:,.0f}".format(v)
    return ("~" + text) if approx else text


def kwh_text(kwh):
    k = _num(kwh)
    return "{:.1f} kWh".format(k) if k < 100 else "{:.0f} kWh".format(k)


def per_hour(watts, rate_cents):
    """'About 37 cents an hour' at the current draw, or '' without a rate."""
    rate = _num(rate_cents)
    if rate <= 0:
        return ""
    cents = _num(watts) / 1000.0 * rate
    if cents < 1:
        return "Under a cent an hour"
    if cents < 100:
        return "About {:.0f} cents an hour".format(cents)
    return "About ${:.2f} an hour".format(cents / 100.0)


def display_name(name):
    n = (name or "").strip()
    return BALANCE_NAME if n.lower() == "balance" else n


def clock(dt):
    hour = dt.hour % 12 or 12
    return "{}:{:02d} {}".format(hour, dt.minute, "AM" if dt.hour < 12 else "PM")


def hour_name(h):
    h = int(h) % 24
    return "Midnight" if h == 0 else ("Noon" if h == 12 else "{} {}".format(h % 12, "AM" if h < 12 else "PM"))


# ── Now ─────────────────────────────────────────────────────────────────────

def now_rows(rows, home_watts, limit=6):
    """The busiest circuits, with their share of the whole home, and the rest.

    Returns (rows, rest): rows = [{key, name, watts, text, share}], rest =
    (count, watts) of the circuits left out."""
    home = max(_num(home_watts), 1.0)
    out = []
    for r in rows or []:
        w = _num(r.get("watts"))
        out.append({"key": r.get("key"), "name": display_name(r.get("name")), "watts": w,
                    "text": watts_text(w), "share": max(0.0, min(1.0, w / home))})
    out.sort(key=lambda r: r["watts"], reverse=True)
    shown, rest = out[:limit], out[limit:]
    return shown, (len(rest), sum(r["watts"] for r in rest))


def rest_text(rest):
    count, watts = rest
    if not count:
        return ""
    noun = "circuit" if count == 1 else "circuits"
    return "{} more {}, {} together".format(count, noun, watts_text(watts))


def usual_now_text(watts, usual_kw):
    """Compare the draw now with this hour on a usual day."""
    if usual_kw is None or usual_kw <= 0:
        return ""
    ratio = _num(watts) / 1000.0 / usual_kw
    if ratio >= 1.5:
        return "{:.1f}x usual for this hour".format(ratio)
    if ratio <= 0.67:
        return "Below usual for this hour"
    return "About usual for this hour"


# ── Hourly and daily data ───────────────────────────────────────────────────

def group_hours(values, first, today):
    """Hourly kWh from Emporia (oldest first, starting at *first*, a local datetime)
    -> (today: list of kWh by hour so far, past: {date: [24 kWh]}). DST-safe: each
    value is placed by its own local hour."""
    today_hours = []
    past = {}
    if first is None:
        return today_hours, past
    for i, v in enumerate(values or []):
        at = (first + datetime.timedelta(hours=i)).astimezone()
        kwh = _num(v)
        if at.date() == today:
            while len(today_hours) <= at.hour:
                today_hours.append(0.0)
            today_hours[at.hour] = kwh
        elif at.date() < today:
            day = past.setdefault(at.date(), [0.0] * 24)
            day[at.hour] = kwh
    return today_hours, past


def usual_hours(past):
    """Average kWh for each hour of the day over the past days."""
    days = [d for d in (past or {}).values() if any(d)]
    if not days:
        return []
    return [sum(d[h] for d in days) / len(days) for h in range(24)]


def usual_by_now(past, now):
    """kWh a usual day had used by this time (whole hours plus this hour's share)."""
    return usual_so_far(usual_hours(past), now)


def usual_so_far(usual, now):
    if not usual or len(usual) < 24:
        return None
    return sum(usual[:now.hour]) + usual[now.hour] * (now.minute / 60.0)


def compare_text(today_kwh, usual_kwh):
    if usual_kwh is None or usual_kwh <= 0.05:
        return ""
    change = (_num(today_kwh) - usual_kwh) / usual_kwh
    if abs(change) < 0.05:
        return "About usual for this time of day"
    word = "Up" if change > 0 else "Down"
    return "{} {:.0f}% on a usual day by now".format(word, abs(change) * 100)


def busiest_hour(today_hours):
    """'Busiest hour: 2 AM, 3.9 kWh', or '' before there is one worth naming."""
    if not today_hours:
        return ""
    h = max(range(len(today_hours)), key=lambda i: today_hours[i])
    if today_hours[h] <= 0:
        return ""
    return "Busiest hour: {}, {}".format(hour_name(h), kwh_text(today_hours[h]))


def went_rows(today_by_key, names, limit=8):
    """Circuits by energy used today: [{key, name, kwh, cost, kwh_text, cost_text, frac}]."""
    rows = []
    for key, v in (today_by_key or {}).items():
        kwh = _num((v or {}).get("kwh"))
        if kwh <= 0.005:
            continue
        name = display_name(names.get(key) or names.get(tuple(key) if isinstance(key, list) else key)
                            or "Circuit")
        rows.append({"key": key, "name": name, "kwh": kwh, "cost": (v or {}).get("cost"),
                     "kwh_text": kwh_text(kwh),
                     "cost_text": money((v or {}).get("cost")) if (v or {}).get("cost") is not None else ""})
    rows.sort(key=lambda r: r["kwh"], reverse=True)
    top = rows[0]["kwh"] if rows else 1.0
    for r in rows:
        r["frac"] = r["kwh"] / top if top else 0.0
    return rows[:limit]


# ── The bill ────────────────────────────────────────────────────────────────

def billing_cycle(today, start_day=1):
    """(first day, days in the cycle, today's day number) for a cycle starting on
    *start_day* of each month (clamped to 1..28)."""
    sd = min(max(1, int(start_day or 1)), 28)
    if today.day >= sd:
        start = today.replace(day=sd)
    else:
        start = (today.replace(day=1) - datetime.timedelta(days=1)).replace(day=sd)
    nxt = start.replace(year=start.year + 1, month=1) if start.month == 12 else \
        start.replace(month=start.month + 1)
    return start, (nxt - start).days, (today - start).days + 1


def bill(cost, today, start_day=1):
    """{'so_far', 'projected', 'text', 'frac', 'day_text', 'end_text'} for this bill."""
    cost = cost or {}
    start, days, day = billing_cycle(today, start_day)
    end = start + datetime.timedelta(days=days - 1)
    month, proj = cost.get("month"), cost.get("projected")
    text = money(month) if proj is None else "{} of {}".format(money(month), money(proj, approx=True))
    return {"so_far": money(month), "projected": money(proj, approx=True), "text": text,
            "frac": max(0.0, min(1.0, day / float(days))), "day_text": "Day {} of {}".format(day, days),
            "end_text": "{} {}".format(end.strftime("%b"), end.day)}


# ── History ─────────────────────────────────────────────────────────────────

DAY_ABBR = ("Mo", "Tu", "We", "Th", "Fr", "Sa", "Su")


def day_label(date, today):
    return "Today" if date == today else DAY_ABBR[date.weekday()]


def history_stats(vals, dates, today, rate_cents):
    """Totals, the usual day (complete days only) and the biggest day."""
    vals = [_num(v) for v in vals or []]
    rate = _num(rate_cents) / 100.0
    total = sum(vals)
    done = [(v, d) for v, d in zip(vals, dates or []) if d != today and v > 0]
    usual = sum(v for v, _ in done) / len(done) if done else None
    out = {"total": total, "total_text": kwh_text(total),
           "cost_text": money(total * rate) if rate else "",
           "usual": usual, "usual_text": kwh_text(usual) if usual else "--",
           "usual_sub": "About {} a day".format(money(usual * rate)) if usual and rate else "",
           "big_text": "--", "big_sub": ""}
    if done:
        v, d = max(done, key=lambda x: x[0])
        out["big_text"] = "{}, {:.0f} kWh".format(d.strftime("%a"), v)
        ratio = v / usual if usual else 0
        sub = "{:.1f}x a usual day".format(ratio) if ratio >= 1.15 else "About a usual day"
        out["big_sub"] = (money(v * rate) + ", " + sub) if rate else sub
        out["big_date"] = d
    return out


# ── One circuit ─────────────────────────────────────────────────────────────

def share_text(part, whole):
    p, w = _num(part), _num(whole)
    if w <= 0 or p <= 0:
        return ""
    pct = p / w * 100
    return "Under 1% of the bill" if pct < 1 else "{:.0f}% of the bill".format(pct)


def run_text(run, now_ts):
    """'Running for 25 min', 'Last ran 1:04 to 2:51 AM', or ''."""
    if not run:
        return ""
    start, end = run.get("start"), run.get("end")
    if start and not end:
        mins = max(1, int((now_ts - start) / 60))
        return "Running for {}".format(minutes_text(mins))
    if start and end:
        a = datetime.datetime.fromtimestamp(start)
        b = datetime.datetime.fromtimestamp(end)
        day = "" if b.date() == datetime.datetime.fromtimestamp(now_ts).date() else \
            (" yesterday" if (datetime.datetime.fromtimestamp(now_ts).date() - b.date()).days == 1
             else " on " + b.strftime("%a"))
        sa, sb = clock(a), clock(b)
        if sa[-2:] == sb[-2:]:
            sa = sa[:-3]
        return "Last ran {} to {}{}".format(sa, sb, day)
    return ""


def minutes_text(mins):
    m = int(mins)
    if m < 60:
        return "{} min".format(m)
    h, m = divmod(m, 60)
    return "{}h {}m".format(h, m) if m else "{}h".format(h)


# ── Runs: when a circuit goes busy, then quiet ──────────────────────────────

RUN_WATTS = 30.0        # busy above this
RUN_QUIET = 300         # quiet this long (s) before a run counts as finished
RUN_MIN = 120           # runs shorter than this (s) are ignored


def run_step(state, watts, now, limit=RUN_WATTS, quiet=RUN_QUIET, min_run=RUN_MIN):
    """Advance one circuit's run tracker by one reading.

    *state* is a small dict (``start``: when it went busy, ``quiet_from``: when it
    last dropped below the limit), kept by the caller. Returns ``(state, finished)``
    where *finished* is ``{"start", "end", "minutes"}`` the one time a run of at
    least *min_run* seconds has been quiet for *quiet* seconds, else None. Pauses
    shorter than *quiet* (a dishwasher between cycles) stay part of the run.
    """
    state = dict(state or {})
    busy = _num(watts) >= _num(limit, RUN_WATTS)
    if busy:
        if state.get("start") is None:
            state["start"] = now
        state["quiet_from"] = None
        return state, None
    start = state.get("start")
    if start is None:
        return state, None
    if state.get("quiet_from") is None:
        state["quiet_from"] = now
    if now - state["quiet_from"] < quiet:
        return state, None
    end = state["quiet_from"]
    state = {"start": None, "quiet_from": None}
    if end - start < min_run:
        return state, None
    return state, {"start": start, "end": end, "minutes": max(1, int(round((end - start) / 60.0)))}
