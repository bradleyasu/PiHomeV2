"""The Pi-hole screen's widgets: the blocking card, the four numbers, the
hourly chart, the blocked and device rows, and the allow sheet. They draw what
phview gives them and call back; none of them talks to the Pi-hole."""

from kivy.graphics import Color, Ellipse, RoundedRectangle
from kivy.metrics import dp
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.widget import Widget

from components.Sheet.kitparts import _line, _text, circle, pill
from components.Sheet.sheetkit import KitSheet, glyph, label, paint, with_alpha
from screens.PiHole import phview as v


def _icon(name, c, size, color):
    lbl = _text(glyph(name), c, size, color=color, extra=False)
    lbl.font_name = "MaterialIcons"
    return lbl


def _kicker(text, c):
    return _text(text, c, 12, color="muted")


class Disc(Widget):
    """A tinted circle with a glyph in it."""

    def __init__(self, c, name, size=dp(52), font=28, **kw):
        super().__init__(size_hint=(None, None), size=(size, size), **kw)
        with self.canvas.before:
            self._fill = Color(0, 0, 0, 0)
            self._disc = Ellipse()
        self.icon = _icon(name, c, font, "text")
        self.add_widget(self.icon)
        self.bind(pos=self._layout, size=self._layout)

    def set(self, name, rgba):
        self.icon.text = glyph(name)
        self.icon.color = rgba
        self._fill.rgba = with_alpha(rgba, 0.18)

    def _layout(self, *_):
        self._disc.pos, self._disc.size = self.pos, self.size
        self.icon.pos = (self.x + (self.width - self.icon.width) / 2.0,
                         self.y + (self.height - self.icon.height) / 2.0)


class ShieldCard(BoxLayout):
    """Blocking or paused: what it is doing and the buttons to change it.
    Callbacks: on_pause(seconds), on_resume(), on_add()."""

    def __init__(self, c, **kw):
        super().__init__(orientation="vertical", spacing=dp(12), padding=dp(20),
                         size_hint_x=None, width=dp(268), **kw)
        self.c = c
        self.on_pause = self.on_resume = self.on_add = None
        paint(self, c["card"], dp(22))
        top = BoxLayout(size_hint_y=None, height=dp(52), spacing=dp(12))
        self.disc = Disc(c, "verified_user")
        top.add_widget(self.disc)
        names = BoxLayout(orientation="vertical", padding=(0, dp(4)))
        self.title = _line("", c, 22)
        self.sub = _line("", c, 12, color="muted", extra=False)
        names.add_widget(self.title)
        names.add_widget(self.sub)
        top.add_widget(names)
        self.add_widget(top)
        self.add_widget(Widget())
        self.big = label("", c, size=42, extra=True, halign="center", size_hint_y=None,
                         height=dp(50))
        self.cap = label("", c, size=13, color="muted", bold=True, halign="center",
                         size_hint_y=None, height=dp(20))
        self.add_widget(self.big)
        self.add_widget(self.cap)
        self.add_widget(Widget())
        self.actions = BoxLayout(orientation="vertical", spacing=dp(8), size_hint_y=None)
        self.add_widget(self.actions)
        self.mode = None

    def show(self, state, left, blocked, listed):
        c = self.c
        paused = state == "paused"
        if paused:
            self.disc.set("gpp_maybe", c["warn"])
            self.title.text = "Paused"
            self.sub.text = "Ads get through for now"
            self.big.text = v.clock(left) if left else "Paused"
            self.big.color = c["warn"]
            self.cap.text = "until blocking is back on" if left else "until you turn it back on"
        else:
            self.disc.set("verified_user", c["good"])
            self.title.text = "Blocking" if state == "on" else "Checking"
            self.sub.text = "%s domains on the list" % v.num(listed) if listed else ""
            self.big.text = v.num(blocked)
            self.big.color = c["text"]
            self.cap.text = "blocked in 24 h"
        mode = "paused" if paused else "on"
        if mode != self.mode:
            self.mode = mode
            self._buttons(paused)

    def _buttons(self, paused):
        c = self.c
        self.actions.clear_widgets()
        if paused:
            resume = pill(c, "Turn back on now", "verified_user",
                          lambda: self.on_resume and self.on_resume(), kind="accent", height=dp(48))
            add = pill(c, "Add 30 min", "timer", lambda: self.on_add and self.on_add())
            for b in (resume, add):
                b.size_hint_x = 1
                self.actions.add_widget(b)
            self.actions.height = dp(48 + 8 + 44)
            return
        row = BoxLayout(size_hint_y=None, height=dp(18), spacing=dp(6))
        row.add_widget(_icon("pause", c, 14, "muted"))
        row.add_widget(_kicker("PAUSE BLOCKING", c))
        row.add_widget(Widget())
        self.actions.add_widget(row)
        chips = BoxLayout(size_hint_y=None, height=dp(44), spacing=dp(8))
        for text, seconds in v.PAUSES:
            b = pill(c, text, "", lambda s=seconds: self.on_pause and self.on_pause(s))
            b.size_hint_x = 1
            chips.add_widget(b)
        self.actions.add_widget(chips)
        self.actions.height = dp(18 + 8 + 44)


