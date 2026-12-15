"""What the Calendar screen and its Home widgets show, as plain data.

Kivy-free and pure, so it is unit-tested (``tests/test_view.py``). The screen
builds its pages from these dicts; the Home providers send them as payloads.

Events come from ``calstore.read_events_cache()`` as dicts with ISO ``start`` /
``end`` strings. ``occurrences()`` turns them into one list of occurrences with
real datetimes, merging an event that two calendars both list (two holiday
feeds, a shared family event) into one occurrence that remembers both colours.

All text is ASCII: the screen's font (Nunito) has no en dash, bullet or ellipsis.
"""

from datetime import date, datetime, timedelta

DOW = ["MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN"]
DAY_NAMES = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
MONTHS = ["", "January", "February", "March", "April", "May", "June", "July", "August",
          "September", "October", "November", "December"]
DEFAULT_COLOR = "7FB5F0"
AGENDA_DAYS = 7
REMIND_CHOICES = (None, 0, 5, 15, 30)  # the event sheet's "Remind me": usual, off, minutes
REMIND_LABELS = ("Usual", "Off", "5 min", "15 min", "30 min")


# ── Parsing and merging ─────────────────────────────────────────────────────

def _parse(value, tz):
    try:
        dt = datetime.fromisoformat(value or "")
    except (TypeError, ValueError):
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=tz)
    return dt


def _hex(value):
    h = (value or "").strip().lstrip("#")
    return h.upper() if len(h) == 6 and all(c in "0123456789abcdefABCDEF" for c in h) else DEFAULT_COLOR


def occurrences(events, tz):
    """Cached event dicts -> sorted occurrences, duplicates merged.

    Each occurrence: ``key`` (``uid|start``, what reminders and overrides use),
    ``title``, ``location``, ``notes``, ``start``/``end`` (aware datetimes; an
    all-day ``end`` is the exclusive midnight after its last day), ``all_day``,
    ``colors`` and ``calendars`` (one per calendar that lists it), ``color``.
    """
    merged = {}
    order = []
    for ev in events or []:
        if not isinstance(ev, dict):
            continue
        start = _parse(ev.get("start"), tz)
        if start is None:
            continue
        all_day = bool(ev.get("all_day"))
        end = _parse(ev.get("end"), tz) or start
        if all_day:
            start = start.replace(hour=0, minute=0, second=0, microsecond=0)
            end = end.replace(hour=0, minute=0, second=0, microsecond=0)
            if end <= start:
                end = start + timedelta(days=1)
        elif end < start:
            end = start
        title = " ".join(str(ev.get("title") or "").split()) or "(no title)"
        ident = (title.casefold(), start, all_day)
        color, cal = _hex(ev.get("color")), str(ev.get("calendar_name") or "").strip()
        occ = merged.get(ident)
        if occ is None:
            occ = {"key": "{}|{}".format(ev.get("uid", ""), ev.get("start", "")),
                   "title": title, "location": str(ev.get("location") or "").strip(),
                   "notes": str(ev.get("description") or "").strip(),
                   "start": start, "end": end, "all_day": all_day, "colors": [], "calendars": []}
            merged[ident] = occ
            order.append(occ)
        if color not in occ["colors"]:
            occ["colors"].append(color)
        if cal and cal not in occ["calendars"]:
            occ["calendars"].append(cal)
        if not occ["location"]:
            occ["location"] = str(ev.get("location") or "").strip()
        if not occ["notes"]:
            occ["notes"] = str(ev.get("description") or "").strip()
    for occ in order:
        occ["color"] = occ["colors"][0] if occ["colors"] else DEFAULT_COLOR
    order.sort(key=lambda o: (o["start"], not o["all_day"], o["title"].casefold()))
    return order


# ── Words ───────────────────────────────────────────────────────────────────

def clock(dt, meridiem=True):
    text = dt.strftime("%I:%M").lstrip("0")
    return text + (" " + dt.strftime("%p") if meridiem else "")


