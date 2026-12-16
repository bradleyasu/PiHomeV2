"""Widgets for the Calendar screen, built in Python from the sheet kit.

Pages are rebuilt when what they show changes (a fetch, a new minute for the
countdown, another week); the screen compares each page's model first, so an
unchanged page is left alone. Words and layout decisions come from the Kivy-free
``calview.py``; this module only draws them.
"""

from datetime import timedelta

from kivy.graphics import Color, Ellipse, Rectangle, RoundedRectangle
from kivy.metrics import dp, sp
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.floatlayout import FloatLayout
from kivy.uix.gridlayout import GridLayout
from kivy.uix.image import Image
from kivy.uix.label import Label
from kivy.uix.scrollview import ScrollView
from kivy.uix.widget import Widget

from components.Sheet.sheetkit import (
    CLEAR, KitButton, KitCircleButton, KitGlyphTile, KitSheet, KitTap, glyph, hex_rgba, hue,
    label, paint, with_alpha,
)
from screens.Calendar import calview as cv


# ── Colours ─────────────────────────────────────────────────────────────────

def ev_color(occ_or_hex, colors, fg=False):
    """An event's calendar colour; as text or a glyph on a light theme, darker."""
    h = occ_or_hex if isinstance(occ_or_hex, str) else occ_or_hex["color"]
    rgba = hex_rgba(h)
    if fg and not colors["dark"]:
        rgba = [rgba[0] * 0.55, rgba[1] * 0.55, rgba[2] * 0.55, 1]
    return rgba


def ev_tint(occ_or_hex, colors, strength=1.0):
    return with_alpha(ev_color(occ_or_hex, colors), (0.15 if colors["dark"] else 0.24) * strength)


# ── Small pieces ────────────────────────────────────────────────────────────

class TapBox(KitTap, BoxLayout):
    pass


def hug(text, colors, size=14, color="text", extra=True):
    lbl = Label(text=text, font_name="NunitoExtraBold" if extra else "Nunito", bold=not extra,
                font_size=sp(size), color=colors[color] if isinstance(color, str) else color,
                size_hint_x=None)
    lbl.bind(texture_size=lambda w, t: setattr(w, "width", t[0]))
    return lbl


def line(text, colors, size=13, color="muted", height=None, extra=False, halign="left"):
    lbl = label(text, colors, size=size, color=color, bold=not extra, extra=extra, shorten=True,
                halign=halign, size_hint_y=None, height=height or dp(size * 1.5))
    return lbl


def wrap(text, colors, size=13.5, color="muted", max_lines=0, extra=False, halign="left"):
    """A label that wraps to its width and grows to its text."""
    lbl = Label(text=text, font_name="NunitoExtraBold" if extra else "Nunito", bold=not extra,
                font_size=sp(size), color=colors[color] if isinstance(color, str) else color,
                halign=halign, valign="top", size_hint_y=None, max_lines=max_lines)
    lbl.bind(width=lambda w, v: setattr(w, "text_size", (v, None)),
             texture_size=lambda w, t: setattr(w, "height", t[1]))
    return lbl


def card(colors, orientation="vertical", padding=(dp(16), dp(12)), spacing=dp(4), rgba=None,
         radius=dp(18), **kw):
    box = BoxLayout(orientation=orientation, padding=padding, spacing=spacing, **kw)
    paint(box, rgba or colors["card"], radius)
    return box


def kicker(text, colors, color="muted", right=None):
    row = BoxLayout(size_hint_y=None, height=dp(18), spacing=dp(8))
    row.add_widget(label(text, colors, size=11.5, color=color, extra=True, shorten=True))
    if right:
        row.add_widget(hug(right, colors, size=12.5, color="muted", extra=False))
    return row


def dot(rgba, size=dp(8)):
    w = Widget(size_hint=(None, None), size=(size, size))
    with w.canvas:
        Color(*rgba)
        e = Ellipse()
    w.bind(pos=lambda x, v: setattr(e, "pos", x.pos), size=lambda x, v: setattr(e, "size", x.size))
    e.pos, e.size = w.pos, w.size
    return w


def color_bar(rgba, height=dp(26), width=dp(4)):
    w = Widget(size_hint=(None, None), size=(width, height))
    paint(w, rgba, width / 2.0)
    return w


def rule_above(widget, colors):
    with widget.canvas.before:
        Color(*with_alpha(colors["text"], 0.07))
        r = Rectangle()
    widget.bind(pos=lambda w, v: setattr(r, "pos", (w.x, w.top - dp(1))),
                size=lambda w, v: setattr(r, "size", (w.width, dp(1))))


def middle(widget):
    """Centre a fixed-height child vertically in a row."""
    widget.pos_hint = {"center_y": 0.5}
    return widget


