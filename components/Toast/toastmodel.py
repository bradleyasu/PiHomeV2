"""Toast stacking rules, kept free of Kivy so they can be unit-tested.

A :class:`ToastQueue` holds the toasts on screen, newest first. It decides what
a new toast does: join the stack, or bump the count of an identical one that is
still showing. The widgets in ``toast.py`` only draw what it says.
"""

import itertools
import json
import os

MAX_VISIBLE = 3

# Every level spelling in use maps to one of four tones.
LEVELS = {
    "info": "info", "default": "info", "": "info",
    "success": "success", "done": "success", "ok": "success",
    "warning": "warning", "warn": "warning",
    "error": "error", "danger": "error", "fail": "error",
}

# MaterialIcons codepoints, one per tone
TONE_ICONS = {
    "info": "",      # info
    "success": "",   # done
    "warning": "",   # warning
    "error": "",     # close
}

# Nunito is ASCII-only: common typographic characters become ASCII, the rest drop.
_ASCII = {
    "—": "-", "–": "-", "…": "...", "‘": "'", "’": "'",
    "“": '"', "”": '"', "→": "->", "←": "<-", "•": "*",
    "°": " deg", "×": "x", "✓": "", "✗": "", " ": " ",
}


_ICON_NAMES = None


def icon_glyph(icon):
    """A MaterialIcons glyph from a name ("print"), hex ("e8ad") or the glyph itself.

    Returns "" when it can't be resolved, so the tone's icon is used instead.
    """
    global _ICON_NAMES
    if not icon:
        return ""
    icon = str(icon).strip()
    if len(icon) == 1 and 0xE000 <= ord(icon) <= 0xF8FF:
        return icon
    if _ICON_NAMES is None:
        path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "icon_names.json")
        try:
            with open(path) as f:
                _ICON_NAMES = json.load(f)
        except Exception:
            _ICON_NAMES = {}
    code = _ICON_NAMES.get(icon.lower())
    if code is None:
        raw = icon.lower().replace("\\u", "").replace("0x", "")
        if len(raw) == 4 and all(c in "0123456789abcdef" for c in raw) and raw[0] in "ef":
            code = raw
    return chr(int(code, 16)) if code else ""


def normalize_progress(progress):
    """None, "spin", or a percentage clamped to 0-100."""
    if progress is None or progress == "":
        return None
    if str(progress).strip().lower() in ("spin", "spinner", "indeterminate", "true"):
        return "spin"
    try:
        return max(0.0, min(100.0, float(progress)))
    except (TypeError, ValueError):
        return None


def normalize_level(level):
    """The tone for any level spelling; unknown values are info."""
    return LEVELS.get(str(level or "").strip().lower(), "info")


def ascii_text(text):
    out = []
    for ch in str(text if text is not None else ""):
        if ord(ch) < 128:
            out.append(ch)
        else:
            out.append(_ASCII.get(ch, ""))
    return " ".join("".join(out).split())


def normalize_timeout(timeout, default=5):
    try:
        value = float(timeout)
    except (TypeError, ValueError):
        return float(default)
    return max(0.0, value)


class ToastSpec:
    """One toast's content: what the widget draws."""

    _ids = itertools.count(1)

    def __init__(self, message, level="info", timeout=None, title="", icon=None,
                 id=None, progress=None, action=None, event=None, keep=False):
        self.key = next(ToastSpec._ids)
        self.id = str(id) if id not in (None, "") else None
        self.message = ascii_text(message)
        self.title = ascii_text(title).upper()
        self.tone = normalize_level(level)
        self.glyph = icon_glyph(icon)
        self.progress = normalize_progress(progress)
        # Progress stays until replaced or dismissed, unless a timeout is given.
        default = 0 if self.progress is not None else 5
        self.timeout = normalize_timeout(timeout if timeout is not None else default, default)
        self.event = event if isinstance(event, dict) and event.get("type") else None
        label = ascii_text(action) if action else ""
        self.action = (label or "Open") if self.event else ""
        self.keep = bool(keep) and str(keep).strip().lower() not in ("0", "false", "no")
        self.count = 1

    def same_as(self, other):
        """Identical content, for collapsing repeats (toasts with an id never collapse)."""
        if self.id or other.id:
            return False
        return (self.message == other.message and self.tone == other.tone
                and self.title == other.title and self.action == other.action
                and self.progress is None and other.progress is None)

    def take(self, other):
        """Take *other*'s content (an update by id), keeping this toast's identity."""
        for name in ("message", "title", "tone", "glyph", "progress", "timeout",
                     "event", "action", "keep"):
            setattr(self, name, getattr(other, name))

    def __repr__(self):
        return "ToastSpec(%r, %s, x%d)" % (self.message, self.tone, self.count)


class ToastQueue:
    """The toasts on screen, newest first, at most ``limit``."""

    def __init__(self, limit=MAX_VISIBLE):
        self.limit = limit
        self.items = []

    def push(self, spec):
        """Add *spec*. Returns ``(shown, dropped)``.

        *shown* is the spec now in front: *spec* itself, or an identical toast
        already on screen whose count went up (and which moved to the front).
        *dropped* lists specs pushed out past the limit, oldest last.

        A spec whose ``id`` matches one on screen updates that toast in place,
        as a progress toast does on each step. An update without progress (it
        settled into a result) comes to the front, where its action can be tapped.
        """
        if spec.id:
            existing = self.find(spec.id)
            if existing is not None:
                existing.take(spec)
                if existing.progress is None:
                    self.items.remove(existing)
                    self.items.insert(0, existing)
                return existing, []
        for existing in self.items:
            if existing.same_as(spec):
                existing.count += 1
                existing.timeout = spec.timeout
                self.items.remove(existing)
                self.items.insert(0, existing)
                return existing, []
        self.items.insert(0, spec)
        dropped = self.items[self.limit:]
        del self.items[self.limit:]
        return spec, dropped

    def remove(self, key):
        before = len(self.items)
        self.items = [s for s in self.items if s.key != key]
        return len(self.items) != before

    def find(self, toast_id):
        for spec in self.items:
            if spec.id is not None and spec.id == str(toast_id):
                return spec
        return None

    @property
    def front(self):
        return self.items[0] if self.items else None

    def depth(self, key):
        """0 for the front toast, 1 behind it, ...; None when not shown."""
        for i, spec in enumerate(self.items):
            if spec.key == key:
                return i
        return None

    def __len__(self):
        return len(self.items)
