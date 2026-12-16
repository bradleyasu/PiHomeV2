"""Home widget: Pi-hole queries blocked today, as a context-strip chip.
A long-press opens the peek: today's numbers and buttons to pause blocking
for 5 minutes, turn it off, or turn it back on.

Declared in ``screens/PiHole/manifest.json`` (``"widgets"``). Pi-hole has no
always-on service, so the widget polls the v6 API itself from a background
thread, but only while the chip is on a visible Home screen. One session id is
reused across polls (v6 limits concurrent sessions) and renewed on a 401.
"""

import json
import threading
import urllib.error
import urllib.request

from util.configuration import CONFIG
from util.homewidgets import (HomeWidgetProvider, STATUS_NEEDS_SETUP,
                              STATUS_OFFLINE, STATUS_OK)
from util.phlog import PIHOME_LOGGER

POLL_SECONDS = 60
TIMEOUT = 8


def _settings():
    enabled = CONFIG.get("pihole", "enabled", "0").strip().lower() in ("1", "true")
    host = CONFIG.get("pihole", "host", "").strip().rstrip("/")
    if host and "://" not in host:
        host = "http://" + host
    return enabled, host, CONFIG.get("pihole", "api_key", "").strip()


def blocked_chip(summary, blocking):
    """Map a v6 ``/api/stats/summary`` body + blocking state to a ``stat`` payload.

    Pure, unit-tested. ``blocking`` is the ``/api/dns/blocking`` string
    ("enabled"/"disabled"/...) or None when unknown. Also reads the v5 shape.
    """
    if blocking is not None and str(blocking).lower() == "disabled":
        return {"key": "PI-HOLE", "value": "Off", "unit": "not blocking", "tone": "warn"}
    queries = summary.get("queries") if isinstance(summary.get("queries"), dict) else {}
    blocked = queries.get("blocked", summary.get("ads_blocked_today"))
    pct = queries.get("percent_blocked", summary.get("ads_percentage_today"))
    try:
        value = f"{int(blocked):,}"
    except (TypeError, ValueError):
        return {"key": "PI-HOLE", "value": "--", "tone": "default"}
    try:
        unit = f"blocked ({float(pct):.0f}%)"
    except (TypeError, ValueError):
        unit = "blocked today"
    return {"key": "PI-HOLE", "value": value, "unit": unit, "tone": "accent"}


PAUSE_SECONDS = 5 * 60


def _off(blocking):
    return blocking is not None and str(blocking).lower() == "disabled"


def peek(summary, blocking, timer=None):
    """The peek's ``rows`` and ``actions`` (pure, unit-tested). ``timer``: seconds
    until a pause ends, or None."""
    queries = summary.get("queries") if isinstance(summary, dict) and \
        isinstance(summary.get("queries"), dict) else {}
    rows = []
    if _off(blocking):
        try:
            left = int(timer)
        except (TypeError, ValueError):
            left = 0
        rows.append({"label": "Blocking", "value": "Paused" if left > 0 else "Off"})
        if left > 0:
            rows.append({"label": "Back on in", "value": _length(left)})
        actions = [{"id": "on", "icon": "verified_user", "label": "Turn on", "primary": True}]
    else:
        rows.append({"label": "Blocking", "value": "On" if blocking is not None else "--"})
        actions = [{"id": "pause", "icon": "timer", "label": "Pause 5 min"},
                   {"id": "off", "icon": "block", "label": "Turn off"}]
    for label, key, fmt in (("Blocked today", "blocked", "{:,}"), ("Share blocked", "percent_blocked", "{:.0f}%"),
                            ("Queries today", "total", "{:,}")):
        try:
            value = queries.get(key)
            rows.append({"label": label, "value": fmt.format(float(value) if "%" in fmt else int(value))})
        except (TypeError, ValueError):
            pass
    return {"rows": rows, "actions": actions}


