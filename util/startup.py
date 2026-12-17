"""What PiHome is doing as it starts, whether the last start crashed, and
what's new since the last version. Kivy-free; tests in util/test_startup.py.

``STARTUP`` is a list of steps (network, Home Assistant, apps, background
services, Home widgets, weather). The code doing each step reports to it from
any thread; the startup card on Home (composites/Startup/) draws it and hands
over to Home once every step has finished, or after ``CEILING_S``.

``GUARD`` keeps a marker file in cache/ while PiHome is young: written at
start, removed after ``HEALTHY_S`` running or on a clean stop. Found at the
next start, it means that start crashed. Two in a row and PiHome starts in
Safe start by itself: only its own screens, no apps, no screen services and
no Home widgets, so one broken app can't keep it down (updates arrive over
MQTT/HTTP, which still start). After one crash the card asks.
"""

import json
import os
import subprocess
import threading
import time

WAITING, RUNNING, DONE, FAILED, SKIPPED = "waiting", "running", "done", "failed", "skipped"
FINISHED = (DONE, FAILED, SKIPPED)

STEPS = (
    ("network", "Network"),
    ("homeassistant", "Home Assistant"),
    ("apps", "Apps"),
    ("services", "Background services"),
    ("widgets", "Home widgets"),
    ("weather", "Weather"),
)

# What doesn't work while a step has failed: the line under its name on the card.
IMPACT = {
    "network": "Weather, Home Assistant and updates need the network. PiHome keeps trying.",
    "homeassistant": "Lights, the thermostat and Home Assistant automations wait for it. "
                     "PiHome keeps trying and lets you know when it connects.",
    "apps": "Left out of the app menu until it's fixed.",
    "services": "Its automations and Home widgets may not update.",
    "widgets": "Those widgets show as Offline on Home.",
    "weather": "Weather on Home stays empty until it answers.",
}

CEILING_S = 25          # hand over to Home by then, whatever is still going
MIN_SHOW_S = 2.5        # never flash the card
GO_ON_S = 20            # a failure waits this long for a choice, then goes on
HEALTHY_S = 60          # running this long means the start went fine
CHOICE_S = 30           # the crash card picks its default after this long

GUARD_FILE = "cache/startup_guard.json"
SAFE_NEXT_FILE = "cache/startup_safe_next"     # "restart in Safe start" was asked for

# What a Safe start loads: PiHome's own screens, none of the apps (an app's
# module can start its own background work when it loads).
SAFE_SCREENS = {"_home", "_task", "_settings", "_devtools", "_timers", "_timer_done", "_shutdown",
                "_theme", "_display", "_display_image"}
VERSION_FILE = "cache/startup_version.json"


class Step:
    __slots__ = ("key", "label", "state", "value", "detail", "retry", "changed")

    def __init__(self, key, label):
        self.key, self.label = key, label
        self.state, self.value, self.detail = WAITING, "", ""
        self.retry = None
        self.changed = 0.0

    def as_dict(self):
        return {"key": self.key, "label": self.label, "state": self.state, "value": self.value,
                "detail": self.detail, "can_retry": self.retry is not None}