def event_row(occ, colors, time_text, on_tap, sub=True, height=dp(42)):
    """A tappable agenda row: time, colour bar, title over a quiet line."""
    row = TapBox(size_hint_y=None, height=height, spacing=dp(10))
    row.add_widget(label(time_text, colors, size=13.5, color="muted", extra=True,
                         size_hint_x=None, width=dp(64)))
    row.add_widget(middle(color_bar(ev_color(occ, colors), height=height - dp(16))))
    col = BoxLayout(orientation="vertical", padding=(0, dp(4)))
    col.add_widget(label(occ["title"], colors, size=15, extra=True, shorten=True))
    subtext = cv.sub_text(occ) if sub else ""
    if subtext:
        col.add_widget(label(subtext, colors, size=12, color="muted", bold=True, shorten=True,
                             size_hint_y=None, height=dp(16)))
    row.add_widget(col)
    row.tap_callback = lambda o=occ: on_tap(o)
    return row


def all_day_chip(occ, colors, on_tap, start_day=None):
    text = occ["title"]
    span = cv.span_text(occ)
    extra = span[len("All day, "):] if span.startswith("All day, ") else ""
    chip = TapBox(size_hint=(None, None), height=dp(28), padding=(dp(12), 0), spacing=dp(7))
    paint(chip, ev_tint(occ, colors, 1.5), dp(14))
    chip.add_widget(hug(text, colors, size=13))
    if extra:
        chip.add_widget(hug(extra, colors, size=13, color="muted", extra=False))
    chip.bind(minimum_width=chip.setter("width"))
    chip.tap_callback = lambda o=occ: on_tap(o)
    return chip


def chip_row(chips):
    row = BoxLayout(size_hint_y=None, height=dp(34), spacing=dp(6), padding=(0, dp(3)))
    for c in chips:
        row.add_widget(c)
    row.add_widget(Widget())
    return row


def scroller(content):
    sv = ScrollView(do_scroll_x=False, bar_width=dp(3), scroll_type=["bars", "content"])
    content.size_hint_y = None
    content.bind(minimum_height=content.setter("height"))
    sv.add_widget(content)
    return sv


# ── Segmented control ───────────────────────────────────────────────────────

class SegOption(KitTap, Label):
    pass


def segmented(colors, labels, index, on_pick, height=dp(34), font=13.5):
    seg = BoxLayout(size_hint_y=None, height=height + dp(6), spacing=dp(2), padding=dp(3))
    paint(seg, with_alpha(colors["text"], 0.07), (height + dp(6)) / 2.0)
    options = []

    def show(i):
        for j, (opt, bg) in enumerate(options):
            bg.rgba = colors["text"] if j == i else CLEAR
            opt.color = colors["sheet"] if j == i else colors["muted"]

    for i, text in enumerate(labels):
        opt = SegOption(text=text, font_name="NunitoExtraBold", font_size=sp(font),
                        halign="center", valign="middle")
        opt.bind(size=lambda w, s: setattr(w, "text_size", s))
        with opt.canvas.before:
            bg = Color(*CLEAR)
            shape = RoundedRectangle(radius=[height / 2.0])
        opt.bind(pos=lambda w, v, r=shape: setattr(r, "pos", w.pos),
                 size=lambda w, v, r=shape: setattr(r, "size", w.size))
        opt.tap_callback = lambda i=i: (show(i), on_pick(i))
        options.append((opt, bg))
        seg.add_widget(opt)
    show(index)
    return seg, show


# ── Messages ────────────────────────────────────────────────────────────────

def message_page(colors, icon, title, text, button=None, on_button=None):
    page = FloatLayout()
    box = BoxLayout(orientation="vertical", size_hint=(None, None), width=dp(470), spacing=dp(10),
                    pos_hint={"center_x": 0.5, "center_y": 0.55})
    tile_row = BoxLayout(size_hint_y=None, height=dp(56))
    tile_row.add_widget(Widget())
    tile_row.add_widget(KitGlyphTile(size=(dp(56), dp(56)), size_hint=(None, None), glyph=glyph(icon),
                                     fill_color=with_alpha(hue("plan"), 0.17),
                                     glyph_color=hue("plan", colors, fg=True)))
    tile_row.add_widget(Widget())
    box.add_widget(tile_row)
    box.add_widget(label(title, colors, size=20, extra=True, halign="center", size_hint_y=None,
                         height=dp(30)))
    box.add_widget(wrap(text, colors, size=14, halign="center"))
    if button:
        row = BoxLayout(size_hint_y=None, height=dp(56), padding=(0, dp(8), 0, 0))
        row.add_widget(Widget())
        btn = KitButton(text=button, glyph=glyph("add"), size_hint_x=None, width=dp(220),
                        height=dp(48), fill_color=colors["accent"], label_color=colors["on_accent"])
        btn.tap_callback = on_button
        row.add_widget(btn)
        row.add_widget(Widget())
        box.add_widget(row)

    def fit(*_):
        box.height = sum(ch.height for ch in box.children) + dp(10) * (len(box.children) - 1)
    for ch in box.children:
        ch.bind(height=fit)
    fit()
    page.add_widget(box)
    return page


# ── Agenda ──────────────────────────────────────────────────────────────────

LATER_ROWS = 3


