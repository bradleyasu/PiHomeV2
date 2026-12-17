"""The restart screen: update, restart, reboot and shut down.

Opened by ``util.power.request`` (never navigated to by hand). It's the
startup card run backwards: the same ground, brand block, card and step rows,
so a restart reads as one sequence: this screen, the boot image, the startup
card, What's new.

- With ``ask`` (a remote event, the nightly update) it counts down first, with
  Not now / Cancel. A tap on this device starts straight away.
- ``update`` checks GitHub, then hands the commit to the updater
  (``util/updaterun.py``), which restarts PiHome on it. Up to date or no
  connection: it says so and stays, with Close.
- Once it's going there's no Back: the corner button is hidden and the
  screen is locked.
"""

from kivy.clock import Clock
from kivy.graphics import Color, Rectangle
from kivy.metrics import dp
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.floatlayout import FloatLayout
from kivy.uix.image import Image
from kivy.uix.widget import Widget

from components.Sheet.kitparts import pill
from components.Sheet.sheetkit import paint, with_alpha
from composites.Startup.startupcard import C, GROUND, MARK, Bar, StepRow, _hug, _txt, _wrap
from interface.pihomescreen import PiHomeScreen
from util import power
from util import startup as su
from util import updates as up
from util.phlog import PIHOME_LOGGER

RESULT_POLL_S = 2
RESULT_WAIT_S = 600


