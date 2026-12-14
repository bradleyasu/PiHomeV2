"""Widgets for the Power screen, built in Python from the sheet kit.

Each page builder returns ``(widget, update)``: the widget is built when the tab
opens (or the theme changes) and ``update(snap)`` refreshes it in place on every
poll, so a reading every 30 seconds never rebuilds widgets.
"""

import datetime

from kivy.graphics import Color, Line, Mesh, Rectangle, RoundedRectangle
from kivy.metrics import dp, sp
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.floatlayout import FloatLayout
from kivy.uix.label import Label
from kivy.uix.widget import Widget

from components.Sheet.sheetkit import (
    CLEAR, KitButton, KitCircleButton, KitGlyphTile, KitSheet, KitTap, glyph, hex_rgba,
    hue, label, paint, with_alpha,
)
from screens.EmporiumPower import powerview as pv

COST_HUE = "#F0A57F"


def power_hue(colors):
    return hue("devices", colors, fg=True)


def cost_hue(colors):
    rgba = hex_rgba(COST_HUE)
    return rgba if colors["dark"] else [rgba[0] * 0.62, rgba[1] * 0.62, rgba[2] * 0.62, 1]


# ── Small helpers ───────────────────────────────────────────────────────────

def hug(text, colors, size=14, color="text", extra=True):
    lbl = Label(text=text, font_name="NunitoExtraBold" if extra else "Nunito",
                bold=not extra, font_size=sp(size),
                color=colors[color] if isinstance(color, str) else color, size_hint_x=None)
    lbl.bind(texture_size=lambda w, t: setattr(w, "width", t[0]))
    return lbl


def fill(widget, rgba, radius=0):
    """A rounded fill that follows ``widget``; returns its Color to change later."""
    with widget.canvas.before:
        color = Color(*rgba)
        shape = RoundedRectangle(radius=[radius])

    def follow(*_):
        shape.pos, shape.size = widget.pos, widget.size
    widget.bind(pos=follow, size=follow)
    follow()
    return color


def card(colors, orientation="vertical", padding=(dp(14), dp(10)), spacing=dp(6),
         rgba=None, radius=dp(16), **kw):
    box = BoxLayout(orientation=orientation, padding=padding, spacing=spacing, **kw)
    paint(box, rgba or colors["card"], radius)
    return box


class TapBox(KitTap, BoxLayout):
    pass


def kicker(text, colors, color="muted", right=None):
    """A small caps line, with optional text on the right."""
    row = BoxLayout(size_hint_y=None, height=dp(18), spacing=dp(8))
    key = label(text, colors, size=11.5, color=color, extra=True, shorten=True)
    row.add_widget(key)
    row.key = key
    if right is not None:
        r = hug(right, colors, size=12, color="muted", extra=False)
        row.add_widget(r)
        row.right_label = r
    return row


def value_label(colors, size, color="text", height=None):
    lbl = label("", colors, size=size, color=color, extra=True, shorten=True,
                size_hint_y=None, height=height or dp(size * 1.45))
    return lbl


class Bar(Widget):
    """A thin rounded track filled from the left, with an optional marker."""

    def __init__(self, colors, rgba, height=dp(6), marker=False, **kw):
        kw.setdefault("size_hint_y", None)
        super().__init__(height=height, **kw)
        self.frac = 0.0
        self.marker = marker
        with self.canvas:
            Color(*with_alpha(colors["text"], 0.09))
            self._track = RoundedRectangle(radius=[height / 2.0])
            self.fill_color = Color(*rgba)
            self._fill = RoundedRectangle(radius=[height / 2.0])
            Color(*(colors["text"] if marker else CLEAR))
            self._mark = Rectangle()
        self.bind(pos=self._draw, size=self._draw)

    def set(self, frac):
        self.frac = max(0.0, min(1.0, frac or 0.0))
        self._draw()

    def _draw(self, *_):
        y = self.center_y - self.height / 2.0
        self._track.pos, self._track.size = (self.x, y), (self.width, self.height)
        self._fill.pos, self._fill.size = (self.x, y), (self.width * self.frac, self.height)
        x = self.x + self.width * self.frac - dp(1)
        self._mark.pos, self._mark.size = (x, y - dp(3)), (dp(2), self.height + dp(6))


# ── Charts ──────────────────────────────────────────────────────────────────

