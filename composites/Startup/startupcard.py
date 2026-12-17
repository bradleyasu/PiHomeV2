"""The startup card: what PiHome is doing as it starts, drawn over Home.

Home adds it on its first entry (``attach``) in place of the old fixed 10 s
logo. It shows the steps from ``util.startup.STARTUP`` and hands over to Home
(``on_done``, Home's reveal) as soon as they've finished. On the way it can:

- after a crash, ask first: Safe start or Start normally (30 s, then the default);
- when a step failed, say what won't work, with Try again / Go on (20 s);
- after an update, show what's new once (12 s), and file it in Notifications.

Always dark glass over the wallpaper, whatever the theme, like Home's chips.
Its first frame (opaque ground, the mark and "PiHome" on the left) matches the
boot image in setup/splash.png, so the hand-over from boot is seamless.
"""

import threading

from kivy.animation import Animation
from kivy.clock import Clock
from kivy.graphics import Color, Ellipse, Line, Rectangle, RoundedRectangle
from kivy.metrics import dp, sp
from kivy.properties import NumericProperty
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.floatlayout import FloatLayout
from kivy.uix.image import Image
from kivy.uix.label import Label
from kivy.uix.scrollview import ScrollView
from kivy.uix.widget import Widget

from components.Sheet.kitparts import pill
from components.Sheet.sheetkit import glyph, hex_rgba, label, paint, with_alpha
from util import startup as su
from util.phlog import PIHOME_LOGGER

MARK = "assets/images/pihome_mark.png"
GROUND = hex_rgba("#171513")
C = {
    "text": hex_rgba("#F5F0E8"), "muted": hex_rgba("#CFC6B8"), "dim": hex_rgba("#9A9084"),
    "accent": hex_rgba("#DB8A63"), "on_accent": hex_rgba("#2A1D16"),
    "card": [0.11, 0.10, 0.094, 0.88], "line": [1, 1, 1, 0.08], "sheet": hex_rgba("#1C1A18"),
    "good": hex_rgba("#8FCB8F"), "warn": hex_rgba("#F0C36A"), "danger": hex_rgba("#EE7B62"),
}
NEWS_S = 12


def attach_root(layout):
    """Put the card on top of the app's root layout, before any app loads.
    Home takes it over when it appears (``adopt``). Returns it, or None if it
    couldn't be built (Home then falls back to its old logo)."""
    try:
        card = StartupCard(on_done=None)
        layout.add_widget(card)
        card.begin()
        return card
    except Exception as e:
        import traceback
        PIHOME_LOGGER.error("Startup card failed, using the old intro: {}\n{}".format(e, traceback.format_exc()))
        return None


def attach(home, on_done):
    """Put the card over ``home``. Returns it, or None if it couldn't be built
    (Home then falls back to its old logo)."""
    try:
        card = StartupCard(on_done=on_done)
        home.add_widget(card)
        card.begin()
        return card
    except Exception as e:
        import traceback
        PIHOME_LOGGER.error("Startup card failed, using the old intro: {}\n{}".format(e, traceback.format_exc()))
        return None


def _txt(text, size, color="text", extra=True, **kw):
    return label(text, C, size=size, color=color, extra=extra, bold=not extra, **kw)


def _wrap(text, size, color="text", extra=True, max_lines=0):
    """A label that wraps to its width and takes the height its lines need."""
    lbl = Label(text=text, font_name="NunitoExtraBold" if extra else "Nunito", bold=not extra,
                font_size=sp(size), color=C[color] if isinstance(color, str) else color,
                halign="left", valign="top", size_hint_y=None, max_lines=max_lines)
    lbl.bind(width=lambda w, v: setattr(w, "text_size", (v, None)),
             texture_size=lambda w, ts: setattr(w, "height", ts[1]))
    return lbl


def _hug(text, size, color="text", extra=True, **kw):
    lbl = Label(text=text, font_name="NunitoExtraBold" if extra else "Nunito", bold=not extra,
                font_size=sp(size), color=C[color] if isinstance(color, str) else color,
                size_hint=(None, None), **kw)
    lbl.bind(texture_size=lambda w, ts: setattr(w, "size", ts))
    lbl.texture_update()
    lbl.size = lbl.texture_size
    return lbl