class ShutdownScreen(PiHomeScreen):

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.busy = False
        self._leaving = False
        self._sent_at = 0
        self.req = None
        self.plan = None
        self.steps = {}
        self._rows = {}
        self._events = []
        self._left = 0
        self._started_at = 0
        with self.canvas.before:
            Color(*GROUND)
            self._ground = Rectangle(pos=self.pos, size=self.size)
        self.layer = FloatLayout()
        self.add_widget(self.layer)
        self.mark = Image(source=MARK, size_hint=(None, None), size=(dp(96), dp(75)), allow_stretch=True)
        self.title = _hug("PiHome", 46)
        self.sub = _hug("Restarting", 18, color="muted")
        self.foot = _hug("", 13, color="muted")
        for w in (self.mark, self.title, self.sub, self.foot):
            self.layer.add_widget(w)
        self.panel = None
        self.bind(pos=self._layout, size=self._layout)

    # ── geometry: where the startup card has it ──
    def _layout(self, *_):
        self._ground.pos, self._ground.size = self.pos, self.size
        x, top = self.x + dp(52), self.top - dp(118)
        self.mark.pos = (x, top - self.mark.height)
        self.title.pos = (x - dp(2), self.mark.y - dp(14) - self.title.height)
        self.sub.pos = (x, self.title.y - dp(2) - self.sub.height)
        self.foot.pos = (x, self.y + dp(40))
        if self.panel is not None:
            self.panel.size = (dp(368), dp(400))
            self.panel.pos = (self.right - dp(40) - self.panel.width, self.y + dp(40))

    # ── lifecycle ──
    def on_enter(self, *args):
        super().on_enter(*args)
        self.locked = True
        self._leaving = False
        self._nav(False)
        self.begin(power.take())

    def on_pre_leave(self, *args):
        self._cancel()
        self.busy = False
        self._nav(True)
        return super().on_pre_leave(*args)

    @staticmethod
    def _nav(show):
        try:
            from util.helpers import get_app
            btn = get_app().menu_button
            btn.enable() if show else btn.disable()
        except Exception:
            pass

    def _later(self, fn, delay):
        ev = Clock.schedule_once(lambda dt: fn(), delay)
        self._events.append(ev)
        return ev

    def _cancel(self):
        for ev in self._events:
            ev.cancel()
        self._events = []

    # ── the flow ──
    def begin(self, req):
        self._cancel()
        self.req = req
        self.busy = False
        self.plan = power.plan(req["action"], req.get("reason", ""))
        self.steps = {k: {"key": k, "label": label, "value": value, "state": su.WAITING}
                      for k, label, value in self.plan["rows"]}
        self.sub.text = self.plan["brand"]
        ver = su.GUARD._data.get("version", "") if su.GUARD._data else ""
        self.foot.text = ("version " + ver) if ver else ""
        PIHOME_LOGGER.info("Restart screen: %s (%s)" % (req["action"], req.get("reason") or "no reason"))
        if req.get("ask"):
            self._left = power.COUNTDOWN_S
            self._draw(countdown=True)
            self._tick()
        else:
            self.go()

    def _tick(self):
        if self._left <= 0:
            self.go()
            return
        self._head.text = self.plan["title"] % self._left
        self._left -= 1
        self._later(self._tick, 1)

    def go(self):
        """Past the point of no return (for restart, reboot and shut down)."""
        self._cancel()
        self.busy = True
        self._started_at = Clock.get_time()
        action = self.req["action"]
        try:
            from services.audio.sfx import SFX
            if action != "update":
                SFX.play("shutdown")
        except Exception:
            pass
        if action == "update":
            self._set("get", su.RUNNING, "Downloading")
            self._draw()
            up.UPDATES.check_now(self._checked)
            return
        first = "restart" if action == "restart" else "stop"
        self._set(first, su.RUNNING, "Stopping apps" if action != "restart" else "Saving")
        self._draw()
        if action == "shutdown":
            self._later(lambda: self._note("When the screen goes dark, it's safe to unplug PiHome.", None), 0.1)
        self._later(lambda: self._send(action), 1.5)

    def _send(self, action):
        if action in ("reboot", "shutdown"):
            self._set("stop", su.DONE, "Stopped")
            self._set("reboot" if action == "reboot" else "off", su.RUNNING, "Now")
        if not power.run(action):
            self._fail("This only works on the Pi.", retry=False)

    def _checked(self, info):
        if self.req is None or self.req["action"] != "update":
            return
        state = info.get("state")
        if state == up.AVAILABLE:
            self._set("get", su.DONE, up.plural(info.get("count", 0), "change"))
            self._set("restart", su.RUNNING, "Installing")
            self._head.text = "Restarting PiHome"
            import time
            self._sent_at = time.time()
            ok, err = up.UPDATES.request(info, reason=self.req.get("reason", ""))
            if not ok:
                self._set("restart", su.FAILED, "Didn't start")
                self._fail(err, retry=False)
                return
            self._progress()
            self._later(self._wait_result, RESULT_POLL_S)
            return
        if state in (up.CURRENT, up.SKIPPED):
            self._set("get", su.DONE, "Up to date")
            self.busy = False
            self._draw(done="PiHome is up to date",
                       note=("Nothing to install. %s." % info["note"]) if info.get("note") else "Nothing to install.")
            return
        self._set("get", su.FAILED, info.get("error") or "Didn't work")
        self._fail("PiHome stays on this version. It tries again later.", retry=True,
                   head="Couldn't get the update")

    def _wait_result(self):
        """The updater normally restarts PiHome (and this goes with it). If it
        writes a result first, nothing was installed: say why."""
        res = up.UPDATES.last_result()
        if res and not res.get("seen") and res.get("at", 0) >= self._sent_at - 5 and not res.get("ok"):
            res["seen"] = True
            try:
                up.ur._write(up.UPDATES.path(up.ur.RESULT), res)
            except Exception:
                pass
            self._set("restart", su.FAILED, "Not installed")
            self._fail(res.get("error", "It didn't install") + ".", retry=False)
            return
        if Clock.get_time() - self._started_at < RESULT_WAIT_S:
            self._later(self._wait_result, RESULT_POLL_S)

    def _fail(self, text, retry, head=None):
        self.busy = False
        self._draw(done=head or self._head.text, note=text, danger=True, retry=retry)

    def stop(self):
        """Not now / Cancel / Close."""
        if self.busy:
            return
        self._cancel()
        self.req = None
        self.locked = False
        self._leaving = True
        from interface.pihomescreenmanager import PIHOME_SCREEN_MANAGER
        PIHOME_SCREEN_MANAGER.back()

    def retry(self):
        req = dict(self.req or {"action": "update"})
        req["ask"] = False
        self.begin(req)

    # ── drawing ──
    def _set(self, key, state, value):
        step = self.steps.get(key)
        if step is None:
            return
        step["state"], step["value"] = state, value
        row = self._rows.get(key)
        if row is not None:
            row.update(step)
        if hasattr(self, "_bar"):
            self._progress()

    def _progress(self):
        if getattr(self, "_bar", None) is None:
            return
        steps = list(self.steps.values())
        done = sum(1 for s in steps if s["state"] == su.DONE) + 0.5 * sum(1 for s in steps if s["state"] == su.RUNNING)
        self._bar.frac = min(1.0, done / max(1, len(steps)))

    def _draw(self, countdown=False, done=None, note=None, danger=False, retry=False):
        """The card. ``countdown``: the buttons; ``done``: a finished state with
        a title, a note and Close; else working, with a bar."""
        p = self.plan
        box = BoxLayout(orientation="vertical", size_hint=(None, None), padding=(dp(22), dp(20)), spacing=dp(4))
        paint(box, C["card"], dp(24))
        box.add_widget(_txt(p["kicker"], 12, color="danger" if p["danger"] else "muted",
                            size_hint_y=None, height=dp(20)))
        if countdown:
            title = p["title"] % power.COUNTDOWN_S
        else:
            title = done or p["title_now"]
        self._head = _txt(title, 24, size_hint_y=None, height=dp(36), shorten=True, shorten_from="right")
        box.add_widget(self._head)
        if countdown or done is None:
            box.add_widget(_wrap(p["sub"], 14, color="muted", extra=False, max_lines=3))
        box.add_widget(Widget(size_hint_y=None, height=dp(8)))
        self._rows = {}
        for key, _, _ in p["rows"]:
            if done is not None and self.steps[key]["state"] == su.WAITING:
                continue              # it stopped here: steps that won't happen go
            row = StepRow(self.steps[key])
            self._rows[key] = row
            box.add_widget(row)
        self._bar = None
        if note:
            n = BoxLayout(orientation="vertical", size_hint_y=None, padding=(dp(16), dp(12)), spacing=dp(6))
            paint(n, with_alpha(C["danger"] if danger else C["text"], 0.12 if danger else 0.07), dp(16))
            n.add_widget(_wrap(note, 14, color="text" if danger else "muted", extra=False))
            n.bind(minimum_height=n.setter("height"))
            box.add_widget(Widget(size_hint_y=None, height=dp(8)))
            box.add_widget(n)
        box.add_widget(Widget())
        if countdown:
            row = BoxLayout(size_hint_y=None, height=dp(44), spacing=dp(10))
            go = pill(C, p["go"], None, self.go, kind="quiet" if p["danger"] else "accent")
            stop = pill(C, p["stop"], None, self.stop, kind="accent" if p["danger"] else "quiet")
            for b in ((stop, go) if p["danger"] else (go, stop)):
                row.add_widget(b)
            box.add_widget(row)
        elif done is not None:
            row = BoxLayout(size_hint_y=None, height=dp(44), spacing=dp(10))
            if retry:
                row.add_widget(pill(C, "Try again", None, self.retry, kind="accent"))
            row.add_widget(pill(C, "Close", None, self.stop, kind="quiet" if retry else "accent"))
            row.add_widget(Widget())
            box.add_widget(row)
        else:
            col = BoxLayout(orientation="vertical", size_hint_y=None, height=dp(34), spacing=dp(8))
            self._bar = Bar()
            col.add_widget(self._bar)
            col.add_widget(_txt(p["caption"], 13, color="muted", size_hint_y=None, height=dp(18)))
            box.add_widget(col)
        if self.panel is not None:
            self.layer.remove_widget(self.panel)
        for r in getattr(self, "_old_rows", []):
            r.disc.stop()
        self._old_rows = list(self._rows.values())
        self.panel = box
        self.layer.add_widget(box)
        self._layout()
        self._progress()

    def _note(self, text, _):
        if self.req is not None and self.busy:
            self._draw(note=text)

    # ── input ──
    def handle_back(self):
        if self._leaving:
            return False              # stop() is on its way out
        if not self.busy:
            self.stop()
        return True

    def on_rotary_turn(self, direction, button_pressed):
        return True

    def on_rotary_pressed(self):
        if not self.busy:
            self.stop()
        return True

    def on_rotary_long_pressed(self):
        return True