def agenda_page(colors, ag, now, on_event):
    c = colors
    page = BoxLayout(spacing=dp(12))
    left = BoxLayout(orientation="vertical", size_hint_x=None, width=dp(330), spacing=dp(12))

    nxt = ag["next"]
    kick, number, unit = cv.hero_text(nxt, now)
    if nxt is not None:
        hero = TapBox(orientation="vertical", size_hint_y=None, padding=(dp(18), dp(14)),
                      spacing=dp(2))
        paint(hero, ev_tint(nxt, c, 0.9), dp(18))
        hero.tap_callback = lambda o=nxt: on_event(o)
        head = BoxLayout(size_hint_y=None, height=dp(18), spacing=dp(6))
        head.add_widget(label(kick, c, size=11.5, color=ev_color(nxt, c, fg=True), extra=True))
        if nxt["calendars"]:
            head.add_widget(hug(cv.calendars_text(nxt), c, size=12.5, color="muted", extra=False))
            head.add_widget(middle(dot(ev_color(nxt, c))))
        hero.add_widget(head)
        big = BoxLayout(size_hint_y=None, height=dp(64), spacing=dp(8))
        big.add_widget(hug(number, c, size=52))
        if unit:
            u = hug(unit, c, size=19)
            u.size_hint_y, u.height, u.pos_hint = None, dp(28), {"y": 0.08}
            big.add_widget(u)
        big.add_widget(Widget())
        hero.add_widget(big)
        hero.add_widget(wrap(nxt["title"], c, size=22, color="text", max_lines=2, extra=True))
        hero.add_widget(line(cv.span_text(nxt) if nxt["start"].date() == now.date() or nxt["all_day"]
                             else cv.when_text(nxt, now).split("  -  ")[0], c, size=14.5,
                             color="text", height=dp(22)))
        if nxt["location"]:
            loc = BoxLayout(size_hint_y=None, height=dp(22), spacing=dp(6))
            loc.add_widget(Label(text=glyph("place"), font_name="MaterialIcons", font_size=sp(16),
                                 color=ev_color(nxt, c, fg=True), size_hint_x=None, width=dp(16)))
            loc.add_widget(label(nxt["location"].split("\n")[0], c, size=14, color="muted", bold=True,
                                 shorten=True))
            hero.add_widget(loc)
        hero.bind(minimum_height=hero.setter("height"))
    else:
        hero = card(c, size_hint_y=None, height=dp(150), padding=(dp(18), dp(14)))
        hero.add_widget(kicker(kick, c))
        hero.add_widget(wrap("Nothing on your calendars for the next {} days.".format(cv.AGENDA_DAYS),
                             c, size=17, color="text", extra=True))
        hero.add_widget(Widget())
    left.add_widget(hero)

    later = card(c, padding=(dp(16), dp(12)), spacing=0)
    more = len(ag["later"]) - LATER_ROWS
    later.add_widget(kicker("LATER TODAY", c, right=("{} more".format(len(ag["later"]))
                                                     if ag["later"] else None)))
    later.add_widget(Widget(size_hint_y=None, height=dp(4)))
    for o in ag["later"][:LATER_ROWS]:
        r = event_row(o, c, cv.clock(o["start"]), on_event, sub=False, height=dp(40))
        rule_above(r, c)
        later.add_widget(r)
    if not ag["later"]:
        later.add_widget(line("Nothing else today", c, size=14, height=dp(30)))
    if more > 0:
        later.add_widget(line("and {} more".format(more), c, size=13, height=dp(22)))
    later.add_widget(Widget())
    foot = cv.later_line(ag)
    if foot:
        later.add_widget(line(foot, c, size=12.5, height=dp(20)))
    left.add_widget(later)
    page.add_widget(left)

    right = card(c, padding=(dp(16), dp(12), dp(16), dp(4)), spacing=dp(4))
    right.add_widget(kicker("COMING UP", c, right="Next {} days".format(cv.AGENDA_DAYS)))
    days = BoxLayout(orientation="vertical", spacing=0)
    for day in ag["days"]:
        head = BoxLayout(size_hint_y=None, height=dp(30), spacing=dp(8), padding=(0, dp(8), 0, 0))
        head.add_widget(hug(day["name"], c, size=12.5))
        head.add_widget(hug(day["date_text"], c, size=12.5, color="muted", extra=False))
        head.add_widget(Widget())
        days.add_widget(head)
        if day["all_day"]:
            days.add_widget(chip_row([all_day_chip(o, c, on_event) for o in day["all_day"][:3]]))
        for o in day["rows"]:
            r = event_row(o, c, cv.clock(o["start"]), on_event)
            days.add_widget(r)
    if not ag["days"]:
        days.add_widget(line("Nothing else this week", c, size=14, height=dp(36)))
    right.add_widget(scroller(days))
    page.add_widget(right)
    return page


# ── Week ────────────────────────────────────────────────────────────────────

