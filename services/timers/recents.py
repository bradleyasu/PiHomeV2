"""Timers started before, for the one-tap "Start again" lists.

``cache/timer_recents.json``, newest first, one entry per name (case-blind).
Unnamed timers ("12 min timer") are not kept: the quick chips already cover
plain durations. Kivy-free; tested in test_recents.py.
"""

import json
import os
import threading
from datetime import datetime

from util.phlog import PIHOME_LOGGER

PATH = "cache/timer_recents.json"
MAX = 12


def _key(name):
    return " ".join((name or "").split()).lower()


def is_auto(label):
    return _key(label).endswith(" timer") or not _key(label)


class TimerRecents:
    def __init__(self, path=PATH):
        self.path = path
        self._lock = threading.Lock()
        self._items = None

    def _load(self):
        if self._items is None:
            items = []
            try:
                with open(self.path) as f:
                    raw = json.load(f)
                items = [e for e in raw if isinstance(e, dict) and e.get("label") and e.get("seconds")]
            except FileNotFoundError:
                pass
            except Exception as e:
                PIHOME_LOGGER.error(f"TimerRecents: unreadable {self.path}: {e}")
            self._items = items
        return self._items

    def items(self):
        """[{label, seconds, used: datetime}] newest first."""
        with self._lock:
            out = []
            for e in self._load():
                try:
                    used = datetime.fromisoformat(e.get("used"))
                except Exception:
                    used = datetime.now()
                out.append({"label": e["label"], "seconds": int(e["seconds"]), "used": used})
            return out

    def record(self, label, seconds):
        if is_auto(label) or seconds <= 0:
            return
        label = " ".join(label.split())
        with self._lock:
            items = [e for e in self._load() if _key(e["label"]) != _key(label)]
            items.insert(0, {"label": label, "seconds": int(round(seconds)),
                             "used": datetime.now().isoformat(timespec="seconds")})
            self._items = items[:MAX]
            try:
                os.makedirs(os.path.dirname(self.path) or ".", exist_ok=True)
                tmp = self.path + ".tmp"
                with open(tmp, "w") as f:
                    json.dump(self._items, f, indent=1)
                os.replace(tmp, self.path)
            except Exception as e:
                PIHOME_LOGGER.error(f"TimerRecents: could not save {self.path}: {e}")


TIMER_RECENTS = TimerRecents()