def problem_text(step):
    """(bold line, muted line) for a failed step on the card."""
    key, detail = step["key"], step.get("detail") or ""
    first = detail.split("; ")[0]
    name, _, err = first.partition(": ")
    if key == "apps" and name:
        count = detail.count("; ") + 1
        head = ("%s didn't load" % name) if count == 1 else ("%s and %d more didn't load" % (name, count - 1))
        return head, "Left out of the app menu until it's fixed. " + err
    if key == "services" and name:
        return "%s's background work didn't start" % name, su.IMPACT["services"] + " " + err
    impact = su.IMPACT.get(key, "")
    if ". " in impact:
        head, rest = impact.split(". ", 1)
        return head + ".", rest
    return impact, su.last_line(detail)


class StatusDisc(Widget):
    """Done (a check), running (a turning arc), waiting (a dot), failed (!)."""

    angle = NumericProperty(0)

    def __init__(self, **kw):
        super().__init__(size_hint=(None, None), size=(dp(28), dp(28)), **kw)
        self.state = None
        self._spin = None
        self.bind(pos=self._draw, size=self._draw, angle=self._draw)

    def set(self, state):
        if state == self.state:
            return
        self.state = state
        if state == su.RUNNING and self._spin is None:
            self._spin = Clock.schedule_interval(lambda dt: setattr(self, "angle", (self.angle + 300 * dt) % 360), 1 / 30.)
        elif state != su.RUNNING and self._spin is not None:
            self._spin.cancel()
            self._spin = None
        self._draw()

    def stop(self):
        if self._spin is not None:
            self._spin.cancel()
            self._spin = None

    def _draw(self, *_):
        self.canvas.clear()
        self.clear_widgets()
        cx, cy, r = self.center_x, self.center_y, self.width / 2
        with self.canvas:
            if self.state == su.RUNNING:
                Color(*with_alpha(C["text"], 0.14))
                Line(circle=(cx, cy, r * 0.72), width=dp(1))
                Color(*C["accent"])
                Line(circle=(cx, cy, r * 0.72, self.angle, self.angle + 100), width=dp(1), cap="round")
            elif self.state in (su.DONE, su.FAILED):
                col = C["good"] if self.state == su.DONE else C["danger"]
                Color(*with_alpha(col, 0.2))
                Ellipse(pos=(cx - r, cy - r), size=(2 * r, 2 * r))
            else:
                Color(*with_alpha(C["text"], 0.28))
                Ellipse(pos=(cx - dp(4), cy - dp(4)), size=(dp(8), dp(8)))
        if self.state in (su.DONE, su.FAILED):
            col = C["good"] if self.state == su.DONE else C["danger"]
            g = Label(text=glyph("check" if self.state == su.DONE else "priority_high"), font_name="MaterialIcons",
                      font_size=sp(17), color=col, size=self.size, pos=self.pos)
            self.add_widget(g)


class StepRow(BoxLayout):
    def __init__(self, step, **kw):
        super().__init__(size_hint_y=None, height=dp(40), spacing=dp(12), **kw)
        self.disc = StatusDisc(pos_hint={"center_y": 0.5})
        self.add_widget(self.disc)
        self.name = _txt(step["label"], 16, shorten=True, shorten_from="right")
        self.add_widget(self.name)
        self.value = _hug("", 14, color="muted", pos_hint={"center_y": 0.5})
        self.add_widget(self.value)
        self.update(step)

    def update(self, step):
        state = step["state"]
        self.disc.set(state)
        waiting = state == su.WAITING
        self.name.text = step["label"]
        self.name.color = C["dim"] if waiting else C["text"]
        self.value.text = step["value"] or ("Next" if waiting else "")
        self.value.color = C["danger"] if state == su.FAILED else C["dim"] if waiting else \
            C["text"] if state == su.RUNNING else C["muted"]


