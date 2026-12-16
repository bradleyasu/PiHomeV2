"""The Dev Tools screen's widgets: the temperature dial, the vitals, the
version and phone cards, problem rows, tool tiles, the power card and the
confirm sheet. They draw what dtview gives them and call back."""

from kivy.graphics import Color, Line, RoundedRectangle
from kivy.metrics import dp
from kivy.uix.anchorlayout import AnchorLayout
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.image import Image
from kivy.uix.widget import Widget

from components.Sheet.kitparts import _line, _text, circle, pill
from components.Sheet.sheetkit import KitSheet, KitTap, glyph, label, paint, with_alpha
from components.Switch.switch import PiHomeSwitch


def _icon(name, c, size, color):
    lbl = _text(glyph(name), c, size, color=color, extra=False)
    lbl.font_name = "MaterialIcons"
    return lbl


def _kicker(icon, text, c):
    row = BoxLayout(size_hint_y=None, height=dp(18), spacing=dp(6))
    if icon:
        ic = _icon(icon, c, 15, "muted")
        ic.pos_hint = {"center_y": 0.5}
        row.add_widget(ic)
    row.add_widget(_line(text, c, 12, color="muted"))
    return row


def tone_color(c, tone):
    return {"good": c["good"], "warn": c["warn"], "danger": c["danger"], "accent": c["accent"],
            "muted": c["muted"]}.get(tone, c["text"])


class Card(BoxLayout):
    def __init__(self, c, **kw):
        kw.setdefault("orientation", "vertical")
        super().__init__(**kw)
        paint(self, c["card"], dp(22))


class Dial(Widget):
    """A 270-degree gauge with a big number in the middle."""

    def __init__(self, c, **kw):
        super().__init__(size_hint=(None, None), size=(dp(176), dp(176)), **kw)
        self.c = c
        self.frac, self.color = 0.0, c["accent"]
        self.big = _text("--", c, 34)
        self.sub = _text("", c, 12, color="muted", extra=False)
        self.add_widget(self.big)
        self.add_widget(self.sub)
        self.bind(pos=self._draw, size=self._draw)

    def show(self, big, sub, frac, color):
        self.big.text, self.sub.text, self.frac, self.color = big, sub, frac, color
        self._draw()

    def _draw(self, *_):
        self.canvas.before.clear()
        r = min(self.width, self.height) / 2.0 - dp(8)
        cx, cy = self.x + self.width / 2.0, self.y + self.height / 2.0
        w = dp(6)
        with self.canvas.before:
            Color(*with_alpha(self.c["text"], 0.08))
            Line(circle=(cx, cy, r, -135, 135), width=w, cap="round")
            if self.frac > 0.005:
                Color(*self.color)
                Line(circle=(cx, cy, r, -135, -135 + 270 * self.frac), width=w, cap="round")
        for lbl in (self.big, self.sub):
            lbl.texture_update()
            lbl.size = lbl.texture_size
        self.big.pos = (cx - self.big.width / 2.0, cy - dp(6))
        self.sub.pos = (cx - self.sub.width / 2.0, cy - dp(6) - self.sub.height - dp(2))


class HealthCard(Card):
    def __init__(self, c, **kw):
        super().__init__(c, padding=dp(20), spacing=dp(10), size_hint_x=None, width=dp(252), **kw)
        self.c = c
        self.add_widget(_kicker("thermostat", "CPU TEMPERATURE", c))
        holder = AnchorLayout(size_hint_y=None, height=dp(180))
        self.dial = Dial(c)
        holder.add_widget(self.dial)
        self.add_widget(holder)
        self.title = label("", c, size=15, extra=True, halign="center", size_hint_y=None, height=dp(22))
        self.note = label("", c, size=12, color="muted", bold=True, halign="center", valign="top")
        self.add_widget(self.title)
        self.add_widget(self.note)

    def show(self, temp, frac, tone, title, note):
        col = tone_color(self.c, tone)
        if temp is None:
            self.dial.show("--", "no sensor", 0.0, col)
        else:
            self.dial.show("%.1f°" % temp, "of 85° limit", frac, col)
        self.dial.big.font_name = "NunitoExtraBold"
        self.title.text, self.note.text = title, note