class Bars(FloatLayout):
    """Vertical bars on a zero baseline, with an optional reference line (a
    constant, or one value per bar for a profile) and value tips over some bars."""

    def __init__(self, colors, gap=dp(4), **kw):
        super().__init__(**kw)
        self.colors = colors
        self.gap = gap
        self.values, self.fills, self.tips = [], [], {}
        self.ref, self.top_value = None, None
        self._tips = []
        self.bind(pos=self._draw, size=self._draw)

    def set(self, values, fills, ref=None, tips=None, top=None):
        self.values, self.fills = list(values), list(fills)
        self.ref, self.tips, self.top_value = ref, dict(tips or {}), top
        self._draw()

    def _draw(self, *_):
        self.canvas.before.clear()
        for t in self._tips:
            self.remove_widget(t)
        self._tips = []
        n = len(self.values)
        if not n or self.width < 10:
            return
        refs = self.ref if isinstance(self.ref, (list, tuple)) else (
            [self.ref] * n if self.ref is not None else [])
        top = self.top_value or max(list(self.values) + [r for r in refs if r] + [0.001])
        tip_room = dp(18) if self.tips else dp(2)
        usable = self.height - tip_room
        bw = (self.width - self.gap * (n - 1)) / float(n)
        c = self.colors
        with self.canvas.before:
            Color(*with_alpha(c["text"], 0.12))
            Rectangle(pos=(self.x, self.y - dp(1)), size=(self.width, dp(1)))
            for i, v in enumerate(self.values):
                x = self.x + i * (bw + self.gap)
                h = max(dp(2), usable * max(0.0, v) / top)
                Color(*self.fills[i])
                RoundedRectangle(pos=(x, self.y), size=(bw, h),
                                 radius=[min(dp(4), bw / 2.0), min(dp(4), bw / 2.0), dp(1), dp(1)])
            if refs:
                Color(*with_alpha(c["text"], 0.45))
                if isinstance(self.ref, (list, tuple)):
                    pts = []
                    for i, r in enumerate(refs):
                        y = self.y + usable * max(0.0, r or 0.0) / top
                        x = self.x + i * (bw + self.gap)
                        pts += [x, y, x + bw + (self.gap if i < n - 1 else 0), y]
                    Line(points=pts, width=dp(1.1))
                else:
                    y = self.y + usable * max(0.0, self.ref) / top
                    Line(points=[self.x, y, self.right, y], width=1, dash_length=dp(5),
                         dash_offset=dp(4))
        for i, text in self.tips.items():
            if not 0 <= i < n:
                continue
            x = self.x + i * (bw + self.gap)
            h = max(dp(2), usable * max(0.0, self.values[i]) / top)
            tip = Label(text=text, font_name="NunitoExtraBold", font_size=sp(11),
                        color=c["text"], size_hint=(None, None), size=(dp(60), dp(16)),
                        halign="center", valign="middle")
            tip.text_size = tip.size
            tip.pos = (x + bw / 2.0 - dp(30), self.y + h + dp(1))
            self.add_widget(tip)
            self._tips.append(tip)


def axis_labels(colors, texts, spread=True):
    """A row of small labels under a chart: spread edge to edge, or one per bar."""
    row = BoxLayout(size_hint_y=None, height=dp(16), spacing=dp(4))
    for t in texts:
        lbl = Label(text=t, font_name="Nunito", bold=True, font_size=sp(11),
                    color=colors["muted"], halign="center", valign="middle")
        if spread:
            lbl.bind(size=lambda w, s: setattr(w, "text_size", s))
        row.add_widget(lbl)
    if spread and len(row.children) > 1:
        kids = list(reversed(row.children))
        kids[0].halign, kids[-1].halign = "left", "right"
    return row


class Spark(Widget):
    """An area chart of recent values, newest at the right, with a dot on the end."""

    def __init__(self, colors, rgba, **kw):
        super().__init__(**kw)
        self.colors, self.rgba = colors, rgba
        self.values = []
        self.bind(pos=self._draw, size=self._draw)

    def set(self, values):
        self.values = [max(0.0, v) for v in values or []]
        self._draw()

    def _draw(self, *_):
        self.canvas.clear()
        vals = self.values
        with self.canvas:
            Color(*with_alpha(self.colors["text"], 0.12))
            Rectangle(pos=self.pos, size=(self.width, dp(1)))
        if len(vals) < 2 or self.width < 10:
            return
        top = max(vals) * 1.15 or 1.0
        step = self.width / float(len(vals) - 1)
        pts = []
        for i, v in enumerate(vals):
            pts += [self.x + i * step, self.y + dp(1) + (self.height - dp(8)) * v / top]
        verts, idx = [], []
        for i in range(len(vals)):
            x, y = pts[2 * i], pts[2 * i + 1]
            verts += [x, self.y, 0, 0, x, y, 0, 0]
            idx += [2 * i, 2 * i + 1]
        with self.canvas:
            Color(*with_alpha(self.rgba, 0.20))
            Mesh(vertices=verts, indices=idx, mode="triangle_strip")
            Color(*self.rgba)
            Line(points=pts, width=dp(1.3), joint="round", cap="round")
            Color(*self.colors["sheet"])
            r = dp(5.5)
            RoundedRectangle(pos=(pts[-2] - r, pts[-1] - r), size=(2 * r, 2 * r), radius=[r])
            Color(*self.rgba)
            r = dp(4)
            RoundedRectangle(pos=(pts[-2] - r, pts[-1] - r), size=(2 * r, 2 * r), radius=[r])


