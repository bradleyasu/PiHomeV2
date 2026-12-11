"""Which home widgets are placed on the context strip, and in what order.

Layouts live in ``cache/home_layout.json`` (gitignored)::

    {
        "version": 1,
        "slots": 4,
        "active": "default",
        "layouts": {"default": ["calendar.next", "bambu.print"]}
    }

Milestone 1 only reads the file. With no file (the normal case until edit mode
exists) the strip is filled with the first ``slots`` registered widgets by
priority, skipping ones that still need setup, and nothing is written.

An id whose screen has been removed is skipped when placing chips but kept in the
file, so reinstalling the screen brings the chip back.

Kivy-free; unit-tested in ``services/homelayout/test_homelayout.py``.
"""

import json
import os

from util.homewidgets import HOME_WIDGETS, STATUS_NEEDS_SETUP
from util.phlog import PIHOME_LOGGER

LAYOUT_FILE = "cache/home_layout.json"
DEFAULT_SLOTS = 4
MAX_SLOTS = 4
DEFAULT_MODE = "default"


class HomeLayout:
    def __init__(self, path=LAYOUT_FILE, registry=None):
        self._path = path
        self._registry = registry if registry is not None else HOME_WIDGETS

    # ── File ──

    def load(self):
        """Return the parsed layout file, or None when absent or unusable."""
        if not os.path.exists(self._path):
            return None
        try:
            with open(self._path, "r") as f:
                data = json.load(f)
        except Exception as e:
            PIHOME_LOGGER.error(f"HomeLayout: unreadable {self._path}, using defaults: {e}")
            return None
        if not isinstance(data, dict) or not isinstance(data.get("layouts"), dict):
            PIHOME_LOGGER.error(f"HomeLayout: malformed {self._path}, using defaults")
            return None
        return data

    def has_saved_layout(self):
        return self.load() is not None

    # ── Placement ──

    def slots(self, data=None):
        data = data if data is not None else self.load()
        try:
            n = int((data or {}).get("slots", DEFAULT_SLOTS))
        except (TypeError, ValueError):
            n = DEFAULT_SLOTS
        return max(1, min(MAX_SLOTS, n))

    def default_ids(self, slots=DEFAULT_SLOTS):
        """First *slots* registered widgets by priority that don't need setup."""
        ids = []
        for entry in self._registry.list():
            if self._registry.status_of(entry.id) == STATUS_NEEDS_SETUP:
                continue
            ids.append(entry.id)
            if len(ids) >= slots:
                break
        return ids

    def placed_ids(self, mode=None):
        """The widget ids to show, in order, for *mode* (default: the active one)."""
        data = self.load()
        if data is None:
            return self.default_ids(DEFAULT_SLOTS)
        mode = mode or data.get("active") or DEFAULT_MODE
        saved = data["layouts"].get(mode)
        if not isinstance(saved, list):
            saved = data["layouts"].get(DEFAULT_MODE, [])
        if not isinstance(saved, list):
            return []
        ids = []
        for wid in saved:
            if isinstance(wid, str) and wid in self._registry and wid not in ids:
                ids.append(wid)
        return ids[: self.slots(data)]


HOME_LAYOUT = HomeLayout()
