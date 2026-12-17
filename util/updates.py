"""Checking for PiHome updates, and handing them to the updater.

PiHome checks GitHub with ``git fetch`` at start and every few hours, and
compares its commit with the newest one on its channel:

- ``latest``: the branch it was cloned from (master). PiHome's own Pi.
- ``releases``: the newest ``v*`` tag (``v2.0.0``). Installs from pihome.io.

What happens when there's one is the ``when`` setting: ``night`` installs it
between 3 and 4 AM when nobody has touched the screen for half an hour, ``ask``
files a notification with Install, ``off`` only checks when asked to.

Installing goes through the restart screen (``util/power.py``), which hands the
chosen commit to ``util/updaterun.py``, run by the ``pihome-update`` systemd
unit outside the app; that installs it, and goes back if it doesn't start.

The functions at the top are pure (tests in ``util/test_updates.py``); the
``Updates`` service below them is the only part that touches git, files,
systemd and Kivy.
"""

import json
import os
import subprocess
import sys
import threading
import time

from util import updaterun as ur

CHANNELS = ("latest", "releases")
WHENS = ("night", "ask", "off")
CHECK_EVERY_S = 6 * 3600
FIRST_CHECK_S = 90             # after start, once things have settled
TICK_S = 600
NIGHT = (3, 4)                 # local hours: install from 3:00 to 3:59
IDLE_S = 30 * 60
UNIT = "/etc/systemd/system/pihome-update.service"

AVAILABLE, CURRENT, FAILED, SKIPPED = "available", "current", "failed", "skipped"


# ── pure ────────────────────────────────────────────────────────────────────

def read_when(value):
    v = str(value or "").strip().lower()
    if v.startswith("auto") or v == "night":
        return "night"
    if v.startswith("ask"):
        return "ask"
    if v in ("off", "never", "0", "false"):
        return "off"
    return "night"


def read_channel(value):
    v = str(value or "").strip().lower()
    return "releases" if v.startswith("release") else "latest"


def version_key(tag):
    """Sort key for v-tags: v2.10.0 after v2.9.1; anything odd sorts first."""
    parts = []
    for p in tag.lstrip("vV").replace("-", ".").split("."):
        parts.append((0, int(p)) if p.isdigit() else (-1, p))
    return parts


def pick_release(tags):
    """The newest v-tag of ``tags`` (names), or None."""
    tags = [t for t in tags if t[:1] in ("v", "V") and t[1:2].isdigit()]
    return max(tags, key=version_key) if tags else None


def plural(n, word):
    return "%d %s%s" % (n, word, "" if n == 1 else "s")


def ago(seconds):
    if seconds < 90:
        return "just now"
    if seconds < 90 * 60:
        return "%d min ago" % round(seconds / 60)
    if seconds < 36 * 3600:
        return "%d h ago" % round(seconds / 3600)
    return plural(round(seconds / 86400), "day") + " ago"


def status_text(info, now):
    """One line for Dev Tools and Settings: "Up to date, checked 2 h ago"."""
    if not info:
        return "Not checked yet"
    when = ago(now - info.get("checked_at", now))
    state = info.get("state")
    if state == AVAILABLE:
        return "%s ready (%s)" % (plural(info.get("count", 0), "change"), info.get("label", ""))
    if state == FAILED:
        return "Couldn't check, %s" % when
    if state == SKIPPED:
        return "Skipped %s: it didn't start" % info.get("label", "")
    return "Up to date, checked %s" % when


def night_due(when, info, hour, idle_s, tried):
    """Install now? Only on ``night``, from 3 to 4 AM, with an update not
    tried yet tonight, after half an hour without a touch."""
    return (when == "night" and info is not None and info.get("state") == AVAILABLE
            and NIGHT[0] <= hour < NIGHT[1] and idle_s >= IDLE_S
            and info.get("target") != tried)


def result_notice(result):
    """(title, text, level) to show once about the updater's last run, or None."""
    if not result or result.get("seen"):
        return None
    if result.get("rolled_back"):
        return ("Update didn't start",
                "%s didn't start, so PiHome went back to %s. It won't try %s again." % (
                    result.get("to"), result.get("from"), result.get("to")), "warning")
    if result.get("error") and not result.get("ok"):
        return ("Update didn't install", result["error"] + ".", "warning")
    return None


