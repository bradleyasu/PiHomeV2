"""Home screen widgets: the contract between screens and the Home context strip.

A screen declares widgets in its ``manifest.json``::

    "widgets": [
        {
            "id": "calendar.next",              # globally unique, prefixed with the screen
            "label": "Next event",              # shown in the picker / setup chip
            "description": "Your next calendar event",
            "template": "list",                 # stat | progress | list
            "provider": "widgets.next_event",   # module under screens/<Dir>/
            "priority": 10,                     # default-layout order, lower first
            "tap": {"screen": "_calendar"}      # optional; defaults to the screen's id
        }
    ]

The provider module exposes either a module-level ``PROVIDER`` instance or exactly
one :class:`HomeWidgetProvider` subclass (instantiated with no arguments). It
supplies *values only*; the Home screen owns every colour, font and size through
its templates (see :func:`chip_content`).

At startup :func:`load_home_widgets` (called from ``main.py`` right after
``load_screen_services()``) scans every non-disabled manifest, imports providers by
package path (``screens.<Dir>.<provider>``, so they share singletons with the
screen's own service) and registers them in :data:`HOME_WIDGETS`.

Data flow: a provider calls :meth:`HomeWidgetProvider.publish` from any thread when
its values change. The registry coalesces bursts into one refresh on the Kivy main
thread, re-reads ``snapshot()`` and notifies listeners only for widgets whose
content actually changed.

This module is Kivy-free at module scope (the default scheduler imports Kivy's
Clock lazily) so it can be unit-tested headlessly: ``util/test_homewidgets.py``.
"""

import glob
import importlib
import inspect
import json
import threading

from util.phlog import PIHOME_LOGGER

_MANIFEST_GLOB = "./screens/*/manifest.json"

# Templates the Home strip can draw today. "media" (Now Playing) and "custom"
# (screen-drawn widgets) are reserved names for later milestones.
TEMPLATES = ("stat", "progress", "list", "timeline", "bars", "segments", "pair", "track", "panel")
RESERVED_TEMPLATES = ("media", "custom")

# How much of the strip a widget takes: a chip is one of the four slots, a wide
# widget two. A panel is a card on the wallpaper (one per layout), not in the strip.
SIZES = {"chip": 1, "wide": 2, "panel": 0}
RESERVED_SIZES = ()
MAX_PANEL_ROWS = 3
MAX_TRACK_STOPS = 8

MAX_MARKS = 12           # timeline marks drawn
MAX_BARS = 48
MAX_SEGMENTS = 12

STATUS_OK = "ok"
STATUS_NEEDS_SETUP = "needs_setup"
STATUS_OFFLINE = "offline"
STATUSES = (STATUS_OK, STATUS_NEEDS_SETUP, STATUS_OFFLINE)

TONES = ("default", "accent", "good", "warn", "danger")


class HomeWidgetProvider:
    """Base class for a screen's home widget.

    Override :meth:`snapshot` (and usually :meth:`sample` and :meth:`status`).
    ``snapshot()`` is called on the main thread and must be cheap: read cached
    state only, never block on the network or disk-heavy work.
    """

    # Set by the registry when the provider is registered.
    widget_id = None
    _registry = None

    def snapshot(self):
        """Current values as a template payload dict, or ``None`` to hide."""
        return None

    def sample(self):
        """Fixed example values, used for picker previews."""
        return {}

    def status(self):
        """One of ``ok``, ``needs_setup`` or ``offline``."""
        return STATUS_OK

    def on_visible(self):
        """The widget is placed on Home and Home is showing. Start polling here."""

    def on_hidden(self):
        """The widget left the screen. Stop polling here."""

    def on_tap(self):
        """The chip was tapped (main thread). Return True if handled here, e.g. a
        widget that controls a device; False runs the declared ``tap`` instead.
        A hold on the chip always runs the declared ``tap``."""
        return False

    def on_action(self, action_id):
        """A button in the chip's peek or along the panel was pressed (main thread): one of the ids
        the payload's ``actions`` sent. Act and ``publish()``; return True if
        handled. The peek stays open and redraws from the next snapshot."""
        return False

    def publish(self):
        """Tell Home this widget's values changed. Safe from any thread."""
        reg = self._registry
        if reg is not None and self.widget_id:
            reg.mark_dirty(self.widget_id)