def week_page(colors, cols, bars, now, on_event):
    c = colors
    page = BoxLayout(orientation="vertical", spacing=dp(6), padding=dp(8))
    paint(page, c["card"], dp(18))

    heads = GridLayout(cols=7, spacing=dp(6), size_hint_y=None, height=dp(40))
    for col in cols:
        h = BoxLayout(spacing=dp(6), padding=(dp(6), 0))
        paint(h, c["text"] if col["today"] else with_alpha(c["text"], 0.05), dp(12))
        fg = c["sheet"] if col["today"] else (c["muted"] if col["past"] else c["text"])
        h.add_widget(Widget())
        h.add_widget(hug(col["dow"], c, size=11.5, color=with_alpha(fg, 0.8)))
        h.add_widget(hug(str(col["num"]), c, size=17, color=fg))
        h.add_widget(Widget())
        heads.add_widget(h)
    page.add_widget(heads)

    rows, hidden = cv.bar_rows(bars)
    if rows:
        lane_box = BoxLayout(orientation="vertical", spacing=dp(4), size_hint_y=None,
                             height=len(rows) * dp(24) + (len(rows) - 1) * dp(4))
        for lane in rows:
            lane_box.add_widget(_bar_lane(lane, c, on_event))
        page.add_widget(lane_box)

    grid = GridLayout(cols=7, spacing=dp(6))
    for i, col in enumerate(cols):
        box = BoxLayout(orientation="vertical", spacing=dp(4), padding=(dp(2), dp(3)))
        for j, o in enumerate(col["events"]):
            if col["now_at"] == j:
                box.add_widget(_now_line(c, now))
            box.add_widget(_week_card(o, c, now, on_event))
        if col["now_at"] is not None and col["now_at"] >= len(col["events"]):
            box.add_widget(_now_line(c, now))
        if hidden.get(i):
            box.add_widget(line("+{} all day".format(hidden[i]), c, size=11.5, height=dp(18)))
        holder = scroller(box)
        if col["today"]:
            paint(holder, with_alpha(c["text"], 0.035), dp(12))
        grid.add_widget(holder)
    page.add_widget(grid)
    return page


def _bar_lane(lane, colors, on_event):
    """One row of all-day bars, placed by column in a seven-column strip."""
    strip = FloatLayout(size_hint_y=None, height=dp(24))
    gap = dp(6)

    def place(*_):
        w = (strip.width - 6 * gap) / 7.0
        for bar, widget in pairs:
            widget.size = (w * bar["span"] + gap * (bar["span"] - 1), strip.height)
            widget.pos = (strip.x + bar["col"] * (w + gap), strip.y)

    pairs = []
    for bar in lane:
        o = bar["occ"]
        b = TapBox(size_hint=(None, None), padding=(dp(8), 0))
        paint(b, ev_tint(o, colors, 1.5), dp(8))
        b.add_widget(label(o["title"], colors, size=12, extra=True, shorten=True))
        b.tap_callback = lambda o=o: on_event(o)
        strip.add_widget(b)
        pairs.append((bar, b))
    strip.bind(pos=place, size=place)
    return strip


def _week_card(o, colors, now, on_event):
    c = colors
    box = TapBox(orientation="vertical", size_hint_y=None, padding=(dp(7), dp(5)), spacing=dp(1))
    paint(box, ev_tint(o, c), dp(10))
    top = BoxLayout(size_hint_y=None, height=dp(16), spacing=dp(5))
    top.add_widget(middle(dot(ev_color(o, c), dp(6))))
    top.add_widget(label(cv.clock(o["start"], meridiem=False), c, size=11.5, color="muted",
                         extra=True))
    box.add_widget(top)
    box.add_widget(wrap(o["title"], c, size=13, color="text", max_lines=2, extra=True))
    box.bind(minimum_height=box.setter("height"))
    box.opacity = 0.42 if cv.is_done(o, now) else 1
    box.tap_callback = lambda o=o: on_event(o)
    return box


def _now_line(colors, now):
    good = hue("plan", colors, fg=True)
    row = BoxLayout(size_hint_y=None, height=dp(12), spacing=dp(3))
    row.add_widget(middle(dot(good, dp(7))))
    bar = Widget(size_hint_y=None, height=dp(2))
    paint(bar, good, 0)
    row.add_widget(middle(bar))
    row.add_widget(hug(cv.clock(now, meridiem=False), colors, size=10.5, color=good))
    return row


# ── Month ───────────────────────────────────────────────────────────────────

def month_page(colors, cells, selected, today, day_lists, on_pick, on_event, on_week):
    c = colors
    page = BoxLayout(spacing=dp(12))
    grid_card = BoxLayout(orientation="vertical", size_hint_x=None, width=dp(486),
                          padding=(dp(10), dp(8), dp(10), dp(10)), spacing=dp(4))
    paint(grid_card, c["card"], dp(18))
    dows = GridLayout(cols=7, size_hint_y=None, height=dp(18), spacing=dp(4))
    for name in ("SUN", "MON", "TUE", "WED", "THU", "FRI", "SAT"):
        dows.add_widget(label(name, c, size=11, color="muted", extra=True, halign="center"))
    grid_card.add_widget(dows)
    grid = GridLayout(cols=7, spacing=dp(4))
    for cell in cells:
        grid.add_widget(_month_cell(cell, c, on_pick))
    grid_card.add_widget(grid)
    page.add_widget(grid_card)

    all_day, timed = day_lists
    side = card(c, padding=(dp(16), dp(14), dp(16), dp(12)), spacing=dp(2))
    side.add_widget(kicker(cv.day_kicker(selected, today), c))
    side.add_widget(line(cv.day_title(selected), c, size=21, color="text", height=dp(32), extra=True))
    body = BoxLayout(orientation="vertical", spacing=0)
    if all_day:
        for o in all_day[:3]:
            body.add_widget(chip_row([all_day_chip(o, c, on_event)]))
    for o in timed:
        body.add_widget(_day_row(o, c, on_event))
    if not all_day and not timed:
        body.add_widget(line("Nothing on this day", c, size=14, height=dp(36)))
    side.add_widget(Widget(size_hint_y=None, height=dp(6)))
    side.add_widget(scroller(body))
    btn = KitButton(text="See the week", glyph=glyph("view_week"), height=dp(44),
                    fill_color=with_alpha(c["text"], 0.10), label_color=c["text"])
    btn.tap_callback = on_week
    side.add_widget(Widget(size_hint_y=None, height=dp(6)))
    side.add_widget(btn)
    page.add_widget(side)
    return page


