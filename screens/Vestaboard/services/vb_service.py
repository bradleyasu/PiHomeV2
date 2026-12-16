"""Vestaboard service: talks to the board over its local API, one message at a time.

``VESTABOARD`` is a module-level singleton, started by the manifest's
``services`` entry and shared by the screen, its events and the Home widgets.

- **Key.** The board's local API wants a key. Settings takes the enablement
  token Vestaboard emails; the first time the service sees it, it trades it
  for a key (one call to ``/local-api/enablement``) and keeps the key in
  ``cache/vestaboard.json``. A key can also be typed straight into Settings.
- **Sending.** One thread sends, at least ``MIN_GAP_S`` apart. Only the newest
  message waits: a burst of sends collapses into the last one.
- **For a while.** A message sent with ``seconds`` is replaced by what was on
  the board before once the time is up (unless something else was sent).
- **Watching.** With "Notice changes from the app" on, the board is read every
  ``READ_EVERY_S``; a message PiHome didn't send counts as one from the
  Vestaboard app, and fires the "changed from the app" automations.

Listeners are called on the main thread, coalesced.
"""

import json
import os
import threading
import time
import urllib.error
import urllib.request

from screens.Vestaboard import vbmodel as m
from util.configuration import CONFIG
from util.phlog import PIHOME_LOGGER
from util.rulestore import RuleStore

SECTION = "vestaboard"
KEY_FILE = "cache/vestaboard.json"
QUICK_FILE = "cache/vestaboard_quick.json"
STATE_FILE = "cache/vestaboard_state.json"
PORT = 7000
MIN_GAP_S = 4.0
READ_EVERY_S = 60
QUIET_AFTER_SEND_S = 12      # a read this soon after a send may catch the tiles mid-flip
TIMEOUT_S = 8

# "When the Vestaboard is changed from its app" automations.
RULES = RuleStore(
    key="vestaboard",
    label="Vestaboard",
    path="cache/vestaboard_rules.json",
    glyph="",          # dashboard
    describe=m.describe_change_rule,
    create_event="vestaboard_change_alert",
    examples=[
        {"change": "elsewhere", "event": {"type": "toast", "message": "New on the Vestaboard: $text",
                                          "level": "info", "timeout": 8}},
    ],
)


def _main(fn):
    try:
        from kivy.clock import Clock
        Clock.schedule_once(lambda dt: fn(), 0)
    except Exception:
        fn()


def _load(path, default):
    try:
        with open(path) as f:
            return json.load(f)
    except Exception:
        return default


def _save(path, data):
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        tmp = path + ".tmp"
        with open(tmp, "w") as f:
            json.dump(data, f)
        os.replace(tmp, path)
    except Exception as e:
        PIHOME_LOGGER.error(f"Vestaboard: could not save {path}: {e}")