class Meter(Widget):
    def __init__(self, c, **kw):
        super().__init__(size_hint_y=None, height=dp(8), **kw)
        self.frac, self.color = 0.0, c["accent"]
        with self.canvas:
            Color(*with_alpha(c["text"], 0.08))
            self._track = RoundedRectangle(radius=[dp(4)])
            self._col = Color(*self.color)
            self._fill = RoundedRectangle(radius=[dp(4)])
        self.bind(pos=self._draw, size=self._draw)

    def show(self, frac, color):
        self.frac = frac
        self._col.rgba = color
        self._draw()

    def _draw(self, *_):
        self._track.pos, self._track.size = self.pos, self.size
        self._fill.pos = self.pos
        self._fill.size = (max(self.height, self.width * self.frac), self.height)


class VitalsCard(Card):
    def __init__(self, c, **kw):
        super().__init__(c, orientation="horizontal", spacing=dp(18), padding=(dp(20), dp(14)),
                         size_hint_y=None, height=dp(118), **kw)
        self.c = c
        self.cols = []
        for _ in range(4):
            col = BoxLayout(orientation="vertical", spacing=dp(4))
            head = BoxLayout(size_hint_y=None, height=dp(18), spacing=dp(6))
            ic = _icon("schedule", c, 15, "muted")
            ic.pos_hint = {"center_y": 0.5}
            name = _line("", c, 12, color="muted")
            head.add_widget(ic)
            head.add_widget(name)
            val = _line("", c, 20, size_hint_y=None, height=dp(28))
            meter = Meter(c)
            sub = _line("", c, 12, color="muted", extra=False, size_hint_y=None, height=dp(18))
            for w in (head, val, meter, sub):
                col.add_widget(w)
            col.add_widget(Widget())
            self.add_widget(col)
            self.cols.append((ic, name, val, meter, sub))

    def show(self, rows):
        for (ic, name, val, meter, sub), (icon, key, value, note, frac, tone) in zip(self.cols, rows):
            ic.text, name.text = glyph(icon), key
            val.text, sub.text = value, note
            meter.opacity = 0 if frac is None else 1
            meter.show(frac or 0.0, tone_color(self.c, tone))


class VersionCard(Card):
    """PiHome's version with Update and Restart. on_update(), on_restart()."""

    def __init__(self, c, **kw):
        super().__init__(c, padding=(dp(20), dp(16)), spacing=dp(8), **kw)
        self.on_update = self.on_restart = None
        head = BoxLayout(size_hint_y=None, height=dp(22), spacing=dp(10))
        t = _text("PiHome", c, 15)
        t.pos_hint = {"center_y": 0.5}
        head.add_widget(t)
        self.line = _line("", c, 12, color="muted")
        head.add_widget(self.line)
        self.add_widget(head)
        self.quote = label("", c, size=13, color="muted", bold=True, valign="top",
                           size_hint_y=None, height=dp(56))
        self.add_widget(self.quote)
        self.facts = label("", c, size=12, color="muted", bold=True, valign="top")
        self.add_widget(self.facts)
        row = BoxLayout(size_hint_y=None, height=dp(42), spacing=dp(8))
        row.add_widget(pill(c, "Update", "system_update", lambda: self.on_update and self.on_update(),
                            height=dp(42)))
        row.add_widget(pill(c, "Restart", "refresh", lambda: self.on_restart and self.on_restart(),
                            height=dp(42)))
        row.add_widget(Widget())
        self.add_widget(row)

    def show(self, line, quote, facts):
        self.line.text = line
        self.quote.text = ('"%s"' % quote) if quote else ""
        self.facts.text = facts


class PhoneCard(Card):
    def __init__(self, c, **kw):
        super().__init__(c, padding=dp(16), spacing=dp(8), size_hint_x=None, width=dp(194), **kw)
        self.add_widget(_kicker("smartphone", "OPEN ON A PHONE", c))
        holder = AnchorLayout()
        self.qr = Image(size_hint=(None, None), size=(dp(132), dp(132)), allow_stretch=True)
        holder.add_widget(self.qr)
        self.add_widget(holder)
        self.url = label("", c, size=13, extra=True, halign="center", size_hint_y=None, height=dp(20))
        self.state = label("", c, size=11, color="muted", bold=True, halign="center",
                           size_hint_y=None, height=dp(16))
        self.add_widget(self.url)
        self.add_widget(self.state)

    def show(self, qr_path, url, online):
        if qr_path and self.qr.source != qr_path:
            self.qr.source = qr_path
        self.qr.opacity = 1 if (qr_path and online) else 0.25
        self.url.text = url
        self.state.text = "Web server on" if online else "Web server off (Tools)"