class WidgetEntry:
    """One registered widget: its manifest declaration plus its provider."""

    __slots__ = ("id", "label", "description", "template", "priority", "tap",
                 "screen_dir", "screen_label", "provider", "size")

    def __init__(self, id, label, template, provider, description="", priority=100,
                 tap=None, screen_dir="", screen_label="", size="chip"):
        self.id = id
        self.size = size if size in SIZES else "chip"
        self.label = label
        self.description = description
        self.template = template
        self.priority = priority
        self.tap = tap
        self.screen_dir = screen_dir
        self.screen_label = screen_label or screen_dir
        self.provider = provider

    def to_dict(self):
        return {
            "id": self.id,
            "label": self.label,
            "description": self.description,
            "template": self.template,
            "priority": self.priority,
            "tap": self.tap,
            "screen": self.screen_dir,
            "screen_label": self.screen_label,
            "size": self.size,
            "slots": self.units,
        }

    @property
    def units(self):
        """Strip slots this widget takes (0 for a panel)."""
        return SIZES.get(self.size, 1)

    @property
    def is_panel(self):
        return self.size == "panel"


def _kivy_scheduler(fn):
    """Run *fn* on the Kivy main thread at the next frame."""
    from kivy.clock import Clock
    Clock.schedule_once(lambda _dt: fn(), 0)


class HomeWidgetRegistry:
    """Registered widgets, their last-drawn content, and who is visible.

    Listeners are called as ``listener(kind, ids)`` where *kind* is
    ``"registered"`` (new widgets exist), ``"unregistered"`` (these are gone) or
    ``"updated"`` (these widgets' content or status changed). Call register and
    unregister on the main thread; updates are always delivered there.
    """

    def __init__(self, scheduler=None):
        self._entries = {}
        self._listeners = []
        self._lock = threading.Lock()
        self._dirty = set()
        self._flush_pending = False
        self._last = {}            # id -> (status, payload) last reported to listeners
        self._visible = set()
        self._broken = set()       # ids already logged as raising, to log once
        self._scheduler = scheduler or _kivy_scheduler

    # ── Registration ──

    def register(self, entry):
        """Add *entry*. Returns False (and logs) if its id is already taken."""
        if entry.id in self._entries:
            PIHOME_LOGGER.error(f"HomeWidgets: duplicate widget id '{entry.id}' - skipped")
            return False
        entry.provider.widget_id = entry.id
        entry.provider._registry = self
        self._entries[entry.id] = entry
        self._notify("registered", [entry.id])
        return True

    def unregister(self, widget_id):
        entry = self._entries.pop(widget_id, None)
        if entry is None:
            return
        if widget_id in self._visible:
            self._visible.discard(widget_id)
            self._safe_call(entry, "on_hidden")
        self._last.pop(widget_id, None)
        entry.provider._registry = None
        self._notify("unregistered", [widget_id])

    def get(self, widget_id):
        return self._entries.get(widget_id)

    def list(self):
        """All entries, ordered by priority then id."""
        return sorted(self._entries.values(), key=lambda e: (e.priority, e.id))

    def __contains__(self, widget_id):
        return widget_id in self._entries

    # ── Listeners ──

    def add_listener(self, cb):
        if cb not in self._listeners:
            self._listeners.append(cb)

    def remove_listener(self, cb):
        if cb in self._listeners:
            self._listeners.remove(cb)

    def _notify(self, kind, ids):
        for cb in list(self._listeners):
            try:
                cb(kind, list(ids))
            except Exception as e:
                PIHOME_LOGGER.error(f"HomeWidgets: listener error: {e}")

    # ── Reading values ──

    def status_of(self, widget_id):
        entry = self._entries.get(widget_id)
        if entry is None:
            return STATUS_OFFLINE
        try:
            status = entry.provider.status()
        except Exception as e:
            self._log_broken(widget_id, "status", e)
            return STATUS_OFFLINE
        return status if status in STATUSES else STATUS_OFFLINE

    def read(self, widget_id):
        """Return ``(status, payload)``. Never raises; a broken provider is offline."""
        status = self.status_of(widget_id)
        if status != STATUS_OK:
            return status, None
        entry = self._entries[widget_id]
        try:
            payload = entry.provider.snapshot()
        except Exception as e:
            self._log_broken(widget_id, "snapshot", e)
            return STATUS_OFFLINE, None
        if payload is not None and not isinstance(payload, dict):
            self._log_broken(widget_id, "snapshot", TypeError("snapshot() must return a dict or None"))
            return STATUS_OFFLINE, None
        self._broken.discard(widget_id)
        return STATUS_OK, payload

    def sample(self, widget_id):
        entry = self._entries.get(widget_id)
        if entry is None:
            return {}
        try:
            return entry.provider.sample() or {}
        except Exception as e:
            self._log_broken(widget_id, "sample", e)
            return {}

    def units(self, widget_id):
        """Strip slots *widget_id* takes (1 for an unknown id)."""
        entry = self._entries.get(widget_id)
        return entry.units if entry is not None else 1

    def is_panel(self, widget_id):
        entry = self._entries.get(widget_id)
        return entry is not None and entry.is_panel

    def _log_broken(self, widget_id, method, err):
        if widget_id not in self._broken:
            self._broken.add(widget_id)
            PIHOME_LOGGER.error(f"HomeWidgets: '{widget_id}' {method}() failed: {err}")

    # ── Change propagation ──

    def mark_dirty(self, widget_id):
        """Queue *widget_id* for a refresh. Safe from any thread; bursts coalesce."""
        with self._lock:
            self._dirty.add(widget_id)
            if self._flush_pending:
                return
            self._flush_pending = True
        self._scheduler(self.flush)

    def refresh_visible(self):
        """Re-read every visible widget (for time-dependent text like countdowns)."""
        for wid in list(self._visible):
            self.mark_dirty(wid)

    def flush(self):
        """Re-read dirty widgets and notify listeners about the ones that changed."""
        with self._lock:
            dirty = self._dirty
            self._dirty = set()
            self._flush_pending = False
        changed = []
        for wid in sorted(dirty):
            if wid not in self._entries:
                continue
            current = self.read(wid)
            if self._last.get(wid) != current:
                self._last[wid] = current
                changed.append(wid)
        if changed:
            self._notify("updated", changed)
        return changed

    def remember(self, widget_id, content):
        """Record *content* as already drawn, so an identical flush stays silent."""
        self._last[widget_id] = content

    # ── Visibility ──

    def set_visible(self, ids):
        """Make exactly *ids* the visible set, calling on_visible / on_hidden."""
        wanted = {i for i in ids if i in self._entries}
        for wid in sorted(self._visible - wanted):
            self._safe_call(self._entries.get(wid), "on_hidden")
        for wid in sorted(wanted - self._visible):
            self._safe_call(self._entries.get(wid), "on_visible")
        self._visible = wanted

    @property
    def visible(self):
        return set(self._visible)

    def act(self, widget_id, action_id):
        """Run a peek button's action on its provider. False when it failed or
        wasn't handled; a provider that raises is logged, never fatal."""
        entry = self._entries.get(widget_id)
        if entry is None or entry.provider is None:
            return False
        try:
            return bool(entry.provider.on_action(action_id))
        except Exception as e:
            self._log_broken(widget_id, "on_action", e)
            return False

    def _safe_call(self, entry, method):
        if entry is None:
            return
        try:
            getattr(entry.provider, method)()
        except Exception as e:
            self._log_broken(entry.id, method, e)