# ── Now ─────────────────────────────────────────────────────────────────────

NOW_ROWS = 6
SPARK_BUCKETS = 30


def spark_values(snap, now):
    from screens.EmporiumPower.widgets.power_widget import spark_points
    return spark_points(snap.get("history"), now, buckets=SPARK_BUCKETS)


def now_page(colors, snap, on_circuit):
    """Using now (with the last hour), today and the bill; what's using it."""
    c = colors
    page = BoxLayout(spacing=dp(12))
    ph = power_hue(c)

    left = BoxLayout(orientation="vertical", size_hint_x=None, width=dp(348), spacing=dp(12))
    hero = card(c, padding=(dp(18), dp(14), dp(18), dp(12)), spacing=dp(2),
                rgba=with_alpha(hue("devices"), 0.10 if c["dark"] else 0.16), radius=dp(18))
    hero.add_widget(kicker("USING NOW", c, color=ph))
    big = BoxLayout(size_hint_y=None, height=dp(70), spacing=dp(8))
    num = hug("", c, size=60)
    unit = hug("", c, size=22)
    unit.size_hint_y, unit.valign = None, "bottom"
    unit.bind(texture_size=lambda w, t: setattr(w, "height", t[1]))
    unit_box = BoxLayout(orientation="vertical", size_hint_x=None)
    unit_box.bind(minimum_width=lambda w, v: setattr(w, "width", unit.width))
    unit.bind(width=lambda w, v: setattr(unit_box, "width", v))
    unit_box.add_widget(Widget(size_hint_y=None, height=dp(30)))
    unit_box.add_widget(unit)
    unit_box.add_widget(Widget())
    big.add_widget(num)
    big.add_widget(unit_box)
    big.add_widget(Widget())
    hero.add_widget(big)
    cost_line = value_label(c, 14, color="muted", height=dp(20))
    cost_line.font_name, cost_line.bold = "Nunito", True
    hero.add_widget(cost_line)
    usual_line = value_label(c, 14, color="muted", height=dp(20))
    usual_line.font_name, usual_line.bold = "Nunito", True
    hero.add_widget(usual_line)
    hero.add_widget(Widget(size_hint_y=None, height=dp(6)))
    spark_box = FloatLayout()
    spark = Spark(c, ph, size_hint=(1, 1), pos_hint={"x": 0, "y": 0})
    spark_note = Label(text="The last hour fills in as readings arrive", font_name="Nunito",
                       bold=True, font_size=sp(13), color=with_alpha(c["muted"], 0.8),
                       pos_hint={"center_x": 0.5, "center_y": 0.5})
    spark_box.add_widget(spark)
    spark_box.add_widget(spark_note)
    hero.add_widget(spark_box)
    hero.add_widget(axis_labels(c, ["1 hour ago", "", "now"]))
    left.add_widget(hero)

    tiles = BoxLayout(size_hint_y=None, height=dp(108), spacing=dp(12))
    today = card(c, padding=(dp(14), dp(11)), spacing=dp(1))
    today.add_widget(kicker("TODAY", c))
    today_val = value_label(c, 25)
    today_sub = value_label(c, 12.5, color="muted", height=dp(18))
    today_sub.font_name, today_sub.bold = "Nunito", True
    today.add_widget(today_val)
    today.add_widget(today_sub)
    today.add_widget(Widget())
    bill = card(c, padding=(dp(14), dp(11)), spacing=dp(1), size_hint_x=1.25)
    bill.add_widget(kicker("THIS BILL", c))
    bill_val = value_label(c, 22)
    bill.add_widget(bill_val)
    bill_bar = Bar(c, cost_hue(c), marker=True, height=dp(6))
    bill.add_widget(Widget(size_hint_y=None, height=dp(4)))
    bill.add_widget(bill_bar)
    bill_sub = value_label(c, 11.5, color="muted", height=dp(18))
    bill_sub.font_name, bill_sub.bold = "Nunito", True
    bill.add_widget(bill_sub)
    tiles.add_widget(today)
    tiles.add_widget(bill)
    left.add_widget(tiles)
    page.add_widget(left)

    right = card(c, padding=(dp(16), dp(12), dp(16), dp(6)), spacing=0, radius=dp(18))
    right.add_widget(kicker("WHAT'S USING IT", c, right="Tap for details"))
    right.add_widget(Widget(size_hint_y=None, height=dp(4)))
    rows = []
    for _ in range(NOW_ROWS):
        row = TapBox(orientation="vertical", size_hint_y=None, height=dp(46),
                     padding=(0, dp(7)), spacing=dp(5))
        top = BoxLayout(size_hint_y=None, height=dp(20), spacing=dp(10))
        name = label("", c, size=14.5, extra=True, shorten=True)
        watts = hug("", c, size=14.5)
        top.add_widget(name)
        top.add_widget(watts)
        bar = Bar(c, ph, height=dp(5))
        row.add_widget(top)
        row.add_widget(bar)
        with row.canvas.before:
            Color(*with_alpha(c["text"], 0.07))
            rule = Rectangle()
        row.bind(pos=lambda w, v, r=rule: setattr(r, "pos", (w.x, w.top - dp(1))),
                 size=lambda w, v, r=rule: setattr(r, "size", (w.width, dp(1))))
        right.add_widget(row)
        rows.append((row, name, watts, bar))
    right.add_widget(Widget())
    rest = label("", c, size=13, color="muted", bold=True, size_hint_y=None, height=dp(32))
    right.add_widget(rest)
    page.add_widget(right)

    def update(s):
        import time
        now = time.time()
        watts = s.get("home_watts") or 0.0
        n, u = pv.hero_power(watts)
        num.text, unit.text = n, u
        cost = s.get("cost") or {}
        cost_line.text = pv.per_hour(watts, cost.get("rate_cents"))
        dt = datetime.datetime.now()
        usual = (s.get("hours") or {}).get("usual") or []
        usual_line.text = pv.usual_now_text(watts, usual[dt.hour]) if len(usual) == 24 else ""
        points = spark_values(s, now)
        spark.set(points)
        spark_note.opacity = 0 if len([p for p in points if p]) >= 2 else 1
        today_val.text = pv.money(cost.get("today"))
        hours = (s.get("hours") or {}).get("today") or []
        today_sub.text = (pv.kwh_text(sum(hours)) + " so far") if hours else "So far today"
        b = pv.bill(cost, dt.date(), s.get("billing_start_day") or 1)
        bill_val.text = b["text"]
        bill_bar.set(b["frac"])
        bill_sub.text = b["day_text"]
        shown, rest_info = pv.now_rows(s.get("rows"), watts, NOW_ROWS)
        for i, (row, name, wl, bar) in enumerate(rows):
            if i < len(shown):
                r = shown[i]
                row.opacity = 1
                name.text, wl.text = r["name"], r["text"]
                name.color = c["muted"] if r["name"] == pv.BALANCE_NAME else c["text"]
                bar.set(max(0.02, r["share"]) if r["watts"] > 0 else 0)
                bar.fill_color.rgba = ph if i == 0 else with_alpha(ph, 0.5)
                row.tap_callback = (lambda k=r["key"]: on_circuit(k)) if r["name"] != pv.BALANCE_NAME \
                    else None
            else:
                row.opacity = 0
                row.tap_callback = None
        rest.text = pv.rest_text(rest_info)
    update(snap)
    return page, update


