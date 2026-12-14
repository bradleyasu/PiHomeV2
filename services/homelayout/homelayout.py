"""Which home widgets are placed on the context strip, per mode, and in what order.

Layouts live in ``cache/home_layout.json`` (gitignored)::

    {
        "version": 2,
        "slots": 4,
        "active": "default",
        "layouts": {"default": ["calendar.next", "bambu.print"], "night": []},
        "schedule": {"morning": "06:00-09:00", "evening": "18:00-22:00",
                     "night": "22:00-06:00"},
        "override": {"mode": "night", "until": 1765515600}
    }

With no file the strip is filled with the first ``slots`` registered widgets by
priority, skipping ones that still need setup, and nothing is written until the
user first edits (edit mode or the ``home_*`` events).

Modes: ``default``, ``morning``, ``evening`` and ``night``. The mode on screen is, in order:
a manual ``override`` that hasn't expired, the ``schedule`` window containing
the current time, then ``active``. A mode with no saved list shows the default
list, so the stock schedule changes nothing until a mode is customised; the first
edit of a mode starts from a copy of the default list.

Version 1 files predate ``evening``: reading one adds the stock evening window
to its schedule (unless the schedule was cleared), and the next write saves it
as version 2.

An id whose screen has been removed is skipped when placing chips but kept in the
file, so reinstalling the screen brings the chip back.

Every change goes through this module, so touch editing and the events (and a
future web editor) share one code path. Listeners are called after each write.

Kivy-free; unit-tested in ``services/homelayout/test_homelayout.py``.
"""

import copy
import json
import os
import time
from datetime import datetime, timedelta

from util.homewidgets import HOME_WIDGETS, STATUS_NEEDS_SETUP
from util.phlog import PIHOME_LOGGER

LAYOUT_FILE = "cache/home_layout.json"
DEFAULT_SLOTS = 4
MAX_SLOTS = 4
DEFAULT_MODE = "default"
MODES = ("default", "morning", "evening", "night")
MODE_LABELS = {"default": "Default", "morning": "Morning", "evening": "Evening", "night": "Night"}
DEFAULT_SCHEDULE = {"morning": "06:00-09:00", "evening": "18:00-22:00", "night": "22:00-06:00"}
LAYOUT_VERSION = 2


def upgrade(data):
    """Bring a parsed layout file up to LAYOUT_VERSION in place; return it."""
    try:
        version = int(data.get("version", 1))
    except (TypeError, ValueError):
        version = 1
    if version < 2:
        schedule = data.get("schedule")
        if isinstance(schedule, dict) and schedule and "evening" not in schedule:
            schedule["evening"] = DEFAULT_SCHEDULE["evening"]
    data["version"] = LAYOUT_VERSION
    return data


class LayoutError(Exception):
    """A rejected change. ``code`` is the HTTP-style status the events return."""

    def __init__(self, code, message):
        super().__init__(message)
        self.code = code
        self.message = message


# ── Schedule (pure) ──

def parse_window(text):
    """'22:00-06:00' -> (1320, 360) minutes of the day, or None if malformed."""
    try:
        start, end = str(text).split("-")
        out = []
        for part in (start, end):
            h, m = part.strip().split(":")
            h, m = int(h), int(m)
            if not (0 <= h < 24 and 0 <= m < 60):
                return None
            out.append(h * 60 + m)
        return tuple(out) if out[0] != out[1] else None
    except (ValueError, AttributeError):
        return None


def in_window(window, minute):
    start, end = window
    if start < end:
        return start <= minute < end
    return minute >= start or minute < end      # wraps past midnight


def scheduled_mode(schedule, now):
    """The mode whose window contains *now* (a datetime), else None."""
    minute = now.hour * 60 + now.minute
    for mode in MODES:
        window = parse_window((schedule or {}).get(mode, ""))
        if window and in_window(window, minute):
            return mode
    return None


