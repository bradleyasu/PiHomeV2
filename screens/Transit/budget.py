"""API budget guard for the Transit screen.

The developer Transit API key is rate limited to 5 requests/minute and 1500
requests/month. This guard enforces both limits before any call is made and
persists the monthly counter to disk so the budget survives app restarts.

Pure Python and side-effect-free apart from the JSON file it reads/writes, so the
core accounting can be unit tested headlessly. A `time_fn` hook is injected to
make the time-window logic deterministic in tests.
"""

import json
import os
import threading
import time


class BudgetGuard:
    """Token-bucket (per-minute) + persistent monthly counter."""

    def __init__(self, path="cache/transit_budget.json",
                 per_minute=5, per_month=1500, time_fn=time.time):
        self._path = path
        self._per_minute = per_minute
        self._per_month = per_month
        self._time = time_fn
        self._lock = threading.RLock()

        # Timestamps (epoch seconds) of recent calls within the trailing minute.
        self._recent = []
        # {"month": "YYYY-MM", "count": int}
        self._month_key = self._current_month()
        self._month_count = 0
        self._load()

    # ── Persistence ───────────────────────────────────────────────────

    def _current_month(self):
        return time.strftime("%Y-%m", time.gmtime(self._time()))

    def _load(self):
        try:
            with open(self._path) as fh:
                data = json.load(fh)
            if data.get("month") == self._month_key:
                self._month_count = int(data.get("count", 0))
            else:
                # New month — counter resets.
                self._month_count = 0
        except (OSError, ValueError, TypeError):
            self._month_count = 0

    def _save(self):
        try:
            os.makedirs(os.path.dirname(self._path), exist_ok=True)
            with open(self._path, "w") as fh:
                json.dump({"month": self._month_key, "count": self._month_count}, fh)
        except OSError:
            pass

    # ── Accounting ────────────────────────────────────────────────────

    def _roll_month(self):
        key = self._current_month()
        if key != self._month_key:
            self._month_key = key
            self._month_count = 0

    def _prune(self, now):
        cutoff = now - 60.0
        self._recent = [t for t in self._recent if t > cutoff]

    def can_spend(self, n=1):
        """True if `n` calls fit within both the per-minute and monthly limits."""
        with self._lock:
            now = self._time()
            self._roll_month()
            self._prune(now)
            if len(self._recent) + n > self._per_minute:
                return False
            if self._month_count + n > self._per_month:
                return False
            return True

    def try_spend(self, n=1):
        """Atomically reserve `n` calls. Returns True if granted, else False."""
        with self._lock:
            if not self.can_spend(n):
                return False
            now = self._time()
            self._recent.extend([now] * n)
            self._month_count += n
            self._save()
            return True

    # ── Introspection (for the UI meters) ─────────────────────────────

    @property
    def month_remaining(self):
        with self._lock:
            self._roll_month()
            return max(0, self._per_month - self._month_count)

    @property
    def month_used(self):
        with self._lock:
            self._roll_month()
            return self._month_count

    @property
    def per_month(self):
        return self._per_month

    def seconds_until_token(self):
        """Seconds until a per-minute slot frees up (0 if one is available now)."""
        with self._lock:
            now = self._time()
            self._prune(now)
            if len(self._recent) < self._per_minute:
                return 0.0
            oldest = min(self._recent)
            return max(0.0, 60.0 - (now - oldest))


_SHARED = {}
_SHARED_LOCK = threading.Lock()


def shared_guard(path="cache/transit_budget.json"):
    """The one BudgetGuard for ``path`` in this process.

    The screen and the Home widget must spend from the same instance: each guard
    keeps its counters in memory and rewrites the file, so two guards on one file
    would undercount and overwrite each other.
    """
    with _SHARED_LOCK:
        guard = _SHARED.get(path)
        if guard is None:
            guard = _SHARED[path] = BudgetGuard(path=path)
        return guard