# ── Today ───────────────────────────────────────────────────────────────────

WENT_ROWS = 8


def today_page(colors, snap, on_circuit):
    c = colors
    page = BoxLayout(spacing=dp(12))
    ph, ch = power_hue(c), cost_hue(c)

    left = card(c, size_hint_x=None, width=dp(348), padding=(dp(18), dp(14), dp(18), dp(12)),
                spacing=dp(2), radius=dp(18))
    left.add_widget(kicker("TODAY SO FAR", c))
    big = BoxLayout(size_hint_y=None, height=dp(52), spacing=dp(10))
    cost = hug("", c, size=40)
    kwh = hug("", c, size=16, color="muted")
    big.add_widget(cost)
    big.add_widget(kwh)
    big.add_widget(Widget())
    left.add_widget(big)
    compare = value_label(c, 13.5, color="muted", height=dp(20))
    compare.font_name, compare.bold = "Nunito", True
    left.add_widget(compare)
    left.add_widget(Widget(size_hint_y=None, height=dp(8)))
    chart = Bars(c, gap=dp(3))
    left.add_widget(chart)
    left.add_widget(axis_labels(c, ["12 AM", "6 AM", "Noon", "6 PM", "12"]))
    left.add_widget(Widget(size_hint_y=None, height=dp(6)))
    legend = BoxLayout(size_hint_y=None, height=dp(18), spacing=dp(8))
    swatch = Widget(size_hint_x=None, width=dp(16))
    legend.add_widget(swatch)
    with swatch.canvas:
        Color(*with_alpha(c["text"], 0.45))
        line = Rectangle()
    swatch.bind(pos=lambda w, v: setattr(line, "pos", (w.x, w.center_y)),
                size=lambda w, v: setattr(line, "size", (w.width, dp(2))))
    legend.add_widget(hug("A usual day", c, size=12, color="muted", extra=False))
    legend.add_widget(Widget())
    note = hug("", c, size=12, color="muted", extra=False)
    legend.add_widget(note)
    left.add_widget(legend)
    page.add_widget(left)

    right = card(c, padding=(dp(16), dp(12), dp(16), dp(6)), spacing=0, radius=dp(18))
    right.add_widget(kicker("WHERE IT WENT", c, right="kWh  -  cost"))
    right.add_widget(Widget(size_hint_y=None, height=dp(4)))
    rows = []
    for i in range(WENT_ROWS):
        row = TapBox(size_hint_y=None, height=dp(41), spacing=dp(10), padding=(0, dp(4)))
        rank = Label(text=str(i + 1), font_name="NunitoExtraBold", font_size=sp(13),
                     color=c["muted"], size_hint_x=None, width=dp(18))
        mid = BoxLayout(orientation="vertical", spacing=dp(4), padding=(0, dp(4)))
        name = label("", c, size=14, extra=True, shorten=True)
        bar = Bar(c, ch, height=dp(4))
        mid.add_widget(name)
        mid.add_widget(bar)
        k = label("", c, size=13.5, color="muted", bold=True, halign="right",
                  size_hint_x=None, width=dp(66))
        cs = label("", c, size=14, extra=True, halign="right", size_hint_x=None, width=dp(50))
        for w in (rank, mid, k, cs):
            row.add_widget(w)
        with row.canvas.before:
            Color(*with_alpha(c["text"], 0.07))
            rule = Rectangle()
        row.bind(pos=lambda w, v, r=rule: setattr(r, "pos", (w.x, w.top - dp(1))),
                 size=lambda w, v, r=rule: setattr(r, "size", (w.width, dp(1))))
        right.add_widget(row)
        rows.append((row, name, bar, k, cs))
    right.add_widget(Widget())
    empty = label("", c, size=13, color="muted", bold=True, size_hint_y=None, height=dp(28))
    right.add_widget(empty)
    page.add_widget(right)

    def update(s):
        costs = s.get("cost") or {}
        hours = (s.get("hours") or {}).get("today") or []
        usual = (s.get("hours") or {}).get("usual") or []
        now = datetime.datetime.now()
        cost.text = pv.money(costs.get("today"))
        total = sum(hours)
        kwh.text = pv.kwh_text(total) if hours else ""
        compare.text = pv.compare_text(total, pv.usual_so_far(usual, now)) if hours else \
            "Hourly use appears after the first update"
        vals, fills = [], []
        for h in range(24):
            if h < len(hours):
                vals.append(hours[h])
                fills.append(ph if h == len(hours) - 1 else with_alpha(ph, 0.55))
            else:
                vals.append(0.0)
                fills.append(with_alpha(c["text"], 0.08))
        chart.set(vals, fills, ref=usual if len(usual) == 24 else None)
        note.text = pv.busiest_hour(hours)
        names = {r["key"]: r["name"] for r in s.get("rows") or []}
        went = pv.went_rows(s.get("today_by_key"), names, WENT_ROWS)
        for i, (row, name, bar, k, cs) in enumerate(rows):
            if i < len(went):
                r = went[i]
                row.opacity = 1
                name.text, k.text, cs.text = r["name"], r["kwh_text"], r["cost_text"]
                bar.set(r["frac"])
                bar.fill_color.rgba = ch if i == 0 else with_alpha(ch, 0.5)
                row.tap_callback = (lambda key=r["key"]: on_circuit(key)) \
                    if r["name"] != pv.BALANCE_NAME else None
            else:
                row.opacity = 0
                row.tap_callback = None
        empty.text = "" if went else "Circuit totals appear after the first update"
    update(snap)
    return page, update