class StatsCard(BoxLayout):
    """The four numbers."""

    def __init__(self, c, **kw):
        super().__init__(spacing=dp(14), padding=(dp(20), dp(14)), size_hint_y=None,
                         height=dp(96), **kw)
        self.c = c
        paint(self, c["card"], dp(22))
        self.cells = []
        for _ in range(4):
            col = BoxLayout(orientation="vertical")
            k = _line("", c, 12, color="muted")
            val = _line("", c, 22)
            sub = _line("", c, 12, color="muted", extra=False)
            for w in (k, val, sub):
                col.add_widget(w)
            col.children[1].size_hint_y = 1.5
            self.add_widget(col)
            self.cells.append((k, val, sub))

    def show(self, tiles):
        for (k, val, sub), (label_, value, note, tone) in zip(self.cells, tiles):
            k.text, val.text, sub.text = label_, value, note
            val.color = self.c["accent"] if tone == "accent" else self.c["text"]


class Bars(Widget):
    """Blocked queries per hour, oldest first, the newest hour full strength."""

    def __init__(self, c, **kw):
        super().__init__(**kw)
        self.c = c
        self.rows = []
        self.color = c["accent"]
        self._labels = [_text("", c, 11, color="muted") for _ in range(5)]
        for lbl in self._labels:
            self.add_widget(lbl)
        self.bind(pos=self._draw, size=self._draw)

    def show(self, rows, color):
        self.rows, self.color = rows, color
        self._draw()

    def _draw(self, *_):
        self.canvas.before.clear()
        n = len(self.rows)
        for lbl in self._labels:
            lbl.text = ""
        if not n:
            return
        foot = dp(18)
        h = self.height - foot
        gap = dp(3)
        bw = (self.width - gap * (n - 1)) / float(n)
        top = max(r[1] for r in self.rows) or 1
        with self.canvas.before:
            for i, (_, blocked, _) in enumerate(self.rows):
                bh = max(dp(3), h * blocked / float(top))
                Color(*with_alpha(self.color, 1.0 if i == n - 1 else 0.55))
                RoundedRectangle(pos=(self.x + i * (bw + gap), self.y + foot), size=(bw, bh),
                                 radius=[dp(2.5)])
        marks = [(i, v.hour_name(self.rows[i][0])) for i in range(0, n, 6)][:4] + [(n - 1, "now")]
        for lbl, (i, text) in zip(self._labels, marks):
            lbl.text = text
            lbl.texture_update()
            lbl.size = lbl.texture_size
            x = self.x + i * (bw + gap)
            if text == "now":
                x = self.x + self.width - lbl.width
            lbl.pos = (x, self.y)


class ChartCard(BoxLayout):
    def __init__(self, c, **kw):
        super().__init__(orientation="vertical", spacing=dp(12), padding=(dp(20), dp(16)), **kw)
        self.c = c
        paint(self, c["card"], dp(22))
        head = BoxLayout(size_hint_y=None, height=dp(22), spacing=dp(10))
        t = _text("Blocked per hour", c, 15)
        t.pos_hint = {"center_y": 0.5}
        head.add_widget(t)
        self.note = _line("", c, 12, color="muted")
        head.add_widget(self.note)
        self.add_widget(head)
        self.bars = Bars(c)
        self.add_widget(self.bars)

    def show(self, rows, paused):
        self.note.text = v.busiest(rows) if rows else "Reading the last 24 hours..."
        self.bars.show(rows, self.c["warn"] if paused else self.c["accent"])


class BlockedRow(BoxLayout):
    """A blocked domain with Allow. on_allow(domain)."""

    def __init__(self, c, row, on_allow, **kw):
        super().__init__(size_hint_y=None, height=dp(54), spacing=dp(12),
                         padding=(dp(14), 0, dp(8), 0), **kw)
        paint(self, c["card"], dp(16))
        disc = Disc(c, "block", size=dp(30), font=16)
        disc.set("block", c["accent"] if not row["allowed"] else c["good"])
        disc.pos_hint = {"center_y": 0.5}
        self.add_widget(disc)
        names = BoxLayout(orientation="vertical", padding=(0, dp(8)))
        names.add_widget(_line(row["domain"], c, 14))
        names.add_widget(_line(row["sub"], c, 12, color="muted", extra=False))
        self.add_widget(names)
        if row["allowed"]:
            done = _text("Allowed", c, 13, color="good")
            done.pos_hint = {"center_y": 0.5}
            self.add_widget(done)
            self.add_widget(Widget(size_hint_x=None, width=dp(8)))
        else:
            b = pill(c, "Allow", "", lambda d=row["domain"]: on_allow(d), height=dp(38))
            b.pos_hint = {"center_y": 0.5}
            self.add_widget(b)