def span_text(occ):
    """2:30 to 3:15 PM / 11:30 AM to 12:15 PM / All day / All day, to Fri."""
    s, e = occ["start"], occ["end"]
    if occ["all_day"]:
        last = (e - timedelta(days=1)).date()
        if last <= s.date():
            return "All day"
        return "All day, to " + short_day(last, s.date())
    if e <= s:
        return clock(s)
    if e.date() != s.date():
        return "{} to {} {}".format(clock(s), short_day(e.date(), s.date()), clock(e))
    same = s.strftime("%p") == e.strftime("%p")
    return "{} to {}".format(clock(s, meridiem=not same), clock(e))


def short_day(d, today):
    days = (d - today).days
    if days == 0:
        return "today"
    if days == 1:
        return "tomorrow"
    if 1 < days < 7:
        return DAY_NAMES[d.weekday()][:3]
    return "{} {}".format(MONTHS[d.month][:3], d.day)


def day_heading(d, today):
    """TODAY / TOMORROW / WEDNESDAY, and the date beside it."""
    days = (d - today).days
    name = "TODAY" if days == 0 else "TOMORROW" if days == 1 else DAY_NAMES[d.weekday()].upper()
    date_text = "{} {}".format(DAY_NAMES[d.weekday()][:3], d.day) if days == 1 else \
        "{} {}".format(MONTHS[d.month][:3], d.day)
    return name, date_text


def is_live(occ, now):
    return occ["start"] <= now < occ["end"]


def until_text(occ, now):
    """in 45 min / in 3 hr / now, until 3:15 / tomorrow / Tue / Dec 28."""
    if is_live(occ, now):
        return "now" if occ["all_day"] else "now, until " + clock(occ["end"], meridiem=False)
    mins = (occ["start"] - now).total_seconds() / 60.0
    if occ["start"].date() == now.date() and not occ["all_day"]:
        if mins < 90:
            return "in {} min".format(max(1, int(round(mins))))
        return "in {} hr".format(int(round(mins / 60.0)))
    return short_day(occ["start"].date(), now.date())


def soon(occ, now):
    """A tag of at most four characters for how soon it starts: Now 45m 3h Tue."""
    if is_live(occ, now):
        return "All" if occ["all_day"] else "Now"
    if occ["all_day"]:
        days = (occ["start"].date() - now.date()).days
        return "Tmrw" if days == 1 else DAY_NAMES[occ["start"].weekday()][:3]
    mins = (occ["start"] - now).total_seconds() / 60.0
    if occ["start"].date() == now.date():
        if mins < 90:
            return "{}m".format(max(1, int(round(mins))))
        return "{}h".format(int(round(mins / 60.0)))
    days = (occ["start"].date() - now.date()).days
    return "Tmrw" if days == 1 else DAY_NAMES[occ["start"].weekday()][:3]


def calendars_text(occ):
    return " and ".join(occ["calendars"]) if occ["calendars"] else ""


def sub_text(occ, include_calendar=True):
    """The quiet line under a title: Work  -  Frick Park."""
    bits = []
    if include_calendar and occ["calendars"]:
        bits.append(calendars_text(occ))
    if occ["location"]:
        bits.append(occ["location"].split("\n")[0].split(",")[0].strip())
    return "  -  ".join(b for b in bits if b)


# ── Agenda ──────────────────────────────────────────────────────────────────

def _covers(occ, d):
    """Whether the occurrence falls on local date ``d``."""
    if occ["all_day"]:
        return occ["start"].date() <= d < occ["end"].date()
    return occ["start"].date() == d


def agenda(occs, now, days=AGENDA_DAYS):
    """The Agenda tab: the event to hero, the rest of today, the next few days.

    ``next`` is the event happening now, else the next one to start (today or
    later); ``later`` are today's other timed events still to come; ``done``
    the titles of today's finished ones; ``all_day`` today's all-day titles;
    ``days`` the following days, each {name, date, all_day: [...], rows: [...]}.
    """
    today = now.date()
    timed_today = [o for o in occs if not o["all_day"] and o["start"].date() == today]
    upcoming = [o for o in occs if not o["all_day"] and o["end"] > now
                and o["start"].date() <= today + timedelta(days=days)]
    live = [o for o in upcoming if is_live(o, now)]
    nxt = live[0] if live else (min(upcoming, key=lambda o: o["start"]) if upcoming else None)
    later = [o for o in timed_today if o["start"] > now and o is not nxt]
    done = [o["title"] for o in timed_today if o["end"] <= now]
    all_day = [o for o in occs if o["all_day"] and _covers(o, today)]
    out_days = []
    for i in range(1, days + 1):
        d = today + timedelta(days=i)
        rows = [o for o in occs if not o["all_day"] and o["start"].date() == d and o is not nxt]
        starts = [o for o in occs if o["all_day"] and o["start"].date() == d]
        if rows or starts:
            name, date_text = day_heading(d, today)
            out_days.append({"date": d, "name": name, "date_text": date_text,
                             "all_day": starts, "rows": rows})
    return {"next": nxt, "later": later, "done": done, "all_day": all_day, "days": out_days}


