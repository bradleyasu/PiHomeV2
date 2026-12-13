"""Tasks made before, so the new-task drawer can offer them again.

The task manager forgets a task 12 hours after it finishes, so the drawer's
"Again?" chips and typing suggestions read from this small list instead:
``cache/task_recents.json``, newest first, one entry per name (case-blind),
at most ``MAX`` entries. It also keeps the drawer's last choices so the next
task starts from them.

Kivy-free and unit-tested (``test_recents.py``).
"""

import json
import os
import threading
from datetime import datetime, timedelta

from util.phlog import PIHOME_LOGGER

PATH = "cache/task_recents.json"
MAX = 20


def _key(name):
    return " ".join((name or "").split()).lower()


def entry_for(name, description, priority, repeat_days, start):
    """The stored shape of one past task."""
    return {"name": " ".join((name or "").split()), "description": description or "",
            "priority": int(priority or 2), "repeat_days": int(repeat_days or 0),
            "time": start.strftime("%H:%M") if start else None,
            "used": datetime.now().isoformat(timespec="seconds")}


def next_at(hhmm, now):
    """The next time the clock reads *hhmm*: later today, else tomorrow."""
    h, m = (int(x) for x in hhmm.split(":"))
    t = now.replace(hour=h, minute=m, second=0, microsecond=0)
    return t if t > now + timedelta(minutes=1) else t + timedelta(days=1)


def matches(entries, prefix, limit=3):
    """Entries whose name starts with (or has a word starting with) *prefix*."""
    p = _key(prefix)
    if not p:
        return list(entries[:limit])
    starts = [e for e in entries if _key(e["name"]).startswith(p)]
    words = [e for e in entries if e not in starts and any(w.startswith(p) for w in _key(e["name"]).split())]
    return (starts + words)[:limit]


def merge(entries, new):
    """*new* first, replacing any entry of the same name; capped at MAX."""
    k = _key(new["name"])
    return ([new] + [e for e in entries if _key(e["name"]) != k])[:MAX]


class TaskRecents:
    def __init__(self, path=PATH):
        self.path = path
        self._lock = threading.Lock()
        self._data = None

    def _load(self):
        if self._data is None:
            data = {"tasks": [], "last": {}}
            try:
                with open(self.path) as f:
                    raw = json.load(f)
                if isinstance(raw, dict):
                    data["tasks"] = [e for e in raw.get("tasks", []) if isinstance(e, dict) and e.get("name")]
                    data["last"] = raw.get("last") if isinstance(raw.get("last"), dict) else {}
            except FileNotFoundError:
                pass
            except Exception as e:
                PIHOME_LOGGER.error(f"TaskRecents: unreadable {self.path}: {e}")
            self._data = data
        return self._data

    def _save(self):
        try:
            os.makedirs(os.path.dirname(self.path) or ".", exist_ok=True)
            tmp = self.path + ".tmp"
            with open(tmp, "w") as f:
                json.dump(self._data, f, indent=1)
            os.replace(tmp, self.path)
        except Exception as e:
            PIHOME_LOGGER.error(f"TaskRecents: could not save {self.path}: {e}")

    def tasks(self, extra=()):
        """Past tasks, newest first, then any *extra* entries (e.g. tasks still
        scheduled) whose names aren't already listed."""
        with self._lock:
            out = list(self._load()["tasks"])
        seen = {_key(e["name"]) for e in out}
        for e in extra:
            if _key(e["name"]) not in seen:
                out.append(e)
                seen.add(_key(e["name"]))
        return out

    def record(self, entry, last=None):
        with self._lock:
            d = self._load()
            d["tasks"] = merge(d["tasks"], entry)
            if last is not None:
                d["last"] = dict(last)
            self._save()

    def last(self):
        with self._lock:
            return dict(self._load().get("last") or {})


TASK_RECENTS = TaskRecents()