def next_boundary(schedule, now):
    """The next datetime after *now* at which any schedule window starts or ends."""
    best = None
    for text in (schedule or {}).values():
        window = parse_window(text)
        if not window:
            continue
        for minute in window:
            t = now.replace(hour=minute // 60, minute=minute % 60, second=0, microsecond=0)
            if t <= now:
                t += timedelta(days=1)
            if best is None or t < best:
                best = t
    return best


def validate_schedule(schedule):
    if not isinstance(schedule, dict):
        raise LayoutError(400, "'schedule' must be an object like {\"night\": \"22:00-06:00\"}")
    clean = {}
    for mode, text in schedule.items():
        if mode not in MODES or mode == DEFAULT_MODE:
            raise LayoutError(400, f"schedule mode must be one of: morning, evening, night "
                                   f"(got '{mode}')")
        if text in (None, ""):
            continue                      # empty clears that mode's window
        if parse_window(text) is None:
            raise LayoutError(400, f"bad window '{text}' for {mode}; use HH:MM-HH:MM")
        clean[mode] = str(text).strip()
    return clean


class HomeLayout:
    def __init__(self, path=LAYOUT_FILE, registry=None, clock=None):
        self._path = path
        self._registry = registry if registry is not None else HOME_WIDGETS
        self._clock = clock or datetime.now
        self._cache = None
        self._cache_mtime = None
        self._listeners = []

    # ── Listeners ──

    def add_listener(self, cb):
        if cb not in self._listeners:
            self._listeners.append(cb)

    def remove_listener(self, cb):
        if cb in self._listeners:
            self._listeners.remove(cb)

    def _notify(self):
        for cb in list(self._listeners):
            try:
                cb()
            except Exception as e:
                PIHOME_LOGGER.error(f"HomeLayout listener error: {e}")

    # ── File ──

    def load(self):
        """Return the parsed layout file, or None when absent or unusable."""
        try:
            st = os.stat(self._path)
            mtime = (st.st_mtime_ns, st.st_size)
        except OSError:
            self._cache = self._cache_mtime = None
            return None
        if mtime == self._cache_mtime:
            return self._cache
        data = None
        try:
            with open(self._path, "r") as f:
                data = json.load(f)
            if not isinstance(data, dict) or not isinstance(data.get("layouts"), dict):
                PIHOME_LOGGER.error(f"HomeLayout: malformed {self._path}, using defaults")
                data = None
            else:
                data = upgrade(data)
        except Exception as e:
            PIHOME_LOGGER.error(f"HomeLayout: unreadable {self._path}, using defaults: {e}")
        self._cache, self._cache_mtime = data, mtime
        return data

    def has_saved_layout(self):
        return self.load() is not None

    def _materialize(self):
        """A mutable copy of the saved layout, or of the current default fill."""
        data = self.load()
        if data is not None:
            return copy.deepcopy(data)
        return {"version": LAYOUT_VERSION, "slots": DEFAULT_SLOTS, "active": DEFAULT_MODE,
                "layouts": {DEFAULT_MODE: self.default_ids(DEFAULT_SLOTS)},
                "schedule": dict(DEFAULT_SCHEDULE)}

    def _save(self, data):
        os.makedirs(os.path.dirname(self._path) or ".", exist_ok=True)
        tmp = self._path + ".tmp"
        with open(tmp, "w") as f:
            json.dump(data, f, indent=2)
        os.replace(tmp, self._path)        # atomic: a crash never leaves half a file
        self._cache = self._cache_mtime = None
        self._notify()

    # ── Reading ──

    def slots(self, data=None):
        data = data if data is not None else self.load()
        try:
            n = int((data or {}).get("slots", DEFAULT_SLOTS))
        except (TypeError, ValueError):
            n = DEFAULT_SLOTS
        return max(1, min(MAX_SLOTS, n))

    def _units(self, widget_id):
        """Slots *widget_id* takes: 2 for a wide widget, else 1."""
        entry = self._registry.get(widget_id)
        return getattr(entry, "units", 1) if entry is not None else 1

    def used(self, ids):
        return sum(self._units(w) for w in ids)

    def _is_panel(self, widget_id):
        entry = self._registry.get(widget_id)
        return bool(getattr(entry, "is_panel", False))

    def _fit(self, ids, slots):
        """The leading strip *ids* that fit in *slots*, skipping any that would
        overflow. Panels are not in the strip and are left out."""
        out, used = [], 0
        for wid in ids:
            if self._is_panel(wid):
                continue
            u = self._units(wid)
            if used + u <= slots:
                out.append(wid)
                used += u
        return out

    def default_ids(self, slots=DEFAULT_SLOTS):
        """Registered widgets by priority that don't need setup, filling *slots*."""
        ready = [e.id for e in self._registry.list()
                 if self._registry.status_of(e.id) != STATUS_NEEDS_SETUP]
        return self._fit(ready, slots)

    def current_mode(self, data=None):
        """The mode on screen now: unexpired override, then schedule, then active."""
        data = data if data is not None else self.load()
        if not data:
            return DEFAULT_MODE
        now = self._clock()
        override = data.get("override")
        if isinstance(override, dict) and override.get("mode") in MODES:
            until = override.get("until")
            if until is None or now.timestamp() < float(until):
                return override["mode"]
        mode = scheduled_mode(data.get("schedule"), now)
        if mode:
            return mode
        active = data.get("active")
        return active if active in MODES else DEFAULT_MODE

    @staticmethod
    def _raw(data, mode):
        saved = data["layouts"].get(mode)
        if not isinstance(saved, list):
            saved = data["layouts"].get(DEFAULT_MODE, [])
        return saved if isinstance(saved, list) else []

    def _visible(self, raw):
        ids = []
        for wid in raw:
            if isinstance(wid, str) and wid in self._registry and wid not in ids:
                ids.append(wid)
        return ids

    def placed_ids(self, mode=None):
        """The widget ids to show, in order, for *mode* (default: the current one)."""
        data = self.load()
        if data is None:
            return self.default_ids(DEFAULT_SLOTS)
        mode = mode if mode in MODES else self.current_mode(data)
        return self._fit(self._visible(self._raw(data, mode)), self.slots(data))

    def panel_id(self, mode=None):
        """The panel shown on the wallpaper for *mode*, or None. There is no
        default panel: one shows only once it has been added."""
        data = self.load()
        if data is None:
            return None
        mode = mode if mode in MODES else self.current_mode(data)
        for wid in self._visible(self._raw(data, mode)):
            if self._is_panel(wid):
                return wid
        return None

    def is_customized(self, mode):
        data = self.load()
        return bool(data) and isinstance(data["layouts"].get(mode), list)

    def snapshot(self):
        """Everything a client needs, for the events and the web editor."""
        data = self.load()
        shown = data or self._materialize()
        return {
            "saved": data is not None,
            "slots": self.slots(shown),
            "mode": self.current_mode(data),
            "active": shown.get("active", DEFAULT_MODE),
            "modes": list(MODES),
            "schedule": shown.get("schedule", {}),
            "override": shown.get("override"),
            "layouts": {m: self.placed_ids(m) for m in MODES},
            "panels": {m: self.panel_id(m) for m in MODES},
            "customized": [m for m in MODES if data and isinstance(data["layouts"].get(m), list)],
        }

    # ── Writing ──

    def _edit(self, mode, fn):
        """Apply *fn(visible_ids, slots)* to *mode*'s list and save; return the new ids.

        *fn* works on the visible ids (installed widgets) and returns the new list;
        ids of uninstalled screens are kept after them so a reinstall restores them.
        """
        mode = mode or self.current_mode()
        if mode not in MODES:
            raise LayoutError(400, f"mode must be one of: {', '.join(MODES)}")
        data = self._materialize()
        raw = list(self._raw(data, mode))
        visible = self._visible(raw)
        hidden = [w for w in raw if isinstance(w, str) and w not in visible]
        new = fn(list(visible), self.slots(data))
        data["layouts"][mode] = new + [w for w in hidden if w not in new]
        self._save(data)
        return self.placed_ids(mode)

    def add(self, widget_id, mode=None, index=None, replace=None):
        if widget_id not in self._registry:
            raise LayoutError(404, f"No home widget '{widget_id}'")

        def fn(ids, slots):
            if widget_id in ids:
                return ids
            if self._is_panel(widget_id):
                # One panel per layout: a new one takes the old one's place.
                return [w for w in ids if not self._is_panel(w)] + [widget_id]
            if replace is not None:
                if replace not in ids:
                    raise LayoutError(404, f"'{replace}' is not on that layout")
                ids[ids.index(replace)] = widget_id
                if self.used(ids) > slots:
                    raise LayoutError(409, f"'{widget_id}' is wide and needs two slots; "
                                           f"remove another widget first")
                return ids
            if self.used(ids) + self._units(widget_id) > slots:
                need = self._units(widget_id)
                raise LayoutError(409, (f"'{widget_id}' is wide and needs {need} free slots"
                                        if need > 1 else f"All {slots} slots are full")
                                  + "; remove a widget or pass 'replace'")
            at = len(ids) if index is None else max(0, min(len(ids), int(index)))
            ids.insert(at, widget_id)
            return ids
        return self._edit(mode, fn)

    def remove(self, widget_id, mode=None):
        def fn(ids, slots):
            if widget_id not in ids:
                raise LayoutError(404, f"'{widget_id}' is not on that layout")
            ids.remove(widget_id)
            return ids
        return self._edit(mode, fn)

    def move(self, widget_id, index, mode=None):
        def fn(ids, slots):
            if widget_id not in ids:
                raise LayoutError(404, f"'{widget_id}' is not on that layout")
            ids.remove(widget_id)
            ids.insert(max(0, min(len(ids), int(index))), widget_id)
            return ids
        return self._edit(mode, fn)

    def set_mode(self, mode):
        """Show *mode* now. With a schedule it lasts until the next schedule boundary."""
        if mode not in MODES:
            raise LayoutError(400, f"mode must be one of: {', '.join(MODES)}")
        data = self._materialize()
        schedule = data.get("schedule") or {}
        boundary = next_boundary(schedule, self._clock())
        if boundary is None:
            data["active"] = mode
            data.pop("override", None)
        else:
            data["override"] = {"mode": mode, "until": int(boundary.timestamp())}
        self._save(data)
        return self.current_mode()

    def set_schedule(self, schedule):
        data = self._materialize()
        data["schedule"] = validate_schedule(schedule)
        data.pop("override", None)
        self._save(data)
        return data["schedule"]


HOME_LAYOUT = HomeLayout()