def hero_text(occ, now):
    """The Agenda hero's kicker and big number: (kicker, number, unit)."""
    if occ is None:
        return "NOTHING COMING UP", "", ""
    if is_live(occ, now):
        return "HAPPENING NOW", "Now", ""
    mins = (occ["start"] - now).total_seconds() / 60.0
    if occ["start"].date() == now.date():
        if mins < 90:
            return "NEXT UP", str(max(1, int(round(mins)))), "min"
        hours = int(round(mins / 60.0))
        return "NEXT UP", str(hours), "hr" if hours == 1 else "hrs"
    days = (occ["start"].date() - now.date()).days
    if days == 1:
        return "NEXT UP", "Tmrw", clock(occ["start"])
    return "NEXT UP", DAY_NAMES[occ["start"].weekday()][:3], clock(occ["start"])


def later_line(ag):
    """The quiet line at the foot of Later today."""
    bits = []
    if ag["done"]:
        bits.append("Done: " + ", ".join(ag["done"][:3]) + ("..." if len(ag["done"]) > 3 else ""))
    if ag["all_day"]:
        bits.append("All day: " + ", ".join(o["title"] for o in ag["all_day"][:2]))
    return "  -  ".join(bits)


# ── Week ────────────────────────────────────────────────────────────────────

def week_start(d):
    """Sunday on or before ``d``."""
    return d - timedelta(days=(d.weekday() + 1) % 7)


def week_label(start):
    end = start + timedelta(days=6)
    if start.month == end.month:
        return "{} {} to {}".format(MONTHS[start.month][:3], start.day, end.day)
    return "{} {} to {} {}".format(MONTHS[start.month][:3], start.day, MONTHS[end.month][:3], end.day)


def week(occs, start, now):
    """Seven columns of cards, Sunday first, and the all-day bars across them.

    Column: {date, dow, num, today, past, events: [occ...], now_at}. ``now_at``
    is the index in today's list where the now line goes (None elsewhere).
    Bar: {occ, col, span}: an all-day event's first column and how many it covers.
    """
    days = [start + timedelta(days=i) for i in range(7)]
    today = now.date()
    cols = []
    for d in days:
        evs = [o for o in occs if not o["all_day"] and o["start"].date() == d]
        now_at = None
        if d == today:
            now_at = next((i for i, o in enumerate(evs) if o["start"] > now), len(evs))
        cols.append({"date": d, "dow": DOW[d.weekday()], "num": d.day, "today": d == today,
                     "past": d < today, "events": evs, "now_at": now_at})
    bars = []
    for o in occs:
        if not o["all_day"]:
            continue
        first = max(o["start"].date(), days[0])
        last = min((o["end"] - timedelta(days=1)).date(), days[-1])
        if first > last:
            continue
        bars.append({"occ": o, "col": (first - days[0]).days, "span": (last - first).days + 1})
    return cols, bars


def bar_rows(bars, lanes=2):
    """Pack all-day bars into at most ``lanes`` rows without overlaps; the rest
    are counted per column. Returns (rows: [[bar...]], hidden: {col: n})."""
    rows, hidden = [[] for _ in range(lanes)], {}
    for b in sorted(bars, key=lambda b: (b["col"], -b["span"])):
        cols = set(range(b["col"], b["col"] + b["span"]))
        for row in rows:
            if all(not cols & set(range(x["col"], x["col"] + x["span"])) for x in row):
                row.append(b)
                break
        else:
            for c in cols:
                hidden[c] = hidden.get(c, 0) + 1
    return [r for r in rows if r], hidden


def is_done(occ, now):
    return occ["end"] <= now