def unit_text(repo, python="/usr/bin/python3"):
    return ("[Unit]\nDescription=PiHome updater\nAfter=network-online.target\n\n"
            "[Service]\nType=oneshot\nWorkingDirectory={repo}\n"
            "ExecStart={py} {repo}/util/updaterun.py\nTimeoutStartSec=2700\n").format(repo=repo, py=python)


# ── git ─────────────────────────────────────────────────────────────────────

def _git(repo, *args, timeout=20):
    try:
        p = subprocess.run(["git", "-c", "safe.directory=*", "-C", repo] + list(args),
                           stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=timeout)
        return p.returncode == 0, p.stdout.decode("utf-8", "replace").strip(), \
            p.stderr.decode("utf-8", "replace").strip()
    except Exception as e:
        return False, "", str(e)


def check(repo, channel, skip=(), git=_git, now=time.time):
    """Fetch, then what's newer on the channel. Returns the info dict:
    ``state`` (available/current/failed/skipped), ``target`` (sha), ``label``
    (tag or short sha), ``count``, ``titles``, ``checked_at``, ``error``."""
    info = {"state": FAILED, "checked_at": now(), "channel": channel}
    ok, _, err = git(repo, "fetch", "--tags", "--prune", "--quiet", "origin", timeout=90)
    if not ok:
        info["error"] = "Couldn't reach GitHub"
        info["detail"] = err[-300:]
        return info
    ok, head, _ = git(repo, "rev-parse", "HEAD")
    if not ok:
        info["error"] = "This PiHome isn't a git checkout"
        return info
    if channel == "releases":
        ok, out, _ = git(repo, "tag", "-l", "v*", "--contains", "HEAD")
        tag = pick_release(out.split()) if ok else None
        if not tag:
            info.update(state=CURRENT, note="No release newer than this one")
            return info
        ok, target, _ = git(repo, "rev-list", "-n", "1", tag)
        label = tag
    else:
        ok, up, _ = git(repo, "rev-parse", "--abbrev-ref", "--symbolic-full-name", "@{u}")
        ref = up if ok and up else "origin/master"
        ok, target, _ = git(repo, "rev-parse", ref)
        label = target[:7] if ok else ""
    if not ok or not target:
        info["error"] = "Couldn't find the newest version"
        return info
    info.update(target=target, label=label)
    if target == head:
        info["state"] = CURRENT
        return info
    if not git(repo, "merge-base", "--is-ancestor", head, target)[0]:
        # This PiHome is ahead of the channel, or off on its own branch.
        info.update(state=CURRENT, note="Newer than %s" % label)
        return info
    if target in skip:
        info["state"] = SKIPPED
        return info
    ok, n, _ = git(repo, "rev-list", "--count", "%s..%s" % (head, target))
    ok2, log, _ = git(repo, "log", "--no-merges", "--format=%s", "-n", "12", "%s..%s" % (head, target))
    info.update(state=AVAILABLE, count=int(n) if ok and n.isdigit() else 1,
                titles=log.splitlines() if ok2 else [])
    return info


# ── service ─────────────────────────────────────────────────────────────────