HOME_WIDGETS = HomeWidgetRegistry()


# ── Template content (pure) ──────────────────────────────────────────────────

# Nunito covers ASCII only; anything else renders as a tofu square.
_ASCII_MAP = {
    "—": "-", "–": "-", "‒": "-", "−": "-",
    "·": "-", "•": "*", "…": "...", "°": "",
    "‘": "'", "’": "'", "“": '"', "”": '"',
    " ": " ", "→": "->", "←": "<-", "×": "x",
}


def ascii_text(value):
    """Make *value* safe for a Nunito label: map common symbols, drop the rest."""
    if value is None:
        return ""
    text = str(value)
    out = []
    for ch in text:
        if ord(ch) < 128:
            out.append(ch)
        elif ch in _ASCII_MAP:
            out.append(_ASCII_MAP[ch])
    return "".join(out).strip()


def _row_text(row):
    if isinstance(row, dict):
        label = ascii_text(row.get("label", ""))
        value = ascii_text(row.get("value", ""))
        return f"{label} - {value}" if label and value else (label or value)
    return ascii_text(row)


MAX_PEEK_ROWS = 6
MAX_PEEK_ACTIONS = 3
_ART_EXTS = (".jpg", ".jpeg", ".png")
MAX_SPARK = 48


def parse_color(value):
    """'#RRGGBB' -> (r, g, b, 1) floats, or None. Only lead/mark colours take one."""
    s = str(value or "").strip().lstrip("#")
    if len(s) != 6:
        return None
    try:
        return (int(s[0:2], 16) / 255.0, int(s[2:4], 16) / 255.0, int(s[4:6], 16) / 255.0, 1.0)
    except ValueError:
        return None