class Startup:
    """The steps, thread-safe, with change listeners (called on the reporting
    thread: marshal to the UI yourself)."""

    def __init__(self, steps=STEPS, clock=time.monotonic):
        self._clock = clock
        self._lock = threading.RLock()
        self._steps = {k: Step(k, label) for k, label in steps}
        self._order = [k for k, _ in steps]
        self._listeners = []
        self.started = clock()
        self.shown_at = None    # when the card appeared: its timings count from here
        self.apps_at = None     # when the apps finished loading: so does the ceiling
        self.ready_at = None

    def _set(self, key, state, value=None, detail=None, retry=None):
        with self._lock:
            s = self._steps.get(key)
            if s is None:
                return
            old = (s.state, s.value, s.detail)
            s.state = state
            if value is not None:
                s.value = value
            if detail is not None:
                s.detail = detail
            if retry is not None:
                s.retry = retry
            s.changed = self._clock()
            if old == (s.state, s.value, s.detail):
                return
            if key == "apps" and state in FINISHED and self.apps_at is None:
                self.apps_at = self._clock()
            if self.ready_at is None and self.all_finished():
                self.ready_at = self._clock()
        self._notify(key)

    def running(self, key, value="", retry=None):
        self._set(key, RUNNING, value, "", retry)

    def done(self, key, value=""):
        self._set(key, DONE, value, "")

    def failed(self, key, value, detail="", retry=None):
        self._set(key, FAILED, value, detail, retry)

    def skipped(self, key, value="Off"):
        self._set(key, SKIPPED, value, "")

    def state(self, key):
        return self._steps[key].state

    def retry(self, key):
        """Run a failed step's retry (on a thread). True if it has one."""
        fn = self._steps[key].retry
        if fn is None:
            return False
        self.running(key, "Trying again")
        threading.Thread(target=fn, daemon=True, name="startup-retry-" + key).start()
        return True

    def steps(self):
        with self._lock:
            return [self._steps[k].as_dict() for k in self._order]

    def failures(self):
        return [s for s in self.steps() if s["state"] == FAILED]

    def all_finished(self):
        return all(self._steps[k].state in FINISHED for k in self._order)

    def elapsed(self):
        return self._clock() - self.started

    def shown(self):
        """The card is on screen. Loading the apps alone can take 25 s on a
        Pi 3, so its minimum and ceiling count from now, not from start."""
        if self.shown_at is None:
            self.shown_at = self._clock()

    def on_screen(self):
        return self._clock() - (self.shown_at if self.shown_at is not None else self.started)

    def progress(self):
        """0..1: finished steps, with running ones counting half."""
        steps = self.steps()
        score = sum(1 if s["state"] in FINISHED else 0.5 if s["state"] == RUNNING else 0 for s in steps)
        return score / max(1, len(steps))

    def ready(self):
        """Time to show Home: everything finished (and shown a moment), or the
        ceiling passed."""
        apps = self._steps.get("apps")
        if apps is not None and apps.state not in FINISHED:
            return False        # Home isn't loaded yet: nothing to hand over to
        e = self.on_screen()
        since = self._clock() - max(self.shown_at or self.started, self.apps_at or 0)
        return (self.all_finished() and e >= MIN_SHOW_S) or since >= CEILING_S

    def ready_in(self):
        """Whole seconds from start to ready (for "Ready in 14 s")."""
        end = self.ready_at if self.ready_at is not None else self._clock()
        return max(1, int(round(end - self.started)))

    def left_text(self):
        """"Waiting for Home Assistant" when only network steps are left (their
        time can't be guessed), else a rough "About 5 s to go"."""
        if self.all_finished():
            return "Ready"
        open_steps = [s for s in self.steps() if s["state"] not in FINISHED]
        if all(s["key"] in ("network", "homeassistant", "weather") for s in open_steps):
            names = [s["label"] for s in open_steps]
            return "Waiting for " + (" and ".join(names) if len(names) <= 2 else ", ".join(names[:-1]) + " and " + names[-1])
        p = self.progress()
        e = self.elapsed()
        guess = e / p - e if p > 0.15 else CEILING_S - self.on_screen()
        guess = max(1, min(CEILING_S - self.on_screen(), guess))
        return "About %d s to go" % max(1, int(round(guess)))

    def add_listener(self, fn):
        if fn not in self._listeners:
            self._listeners.append(fn)

    def remove_listener(self, fn):
        if fn in self._listeners:
            self._listeners.remove(fn)

    def _notify(self, key):
        for fn in list(self._listeners):
            try:
                fn(key)
            except Exception:
                pass


def apps_value(loaded, failed_names):
    """The Apps row: "34 loaded", or "33 loaded, Hex didn't load"."""
    if not failed_names:
        return "%d loaded" % loaded
    if len(failed_names) == 1:
        return "%d loaded, %s didn't" % (loaded, failed_names[0])
    return "%d loaded, %d didn't" % (loaded, len(failed_names))


def last_line(tb):
    """The exception line of a traceback ("KeyError: 'x'"), for one-line display."""
    lines = [ln.strip() for ln in (tb or "").strip().splitlines() if ln.strip()]
    return lines[-1][:200] if lines else ""


# ── Crash guard ─────────────────────────────────────────────────────────────