# ── History ─────────────────────────────────────────────────────────────────

RANGES = (7, 14, 30)


def history_page(colors, snap, days, on_range):
    c = colors
    ph, ch = power_hue(c), cost_hue(c)
    page = BoxLayout(orientation="vertical", spacing=dp(12))

    top = card(c, padding=(dp(18), dp(12), dp(18), dp(10)), spacing=dp(4), radius=dp(18))
    head = BoxLayout(size_hint_y=None, height=dp(44), spacing=dp(10))
    titles = BoxLayout(orientation="vertical")
    key = kicker("", c)
    total = value_label(c, 19, height=dp(26))
    titles.add_widget(key)
    titles.add_widget(total)
    head.add_widget(titles)
    seg, _show = segmented(c, ["{} days".format(n) for n in RANGES], RANGES.index(days),
                           lambda i: on_range(RANGES[i]), height=dp(32))
    seg.size_hint = (None, None)
    seg.width = dp(250)
    seg.pos_hint = {"center_y": 0.5}
    head.add_widget(seg)
    top.add_widget(head)
    top.add_widget(Widget(size_hint_y=None, height=dp(6)))
    chart = Bars(c, gap=dp(8) if days <= 14 else dp(3))
    top.add_widget(chart)
    labels_holder = BoxLayout(size_hint_y=None, height=dp(16))
    top.add_widget(labels_holder)
    page.add_widget(top)

    tiles = BoxLayout(size_hint_y=None, height=dp(88), spacing=dp(12))
    tile_parts = []
    for name in ("USUAL DAY", "BIGGEST DAY", "THIS BILL"):
        t = card(c, padding=(dp(14), dp(10)), spacing=0)
        t.add_widget(kicker(name, c))
        v = value_label(c, 20, height=dp(30))
        sub = value_label(c, 12.5, color="muted", height=dp(18))
        sub.font_name, sub.bold = "Nunito", True
        t.add_widget(v)
        t.add_widget(sub)
        tiles.add_widget(t)
        tile_parts.append((v, sub))
    page.add_widget(tiles)

    def update(s):
        series = s.get("days") or {}
        vals = list(series.get("vals") or [])[-days:]
        dates = list(series.get("dates") or [])[-days:]
        cost = s.get("cost") or {}
        today = datetime.date.today()
        st = pv.history_stats(vals, dates, today, cost.get("rate_cents"))
        key.key.text = "WHOLE HOME  -  LAST {} DAYS".format(days)
        total.text = st["total_text"] + ("  -  " + st["cost_text"] if st["cost_text"] else "") \
            if vals else "Daily totals appear after the first update"
        big = st.get("big_date")
        fills, tips = [], {}
        for i, d in enumerate(dates):
            if d == today:
                fills.append(with_alpha(ph, 0.45))
                tips[i] = "{:.0f}".format(vals[i])
            elif d == big:
                fills.append(ch)
                tips[i] = "{:.0f}".format(vals[i])
            else:
                fills.append(with_alpha(ph, 0.75))
        chart.set(vals, fills, ref=st["usual"], tips=tips)
        labels_holder.clear_widgets()
        if dates:
            every = 1 if days <= 14 else 5
            texts = [pv.day_label(d, today) if (i % every == 0 or d == today) and
                     not (every > 1 and d != today and len(dates) - 1 - i < every) else ""
                     for i, d in enumerate(dates)]
            row = axis_labels(c, texts, spread=False)
            row.spacing = chart.gap
            labels_holder.add_widget(row)
        b = pv.bill(cost, today, s.get("billing_start_day") or 1)
        parts = [(st["usual_text"], st["usual_sub"]), (st["big_text"], st["big_sub"]),
                 (b["so_far"] + " so far", "On track for {} by {}".format(b["projected"], b["end_text"])
                  if cost.get("projected") is not None else b["day_text"])]
        for (v, sub), (vt, st_) in zip(tile_parts, parts):
            v.text, sub.text = vt, st_
    update(snap)
    return page, update