def parse_lead(value):
    """A short coloured tag before the value, e.g. a bus route: {"text", "color"}.
    Returns (text, rgba or None) with text cut to 4 characters, or None."""
    if not isinstance(value, dict):
        return None
    text = ascii_text(value.get("text", ""))[:4]
    if not text:
        return None
    return text, parse_color(value.get("color"))


def _frac(value):
    try:
        f = float(value)
    except (TypeError, ValueError):
        return None
    if f != f:                       # NaN
        return None
    return max(0.0, min(1.0, f))


def parse_ring(value):
    """{"frac": 0..1, "text": "13"} -> (frac, text) with text cut to 3 characters, or None."""
    if not isinstance(value, dict):
        return None
    frac = _frac(value.get("frac"))
    if frac is None:
        return None
    return frac, ascii_text(value.get("text", ""))[:3]


def parse_spark(values):
    """Recent history, oldest first -> points scaled to 0..1 (at most MAX_SPARK), or []."""
    if not isinstance(values, (list, tuple)):
        return []
    nums = []
    for v in values:
        try:
            f = float(v)
        except (TypeError, ValueError):
            continue
        if f == f and f not in (float("inf"), float("-inf")):
            nums.append(f)
    if len(nums) < 2:
        return []
    if len(nums) > MAX_SPARK:            # keep the newest, evenly thinned
        step = len(nums) / float(MAX_SPARK)
        nums = [nums[int(i * step)] for i in range(MAX_SPARK - 1)] + [nums[-1]]
    lo, hi = min(nums), max(nums)
    span = (hi - lo) or 1.0
    return [(n - lo) / span for n in nums]


def peek_rows(rows):
    """A payload's ``rows`` as peek lines: [{"lead": (text, rgba) or None, "label", "value"}]."""
    out = []
    if not isinstance(rows, (list, tuple)):
        return out
    for row in rows:
        if len(out) >= MAX_PEEK_ROWS:
            break
        if isinstance(row, dict):
            label, value = ascii_text(row.get("label", "")), ascii_text(row.get("value", ""))
            lead = parse_lead(row.get("lead"))
        else:
            label, value, lead = ascii_text(row), "", None
        if label or value:
            out.append({"lead": lead, "label": label, "value": value})
    return out


def _plain(key, value, tone, progress=None):
    return {"key": key, "value": value, "progress": progress, "tone": tone, "lead": None,
            "ring": None, "spark": [], "spark_label": "", "rows": [],
            "aside": "", "aside_strong": False, "graphic": None, "actions": []}


def _num(value):
    try:
        f = float(value)
    except (TypeError, ValueError):
        return None
    return f if f == f and f not in (float("inf"), float("-inf")) else None


def parse_timeline(payload):
    """``timeline`` payload -> {"kind", "marks": [(frac, label, rgba|None, tone|None)],
    "shade": frac, "ticks": n}, or None when there is nothing to place."""
    rng = payload.get("range")
    lo, hi = 0.0, 60.0
    if isinstance(rng, (list, tuple)) and len(rng) == 2:
        a, b = _num(rng[0]), _num(rng[1])
        if a is not None and b is not None and b > a:
            lo, hi = a, b
    span = hi - lo
    marks = []
    raw = payload.get("marks")
    for m in raw if isinstance(raw, (list, tuple)) else []:
        if not isinstance(m, dict):
            continue
        at = _num(m.get("at"))
        if at is None or not lo <= at <= hi:
            continue
        tone = m.get("tone") if m.get("tone") in TONES else None
        marks.append(((at - lo) / span, ascii_text(m.get("label", ""))[:6],
                      parse_color(m.get("color")), tone))
        if len(marks) >= MAX_MARKS:
            break
    if not marks:
        return None
    marks.sort(key=lambda m: m[0])
    shade = _num(payload.get("shade"))
    shade = 0.0 if shade is None else max(0.0, min(1.0, (shade - lo) / span))
    ticks = _num(payload.get("ticks"))
    ticks = 4 if ticks is None else max(0, min(12, int(ticks)))
    return {"kind": "timeline", "marks": marks, "shade": shade, "ticks": ticks}