def _length(seconds):
    m = max(1, int(round(seconds / 60.0)))
    return "%d min" % m if m < 60 else "%d hr %d min" % divmod(m, 60) if m % 60 else "%d hr" % (m // 60)


class BlockedWidget(HomeWidgetProvider):
    def __init__(self):
        self._stop = threading.Event()
        self._thread = None
        self._sid = None
        self._summary = None
        self._blocking = None
        self._timer = None
        self._ok = None          # None = no poll yet, False = last poll failed

    # ── Provider contract ──

    def status(self):
        enabled, host, _ = _settings()
        if not (enabled and host):
            return STATUS_NEEDS_SETUP
        return STATUS_OFFLINE if self._ok is False else STATUS_OK

    def snapshot(self):
        if self._summary is None:
            return {"key": "PI-HOLE", "value": "--", "tone": "default"}
        return dict(blocked_chip(self._summary, self._blocking),
                    **peek(self._summary, self._blocking, self._timer))

    def on_action(self, action_id):
        """Peek buttons (main thread): the write runs on a thread, then a re-poll."""
        if action_id not in ("pause", "off", "on"):
            return False
        on = action_id == "on"
        seconds = PAUSE_SECONDS if action_id == "pause" else None
        # Show it straight away; the next poll confirms.
        self._blocking, self._timer = ("enabled", None) if on else ("disabled", seconds)
        self.publish()

        def run():
            enabled, host, password = _settings()
            if not (enabled and host):
                return
            try:
                self._post(host, "/api/dns/blocking", {"blocking": on, "timer": seconds}, password)
                from util.helpers import toast
                toast("Pi-hole blocking is on" if on else
                      ("Pi-hole paused for 5 min" if seconds else "Pi-hole blocking is off"),
                      "success" if on else "warning", 3)
            except Exception as e:
                PIHOME_LOGGER.warn(f"PiHole widget: could not change blocking: {e}")
                from util.helpers import toast
                toast("Couldn't reach Pi-hole", "error", 3)
            self._poll(host, password)
            self.publish()
        threading.Thread(target=run, daemon=True, name="pihole-widget-action").start()
        return True

    def sample(self):
        return {"key": "PI-HOLE", "value": "4,218", "unit": "blocked (12%)"}

    def on_visible(self):
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, daemon=True, name="pihole-widget")
        self._thread.start()

    def on_hidden(self):
        self._stop.set()

    # ── Polling (background thread) ──

    def _run(self):
        while not self._stop.is_set():
            enabled, host, password = _settings()
            if enabled and host:
                self._poll(host, password)
                self.publish()
            self._stop.wait(POLL_SECONDS)

    def _poll(self, host, password):
        try:
            self._summary = self._get(host, "/api/stats/summary", password)
            try:
                state = self._get(host, "/api/dns/blocking", password)
                self._blocking, self._timer = state.get("blocking"), state.get("timer")
            except Exception:
                self._blocking, self._timer = None, None
            self._ok = True
        except Exception as e:
            if self._ok is not False:
                PIHOME_LOGGER.warn(f"PiHole widget: poll failed: {e}")
            self._ok = False

    def _get(self, host, path, password, retry=True):
        if password and not self._sid:
            self._sid = self._auth(host, password)
        url = host + path + (f"?sid={self._sid}" if self._sid else "")
        try:
            with urllib.request.urlopen(url, timeout=TIMEOUT) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            if e.code == 401 and password and retry:
                self._sid = None
                return self._get(host, path, password, retry=False)
            raise

    def _post(self, host, path, body, password, retry=True):
        if password and not self._sid:
            self._sid = self._auth(host, password)
        url = host + path + (f"?sid={self._sid}" if self._sid else "")
        req = urllib.request.Request(url, data=json.dumps(body).encode("utf-8"),
                                     headers={"Content-Type": "application/json"}, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
                return json.loads(resp.read().decode("utf-8") or "{}")
        except urllib.error.HTTPError as e:
            if e.code == 401 and password and retry:
                self._sid = None
                return self._post(host, path, body, password, retry=False)
            raise

    @staticmethod
    def _auth(host, password):
        req = urllib.request.Request(
            host + "/api/auth", data=json.dumps({"password": password}).encode("utf-8"),
            headers={"Content-Type": "application/json"}, method="POST")
        with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
            session = json.loads(resp.read().decode("utf-8")).get("session", {})
        if not session.get("valid"):
            raise RuntimeError("Pi-hole rejected the password")
        return session.get("sid")