# ── Messages ────────────────────────────────────────────────────────────────

def message_page(colors, icon, title, text):
    page = FloatLayout()
    box = BoxLayout(orientation="vertical", size_hint=(None, None), width=dp(460),
                    spacing=dp(10), pos_hint={"center_x": 0.5, "center_y": 0.55})
    tile_row = BoxLayout(size_hint_y=None, height=dp(56))
    tile_row.add_widget(Widget())
    tile_row.add_widget(KitGlyphTile(size=(dp(56), dp(56)), size_hint=(None, None),
                                     glyph=glyph(icon),
                                     fill_color=with_alpha(hue("devices"), 0.17),
                                     glyph_color=power_hue(colors)))
    tile_row.add_widget(Widget())
    box.add_widget(tile_row)
    box.add_widget(label(title, colors, size=20, extra=True, halign="center",
                         size_hint_y=None, height=dp(30)))
    msg = Label(text=text, font_name="Nunito", bold=True, font_size=sp(14),
                color=colors["muted"], halign="center", valign="top", size_hint_y=None)
    msg.bind(width=lambda w, v: setattr(w, "text_size", (v, None)),
             texture_size=lambda w, t: setattr(w, "height", t[1]))
    box.add_widget(msg)

    def fit(*_):
        box.height = sum(ch.height for ch in box.children) + dp(10) * (len(box.children) - 1)
    msg.bind(height=fit)
    fit()
    page.add_widget(box)
    return page, lambda s: None