def parse_bars(values):
    """``bars`` values, oldest first -> heights 0..1 against the largest (zero
    baseline, so a bar chart reads as amounts), or [] with fewer than two."""
    if not isinstance(values, (list, tuple)):
        return []
    nums = [max(0.0, n) for n in (_num(v) for v in values) if n is not None]
    if len(nums) < 2:
        return []
    nums = nums[-MAX_BARS:]
    top = max(nums) or 1.0
    return [n / top for n in nums]


def parse_segments(payload):
    """``segments`` payload -> {"kind", "total", "done", "active"} or None."""
    total, done = _num(payload.get("total")), _num(payload.get("done"))
    if total is None or total < 1:
        return None
    total = min(MAX_SEGMENTS, int(total))
    done = max(0, min(total, int(done or 0)))
    return {"kind": "segments", "total": total, "done": done,
            "active": bool(payload.get("active")) and done < total}


def parse_pair(payload):
    """``pair`` payload -> {"kind": "pair", "halves": [{key, lead, value, sub}] x2}
    or None. Two things side by side (a bus each way), each with its own key."""
    raw = payload.get("halves")
    if not isinstance(raw, (list, tuple)) or len(raw) != 2 or not all(isinstance(h, dict) for h in raw):
        return None
    halves = [{"key": ascii_text(h.get("key", "")).upper()[:24], "lead": parse_lead(h.get("lead")),
               "value": ascii_text(h.get("value", ""))[:16] or "--", "sub": ascii_text(h.get("sub", ""))[:12]}
              for h in raw]
    return {"kind": "pair", "halves": halves}


def parse_chip_track(payload, key):
    """``track`` payload -> {"kind": "track", "key", "lead", "note", "stops", "at"}
    or None. Stops leading to yours (the last dot) and where the vehicle is, like a
    panel's track, drawn across a wide chip under its key and note."""
    t = parse_track(payload.get("track"))
    if t is None:
        return None
    note = ascii_text(payload.get("note", ""))[:20]
    return {"kind": "track", "key": key, "lead": parse_lead(payload.get("lead")), "note": note,
            "stops": t["stops"], "at": t["at"]}


MAP_KINDS = ("stop", "place", "vehicle", "dot")
MAX_MAP_DOTS = 200        # "dot" marks: a small board, a grid of seats
MAX_MAP_POINTS = 240
MAX_MAP_MARKS = 30


def parse_map(value):
    """Panel ``map``: a small map drawn above the title.

    ``{"lines": [{"points": [[x, y], ...], "color"?}], "marks": [{"at": [x, y],
    "kind": "stop"|"place"|"vehicle"|"dot", "color"?, "label"?, "dim"?}]}``, in any flat
    units with y up (e.g. longitude scaled by cos(latitude), latitude): Home fits
    it to the card, keeping its shape. -> {"lines": [(points, rgba|None)],
    "marks": [(x, y, kind, rgba|None, label, dim)]} or None."""
    if not isinstance(value, dict):
        return None

    def pt(v):
        if isinstance(v, (list, tuple)) and len(v) == 2:
            x, y = _num(v[0]), _num(v[1])
            if x is not None and y is not None:
                return (x, y)
        return None
    lines = []
    for ln in value.get("lines") or []:
        if not isinstance(ln, dict) or len(lines) >= 4:
            continue
        pts = [p for p in (pt(v) for v in (ln.get("points") or [])[:MAX_MAP_POINTS]) if p]
        if len(pts) >= 2:
            lines.append((pts, parse_color(ln.get("color"))))
    if not lines:
        return None
    marks = []
    counts = {"dot": 0, "other": 0}
    for m in value.get("marks") or []:
        if not isinstance(m, dict):
            continue
        kind = m.get("kind") if m.get("kind") in MAP_KINDS else "stop"
        group = "dot" if kind == "dot" else "other"
        if counts[group] >= (MAX_MAP_DOTS if kind == "dot" else MAX_MAP_MARKS):
            continue
        counts[group] += 1
        at = pt(m.get("at"))
        if at:
            marks.append((at[0], at[1], kind, parse_color(m.get("color")), ascii_text(m.get("label", ""))[:5],
                          m.get("dim") is True))
    return {"lines": lines, "marks": marks}