def _day_row(o, colors, on_event):
    """A Month side-panel row: colour bar, title, and the time with the place."""
    c = colors
    row = TapBox(size_hint_y=None, height=dp(52), spacing=dp(10))
    row.add_widget(middle(color_bar(ev_color(o, c), height=dp(34))))
    col = BoxLayout(orientation="vertical", padding=(0, dp(7)))
    col.add_widget(label(o["title"], c, size=15.5, extra=True, shorten=True))
    place = cv.sub_text(o, include_calendar=False)
    col.add_widget(label(cv.span_text(o) + ("  -  " + place if place else ""), c, size=12.5,
                         color="muted", bold=True, shorten=True, size_hint_y=None, height=dp(17)))
    row.add_widget(col)
    row.tap_callback = lambda o=o: on_event(o)
    return row


class MonthCell(KitTap, FloatLayout):
    pass


def _month_cell(cell, colors, on_pick):
    c = colors
    w = MonthCell()
    sel = cell["selected"]
    paint(w, with_alpha(c["text"], 0.12 if sel else 0.03), dp(12))
    if sel:
        from kivy.graphics import Line
        with w.canvas.before:
            Color(*c["text"])
            ring = Line(width=dp(1.2))
        w.bind(pos=lambda x, v: setattr(ring, "rounded_rectangle", (x.x + dp(1), x.y + dp(1), x.width - dp(2),
                                                                    x.height - dp(2), dp(11))),
               size=lambda x, v: setattr(ring, "rounded_rectangle", (x.x + dp(1), x.y + dp(1), x.width - dp(2),
                                                                     x.height - dp(2), dp(11))))
    num_fg = c["sheet"] if cell["today"] else (
        with_alpha(c["text"], 0.3) if not cell["in_month"] else (c["muted"] if cell["past"] else c["text"]))
    num = Label(text=str(cell["num"]), font_name="NunitoExtraBold", font_size=sp(14), color=num_fg,
                size_hint=(None, None), size=(dp(24), dp(24)), pos_hint={"x": 0.06, "top": 0.94})
    if cell["today"]:
        paint(num, hue("plan", c, fg=False) if c["dark"] else hue("plan", c, fg=True), dp(12))
    w.add_widget(num)
    if cell["colors"]:
        dots = BoxLayout(size_hint=(None, None), height=dp(8), spacing=dp(3),
                         pos_hint={"x": 0.1, "y": 0.18})
        for h in cell["colors"]:
            dots.add_widget(dot(ev_color(h, c), dp(8)))
        if cell["more"]:
            dots.add_widget(hug("+{}".format(cell["more"]), c, size=10.5, color="muted"))
        dots.bind(minimum_width=dots.setter("width"))
        w.add_widget(dots)
    if cell["multi"]:
        bar = Widget(size_hint=(1, None), height=dp(3), pos_hint={"x": 0, "y": 0})
        paint(bar, with_alpha(c["text"], 0.35), 0)
        w.add_widget(bar)
    w.tap_callback = lambda d=cell["date"]: on_pick(d)
    return w


# ── The event sheet ─────────────────────────────────────────────────────────

def _sheet_frame(sheet, colors):
    sheet.sheet_color = colors["sheet"]
    sheet.line_color = colors["line"]
    card_box = sheet.ids.card
    body = BoxLayout(orientation="vertical", padding=(dp(22), dp(16), dp(22), dp(16)),
                     spacing=dp(14), size_hint=(None, None))
    card_box.add_widget(body)

    def place(*_):
        body.pos, body.size = card_box.pos, card_box.size
    card_box.bind(pos=place, size=place)
    place()
    return body


def _close_button(colors, cb):
    b = KitCircleButton(glyph=glyph("close"), size_hint=(None, None), size=(dp(40), dp(40)),
                        fill_color=with_alpha(colors["text"], 0.10), label_color=colors["text"],
                        pos_hint={"center_y": 0.5})
    b.tap_callback = cb
    return b