# ── Segmented control ───────────────────────────────────────────────────────

class SegOption(KitTap, Label):
    """One option of a segmented control: centred text on its own fill."""


def segmented(colors, labels, index, on_pick, height=dp(34)):
    seg = BoxLayout(orientation="horizontal", size_hint_y=None, height=height + dp(6),
                    spacing=dp(2), padding=dp(3))
    paint(seg, with_alpha(colors["text"], 0.07), (height + dp(6)) / 2.0)
    options = []

    def show(i):
        for j, (opt, bg) in enumerate(options):
            bg.rgba = colors["text"] if j == i else CLEAR
            opt.color = colors["sheet"] if j == i else colors["muted"]

    for i, text in enumerate(labels):
        opt = SegOption(text=text, font_name="NunitoExtraBold", font_size=sp(13.5),
                        halign="center", valign="middle")
        opt.bind(size=lambda w, sz: setattr(w, "text_size", sz))
        bg = fill(opt, CLEAR, height / 2.0)
        opt.tap_callback = lambda i=i: (show(i), on_pick(i))
        options.append((opt, bg))
        seg.add_widget(opt)
    show(index)
    return seg, show


# ── The circuit sheet ───────────────────────────────────────────────────────

class CircuitSheet(KitSheet):
    """One circuit: now, today, this bill, the last 7 days, and 'tell me when it
    finishes'. Callbacks assigned after construction: on_close(), on_finish(),
    on_automations(). ``update(snap)`` follows the readings; ``set_week(vals,
    dates)`` fills the chart once fetched; ``set_finish(on)`` the button."""

    def __init__(self, colors, key, **kw):
        super().__init__(**kw)
        self.colors = c = colors
        self.key = key
        self.sheet_color = c["sheet"]
        self.line_color = c["line"]
        self.on_close = self.on_finish = self.on_automations = None
        ch = cost_hue(c)

        card_box = self.ids.card
        body = BoxLayout(orientation="vertical", padding=(dp(22), dp(16), dp(22), dp(16)),
                         spacing=dp(14), size_hint=(None, None))
        card_box.add_widget(body)

        def place(*_):
            body.pos, body.size = card_box.pos, card_box.size
        card_box.bind(pos=place, size=place)
        place()

        head = BoxLayout(size_hint_y=None, height=dp(48), spacing=dp(12))
        head.add_widget(KitGlyphTile(size=(dp(44), dp(44)), size_hint=(None, None),
                                     pos_hint={"center_y": 0.5}, glyph=glyph("bolt"),
                                     fill_color=with_alpha(hex_rgba(COST_HUE), 0.16),
                                     glyph_color=ch))
        titles = BoxLayout(orientation="vertical")
        self.title = label("", c, size=20, extra=True, shorten=True)
        self.subtitle = label("", c, size=13.5, color="muted", bold=True, shorten=True)
        titles.add_widget(self.title)
        titles.add_widget(self.subtitle)
        head.add_widget(titles)
        close = KitCircleButton(glyph=glyph("close"), size_hint=(None, None), size=(dp(40), dp(40)),
                                fill_color=with_alpha(c["text"], 0.10), label_color=c["text"],
                                pos_hint={"center_y": 0.5})
        close.tap_callback = lambda: self.on_close and self.on_close()
        head.add_widget(close)
        body.add_widget(head)

        mid = BoxLayout(spacing=dp(12))
        stats = BoxLayout(orientation="vertical", size_hint_x=None, width=dp(230), spacing=dp(10))
        self._stats = []
        for name in ("NOW", "TODAY", "THIS BILL"):
            t = card(c, padding=(dp(14), dp(9)), spacing=0,
                     rgba=with_alpha(c["text"], 0.06), radius=dp(14))
            t.add_widget(kicker(name, c))
            v = label("", c, size=20, extra=True, shorten=True)
            sub = label("", c, size=12.5, color="muted", bold=True, shorten=True,
                        size_hint_y=None, height=dp(18))
            t.add_widget(v)
            t.add_widget(sub)
            stats.add_widget(t)
            self._stats.append((v, sub))
        mid.add_widget(stats)
        week = card(c, padding=(dp(14), dp(10)), spacing=dp(6), rgba=with_alpha(c["text"], 0.06),
                    radius=dp(14))
        self.week_key = kicker("LAST 7 DAYS", c)
        week.add_widget(self.week_key)
        self.chart = Bars(c, gap=dp(10))
        week.add_widget(self.chart)
        self.week_labels = BoxLayout(size_hint_y=None, height=dp(16))
        week.add_widget(self.week_labels)
        mid.add_widget(week)
        body.add_widget(mid)

        buttons = BoxLayout(size_hint_y=None, height=dp(48), spacing=dp(10))
        self.finish_btn = KitButton(text="", glyph=glyph("notifications"), height=dp(48),
                                    fill_color=c["accent"], label_color=c["on_accent"])
        self.finish_btn.tap_callback = lambda: self.on_finish and self.on_finish()
        auto = KitButton(text="Automations", glyph=glyph("bolt"), height=dp(48),
                         size_hint_x=None, width=dp(190),
                         fill_color=with_alpha(c["text"], 0.10), label_color=c["text"])
        auto.tap_callback = lambda: self.on_automations and self.on_automations()
        buttons.add_widget(self.finish_btn)
        buttons.add_widget(auto)
        body.add_widget(buttons)

    def set_finish(self, on, available=True):
        c = self.colors
        self.finish_btn.opacity = 1 if available else 0
        self.finish_btn.disabled = not available
        if on:
            self.finish_btn.text = "Stop telling me when it finishes"
            self.finish_btn.glyph = glyph("notifications_off")
            self.finish_btn.fill_color = with_alpha(c["text"], 0.10)
            self.finish_btn.label_color = c["text"]
        else:
            self.finish_btn.text = "Tell me when it finishes"
            self.finish_btn.glyph = glyph("notifications")
            self.finish_btn.fill_color = c["accent"]
            self.finish_btn.label_color = c["on_accent"]

    def update(self, snap):
        import time
        c = self.colors
        row = next((r for r in snap.get("rows") or [] if r.get("key") == self.key), None)
        name = pv.display_name(row["name"]) if row else "Circuit"
        watts = (row or {}).get("watts") or 0.0
        self.name = name
        self.title.text = name
        chnum = self.key[1] if isinstance(self.key, (list, tuple)) and len(self.key) > 1 else ""
        runs = snap.get("runs") or {}
        run = runs.get("|".join(self.key)) if isinstance(self.key, (list, tuple)) else None
        bits = ["Circuit " + chnum if chnum.isdigit() else ""]
        if run and run.get("running"):
            bits.append(pv.run_text({"start": run["running"], "end": None}, time.time()))
        else:
            bits.append("Using " + pv.watts_text(watts) if watts >= pv.RUN_WATTS else "Off now")
            last = pv.run_text(run, time.time()) if run and run.get("end") else ""
            if last:
                bits.append(last[0].lower() + last[1:])
        self.subtitle.text = "  -  ".join(b for b in bits if b)
        today = (snap.get("today_by_key") or {}).get(self.key) or {}
        month = (snap.get("month_by_key") or {}).get(self.key)
        cost = snap.get("cost") or {}
        went = pv.went_rows(snap.get("today_by_key"), {}, 1)
        top_today = went and went[0]["key"] == self.key
        values = [
            (pv.watts_text(watts), "Idle" if watts < pv.RUN_WATTS else "Running"),
            (pv.kwh_text(today.get("kwh")) if today else "--",
             (pv.money(today.get("cost")) + (", the most today" if top_today else ""))
             if today.get("cost") is not None else ""),
            (pv.money(month) if month is not None else "--", pv.share_text(month, cost.get("month"))),
        ]
        for (v, sub), (vt, st) in zip(self._stats, values):
            v.text, sub.text = vt, st

    def set_week(self, vals, dates):
        c = self.colors
        ch = cost_hue(c)
        today = datetime.date.today()
        if not vals:
            self.week_key.key.text = "LAST 7 DAYS  -  NOT AVAILABLE FOR THIS CIRCUIT"
            return
        fills = [ch if d == today else with_alpha(ch, 0.5) for d in dates]
        self.chart.set(vals, fills, tips={i: "{:.1f}".format(v) for i, v in enumerate(vals)})
        self.week_labels.clear_widgets()
        row = axis_labels(c, [pv.day_label(d, today) for d in dates], spread=False)
        row.spacing = self.chart.gap
        self.week_labels.add_widget(row)
        total = sum(vals)
        self.week_key.key.text = "LAST 7 DAYS  -  {}".format(pv.kwh_text(total).upper())