def fit_map(m, width, height, pad):
    """A function mapping a parsed map's (x, y) into a width x height box, keeping
    its shape and centring it. Pure, unit-tested."""
    xs = [p[0] for pts, _c in m["lines"] for p in pts] + [mk[0] for mk in m["marks"]]
    ys = [p[1] for pts, _c in m["lines"] for p in pts] + [mk[1] for mk in m["marks"]]
    minx, maxx, miny, maxy = min(xs), max(xs), min(ys), max(ys)
    spanx, spany = max(maxx - minx, 1e-9), max(maxy - miny, 1e-9)
    k = min((width - 2 * pad) / spanx, (height - 2 * pad) / spany)
    ox = (width - spanx * k) / 2.0
    oy = (height - spany * k) / 2.0
    return lambda x, y: (ox + (x - minx) * k, oy + (y - miny) * k)


def parse_track(value):
    """Panel ``track``: stops leading to yours, and where the vehicle is.

    ``{"stops": n, "at": position, "left"?, "right"?}`` -> dict or None. *n* dots
    (2..8), the last being your stop; *at* is the vehicle between dot 0 and n-1."""
    if not isinstance(value, dict):
        return None
    n, at = _num(value.get("stops")), _num(value.get("at"))
    if n is None or at is None or n < 2:
        return None
    n = min(MAX_TRACK_STOPS, int(n))
    return {"stops": n, "at": max(0.0, min(n - 1.0, at)),
            "left": ascii_text(value.get("left", ""))[:28], "right": ascii_text(value.get("right", ""))[:14]}


def parse_actions(value):
    """``actions``: up to 3 buttons, ``[{"id", "icon", "label"?, "primary"?}]``.
    -> [{"id", "glyph", "label", "primary"}]. An unknown icon drops that button.
    A chip's peek draws them as round icon buttons; a panel draws them in a row
    under the card, with the label beside the icon when there is one."""
    out = []
    if not isinstance(value, (list, tuple)):
        return out
    from components.Toast.toastmodel import icon_glyph
    for a in value:
        if len(out) >= MAX_PEEK_ACTIONS:
            break
        if not isinstance(a, dict):
            continue
        aid = ascii_text(a.get("id", ""))[:24]
        g = icon_glyph(a.get("icon", ""))
        if aid and g:
            out.append({"id": aid, "glyph": g, "label": ascii_text(a.get("label", ""))[:14],
                        "primary": a.get("primary") is True})
    return out


def parse_art(value):
    """Panel ``art``: a local image file (a cover the provider downloaded), never a
    URL, so Home never fetches. A relative path or one under the project. -> str."""
    if not isinstance(value, str):
        return ""
    path = value.strip()
    if (not path or len(path) > 240 or "://" in path or ".." in path.replace("\\", "/").split("/")
            or not path.lower().endswith(_ART_EXTS)):
        return ""
    return path


def panel_content(status, payload, label=""):
    """Turn a panel widget's status + payload into what the Home panel draws.

    Keys: ``key``, ``tone``, ``badge`` ((text, tone) or None), ``hero``,
    ``hero_unit``, ``lead``, ``title``, ``subtitle``, ``track`` (see
    :func:`parse_track`), ``art`` (a local cover image path, or ""), ``progress``
    (0..1 or None: a thin bar under the title), ``rows`` (up to 3: lead, label,
    value, sub), ``actions`` (buttons along the bottom, see :func:`parse_actions`) and
    ``map`` (see :func:`parse_map`, or None) and
    ``hidden``: the payload sent ``"hide": true`` (nothing worth showing now, e.g.
    the printer is off), so Home leaves the wallpaper bare outside edit mode.
    Needs-setup and offline come back as a title so the card still reads. Pure.
    """
    out = {"key": ascii_text(label).upper(), "tone": "default", "badge": None, "hero": "",
           "hero_unit": "", "lead": None, "title": "", "subtitle": "", "track": None, "rows": [],
           "hidden": False, "art": "", "progress": None, "actions": [], "map": None}
    if status == STATUS_NEEDS_SETUP:
        return dict(out, title="Set up in Settings", tone="warn")
    if status != STATUS_OK:
        return dict(out, title="Offline")
    payload = payload or {}
    out["hidden"] = payload.get("hide") is True
    out["key"] = ascii_text(payload.get("key", "")).upper() or out["key"]
    tone = payload.get("tone", "accent")
    out["tone"] = tone if tone in TONES else "accent"
    badge = payload.get("badge")
    if isinstance(badge, dict) and ascii_text(badge.get("text", "")):
        bt = badge.get("tone", "good")
        out["badge"] = (ascii_text(badge["text"])[:12], bt if bt in TONES else "good")
    out["hero"] = ascii_text(payload.get("hero", ""))[:5]
    out["hero_unit"] = ascii_text(payload.get("hero_unit", ""))[:6] if out["hero"] else ""
    out["lead"] = parse_lead(payload.get("lead"))
    out["title"] = ascii_text(payload.get("title", "")) or ascii_text(payload.get("empty", "")) or "--"
    out["subtitle"] = ascii_text(payload.get("subtitle", ""))
    out["track"] = parse_track(payload.get("track"))
    out["art"] = parse_art(payload.get("art"))
    out["progress"] = _frac(payload.get("progress"))
    out["actions"] = parse_actions(payload.get("actions"))
    out["map"] = parse_map(payload.get("map"))
    rows = payload.get("rows")
    for row in rows if isinstance(rows, (list, tuple)) else []:
        if len(out["rows"]) >= MAX_PANEL_ROWS:
            break
        if not isinstance(row, dict):
            continue
        item = {"lead": parse_lead(row.get("lead")), "label": ascii_text(row.get("label", "")),
                "value": ascii_text(row.get("value", "")), "sub": ascii_text(row.get("sub", ""))[:16]}
        if item["label"] or item["value"]:
            out["rows"].append(item)
    return out


