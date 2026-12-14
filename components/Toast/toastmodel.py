"""Toast stacking rules, kept free of Kivy so they can be unit-tested.

A :class:`ToastQueue` holds the toasts on screen, newest first. It decides what
a new toast does: join the stack, or bump the count of an identical one that is
still showing. The widgets in ``toast.py`` only draw what it says.
"""

import itertools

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

    def __init__(self, message, level="info", timeout=5):
        self.key = next(ToastSpec._ids)
        self.message = ascii_text(message)
        self.tone = normalize_level(level)
        self.timeout = normalize_timeout(timeout)
        self.count = 1

    def same_as(self, other):
        return self.message == other.message and self.tone == other.tone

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
        """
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