class Updates:
    """The checks, the settings and the hand-over. ``start()`` from the app."""

    def __init__(self, repo=None):
        self.repo = repo or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        self.info = None
        self._lock = threading.Lock()
        self._listeners = []
        self._stop = threading.Event()
        self._last_touch = time.time()
        self._tried = None
        self._notified = None
        self._started = False

    # settings
    @staticmethod
    def when():
        from util.configuration import CONFIG
        return read_when(CONFIG.get("updates", "when", "Automatically at night"))

    @staticmethod
    def channel():
        from util.configuration import CONFIG
        return read_channel(CONFIG.get("updates", "channel", "Latest"))

    def path(self, rel):
        return os.path.join(self.repo, rel)

    def state(self):
        return ur._read(self.path(ur.STATE)) or {}

    def status(self):
        return status_text(self.info, time.time())

    # lifecycle
    def start(self):
        if self._started:
            return
        self._started = True
        try:
            from kivy.core.window import Window
            Window.bind(on_touch_down=self._touched)
        except Exception:
            pass
        threading.Thread(target=self._loop, daemon=True, name="pihome-updates").start()

    def shutdown(self):
        self._stop.set()

    def _touched(self, *_):
        self._last_touch = time.time()

    def touched(self):
        """The knob counts as using it too."""
        self._last_touch = time.time()

    def _loop(self):
        self._install_unit()
        if self._stop.wait(FIRST_CHECK_S):
            return
        last = 0
        while not self._stop.is_set():
            if self.when() != "off" and time.time() - last >= CHECK_EVERY_S:
                last = time.time()
                self._check()
                self._after_check()
            self._night()
            self._stop.wait(TICK_S)

    # checking
    def check_now(self, done=None):
        """Check on a thread; ``done(info)`` on the main thread."""
        def work():
            info = self._check()
            if done is not None:
                from kivy.clock import Clock
                Clock.schedule_once(lambda dt: done(info), 0)
        threading.Thread(target=work, daemon=True, name="pihome-update-check").start()

    def _check(self):
        with self._lock:
            info = check(self.repo, self.channel(), self.state().get("skip", []))
        self.info = info
        from util.phlog import PIHOME_LOGGER
        PIHOME_LOGGER.info("Updates: %s %s" % (info.get("state"), info.get("label") or info.get("error") or ""))
        for fn in list(self._listeners):
            try:
                fn(info)
            except Exception:
                pass
        return info

    def add_listener(self, fn):
        if fn not in self._listeners:
            self._listeners.append(fn)

    def remove_listener(self, fn):
        if fn in self._listeners:
            self._listeners.remove(fn)

    def _after_check(self):
        info = self.info
        if not info or info.get("state") != AVAILABLE or self.when() != "ask":
            return
        if info.get("target") == self._notified:
            return
        self._notified = info.get("target")
        try:
            from events.notificationevent import NotificationEvent
            from util.helpers import run_on_main_thread_async
            text = "%s: %s" % (plural(info.get("count", 0), "change"), "; ".join(info.get("titles", [])[:3]))
            ev = NotificationEvent(title="PiHome update ready", description=text[:300], level="info",
                                   id="pihome_update", event={"type": "update", "action": "install", "ask": False})
            run_on_main_thread_async(ev.execute)
        except Exception as e:
            from util.phlog import PIHOME_LOGGER
            PIHOME_LOGGER.error("Updates: notification failed: %s" % e)

    def _night(self):
        info = self.info
        hour = time.localtime().tm_hour
        if not night_due(self.when(), info, hour, time.time() - self._last_touch, self._tried):
            return
        self._tried = info.get("target")
        from util import power
        power.request_async("update", reason="night", ask=True)

    # installing
    def can_install(self):
        return sys.platform.startswith("linux") and os.path.isdir("/run/systemd/system")

    def request(self, info, reason="", restart=False):
        """Hand ``info``'s target to the updater. Returns (ok, error)."""
        if not info or not info.get("target"):
            return False, "Nothing to install"
        if not self.can_install():
            return False, "Updates install on the Pi only"
        try:
            ur._write(self.path(ur.REQUEST), {"target": info["target"], "label": info.get("label", ""),
                                              "reason": reason, "restart": restart, "at": time.time()})
            self._install_unit()
            p = subprocess.run(["systemctl", "start", "--no-block", "pihome-update"],
                               stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=20)
            if p.returncode != 0:
                return False, p.stdout.decode("utf-8", "replace").strip()[-200:] or "The updater didn't start"
            return True, ""
        except Exception as e:
            return False, str(e)

    def last_result(self):
        return ur._read(self.path(ur.RESULT))

    def take_result_notice(self):
        """The updater's last outcome, once: (title, text, level) or None."""
        res = self.last_result()
        notice = result_notice(res)
        if res and not res.get("seen"):
            res["seen"] = True
            try:
                ur._write(self.path(ur.RESULT), res)
            except Exception:
                pass
        return notice

    def _install_unit(self):
        """Install or refresh the updater's systemd unit (PiHome runs as root)."""
        if not self.can_install() or not os.path.isdir(os.path.dirname(UNIT)):
            return
        text = unit_text(self.repo)
        try:
            with open(UNIT) as f:
                if f.read() == text:
                    return
        except Exception:
            pass
        try:
            with open(UNIT, "w") as f:
                f.write(text)
            subprocess.run(["systemctl", "daemon-reload"], timeout=60)
        except Exception as e:
            from util.phlog import PIHOME_LOGGER
            PIHOME_LOGGER.error("Updates: couldn't install the updater unit: %s" % e)

    def report_health(self, safe):
        """A minute into a start: tell the updater this version works."""
        ok, head, _ = _git(self.repo, "rev-parse", "HEAD")
        if ok and head:
            try:
                ur._write(self.path(ur.HEALTH), {"version": head, "safe": bool(safe), "at": time.time()})
            except Exception:
                pass


UPDATES = Updates()