# ── Month ───────────────────────────────────────────────────────────────────

def month_label(first):
    return "{} {}".format(MONTHS[first.month], first.year)


def shift_month(d, step):
    m = d.month - 1 + step
    return date(d.year + m // 12, m % 12 + 1, 1)


def month(occs, first, today, selected, dots=3):
    """The month grid: 5 or 6 weeks of cells, Sunday first.

    Cell: {date, num, in_month, today, past, selected, colors (up to ``dots``),
    more (how many beyond), multi (an all-day event spanning several days covers
    it), count}.
    """
    start = week_start(first)
    last = shift_month(first, 1) - timedelta(days=1)
    weeks = ((last - start).days // 7) + 1
    cells = []
    for i in range(weeks * 7):
        d = start + timedelta(days=i)
        evs = [o for o in occs if _covers(o, d)]
        colors = [o["color"] for o in evs]
        multi = any(o["all_day"] and (o["end"] - o["start"]).days > 1 for o in evs)
        cells.append({"date": d, "num": d.day, "in_month": d.month == first.month,
                      "today": d == today, "past": d < today, "selected": d == selected,
                      "colors": colors[:dots], "more": max(0, len(colors) - dots),
                      "multi": multi, "count": len(evs)})
    return cells


def day_list(occs, d):
    """One day's events for the Month side panel: all-day first, then by time."""
    all_day = [o for o in occs if o["all_day"] and _covers(o, d)]
    timed = [o for o in occs if not o["all_day"] and o["start"].date() == d]
    return all_day, timed


def day_kicker(d, today):
    days = (d - today).days
    if days == 0:
        return "TODAY"
    if days == 1:
        return "TOMORROW"
    if days == -1:
        return "YESTERDAY"
    if days > 1:
        return "IN {} DAYS".format(days)
    return "{} DAYS AGO".format(-days)


def day_title(d):
    return "{}, {} {}".format(DAY_NAMES[d.weekday()], MONTHS[d.month][:3], d.day)


# ── The event sheet and reminders ───────────────────────────────────────────

def when_text(occ, now):
    """Today, 2:30 to 3:15 PM  -  in 45 min"""
    day = short_day(occ["start"].date(), now.date())
    day = day[0].upper() + day[1:]
    span = span_text(occ)
    if occ["all_day"]:
        head = "{}, {}".format(day, span[0].lower() + span[1:])
    else:
        head = "{}, {}".format(day, span)
    if occ["end"] <= now:
        return head + "  -  finished"
    return head + "  -  " + until_text(occ, now)


def leads_for(occ, leads, overrides):
    """The reminder lead times (minutes) for one occurrence: its own choice from
    the event sheet if it has one (0 = none), else the usual ones."""
    if occ.get("all_day"):
        return []
    if overrides and occ["key"] in overrides:
        try:
            m = int(overrides[occ["key"]])
        except (TypeError, ValueError):
            m = 0
        return [m] if m > 0 else []
    return sorted({m for m in leads if m > 0}, reverse=True)


def remind_index(occ, overrides):
    """Which ``REMIND_CHOICES`` option is lit: its own choice, else Usual."""
    if overrides and occ["key"] in overrides:
        try:
            m = int(overrides[occ["key"]])
        except (TypeError, ValueError):
            m = 0
        return REMIND_CHOICES.index(m) if m in REMIND_CHOICES else 0
    return 0


def usual_text(leads):
    ms = sorted({m for m in leads if m > 0}, reverse=True)
    if not ms:
        return "Usual is no reminder. A choice here is for this event only."
    when = "{} minutes".format(ms[0]) if len(ms) == 1 else "{} and {} minutes".format(
        ", ".join(str(m) for m in ms[:-1]), ms[-1])
    return "Usual is {} before. A choice here is for this event only.".format(when)


def next_reminder(occ, now, leads, overrides=None):
    """The next time a reminder for it will show, or None."""
    times = [occ["start"] - timedelta(minutes=m) for m in leads_for(occ, leads, overrides)]
    times = [t for t in times if t > now]
    return min(times) if times else None


def reminder_line(occ, now, leads, overrides=None):
    t = next_reminder(occ, now, leads, overrides)
    if occ["all_day"]:
        return "All-day events have no reminder"
    if occ["start"] <= now:
        return "Already started"
    if t is None:
        return "No reminder for this one"
    if t.date() == now.date():
        return "Next reminder at " + clock(t)
    return "Next reminder {} at {}".format(short_day(t.date(), now.date()), clock(t))


def reminder_card(ev, lead, now):
    """What the reminder card shows for a cached event dict fired ``lead``
    minutes ahead: kicker, title, line, minutes left (for the ring) and frac."""
    tz = now.tzinfo
    occ = occurrences([ev], tz)
    occ = occ[0] if occ else None
    if occ is None:
        return {"kicker": "COMING UP", "title": "Event", "line": "", "minutes": lead, "frac": 1.0,
                "color": DEFAULT_COLOR}
    mins = max(0, int(round((occ["start"] - now).total_seconds() / 60.0)))
    line = span_text(occ)
    if occ["location"]:
        line += "  -  " + occ["location"].split("\n")[0].split(",")[0].strip()
    kicker = "COMING UP"
    if occ["calendars"]:
        kicker += "  -  " + calendars_text(occ).upper()
    return {"kicker": kicker, "title": occ["title"], "line": line, "minutes": mins,
            "frac": max(0.0, min(1.0, mins / float(max(lead, 1)))), "color": occ["color"]}


# ── Home ────────────────────────────────────────────────────────────────────

def _lead(occ, now):
    return {"text": soon(occ, now), "color": "#" + occ["color"]}


def upcoming(occs, now, days=AGENDA_DAYS):
    """Events not yet over within ``days``: live first, then by start; all-day
    events after the timed ones of the same day."""
    horizon = now + timedelta(days=days)
    out = [o for o in occs if o["end"] > now and o["start"] <= horizon]
    out.sort(key=lambda o: (not is_live(o, now) or o["all_day"], o["start"].date(),
                            o["all_day"], o["start"]))
    return out


def next_chip(occs, now):
    """``list`` payload: the next event, led by how soon; the peek lists five."""
    ups = upcoming(occs, now)
    if not ups:
        return {"key": "NEXT", "rows": [], "empty": "Nothing this week"}
    first = ups[0]
    rows = []
    for o in ups[:5]:
        value = span_text(o) if o["all_day"] else clock(o["start"])
        if not o["all_day"] and o["start"].date() != now.date():
            value = short_day(o["start"].date(), now.date()).capitalize() + " " + clock(o["start"])
        rows.append({"lead": _lead(o, now), "label": o["title"], "value": value})
    chip_row = {"label": first["title"], "value": until_text(first, now)}
    return {"key": "NOW" if is_live(first, now) and not first["all_day"] else "NEXT",
            "lead": _lead(first, now), "rows": [chip_row] + rows[1:], "tone": "accent"}


def panel(occs, now):
    """``panel`` payload: how soon the next event is, what and where, then the
    three after it. Hides when nothing is coming up this week."""
    ups = [o for o in upcoming(occs, now) if not o["all_day"]]
    if not ups:
        ups = upcoming(occs, now)
    if not ups:
        return {"key": "UP NEXT", "title": "Nothing this week",
                "subtitle": "Enjoy the quiet", "hide": True}
    first = ups[0]
    _kick, hero, unit = hero_text(first, now)
    sub = span_text(first) if (first["start"].date() == now.date() or first["all_day"]) else \
        "{}, {}".format(short_day(first["start"].date(), now.date()).capitalize(), span_text(first))
    if first["location"]:
        sub += ", " + first["location"].split("\n")[0].split(",")[0].strip()
    out = {"key": "UP NEXT", "hero": hero, "hero_unit": unit if len(unit) <= 6 else "",
           "title": first["title"], "subtitle": sub, "lead": None}
    if is_live(first, now):
        out["badge"] = {"text": "Now", "tone": "good"}
    elif first["start"].date() == now.date():
        out["badge"] = {"text": until_text(first, now).capitalize(), "tone": "good"}
    rows = []
    for o in [x for x in upcoming(occs, now) if x is not first][:3]:
        # The lead already says the day (Tmrw, Wed), so no sub line.
        rows.append({"lead": _lead(o, now), "label": o["title"],
                     "value": "All day" if o["all_day"] else clock(o["start"])})
    out["rows"] = rows
    return out