class CrashGuard:
    """The marker file. ``begin()`` once at start; ``healthy()`` after a
    minute; ``clean_exit()`` on a deliberate stop."""

    def __init__(self, path=GUARD_FILE, clock=time.time, safe_next=SAFE_NEXT_FILE):
        self.path, self._clock, self._safe_next = path, clock, safe_next
        self.crashed = False        # the last start ended without a clean stop
        self.streak = 0             # starts in a row that crashed
        self.error = ""             # its traceback, when one was caught
        self.when = None            # when that start began
        self.step = ""              # what it was doing
        self.version = ""
        self.safe = False           # this run is a Safe start
        self.asked_safe = False     # ...because the user asked for it
        self._data = {}

    def begin(self, version=""):
        prev = _read(self.path)
        if prev is not None:
            self.crashed = True
            self.streak = int(prev.get("streak", 0)) + 1
            self.error = str(prev.get("error") or "")
            self.when = prev.get("started")
            self.step = str(prev.get("step") or "")
            self.version = str(prev.get("version") or "")
        self.asked_safe = os.path.exists(self._safe_next)
        _remove(self._safe_next)
        self.safe = self.asked_safe or (self.crashed and self.streak >= 2)
        self._data = {"started": self._clock(), "streak": self.streak if self.crashed else 0,
                      "version": version, "step": "starting"}
        self._save()
        return self

    def ask_safe_next(self):
        """The next start is a Safe start (then back to normal)."""
        try:
            _write(self._safe_next, {"at": self._clock()})
        except Exception:
            pass

    def note_step(self, text):
        if self._data and self._data.get("step") != text:
            self._data["step"] = text
            self._save()

    def record_error(self, tb):
        if self._data:
            self._data["error"] = (tb or "")[-3000:]
            self._save()

    def healthy(self):
        """Ran long enough: forget the marker (and the streak)."""
        self._data = {}
        _remove(self.path)

    clean_exit = healthy

    def _save(self):
        try:
            _write(self.path, self._data)
        except Exception:
            pass


def crash_summary(guard, now=None, streak=True):
    """The crash card's sentence: "Twice in a row, at 9:41 PM, while starting
    background services." (``guard.when`` is epoch seconds)."""
    parts = []
    if streak and guard.streak >= 2:
        parts.append("Twice in a row" if guard.streak == 2 else "%d times in a row" % guard.streak)
    if guard.when:
        t = time.localtime(guard.when)
        parts.append("at " + time.strftime("%I:%M %p", t).lstrip("0"))
    if guard.step and guard.step != "starting":
        parts.append("while " + guard.step)
    text = ", ".join(parts)
    text = (text[0].upper() + text[1:] + ".") if text else "During the last start."
    if not guard.error:
        text += " No error was caught: it may have run out of memory or been stopped by the system."
    return text


# ── Version and what's new ──────────────────────────────────────────────────

def git(*args, timeout=4):
    try:
        out = subprocess.run(["git", "-c", "safe.directory=*"] + list(args), stdout=subprocess.PIPE,
                             stderr=subprocess.DEVNULL, timeout=timeout, cwd=os.getcwd())
        return out.stdout.decode("utf-8", "replace").strip() if out.returncode == 0 else None
    except Exception:
        return None


def current_version():
    return git("rev-parse", "--short", "HEAD") or ""


SKIP_SUBJECTS = ("merge ", "deploy web", "wip", "revert ")


def news_items(subjects, limit=4):
    """Commit titles as card lines: "Hex: redesign, ..." -> ("Hex", "Redesign, ...").
    Returns (items, more): up to ``limit`` items and how many were left out."""
    items = []
    for s in subjects:
        s = (s or "").strip()
        if not s or s.lower().startswith(SKIP_SUBJECTS):
            continue
        if ": " in s and len(s.split(": ", 1)[0]) <= 28:
            head, rest = s.split(": ", 1)
            rest = rest[:1].upper() + rest[1:]
        else:
            head, rest = s, ""
        items.append((head, rest))
    return items[:limit], max(0, len(items) - limit)


def whats_new(path=VERSION_FILE, version=None, log=None):
    """Compare this version with the last one seen and remember it.

    Returns {"from", "to", "items", "more"} when PiHome changed version since
    the last start and there's something to say, else None. ``log(old, new)``
    returns commit titles, newest first (git by default)."""
    version = version if version is not None else current_version()
    if not version:
        return None
    prev = (_read(path) or {}).get("version")
    if prev == version:
        return None
    try:
        _write(path, {"version": version, "seen": time.time()})
    except Exception:
        pass
    if not prev:
        return None                       # first start with this feature: nothing to compare
    if log is None:
        def log(old, new):
            out = git("log", "--no-merges", "--format=%s", "-n", "12", "%s..%s" % (old, new))
            return out.splitlines() if out else []
    items, more = news_items(log(prev, version))
    if not items:
        return None
    return {"from": prev, "to": version, "items": items, "more": more}


def _read(path):
    try:
        with open(path) as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except FileNotFoundError:
        return None
    except Exception:
        return {}


def _write(path, data):
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w") as f:
        json.dump(data, f)
    os.replace(tmp, path)


def _remove(path):
    try:
        os.remove(path)
    except FileNotFoundError:
        pass
    except Exception:
        pass


STARTUP = Startup()
GUARD = CrashGuard()