def chip_content(template, status, payload, label=""):
    """Turn a widget's status + payload into what a chip draws.

    Returns a dict: ``key`` (small label line), ``value`` (main line),
    ``progress`` (0..1 or None) and ``tone``, plus the optional extras a payload
    may send: ``lead`` ((text, rgba or None) or None), ``ring`` ((frac, text) or
    None), ``spark`` (points 0..1), ``spark_label``, ``rows`` (peek lines) and
    ``actions`` (peek buttons: [{"id", "glyph", "primary"}]).
    A payload without extras draws exactly as before. Pure, so it is unit-tested.
    """
    fallback_key = ascii_text(label).upper()
    if status == STATUS_NEEDS_SETUP:
        return _plain(fallback_key, "Set up in Settings", "warn")
    if status != STATUS_OK:
        return _plain(fallback_key, "Offline", "default")

    payload = payload or {}
    key = ascii_text(payload.get("key", "")).upper() or fallback_key
    tone = payload.get("tone", "accent")
    if tone not in TONES:
        tone = "accent"
    progress = None

    if template == "stat":
        value = ascii_text(payload.get("value", ""))
        unit = ascii_text(payload.get("unit", ""))
        text = f"{value} {unit}".strip() if value else "--"
    elif template == "progress":
        try:
            pct = float(payload.get("percent", 0))
        except (TypeError, ValueError):
            pct = 0.0
        pct = max(0.0, min(100.0, pct))
        progress = pct / 100.0
        text = ascii_text(payload.get("caption", "")) or f"{int(round(pct))}%"
    elif template == "list":
        rows = payload.get("rows") or []
        text = _row_text(rows[0]) if rows else ascii_text(payload.get("empty", "")) or "--"
    elif template in ("timeline", "bars", "segments", "pair", "track"):
        value = ascii_text(payload.get("value", ""))
        unit = ascii_text(payload.get("unit", ""))
        text = f"{value} {unit}".strip() or ascii_text(payload.get("empty", "")) or "--"
    else:
        text = "--"

    out = _plain(key, text, tone, progress)
    # Graphic templates: drawn in the chip's body. With nothing to draw they fall
    # back to the value line, so an empty timeline still says something.
    if template == "timeline":
        out["graphic"] = parse_timeline(payload)
        if out["graphic"]:
            out["aside"] = ascii_text(payload.get("note", ""))[:40]
    elif template == "bars":
        bars = parse_bars(payload.get("bars"))
        if bars:
            out["graphic"] = {"kind": "bars", "bars": bars}
            out["aside"] = "" if text == "--" else text
            out["aside_strong"] = True
    elif template == "segments":
        out["graphic"] = parse_segments(payload)
    elif template == "pair":
        out["graphic"] = parse_pair(payload)
    elif template == "track":
        out["graphic"] = parse_chip_track(payload, key)
    out["lead"] = parse_lead(payload.get("lead"))
    out["ring"] = parse_ring(payload.get("ring"))
    if template == "progress" and payload.get("style") == "ring" and progress is not None:
        out["ring"] = (progress, f"{int(round(progress * 100))}")
        out["progress"] = None              # drawn as the ring, not the bar
    out["spark"] = parse_spark(payload.get("spark"))
    out["spark_label"] = ascii_text(payload.get("spark_label", ""))[:8] if out["spark"] else ""
    out["rows"] = peek_rows(payload.get("rows"))
    out["actions"] = parse_actions(payload.get("actions"))
    return out