class Bar(Widget):
    frac = NumericProperty(0)

    def __init__(self, **kw):
        super().__init__(size_hint_y=None, height=dp(6), **kw)
        with self.canvas:
            Color(*with_alpha(C["text"], 0.14))
            self._bg = RoundedRectangle(radius=[dp(3)])
            Color(*C["accent"])
            self._fg = RoundedRectangle(radius=[dp(3)])
        self.bind(pos=self._place, size=self._place, frac=self._place)

    def _place(self, *_):
        self._bg.pos, self._bg.size = self.pos, self.size
        self._fg.pos, self._fg.size = self.pos, (max(self.height, self.width * self.frac), self.height)


class StartupCard(FloatLayout):
    """The overlay. Eats every touch while it's up."""

    scrim = NumericProperty(1.0)

    def __init__(self, on_done=None, **kw):
        super().__init__(**kw)
        self.on_done = on_done
        self.mode = None
        self._news = None
        self._news_done = False
        self._went_on = False
        self._deadline = None          # countdown end (monotonic-ish via Clock time)
        self._tick_ev = None
        self._redraw_ev = None
        self._rows = {}
        self._finished = False
        self._count_label = None
        with self.canvas.before:
            self._scrim_color = Color(*GROUND)
            self._scrim_rect = Rectangle(pos=self.pos, size=self.size)
        self.bind(pos=self._layout, size=self._layout, scrim=self._paint_scrim)
        # The brand block: where the boot image has it.
        self.brand = FloatLayout(size_hint=(None, None))
        self.mark = Image(source=MARK, size_hint=(None, None), size=(dp(96), dp(75)), allow_stretch=True)
        self.title = _hug("PiHome", 46)
        self.sub = _hug("Starting up", 18, color="muted")
        for w in (self.mark, self.title, self.sub):
            self.brand.add_widget(w)
        self.add_widget(self.brand)
        self.foot = _hug("", 13, color="muted")
        self.add_widget(self.foot)
        self.panel = None

    # ── geometry ──
    def _layout(self, *_):
        self._scrim_rect.pos, self._scrim_rect.size = self.pos, self.size
        x, top = self.x + dp(52), self.top - dp(118)
        self.mark.pos = (x, top - self.mark.height)
        self.title.pos = (x - dp(2), self.mark.y - dp(14) - self.title.height)
        self.sub.pos = (x, self.title.y - dp(2) - self.sub.height)
        self.foot.pos = (x, self.y + dp(40))
        if self.panel is not None:
            self._place_panel()

    def _place_panel(self):
        p = self.panel
        if self.mode == "details":
            p.size = (dp(700), dp(400))
            p.pos = (self.center_x - p.width / 2, self.center_y - p.height / 2)
        elif self.mode == "crash":
            p.size = (dp(608), dp(308))
            p.pos = (self.center_x - p.width / 2, self.center_y - p.height / 2)
        else:
            p.size = (dp(368), dp(400))
            p.pos = (self.right - dp(40) - p.width, self.y + dp(40))

    def _paint_scrim(self, *_):
        a = self.scrim
        # From the boot image's solid ground to a see-through tint over the wallpaper.
        self._scrim_color.rgba = [GROUND[0] * a + 0.07 * (1 - a), GROUND[1] * a + 0.063 * (1 - a),
                                  GROUND[2] * a + 0.055 * (1 - a), 0.62 + 0.38 * a]

    # ── flow ──
    def begin(self):
        su.STARTUP.shown()
        su.STARTUP.add_listener(self._changed)
        threading.Thread(target=self._load_news, daemon=True, name="startup-news").start()
        self._tick_ev = Clock.schedule_interval(self._tick, 0.25)
        if su.GUARD.crashed:
            self._show_crash()                 # after a crash: say so first
        else:
            self._show_progress()

    def adopt(self, on_done):
        """Home is here: let it show through, and reveal it when done."""
        self.on_done = on_done
        Animation(scrim=0.0, d=0.9, t="out_cubic").start(self)
        if self._finished and on_done:
            on_done()

    def _load_news(self):
        try:
            self._news = su.whats_new()
        except Exception as e:
            PIHOME_LOGGER.error("Startup: couldn't read what's new: {}".format(e))
        self._news_done = True

    def _changed(self, key):
        if self._redraw_ev is None:
            self._redraw_ev = Clock.schedule_once(self._refresh, 0)

    def _refresh(self, *_):
        self._redraw_ev = None
        if self.mode == "progress":
            self._update_progress()
        elif self.mode == "problem":
            if not su.STARTUP.failures():
                self._next()
            else:
                self._show_problem(keep_deadline=True)

    def _now(self):
        return Clock.get_boottime()

    def _tick(self, dt):
        if self._finished:
            return
        if self.mode == "progress":
            self._update_foot()
            if su.STARTUP.ready():
                self._next()
        elif self.mode in ("problem", "news", "crash") and self._deadline is not None:
            left = int(round(self._deadline - self._now()))
            if self._count_label is not None:
                self._count_label.text = self._count_text(max(0, left))
            if left <= 0:
                {"problem": self.go_on, "news": self.got_it, "crash": self.go_ahead}[self.mode]()

    def _next(self):
        """Ready: a problem to explain, news to show, or Home."""
        if su.STARTUP.failures() and not self._went_on:
            self._show_problem()
        elif self._news and self.mode != "news" and self._news_done:
            self._show_news()
        else:
            self.finish()

    def go_on(self):
        self._went_on = True
        self._next()

    def try_again(self):
        for f in su.STARTUP.failures():
            if f["can_retry"]:
                su.STARTUP.retry(f["key"])
        self._show_problem()

    def got_it(self):
        news = self._news
        self._news = None
        if news:
            self._file_news(news)
        self.finish()

    def skip(self):
        self._went_on = True
        news, self._news = self._news, None
        if news:
            self._file_news(news)
        self.finish()

    def go_ahead(self):
        """Carry on with this start: normally after one crash (start the
        background work the card held back), or in Safe start."""
        if not su.GUARD.safe:
            try:
                from util.helpers import get_app
                get_app().start_background(safe=False)
            except Exception as e:
                PIHOME_LOGGER.error("Startup: couldn't start background work: {}".format(e))
        self._show_progress()

    def restart(self, safe):
        """Restart PiHome, in Safe start or normally."""
        if safe:
            su.GUARD.ask_safe_next()
        self._deadline = None
        self.sub.text = "Restarting"
        try:
            # Straight away: the card is above every screen, so the restart
            # screen would be hidden under it.
            from util import power
            power.run("restart")
        except Exception as e:
            PIHOME_LOGGER.error("Startup: couldn't restart: {}".format(e))

    def knob_press(self):
        """The knob does the main thing on screen."""
        if self.mode == "progress":
            self.skip()
        elif self.mode == "problem":
            self.go_on()
        elif self.mode == "news":
            self.got_it()
        elif self.mode in ("crash", "details"):
            self.go_ahead()
        return True

    def finish(self):
        if self._finished:
            return
        self._finished = True
        su.STARTUP.remove_listener(self._changed)
        if self._tick_ev is not None:
            self._tick_ev.cancel()
        for row in self._rows.values():
            row.disc.stop()
        failures = su.STARTUP.failures()
        _Follow.start(failures)
        anim = Animation(opacity=0, d=0.45, t="out_cubic")
        anim.bind(on_complete=lambda *a: self._gone(failures))
        anim.start(self)

    def _gone(self, failures):
        if self.parent is not None:
            self.parent.remove_widget(self)
        try:
            if self.on_done:
                self.on_done()
        except Exception as e:
            PIHOME_LOGGER.error("Startup: Home's reveal failed: {}".format(e))
        try:
            from util.helpers import toast
            if su.GUARD.safe:
                toast("Background services and Home widgets are off. Restart PiHome to start normally.",
                      "warning", 0, title="Safe start", icon="health_and_safety", keep=True)
            elif failures:
                toast("Started without %s" % ", ".join(f["label"] for f in failures), "warning", 5,
                      icon="error_outline")
            else:
                toast("Ready in %d s" % su.STARTUP.ready_in(), "success", 3, icon="check_circle")
        except Exception:
            pass

    def _file_news(self, news):
        try:
            from composites.Notifications.notificationcenter import NOTIFICATION_CENTER
            lines = ["%s%s" % (a, (": " + b) if b else "") for a, b in news["items"]]
            if news["more"]:
                lines.append("and %d more" % news["more"])
            NOTIFICATION_CENTER.add({"id": "startup-news-" + news["to"], "title": "Updated to " + news["to"],
                                     "description": "\n".join(lines), "level": "info"}, quiet=True)
        except Exception as e:
            PIHOME_LOGGER.error("Startup: couldn't file what's new: {}".format(e))

    # ── panels ──
    def _set_panel(self, mode, panel, sub, foot=""):
        if self.panel is not None:
            self.remove_widget(self.panel)
        for row in self._rows.values():
            row.disc.stop()
        self._rows = {}
        self.mode = mode
        self.panel = panel
        self._count_label = None
        self.add_widget(panel)
        self._place_panel()
        self.sub.text = sub
        self.foot.text = foot
        self.brand.opacity = self.foot.opacity = 0 if mode == "crash" else 1

    def _card(self, padding=(dp(22), dp(20)), spacing=dp(4)):
        box = BoxLayout(orientation="vertical", size_hint=(None, None), padding=padding, spacing=spacing)
        paint(box, C["card"], dp(24))
        return box

    def _foot_text(self):
        ip = next((s["value"] for s in su.STARTUP.steps() if s["key"] == "network" and s["state"] == su.DONE), "")
        ver = su.GUARD._data.get("version", "") if su.GUARD._data else ""
        parts = [p for p in (ip, ("version " + ver) if ver else "") if p]
        return "  -  ".join(parts)

    def _show_progress(self):
        box = self._card()
        box.add_widget(_txt("STARTING", 12, color="muted", size_hint_y=None, height=dp(20)))
        box.add_widget(Widget(size_hint_y=None, height=dp(6)))
        rows = {}
        for step in su.STARTUP.steps():
            row = StepRow(step)
            rows[step["key"]] = row
            box.add_widget(row)
        box.add_widget(Widget())
        foot = BoxLayout(size_hint_y=None, height=dp(48), spacing=dp(14))
        col = BoxLayout(orientation="vertical", spacing=dp(8), padding=(0, dp(8), 0, dp(4)))
        self._bar = Bar()
        col.add_widget(self._bar)
        self._left = _txt("", 13, color="muted", size_hint_y=None, height=dp(18))
        col.add_widget(self._left)
        foot.add_widget(col)
        foot.add_widget(pill(C, "Skip", None, self.skip))
        box.add_widget(foot)
        self._set_panel("progress", box, "Safe start" if su.GUARD.safe else "Starting up", self._foot_text())
        self._rows = rows           # after _set_panel, which clears the last panel's
        self._update_progress()
        self._update_foot()

    def _update_progress(self):
        for step in su.STARTUP.steps():
            row = self._rows.get(step["key"])
            if row is not None:
                row.update(step)
        self.foot.text = self._foot_text()

    def _update_foot(self):
        if self.mode != "progress":
            return
        self._bar.frac = su.STARTUP.progress()
        self._left.text = su.STARTUP.left_text()

    def _count_text(self, left):
        if self.mode == "problem":
            return "Going on by itself in %d s" % left
        if self.mode == "news":
            return "Home in %d s, or tap Got it" % left
        return ("Going on in Safe start in %d s" if su.GUARD.safe else "Going on in %d s") % left

    def _show_problem(self, keep_deadline=False):
        failures = su.STARTUP.failures()
        steps = su.STARTUP.steps()
        ok = [s for s in steps if s["state"] in (su.DONE, su.SKIPPED)]
        busy = [s for s in steps if s["state"] in (su.RUNNING, su.WAITING)]
        box = self._card()
        box.add_widget(_txt("STARTING", 12, color="muted", size_hint_y=None, height=dp(20)))
        box.add_widget(Widget(size_hint_y=None, height=dp(4)))
        if ok:
            names = [s["label"] for s in ok]
            box.add_widget(StepRow({"label": names[0] if len(names) == 1 else "Everything else",
                                    "state": su.DONE, "value": "Ready"}))
        for s in busy[:1]:
            box.add_widget(StepRow(s))
        for f in failures[:2]:
            box.add_widget(StepRow(f))
        first = failures[0]
        note = BoxLayout(orientation="vertical", size_hint_y=None, padding=(dp(16), dp(12)), spacing=dp(6))
        paint(note, with_alpha(C["danger"], 0.12), dp(16))
        head_text, rest = problem_text(first)
        note.add_widget(_wrap(head_text, 15))
        if rest:
            note.add_widget(_wrap(rest, 13, color="muted", extra=False))
        note.bind(minimum_height=note.setter("height"))
        box.add_widget(Widget(size_hint_y=None, height=dp(8)))
        box.add_widget(note)
        box.add_widget(Widget())
        btns = BoxLayout(size_hint_y=None, height=dp(44), spacing=dp(10))
        retry = any(f["can_retry"] for f in failures)
        if retry:
            b = pill(C, "Try again", None, self.try_again)
            b.size_hint_x = 1
            btns.add_widget(b)
        else:
            btns.add_widget(Widget())
        b = pill(C, "Go on", None, self.go_on, kind="accent")
        if retry:
            b.size_hint_x = 1
        btns.add_widget(b)
        box.add_widget(btns)
        if not keep_deadline or self._deadline is None or self.mode != "problem":
            self._deadline = self._now() + su.GO_ON_S
        cnt = _txt("", 13, color="muted", halign="right", size_hint_y=None, height=dp(22))
        box.add_widget(cnt)
        self._set_panel("problem", box, "Almost there", self._foot_text())
        self._count_label = cnt
        cnt.text = self._count_text(su.GO_ON_S)

    def _show_news(self):
        news = self._news
        box = self._card(spacing=dp(6))
        box.add_widget(_txt("UPDATED", 12, color="accent", size_hint_y=None, height=dp(20)))
        box.add_widget(_txt("What's new", 24, size_hint_y=None, height=dp(36)))
        for head, rest in news["items"]:
            item = BoxLayout(orientation="vertical", size_hint_y=None, spacing=dp(1))
            h = _txt(head, 16, size_hint_y=None, height=dp(22), shorten=True, shorten_from="right")
            item.add_widget(h)
            if rest:
                r = _wrap(rest, 13, color="muted", extra=False, max_lines=3)
                item.add_widget(r)
            item.bind(minimum_height=item.setter("height"))
            box.add_widget(item)
        if news["more"]:
            box.add_widget(_txt("and %d more in Notifications" % news["more"], 13, color="muted",
                                size_hint_y=None, height=dp(20)))
        box.add_widget(Widget())
        row = BoxLayout(size_hint_y=None, height=dp(44), spacing=dp(12))
        row.add_widget(_txt("%s to %s" % (news["from"], news["to"]), 13, color="muted"))
        row.add_widget(pill(C, "Got it", None, self.got_it, kind="accent"))
        box.add_widget(row)
        self._deadline = self._now() + NEWS_S
        self._set_panel("news", box, "Ready", "")
        self._count_label = self.foot
        self.foot.text = self._count_text(NEWS_S)

    SAFE_TEXT = ("Only PiHome's own screens are on: no apps, background services or Home widgets. "
                 "Updates still work.")

    def _crash_buttons(self):
        btns = BoxLayout(size_hint_y=None, height=dp(44), spacing=dp(10))
        if su.GUARD.safe:
            btns.add_widget(pill(C, "Go on in Safe start", None, self.go_ahead, kind="accent"))
            btns.add_widget(pill(C, "Restart normally", None, lambda: self.restart(False)))
        else:
            btns.add_widget(pill(C, "Go on", None, self.go_ahead, kind="accent"))
            btns.add_widget(pill(C, "Restart in Safe start", None, lambda: self.restart(True)))
        return btns

    def _show_crash(self):
        g = su.GUARD
        box = self._card(padding=(dp(28), dp(24)), spacing=dp(10))
        head = BoxLayout(size_hint_y=None, height=dp(40), spacing=dp(14))
        disc = StatusDisc(pos_hint={"center_y": 0.5})
        disc.size = (dp(36), dp(36))
        disc.set(su.FAILED)
        head.add_widget(disc)
        head.add_widget(_txt("PiHome stopped twice in a row" if g.safe else "PiHome stopped unexpectedly", 24))
        box.add_widget(head)
        text = su.crash_summary(g, streak=not g.safe)
        if g.safe:
            text += " So it started safely. " + self.SAFE_TEXT
        else:
            text += " Go on starts everything as usual; if it stops again, PiHome starts in Safe start by itself."
        box.add_widget(_wrap(text, 15, color="muted", extra=False))
        if g.error:
            err = BoxLayout(size_hint_y=None, height=dp(40), padding=(dp(14), 0), spacing=dp(10))
            paint(err, [0, 0, 0, 0.35], dp(12))
            err.add_widget(label(su.last_line(g.error), C, size=13, color=hex_rgba("#E9C9BE"),
                                 shorten=True, shorten_from="right"))
            more = _hug("Details", 13, color="accent", pos_hint={"center_y": 0.5})
            more.bind(on_touch_down=lambda w, t: self._show_details() if w.collide_point(*t.pos) else None)
            err.add_widget(more)
            box.add_widget(err)
        box.add_widget(Widget())
        box.add_widget(self._crash_buttons())
        cnt = _txt("", 13, color="muted", size_hint_y=None, height=dp(20))
        box.add_widget(cnt)
        self._deadline = self._now() + su.CHOICE_S
        self._set_panel("crash", box, "", "")
        self._count_label = cnt
        cnt.text = self._count_text(su.CHOICE_S)

    def _show_details(self):
        """The whole traceback, in place of the card (Back returns)."""
        g = su.GUARD
        self._deadline = None                   # reading: don't decide for them
        box = self._card(padding=(dp(24), dp(20)), spacing=dp(10))
        box.add_widget(_txt("What went wrong", 20, size_hint_y=None, height=dp(30)))
        sv = ScrollView(do_scroll_x=False, bar_width=dp(3))
        txt = Label(text=g.error.replace("[", "(").replace("]", ")"), font_size=sp(12), color=hex_rgba("#E9C9BE"),
                    size_hint_y=None, halign="left", valign="top")
        txt.bind(width=lambda w, v: setattr(w, "text_size", (v, None)),
                 texture_size=lambda w, ts: setattr(w, "height", ts[1]))
        sv.add_widget(txt)
        box.add_widget(sv)
        btns = self._crash_buttons()
        btns.add_widget(Widget())
        btns.add_widget(pill(C, "Back", None, self._show_crash))
        box.add_widget(btns)
        self._set_panel("crash", box, "", "")
        self.mode = "details"
        self._place_panel()

    def handle_back(self):
        if self.mode == "details":
            self._show_crash()
            return True
        return True                              # nothing behind the card yet

    def on_touch_down(self, touch):
        super().on_touch_down(touch)
        return True

    def on_touch_move(self, touch):
        super().on_touch_move(touch)
        return True

    def on_touch_up(self, touch):
        super().on_touch_up(touch)
        return True


class _Follow:
    """After the card: tell the user when a step that had failed comes good
    ("Home Assistant connected"), once."""

    _pending = set()

    @classmethod
    def start(cls, failures):
        cls._pending = {f["key"] for f in failures}
        if cls._pending:
            su.STARTUP.add_listener(cls._changed)

    @classmethod
    def _changed(cls, key):
        if key in cls._pending and su.STARTUP.state(key) == su.DONE:
            cls._pending.discard(key)
            label = dict(su.STEPS).get(key, key)
            try:
                from util.helpers import toast
                toast("%s connected" % label if key in ("homeassistant", "network") else "%s ready" % label,
                      "success", 4, icon="check_circle")
            except Exception:
                pass
            if not cls._pending:
                su.STARTUP.remove_listener(cls._changed)