class EventSheet(KitSheet):
    """One event. Callbacks assigned after construction: on_close(),
    on_remind(minutes or None), on_timer(), on_day()."""

    def __init__(self, colors, occ, now, leads, overrides, **kw):
        super().__init__(**kw)
        self.colors = c = colors
        self.occ = occ
        self.on_close = self.on_remind = self.on_timer = self.on_day = None
        body = _sheet_frame(self, c)

        head = BoxLayout(size_hint_y=None, height=dp(48), spacing=dp(12))
        head.add_widget(middle(KitGlyphTile(size=(dp(44), dp(44)), size_hint=(None, None),
                                            glyph=glyph("event"), fill_color=ev_tint(occ, c, 1.2),
                                            glyph_color=ev_color(occ, c, fg=True))))
        titles = BoxLayout(orientation="vertical")
        titles.add_widget(label(occ["title"], c, size=20, extra=True, shorten=True))
        self.when = label(cv.when_text(occ, now), c, size=14, color="muted", bold=True, shorten=True)
        titles.add_widget(self.when)
        head.add_widget(titles)
        head.add_widget(_close_button(c, lambda: self.on_close and self.on_close()))
        body.add_widget(head)

        mid = BoxLayout(spacing=dp(12))
        info = card(c, padding=(dp(14), dp(4)), spacing=0, rgba=with_alpha(c["text"], 0.06),
                    radius=dp(14))
        if occ["location"]:
            parts = [p.strip() for p in occ["location"].replace("\n", ",").split(",") if p.strip()]
            info.add_widget(self._info_row("place", parts[0], ", ".join(parts[1:3])))
        info.add_widget(self._cal_row(occ))
        if occ["notes"]:
            notes = BoxLayout(spacing=dp(12), padding=(0, dp(10), 0, dp(6)), size_hint_y=None)
            notes.add_widget(Label(text=glyph("notes"), font_name="MaterialIcons", font_size=sp(18),
                                   color=c["muted"], size_hint=(None, None), size=(dp(18), dp(20)),
                                   pos_hint={"top": 1}))
            text = wrap(" ".join(occ["notes"].split())[:400], c, size=13.5, color="muted", max_lines=4)
            notes.add_widget(text)
            text.bind(height=lambda w, h, n=notes: setattr(n, "height", h + dp(16)))
            rule_above(notes, c)
            info.add_widget(notes)
        info.add_widget(Widget())
        mid.add_widget(info)

        remind = card(c, size_hint_x=None, width=dp(350), padding=(dp(14), dp(12)), spacing=dp(6),
                      rgba=with_alpha(c["text"], 0.06), radius=dp(14))
        remind.add_widget(kicker("REMIND ME", c))
        if occ["all_day"]:
            remind.add_widget(wrap("All-day events have no reminder.", c, size=13.5))
        else:
            seg, _show = segmented(c, list(cv.REMIND_LABELS), cv.remind_index(occ, overrides),
                                   self._pick, height=dp(36), font=13)
            remind.add_widget(seg)
            remind.add_widget(wrap(cv.usual_text(leads), c, size=12.5))
        remind.add_widget(Widget())
        nxt = BoxLayout(size_hint_y=None, height=dp(38), padding=(dp(12), 0), spacing=dp(10))
        paint(nxt, with_alpha(hue("plan"), 0.12), dp(12))
        nxt.add_widget(Label(text=glyph("notifications"), font_name="MaterialIcons", font_size=sp(18),
                             color=hue("plan", c, fg=True), size_hint_x=None, width=dp(18)))
        self.next_line = label(cv.reminder_line(occ, now, leads, overrides), c, size=13, color="muted",
                               bold=True, shorten=True)
        nxt.add_widget(self.next_line)
        remind.add_widget(nxt)
        mid.add_widget(remind)
        body.add_widget(mid)

        buttons = BoxLayout(size_hint_y=None, height=dp(48), spacing=dp(10))
        starts_in = (occ["start"] - now).total_seconds()
        if not occ["all_day"] and 60 < starts_in < 24 * 3600:
            t = KitButton(text="Start a timer to " + cv.clock(occ["start"], meridiem=False),
                          glyph=glyph("timer"), height=dp(48), fill_color=c["accent"],
                          label_color=c["on_accent"])
            t.tap_callback = lambda: self.on_timer and self.on_timer()
            buttons.add_widget(t)
        else:
            buttons.add_widget(Widget())
        day = KitButton(text="See the day", glyph=glyph("calendar_month"), height=dp(48),
                        size_hint_x=None, width=dp(190), fill_color=with_alpha(c["text"], 0.10),
                        label_color=c["text"])
        day.tap_callback = lambda: self.on_day and self.on_day()
        buttons.add_widget(day)
        body.add_widget(buttons)

    def _pick(self, i):
        if self.on_remind:
            self.on_remind(cv.REMIND_CHOICES[i])

    def _info_row(self, icon, title, sub):
        c = self.colors
        row = BoxLayout(size_hint_y=None, height=dp(48), spacing=dp(12))
        row.add_widget(Label(text=glyph(icon), font_name="MaterialIcons", font_size=sp(18),
                             color=c["muted"], size_hint_x=None, width=dp(18)))
        col = BoxLayout(orientation="vertical", padding=(0, dp(5)))
        col.add_widget(label(title, c, size=14.5, extra=True, shorten=True))
        if sub:
            col.add_widget(label(sub, c, size=12, color="muted", bold=True, shorten=True))
        row.add_widget(col)
        return row

    def _cal_row(self, occ):
        c = self.colors
        row = BoxLayout(size_hint_y=None, height=dp(46), spacing=dp(8))
        dots = BoxLayout(size_hint_x=None, width=dp(18), spacing=dp(2))
        dots.add_widget(Widget())
        for h in occ["colors"][:2]:
            dots.add_widget(middle(dot(ev_color(h, c), dp(9))))
        dots.add_widget(Widget())
        row.add_widget(dots)
        row.add_widget(Widget(size_hint_x=None, width=dp(4)))
        row.add_widget(hug(cv.calendars_text(occ) or "Calendar", c, size=14.5))
        row.add_widget(hug("calendar" if len(occ["calendars"]) < 2 else "calendars", c, size=12.5,
                           color="muted", extra=False))
        row.add_widget(Widget())
        rule_above(row, c)
        return row

    def refresh(self, now, leads, overrides):
        self.when.text = cv.when_text(self.occ, now)
        self.next_line.text = cv.reminder_line(self.occ, now, leads, overrides)