class ProblemRow(BoxLayout):
    def __init__(self, c, row, **kw):
        super().__init__(size_hint_y=None, height=dp(56), spacing=dp(12),
                         padding=(dp(16), 0, dp(14), 0), **kw)
        paint(self, c["card"], dp(16))
        lvl = row["level"]
        tone = "danger" if lvl in ("ERROR", "CRITICAL") else ("warn" if lvl == "WARNING" else "muted")
        col = tone_color(c, tone)
        disc = Widget(size_hint=(None, None), size=(dp(30), dp(30)))
        disc.pos_hint = {"center_y": 0.5}
        paint(disc, with_alpha(col, 0.16), dp(15))
        ic = _icon({"danger": "error", "warn": "warning"}.get(tone, "article"), c, 16, col)
        disc.add_widget(ic)
        disc.bind(pos=lambda w, p: setattr(ic, "pos", (w.x + (w.width - ic.width) / 2.0,
                                                       w.y + (w.height - ic.height) / 2.0)))
        self.add_widget(disc)
        names = BoxLayout(orientation="vertical", padding=(0, dp(8)))
        from screens.DevTools.dtview import short_message
        names.add_widget(_line(short_message(row["message"]), c, 14))
        names.add_widget(_line("%s, %s" % (row["source"], row["time"]), c, 12, color="muted", extra=False))
        self.add_widget(names)
        if row.get("count", 1) > 1:
            badge = KitTapBadge(c, "x%d" % row["count"])
            badge.pos_hint = {"center_y": 0.5}
            self.add_widget(badge)


class KitTapBadge(BoxLayout):
    def __init__(self, c, text, **kw):
        super().__init__(size_hint=(None, None), height=dp(24), padding=(dp(9), 0), **kw)
        paint(self, with_alpha(c["text"], 0.08), dp(12))
        lbl = _text(text, c, 12, color="muted")
        lbl.pos_hint = {"center_y": 0.5}
        self.add_widget(lbl)
        self.width = lbl.width + dp(18)


class ToolTile(KitTap, BoxLayout):
    """An icon, a title and a line, with a switch or a chevron on the right.
    A switch tile calls on_toggle(value); others call tap_callback()."""

    def __init__(self, c, icon, title, sub, switch=None, tone="text", **kw):
        super().__init__(size_hint_y=None, height=dp(64), spacing=dp(12),
                         padding=(dp(14), 0, dp(14), 0), **kw)
        paint(self, c["card"], dp(18))
        self.on_toggle = None
        box = Widget(size_hint=(None, None), size=(dp(36), dp(36)))
        box.pos_hint = {"center_y": 0.5}
        paint(box, with_alpha(c["text"], 0.08), dp(11))
        col = tone_color(c, tone)
        ic = _icon(icon, c, 19, col)
        box.add_widget(ic)
        box.bind(pos=lambda w, p: setattr(ic, "pos", (w.x + (w.width - ic.width) / 2.0,
                                                      w.y + (w.height - ic.height) / 2.0)))
        self.add_widget(box)
        names = BoxLayout(orientation="vertical", padding=(0, dp(11)))
        names.add_widget(_line(title, c, 14, color=col))
        self.sub = _line(sub, c, 12, color="muted", extra=False)
        names.add_widget(self.sub)
        self.add_widget(names)
        self.switch = None
        if switch is not None:
            self.switch = PiHomeSwitch(size=(dp(46), dp(26)), on_change=self._switched)
            self.switch.size_hint = (None, None)
            self.switch.pos_hint = {"center_y": 0.5}
            self.switch.set_state(bool(switch), animate=False)
            self.add_widget(self.switch)
        else:
            ch = _icon("chevron_right", c, 20, "muted")
            ch.pos_hint = {"center_y": 0.5}
            self.add_widget(ch)

    def _switched(self, value):
        if self.on_toggle:
            self.on_toggle(value)

    def on_touch_down(self, touch):
        if self.switch is not None and self.collide_point(*touch.pos):
            if self.switch.collide_point(*touch.pos):
                return self.switch.on_touch_down(touch)
            touch.grab(self)
            touch.ud["dt_tile"] = self
            return True
        return super().on_touch_down(touch)

    def on_touch_up(self, touch):
        if self.switch is not None and touch.grab_current is self:
            touch.ungrab(self)
            if self.collide_point(*touch.pos):
                self.switch.set_state(not self.switch.enabled, notify=True)
            return True
        return super().on_touch_up(touch)