# ── Discovery ────────────────────────────────────────────────────────────────

def _iter_manifests(pattern):
    for path in sorted(glob.glob(pattern)):
        try:
            with open(path, "r") as f:
                manifest = json.load(f)
        except Exception as e:
            PIHOME_LOGGER.error(f"HomeWidgets: failed to read {path}: {e}")
            continue
        if manifest.get("disabled"):
            continue
        screen_dir = path.replace("\\", "/").split("/")[-2]
        yield screen_dir, manifest


def _find_provider(module):
    provider = getattr(module, "PROVIDER", None)
    if isinstance(provider, HomeWidgetProvider):
        return provider
    classes = [
        obj for _, obj in inspect.getmembers(module, inspect.isclass)
        if issubclass(obj, HomeWidgetProvider) and obj is not HomeWidgetProvider
        and obj.__module__ == module.__name__
    ]
    if len(classes) == 1:
        return classes[0]()
    raise LookupError(
        "expected a PROVIDER instance or exactly one HomeWidgetProvider subclass, "
        f"found {len(classes)} subclasses"
    )


def validate_declaration(decl):
    """Return an error string for a bad manifest widget entry, or None."""
    if not isinstance(decl, dict):
        return "entry is not an object"
    for field in ("id", "label", "template", "provider"):
        if not isinstance(decl.get(field), str) or not decl.get(field).strip():
            return f"missing '{field}'"
    if decl["template"] in RESERVED_TEMPLATES:
        return f"template '{decl['template']}' is not available yet"
    if decl["template"] not in TEMPLATES:
        return f"unknown template '{decl['template']}'"
    size = decl.get("size", "chip")
    if size in RESERVED_SIZES:
        return f"size '{size}' is not available yet"
    if size not in SIZES:
        return f"unknown size '{size}' (use one of: {', '.join(SIZES)})"
    if (size == "panel") != (decl["template"] == "panel"):
        return "the 'panel' template goes with \"size\": \"panel\" (and only there)"
    tap = decl.get("tap")
    if tap is not None and not (isinstance(tap, dict) and ("screen" in tap or "event" in tap)):
        return "'tap' must be {\"screen\": ...} or {\"event\": {...}}"
    return None


def load_home_widgets(pattern=_MANIFEST_GLOB, registry=None):
    """Register every widget declared by a non-disabled screen manifest.

    A bad declaration or a provider that fails to import is logged and skipped;
    it never aborts startup. Returns the list of registered ids.
    """
    registry = registry if registry is not None else HOME_WIDGETS
    registered = []
    for screen_dir, manifest in _iter_manifests(pattern):
        widgets = manifest.get("widgets") or []
        if not isinstance(widgets, list):
            PIHOME_LOGGER.error(f"HomeWidgets: '{screen_dir}' manifest 'widgets' is not a list - skipping")
            continue
        for decl in widgets:
            err = validate_declaration(decl)
            if err:
                PIHOME_LOGGER.error(f"HomeWidgets: '{screen_dir}' widget skipped: {err}")
                continue
            if decl["id"] in registry:
                PIHOME_LOGGER.error(f"HomeWidgets: duplicate widget id '{decl['id']}' - skipped")
                continue
            dotted = f"screens.{screen_dir}.{decl['provider']}"
            try:
                module = importlib.import_module(dotted)
                provider = _find_provider(module)
            except Exception as e:
                PIHOME_LOGGER.error(f"HomeWidgets: failed to load {dotted}: {e}")
                continue
            try:
                priority = int(decl.get("priority", 100))
            except (TypeError, ValueError):
                priority = 100
            tap = decl.get("tap")
            if tap is None and manifest.get("id"):
                tap = {"screen": manifest["id"]}
            entry = WidgetEntry(
                id=decl["id"],
                label=decl["label"],
                description=decl.get("description", ""),
                template=decl["template"],
                priority=priority,
                tap=tap,
                screen_dir=screen_dir,
                screen_label=str(manifest.get("label") or screen_dir),
                provider=provider,
                size=decl.get("size", "chip"),
            )
            if registry.register(entry):
                registered.append(entry.id)
                PIHOME_LOGGER.info(f"HomeWidgets: registered {entry.id} ({dotted})")
    return registered