# ── The Calendars sheet ─────────────────────────────────────────────────────

SWATCHES = ["7FB5F0", "F0A57F", "E9A5C9", "A8E0B4", "C9B6F2", "F2D27F"]


class CalendarsSheet(KitSheet):
    """The calendar list, with on/off, colour and remove, and the QR code to add
    one from a phone. Callbacks assigned after construction: on_close(),
    on_toggle(cid, on), on_color(cid, hex), on_remove(cid), on_refresh(),
    on_type(name, url) for the typed fallback."""

    def __init__(self, colors, **kw):
        super().__init__(**kw)
        self.colors = c = colors
        self.on_close = self.on_toggle = self.on_color = self.on_remove = None
        self.on_refresh = self.on_type = None
        self._editing = None
        body = _sheet_frame(self, c)
        head = BoxLayout(size_hint_y=None, height=dp(48), spacing=dp(12))
        titles = BoxLayout(orientation="vertical")
        titles.add_widget(label("Your calendars", c, size=20, extra=True))
        self.sub = label("", c, size=13.5, color="muted", bold=True, shorten=True)
        titles.add_widget(self.sub)
        head.add_widget(titles)
        refresh = KitButton(text="Refresh", glyph=glyph("refresh"), height=dp(40), size_hint_x=None,
                            width=dp(124), fill_color=with_alpha(c["text"], 0.10), label_color=c["text"],
                            pos_hint={"center_y": 0.5})
        refresh.size_hint_y = None
        refresh.tap_callback = lambda: self.on_refresh and self.on_refresh()
        head.add_widget(refresh)
        head.add_widget(_close_button(c, lambda: self.on_close and self.on_close()))
        body.add_widget(head)

        mid = BoxLayout(spacing=dp(12))
        listing = card(c, padding=(dp(14), dp(2), dp(14), dp(8)), spacing=0,
                       rgba=with_alpha(c["text"], 0.06), radius=dp(14))
        self.rows = BoxLayout(orientation="vertical", spacing=0)
        listing.add_widget(scroller(self.rows))
        listing.add_widget(line("Tap a calendar to change its colour or remove it.", c, size=12.5,
                                height=dp(26)))
        mid.add_widget(listing)
        self.side = card(c, size_hint_x=None, width=dp(300), padding=(dp(14), dp(12)), spacing=dp(4),
                         rgba=with_alpha(c["text"], 0.06), radius=dp(14))
        mid.add_widget(self.side)
        body.add_widget(mid)
        self._qr_source = None
        self._cals = []

    # The list

    def set_calendars(self, cals, counts, updated):
        """cals: [{id, name, color, enabled}]; counts: {name: events this week}."""
        c = self.colors
        self._cals = cals
        self.sub.text = "{} calendar{}{}".format(len(cals), "" if len(cals) == 1 else "s",
                                                 "  -  " + updated if updated else "")
        self.rows.clear_widgets()
        from components.Switch.switch import PiHomeSwitch
        for cal in cals:
            on = bool(cal.get("enabled", True))
            row = TapBox(size_hint_y=None, height=dp(56), spacing=dp(12))
            row.opacity = 1 if on else 0.55
            tile = FloatLayout(size_hint=(None, None), size=(dp(30), dp(30)), pos_hint={"center_y": 0.5})
            paint(tile, ev_tint(cv._hex(cal.get("color")), c, 1.2), dp(9))
            swatch = dot(ev_color(cv._hex(cal.get("color")), c), dp(12))
            swatch.pos_hint = {"center_x": 0.5, "center_y": 0.5}
            tile.add_widget(swatch)
            row.add_widget(tile)
            col = BoxLayout(orientation="vertical", padding=(0, dp(9)))
            col.add_widget(label(cal.get("name") or "Calendar", c, size=15.5, extra=True, shorten=True))
            n = counts.get(cal.get("name"), 0)
            sub = ("{} event{} this week".format(n, "" if n == 1 else "s")) if on else "Off"
            col.add_widget(label(sub, c, size=12.5, color="muted", bold=True, shorten=True))
            row.add_widget(col)
            sw = PiHomeSwitch(size=(dp(46), dp(26)))
            sw.pos_hint = {"center_y": 0.5}
            sw.set_state(on, animate=False)
            sw.on_change = lambda v, cid=cal.get("id"): self.on_toggle and self.on_toggle(cid, v)
            row.add_widget(sw)
            row.tap_callback = lambda cal=cal: self.edit(cal)
            rule_above(row, c)
            self.rows.add_widget(row)
        if not cals:
            self.rows.add_widget(line("No calendars yet. Scan the code to add one.", c, size=14,
                                      height=dp(40)))
        if self._editing is not None:
            fresh = next((x for x in cals if x.get("id") == self._editing.get("id")), None)
            if fresh is None:
                self.show_qr(self._qr_source)
            else:
                self.edit(fresh)

    # The side card

    def show_qr(self, source):
        c = self.colors
        self._editing = None
        self._qr_source = source
        side = self.side
        side.clear_widgets()
        side.add_widget(kicker("ADD A CALENDAR", c))
        holder = BoxLayout(size_hint_y=None, height=dp(150))
        holder.add_widget(Widget())
        qr = BoxLayout(size_hint=(None, None), size=(dp(146), dp(146)), padding=dp(8))
        paint(qr, [0.96, 0.94, 0.91, 1], dp(12))
        if source:
            qr.add_widget(Image(source=source, nocache=True, allow_stretch=True, keep_ratio=True,
                                mipmap=False))
        else:
            qr.add_widget(Label(text="No network", font_name="NunitoExtraBold", font_size=sp(13),
                                color=[0.12, 0.1, 0.09, 1]))
        holder.add_widget(qr)
        holder.add_widget(Widget())
        side.add_widget(holder)
        side.add_widget(line("Scan with your phone", c, size=14, color="text", height=dp(22), extra=True,
                             halign="center"))
        side.add_widget(wrap("and paste the calendar's secret iCal address. No typing on the screen.",
                             c, size=12.5, halign="center"))
        side.add_widget(Widget())
        typed = TapBox(size_hint_y=None, height=dp(30))
        typed.add_widget(label("Type it here instead", c, size=13, extra=True, halign="center"))
        typed.tap_callback = self.show_typing
        side.add_widget(typed)

    def edit(self, cal):
        c = self.colors
        self._editing = cal
        side = self.side
        side.clear_widgets()
        side.add_widget(kicker("EDIT", c))
        side.add_widget(line(cal.get("name") or "Calendar", c, size=18, color="text", height=dp(30),
                             extra=True))
        side.add_widget(line("Colour", c, size=12.5, height=dp(22)))
        grid = GridLayout(cols=6, spacing=dp(8), size_hint_y=None, height=dp(36))
        current = cv._hex(cal.get("color"))
        for h in SWATCHES:
            s = TapBox(size_hint=(None, None), size=(dp(36), dp(36)))
            paint(s, hex_rgba(h), dp(18))
            if h == current:
                s.add_widget(Label(text=glyph("check"), font_name="MaterialIcons", font_size=sp(20),
                                   color=[0.12, 0.1, 0.09, 1]))
            s.tap_callback = lambda h=h: self.on_color and self.on_color(cal.get("id"), h)
            grid.add_widget(s)
        side.add_widget(grid)
        side.add_widget(Widget())
        rm = KitButton(text="Remove", glyph=glyph("delete"), height=dp(44),
                       fill_color=with_alpha(c["danger"], 0.18), label_color=c["text"])
        rm.tap_callback = lambda: self.on_remove and self.on_remove(cal.get("id"))
        side.add_widget(rm)
        done = KitButton(text="Done", height=dp(44), fill_color=with_alpha(c["text"], 0.10),
                         label_color=c["text"])
        done.tap_callback = lambda: self.show_qr(self._qr_source)
        side.add_widget(done)

    def show_typing(self):
        from components.Keyboard.keyboard import PiTextInput
        c = self.colors
        self._editing = None
        side = self.side
        side.clear_widgets()
        side.add_widget(kicker("ADD A CALENDAR", c))
        fields = []
        for hint, secure in (("Name, like Family", False), ("Secret iCal address", True)):
            ti = PiTextInput(hint_text=hint, multiline=False, secure=secure, size_hint_y=None,
                             height=dp(40), kb_label="Address" if secure else "Name")
            ti.background_normal = ""
            ti.background_active = ""
            ti.background_color = with_alpha(c["text"], 0.10)
            ti.padding = [dp(10), dp(10), dp(10), dp(10)]
            side.add_widget(ti)
            fields.append(ti)
        side.add_widget(Widget())
        add = KitButton(text="Add", glyph=glyph("add"), height=dp(44), fill_color=c["accent"],
                        label_color=c["on_accent"])
        add.tap_callback = lambda: self.on_type and self.on_type(fields[0].text, fields[1].text)
        side.add_widget(add)
        back = TapBox(size_hint_y=None, height=dp(30))
        back.add_widget(label("Scan a code instead", c, size=13, extra=True, halign="center"))
        back.tap_callback = lambda: self.show_qr(self._qr_source)
        side.add_widget(back)