class MeterRow(BoxLayout):
    """A name, a count and a thin bar of its share: a top domain."""

    def __init__(self, c, name, count, frac, color, **kw):
        super().__init__(orientation="vertical", spacing=dp(4), size_hint_y=None, height=dp(27), **kw)
        top = BoxLayout(size_hint_y=None, height=dp(17), spacing=dp(8))
        top.add_widget(_line(name, c, 13))
        n = _text(count, c, 13, color="muted")
        top.add_widget(n)
        self.add_widget(top)
        bar = Widget(size_hint_y=None, height=dp(6))
        with bar.canvas:
            Color(*with_alpha(c["text"], 0.08))
            track = RoundedRectangle(radius=[dp(3)])
            Color(*color)
            fill = RoundedRectangle(radius=[dp(3)])

        def draw(*_):
            track.pos, track.size = bar.pos, bar.size
            fill.pos, fill.size = bar.pos, (max(dp(6), bar.width * frac), bar.height)
        bar.bind(pos=draw, size=draw)
        self.add_widget(bar)


class DeviceRow(BoxLayout):
    def __init__(self, c, row, color, **kw):
        super().__init__(size_hint_y=None, height=dp(56), spacing=dp(14),
                         padding=(dp(18), 0), **kw)
        paint(self, c["card"], dp(16))
        tile = Widget(size_hint=(None, None), size=(dp(32), dp(32)))
        tile.pos_hint = {"center_y": 0.5}
        paint(tile, with_alpha(c["text"], 0.08), dp(10))
        ic = _icon("devices", c, 18, "muted")
        tile.add_widget(ic)
        tile.bind(pos=lambda w, p: setattr(ic, "pos", (w.x + (w.width - ic.width) / 2.0,
                                                       w.y + (w.height - ic.height) / 2.0)))
        self.add_widget(tile)
        self.add_widget(_line(row["name"], c, 15, size_hint_x=None, width=dp(190)))
        bar = Widget(size_hint_y=None, height=dp(8))
        bar.pos_hint = {"center_y": 0.5}
        with bar.canvas:
            Color(*with_alpha(c["text"], 0.08))
            track = RoundedRectangle(radius=[dp(4)])
            Color(*color)
            fill = RoundedRectangle(radius=[dp(4)])

        def draw(*_):
            track.pos, track.size = bar.pos, bar.size
            fill.pos, fill.size = bar.pos, (max(dp(8), bar.width * row["frac"]), bar.height)
        bar.bind(pos=draw, size=draw)
        self.add_widget(bar)
        n = label(row["count"], c, size=14, color="muted", extra=True, halign="right",
                  size_hint_x=None, width=dp(90))
        self.add_widget(n)


def _short(sheet, height):
    card = sheet.ids.card

    def fit(*_):
        card.height = min(height, sheet.height - dp(22))
        card.y = sheet.y
    sheet.bind(pos=fit, size=fit)
    fit()


class AllowSheet(KitSheet):
    """Allow a blocked domain: on_allow(domain, seconds or None), on_close()."""

    def __init__(self, c, domain, sub, **kw):
        super().__init__(**kw)
        self.sheet_color = c["sheet"]
        self.line_color = c["line"]
        self.on_allow = self.on_close = None
        _short(self, dp(206))
        card = self.ids.card
        body = BoxLayout(orientation="vertical", padding=(dp(22), dp(16)), spacing=dp(12),
                         size_hint=(None, None))
        card.add_widget(body)
        card.bind(pos=lambda *a: setattr(body, "pos", card.pos),
                  size=lambda *a: setattr(body, "size", card.size))
        body.pos, body.size = card.pos, card.size
        head = BoxLayout(size_hint_y=None, height=dp(44), spacing=dp(12))
        names = BoxLayout(orientation="vertical")
        names.add_widget(_line("Allow %s?" % domain, c, 20))
        names.add_widget(_line(sub, c, 13, color="muted", extra=False))
        head.add_widget(names)
        head.add_widget(circle(c, "close", dp(44), lambda: self.on_close and self.on_close()))
        body.add_widget(head)
        body.add_widget(label("Every device on the network can reach it again. You can take it "
                              "back on the Pi-hole admin page.", c, size=14, color="muted",
                              bold=True, size_hint_y=None, height=dp(40), valign="top"))
        body.add_widget(Widget())
        row = BoxLayout(size_hint_y=None, height=dp(48), spacing=dp(10))
        row.add_widget(pill(c, "Allow for 1 hour", "timer",
                            lambda: self.on_allow and self.on_allow(domain, v.ALLOW_HOUR),
                            height=dp(48)))
        row.add_widget(pill(c, "Always allow", "check",
                            lambda: self.on_allow and self.on_allow(domain, None), kind="accent",
                            height=dp(48)))
        row.add_widget(Widget())
        body.add_widget(row)