class VestaboardService:
    def __init__(self):
        self._lock = threading.Lock()
        self._wake = threading.Condition(self._lock)
        self._listeners = []
        self._notify_pending = False
        self._pending = None            # (grid, source, seconds) waiting to go out
        self._last_send = 0.0
        self._last_read = 0.0
        self._restore_grid = None
        self._restore_at = 0.0
        self._enable_tried = ""         # the token last traded, so a bad one isn't retried
        self.error = ""
        self.reload_config()
        saved = _load(STATE_FILE, {})
        grid = m.clean_grid(saved.get("grid")) if isinstance(saved, dict) else None
        self.grid = grid
        self.rows, self.cols = m.size_of(grid) if grid else m.DEFAULT_SIZE
        self.source = saved.get("source", "") if isinstance(saved, dict) else ""
        self.at = float(saved.get("at") or 0) if isinstance(saved, dict) else 0.0
        self.quick = m.clean_quick(_load(QUICK_FILE, []))
        self._thread = threading.Thread(target=self._run, daemon=True, name="vestaboard")
        self._thread.start()

    # ── Settings ──

    def reload_config(self):
        g = lambda k, d="": str(CONFIG.get(SECTION, k, d) or "").strip()
        self.enabled = g("enabled", "0").lower() in ("1", "true")
        host = g("host", "vestaboard.local")
        for prefix in ("http://", "https://"):
            if host.lower().startswith(prefix):
                host = host[len(prefix):]
        self.host = host.split("/")[0]
        self.token = g("enablement_token")
        self.typed_key = g("api_key")
        self.transition = m.TRANSITIONS.get(g("transition", "None"))
        self.step_ms = m.SPEEDS.get(g("transition_speed", "Normal"), m.SPEEDS["Normal"])
        self.white_board = g("board_color", "Black").lower() == "white"
        self.watch = g("watch_app", "1").lower() in ("1", "true")
        with self._wake:
            self._wake.notify()

    def key(self):
        if self.typed_key:
            return self.typed_key
        saved = _load(KEY_FILE, {})
        return str(saved.get("api_key") or "") if isinstance(saved, dict) else ""

    def configured(self):
        return bool(self.enabled and self.host and (self.key() or self.token))

    def ready(self):
        return bool(self.enabled and self.host and self.key())

    def setup_hint(self):
        if not self.enabled:
            return "Turn the Vestaboard on in Settings"
        if not self.host:
            return "Add the board's address in Settings"
        if not (self.key() or self.token):
            return "Add the local API token from Vestaboard's email in Settings"
        return ""

    # ── Listeners ──

    def add_listener(self, cb):
        if cb not in self._listeners:
            self._listeners.append(cb)

    def remove_listener(self, cb):
        if cb in self._listeners:
            self._listeners.remove(cb)

    def _changed(self):
        with self._lock:
            if self._notify_pending:
                return
            self._notify_pending = True
        _main(self._fire)

    def _fire(self):
        with self._lock:
            self._notify_pending = False
        for cb in list(self._listeners):
            try:
                cb()
            except Exception as e:
                PIHOME_LOGGER.error(f"Vestaboard: listener failed: {e}")

    # ── What other code calls ──

    def layout(self, text, align="center", border="none", color=None):
        return m.layout(text, self.rows, self.cols, align, border, color)

    def show(self, spec, source="pihome", seconds=None):
        """Words and options (``vbmodel.clean_spec``) -> queued. Returns layout info,
        or None when there is nothing to show."""
        spec = m.clean_spec(spec)
        if spec is None:
            return None
        grid, info = m.spec_grid(spec, self.rows, self.cols)
        self.send(grid, source, seconds)
        return info

    def send(self, grid, source="pihome", seconds=None):
        grid = m.clean_grid(grid, self.rows, self.cols)
        if grid is None:
            return False
        with self._wake:
            self._pending = (grid, source, seconds)
            self._wake.notify()
        self._changed()
        return True

    def clear(self, source="pihome"):
        return self.send(m.blank(self.rows, self.cols), source)

    def restore(self):
        """Put back what was there before a message sent for a while."""
        with self._wake:
            grid = self._restore_grid
            self._restore_grid, self._restore_at = None, 0.0
        if grid is None:
            return False
        return self.send(grid, "restore")

    def busy(self):
        return self._pending is not None

    def restore_in(self):
        """Seconds until a message sent for a while is replaced, or 0."""
        return max(0.0, self._restore_at - time.time()) if self._restore_grid is not None else 0.0

    def refresh(self):
        """Read the board now (the screen calls it when opened)."""
        with self._wake:
            self._last_read = 0.0
            self._wake.notify()

    # ── Quick messages ──

    def save_quick(self, spec, qid=None, name=None):
        spec = m.clean_spec(spec)
        if spec is None:
            return None
        items = list(self.quick)
        old = next((q for q in items if q["id"] == qid), None) if qid else None
        if old is None and len(items) >= m.MAX_QUICK:
            return None
        entry = dict(spec, id=old["id"] if old else m.new_quick_id(items),
                     name=(name or (old or {}).get("name") or m.quick_name(spec["text"])))
        if old:
            items[items.index(old)] = entry
        else:
            items.append(entry)
        self.quick = m.clean_quick(items)
        _save(QUICK_FILE, self.quick)
        self._changed()
        return next((q for q in self.quick if q["id"] == entry["id"]), None)

    def delete_quick(self, qid):
        before = len(self.quick)
        self.quick = [q for q in self.quick if q["id"] != qid]
        if len(self.quick) == before:
            return False
        _save(QUICK_FILE, self.quick)
        self._changed()
        return True

    def show_quick(self, key, source="pihome", seconds=None):
        q = m.find_quick(self.quick, key)
        if q is None:
            return None
        return self.show(q, source, seconds)

    # ── The thread ──

    def _run(self):
        while True:
            with self._wake:
                wait = self._next_wait()
                if wait > 0:
                    self._wake.wait(wait)
                job = None
                now = time.time()
                if not (self.enabled and self.host):
                    continue
                has_key = bool(self.key())
                if not has_key:
                    pass                            # trade the token first; sends wait
                elif self._pending is not None and now - self._last_send >= MIN_GAP_S:
                    job, self._pending = self._pending, None
                elif (has_key and self._pending is None and self._restore_grid is not None
                      and now >= self._restore_at):
                    job = (self._restore_grid, "restore", None)
                    self._restore_grid, self._restore_at = None, 0.0
            try:
                if not has_key:
                    self._enable()
                    continue
                if job is not None:
                    self._do_send(*job)
                elif self.watch and time.time() - self._last_read >= READ_EVERY_S:
                    self._do_read()
            except Exception as e:
                PIHOME_LOGGER.error(f"Vestaboard: {e}")
                time.sleep(2)

    def _next_wait(self):
        """Seconds to sleep before there is something to do (call with the lock)."""
        now = time.time()
        if not self.enabled or not self.host:
            return 3600
        if not self.key():
            return 0 if (self.token and self.token != self._enable_tried) else 3600
        waits = [READ_EVERY_S - (now - self._last_read) if self.watch else 3600]
        if self._pending is not None:
            waits.append(MIN_GAP_S - (now - self._last_send))
        if self._restore_grid is not None:
            waits.append(self._restore_at - now)
        return max(0.0, min(waits))

    # ── HTTP ──

    def _url(self, path):
        host = self.host if ":" in self.host else "%s:%d" % (self.host, PORT)
        return "http://%s/local-api/%s" % (host, path)

    def _request(self, path, method="GET", body=None, headers=None):
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(self._url(path), data=data, method=method)
        req.add_header("Content-Type", "application/json")
        for k, v in (headers or {}).items():
            req.add_header(k, v)
        with urllib.request.urlopen(req, timeout=TIMEOUT_S) as resp:
            raw = resp.read()
        return json.loads(raw.decode() or "null") if raw else None

    def _fail(self, what, e):
        if isinstance(e, urllib.error.HTTPError):
            msg = ("The board refused the key" if e.code in (401, 403)
                   else "The board answered %d" % e.code)
        else:
            msg = "Can't reach the board at %s" % self.host
        if msg != self.error:
            PIHOME_LOGGER.warning(f"Vestaboard: {what} failed: {msg} ({type(e).__name__})")
        self.error = msg
        self._changed()

    def _ok(self):
        if self.error:
            self.error = ""
            self._changed()

    def _enable(self):
        token = self.token
        if not token or token == self._enable_tried:
            return
        self._enable_tried = token
        try:
            out = self._request("enablement", "POST",
                                headers={"X-Vestaboard-Local-Api-Enablement-Token": token})
        except Exception as e:
            self._fail("enabling the local API", e)
            return
        key = str((out or {}).get("apiKey") or "") if isinstance(out, dict) else ""
        if not key:
            self.error = "The board didn't send back a key"
            self._changed()
            return
        _save(KEY_FILE, {"api_key": key, "host": self.host, "at": time.time()})
        PIHOME_LOGGER.info("Vestaboard: local API enabled, key saved")
        self._ok()
        self.refresh()

    def _headers(self):
        return {"X-Vestaboard-Local-Api-Key": self.key()}

    def _do_send(self, grid, source, seconds):
        body = grid
        if self.transition:
            body = {"characters": grid, "strategy": self.transition,
                    "step_interval_ms": self.step_ms}
        before = self.grid
        try:
            self._request("message", "POST", body, self._headers())
        except Exception as e:
            self._fail("sending", e)
            return
        now = time.time()
        with self._lock:
            self._last_send = now
            if seconds:
                # Keep what was there before the first of a run of timed messages.
                if self._restore_grid is None and before is not None:
                    self._restore_grid = before
                self._restore_at = now + seconds
            elif source != "restore":
                self._restore_grid, self._restore_at = None, 0.0
            self.grid, self.source, self.at = grid, source, now
        self._ok()
        self._persist()
        self._changed()

    def _do_read(self):
        self._last_read = time.time()
        try:
            raw = self._request("message", "GET", headers=self._headers())
        except Exception as e:
            self._fail("reading", e)
            return
        grid = m.clean_grid(raw)
        self._ok()
        if grid is None:
            return
        first = self.grid is None
        rows, cols = m.size_of(grid)
        if (rows, cols) != (self.rows, self.cols):
            PIHOME_LOGGER.info(f"Vestaboard: the board is {rows} x {cols}")
            self.rows, self.cols = rows, cols
        if m.same(grid, self.grid):
            return
        recent = time.time() - self._last_send < QUIET_AFTER_SEND_S
        with self._lock:
            self.grid = grid
            if not first and not recent:
                self.source, self.at = "elsewhere", time.time()
                self._restore_grid, self._restore_at = None, 0.0
            elif first:
                self.source, self.at = self.source or "board", self.at or time.time()
        self._persist()
        self._changed()
        if not first and not recent:
            n = RULES.fire_matching("change", "elsewhere", {"text": m.summary(grid)})
            if n:
                PIHOME_LOGGER.info(f"Vestaboard: changed from the app, fired {n} rule(s)")

    def _persist(self):
        _save(STATE_FILE, {"grid": self.grid, "source": self.source, "at": self.at})

    def test_change(self):
        """Fire the "changed from the app" rules now, with what's on the board."""
        return RULES.fire_matching("change", "elsewhere", {"text": m.summary(self.grid)}, force=True)


VESTABOARD = VestaboardService()