class PowerCard(Card):
    """Restart PiHome, Reboot, Shut down. on_restart/on_reboot/on_shutdown."""

    def __init__(self, c, **kw):
        super().__init__(c, padding=(dp(16), dp(14)), spacing=dp(10), size_hint_y=None,
                         height=dp(146), **kw)
        self.on_restart = self.on_reboot = self.on_shutdown = None
        paint(self, c["card"], dp(18))
        self.add_widget(_kicker("power_settings_new", "POWER", c))
        r1 = BoxLayout(size_hint_y=None, height=dp(44))
        b = pill(c, "Restart PiHome", "refresh", lambda: self.on_restart and self.on_restart())
        b.size_hint_x = 1
        r1.add_widget(b)
        self.add_widget(r1)
        r2 = BoxLayout(size_hint_y=None, height=dp(44), spacing=dp(8))
        for text, icon, attr in (("Reboot Pi", "restart_alt", "on_reboot"),
                                 ("Shut down", "power_settings_new", "on_shutdown")):
            b = pill(c, text, icon, lambda a=attr: getattr(self, a) and getattr(self, a)(), kind="danger")
            b.size_hint_x = 1
            r2.add_widget(b)
        self.add_widget(r2)


def _short(sheet, height):
    card = sheet.ids.card

    def fit(*_):
        card.height = min(height, sheet.height - dp(22))
        card.y = sheet.y
    sheet.bind(pos=fit, size=fit)
    fit()


class ConfirmSheet(KitSheet):
    """Ask before something drastic. on_yes(), on_close()."""

    def __init__(self, c, icon, title, sub, body, yes, danger=True, **kw):
        super().__init__(**kw)
        self.sheet_color = c["sheet"]
        self.line_color = c["line"]
        self.on_yes = self.on_close = None
        _short(self, dp(222))
        card = self.ids.card
        box = BoxLayout(orientation="vertical", padding=(dp(24), dp(20)), spacing=dp(10),
                        size_hint=(None, None))
        card.add_widget(box)
        card.bind(pos=lambda *a: setattr(box, "pos", card.pos),
                  size=lambda *a: setattr(box, "size", card.size))
        box.pos, box.size = card.pos, card.size
        col = c["danger"] if danger else c["accent"]
        head = BoxLayout(size_hint_y=None, height=dp(48), spacing=dp(14))
        disc = Widget(size_hint=(None, None), size=(dp(48), dp(48)))
        paint(disc, with_alpha(col, 0.16), dp(24))
        ic = _icon(icon, c, 24, col)
        disc.add_widget(ic)
        disc.bind(pos=lambda w, p: setattr(ic, "pos", (w.x + (w.width - ic.width) / 2.0,
                                                       w.y + (w.height - ic.height) / 2.0)))
        head.add_widget(disc)
        names = BoxLayout(orientation="vertical")
        names.add_widget(_line(title, c, 21))
        names.add_widget(_line(sub, c, 13, color="muted", extra=False))
        head.add_widget(names)
        head.add_widget(circle(c, "close", dp(44), lambda: self.on_close and self.on_close()))
        box.add_widget(head)
        box.add_widget(label(body, c, size=14, color="muted", bold=True, valign="top",
                             size_hint_y=None, height=dp(40)))
        box.add_widget(Widget())
        row = BoxLayout(size_hint_y=None, height=dp(50), spacing=dp(10))
        no = pill(c, "Cancel", "", lambda: self.on_close and self.on_close(), height=dp(50))
        go = pill(c, yes, icon, lambda: self.on_yes and self.on_yes(),
                  kind="dangerfill" if danger else "accent", height=dp(50))
        row.add_widget(Widget())
        for b in (no, go):
            row.add_widget(b)
        box.add_widget(row)
