"""Widgets for the Automations screen: the overview card, the detail sheet,
the create sheet and a long-list picker. What they show is worked out in
automodel.py; the "Then" step is the shared ActionPicker."""

from kivy.clock import Clock
from kivy.metrics import dp, sp
from kivy.properties import BooleanProperty, ColorProperty, StringProperty
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.floatlayout import FloatLayout
from kivy.uix.gridlayout import GridLayout
from kivy.uix.label import Label
from kivy.uix.recycleboxlayout import RecycleBoxLayout
from kivy.uix.recycleview import RecycleView
from kivy.uix.scrollview import ScrollView
from kivy.uix.widget import Widget

from components.ActionPicker.actionpicker import ActionPicker
from components.Sheet.sheetkit import (
    CLEAR, KitButton, KitChoiceTile, KitCircleButton, KitGlyphTile, KitKindRow,
    KitSheet, KitTap, KitTokenPill, glyph, hue, kicker, label, paint, with_alpha,
)
from screens.Automations import automodel as am

_CLOSE = ""


class AutoCard(KitTap, Widget):
    when_text = StringProperty("")
    then_text = StringProperty("")
    meta = StringProperty("")
    glyph = StringProperty("")
    enabled = BooleanProperty(True)
    card_color = ColorProperty([1, 1, 1, 0.06])
    tile_color = ColorProperty([1, 1, 1, 0.1])
    hue_color = ColorProperty([1, 1, 1, 1])
    text_color = ColorProperty([1, 1, 1, 1])
    muted_color = ColorProperty([0.6, 0.6, 0.6, 1])
    meta_color = ColorProperty([0.6, 0.6, 0.6, 1])
    accent_color = ColorProperty([1, 1, 1, 1])

    def add_switch(self, switch):
        """The on/off switch at the bottom right, kept in place as the card moves."""
        self._switch = switch
        self.add_widget(switch)
        self._place_switch()

    def _place_switch(self, *_):
        switch = getattr(self, "_switch", None)
        if switch is not None:
            # x + width, not self.right: inside on_size the right alias is still stale.
            switch.pos = (self.x + self.width - dp(12) - switch.width, self.y + dp(10))

    def on_size(self, *_):
        self._place_switch()

    def on_pos(self, *_):
        self._place_switch()


class AutoPickRow(KitTap, Widget):
    text = StringProperty("")
    sub = StringProperty("")
    selected = BooleanProperty(False)
    card_color = ColorProperty([1, 1, 1, 0.05])
    sel_fill = ColorProperty([1, 1, 1, 0.1])
    accent_color = ColorProperty([1, 1, 1, 1])
    text_color = ColorProperty([1, 1, 1, 1])
    muted_color = ColorProperty([0.6, 0.6, 0.6, 1])


# ── Shared sheet frame ──────────────────────────────────────────────────────

def frame(sheet, header, body, footer=None):
    """Stack header / body / footer in the sheet's card, with hairlines between."""
    card = sheet.ids.card
    c = sheet.colors
    parts = [w for w in (header, body, footer) if w is not None]
    for w in parts:
        w.size_hint = (None, None)
        card.add_widget(w)

    def place(*_):
        for w in parts:
            w.width = card.width
        header.pos = (card.x, card.top - header.height)
        bottom = card.y
        if footer is not None:
            footer.pos = (card.x, card.y)
            bottom = footer.top
        body.height = header.y - bottom
        body.pos = (card.x, bottom)
    card.bind(pos=place, size=place)
    header.bind(height=place)
    place()

    from kivy.graphics import Color, Line
    with card.canvas.after:
        Color(*c["line"])
        top_line = Line(points=[], width=1)
        bottom_line = Line(points=[], width=1)

    def lines(*_):
        top_line.points = [card.x, header.y, card.x + card.width, header.y]
        if footer is not None:
            bottom_line.points = [card.x, footer.top, card.x + card.width, footer.top]
    header.bind(pos=lines)
    if footer is not None:
        footer.bind(pos=lines, size=lines)
    lines()


def cap(text):
    """First letter up, the rest untouched ('whole Home' keeps its 'Home')."""
    return text[:1].upper() + text[1:]


def hug(text, colors, size=17, color="text", extra=True):
    lbl = Label(text=text, font_name="NunitoExtraBold" if extra else "Nunito",
                bold=not extra, font_size=sp(size),
                color=colors[color] if isinstance(color, str) else color,
                size_hint_x=None)
    lbl.bind(texture_size=lambda w, t: setattr(w, "width", t[0]))
    return lbl


def close_button(colors, callback):
    btn = KitCircleButton(glyph=_CLOSE, fill_color=with_alpha(colors["text"], 0.08),
                          label_color=colors["text"], pos_hint={"center_y": 0.5})
    btn.tap_callback = callback
    return btn


def sentence_block(colors, word, text, tap=None, icon=None, hue_name="devices"):
    """A WHEN / THEN card: small heading, the sentence big, 'Change' at the right."""
    c = colors
    block = KitTapBox(orientation="horizontal", size_hint_y=None, height=dp(86),
                      padding=(dp(16), dp(10), dp(16), dp(10)), spacing=dp(14))
    paint(block, c["card"], dp(16))
    if icon:
        tile = KitGlyphTile(size=(dp(40), dp(40)), glyph=glyph(icon),
                            fill_color=with_alpha(hue(hue_name), 0.17),
                            glyph_color=hue(hue_name, c, fg=True),
                            pos_hint={"center_y": 0.5})
        block.add_widget(tile)
    col = BoxLayout(orientation="vertical", spacing=dp(2))
    col.add_widget(kicker(word, c))
    big = label(text, c, size=19, extra=True, valign="top", shorten=False,
                max_lines=2)
    col.add_widget(big)
    block.add_widget(col)
    block.big = big
    if tap is not None:
        change = hug("Change", c, size=13, color="accent")
        change.pos_hint = {"center_y": 0.5}
        block.add_widget(change)
        block.tap_callback = tap
    return block


class KitTapBox(KitTap, BoxLayout):
    pass


def segmented(colors, labels, index, on_pick):
    """A pill of options; returns (widget, set_index)."""
    c = colors
    seg = BoxLayout(size_hint=(None, None), height=dp(44), spacing=dp(2), padding=dp(3))
    seg.bind(minimum_width=seg.setter("width"))
    paint(seg, with_alpha(c["text"], 0.07), dp(22))
    buttons = []

    def show(i):
        for j, btn in enumerate(buttons):
            btn.fill_color = with_alpha(c["text"], 0.16) if j == i else CLEAR
            btn.label_color = c["text"] if j == i else c["muted"]

    for i, text in enumerate(labels):
        btn = KitButton(text=text, height=dp(38), font_size=sp(13.5))
        btn.tap_callback = lambda i=i: (show(i), on_pick(i))
        buttons.append(btn)
        seg.add_widget(btn)
    show(index)
    return seg, show


# ── Detail sheet ────────────────────────────────────────────────────────────

class DetailSheet(KitSheet):
    """One automation: its sentence, on/off, when it last ran, wait, Run now, Delete.

    ``info`` is the overview card dict plus ``source`` (automodel.source_info)
    and ``create_event``. Callbacks are assigned after construction:
    on_toggle(bool), on_wait(seconds), on_run(), on_delete(), on_change(step),
    on_close().
    """

    def __init__(self, colors, info, rule, can_wait, make_switch, **kw):
        super().__init__(**kw)
        self.colors = colors
        self.sheet_color = colors["sheet"]
        self.line_color = colors["line"]
        self.on_toggle = self.on_wait = self.on_run = self.on_delete = None
        self.on_change = self.on_close = None
        self._build(info, rule, can_wait, make_switch)

    def _build(self, info, rule, can_wait, make_switch):
        c = self.colors
        source = info["source"]
        header = BoxLayout(orientation="horizontal", height=dp(64), spacing=dp(10),
                           padding=(dp(20), 0, dp(12), 0))
        header.add_widget(KitGlyphTile(size=(dp(30), dp(30)), glyph=glyph(source["icon"]),
                                       fill_color=with_alpha(hue(source["category"]), 0.17),
                                       glyph_color=hue(source["category"], c, fg=True),
                                       pos_hint={"center_y": 0.5}))
        header.add_widget(label(source["label"].upper(), c, size=13, color="muted",
                                extra=True, shorten=True))
        if source["can_toggle"]:
            header.add_widget(hug("On" if rule.get("enabled", True) else "Off", c,
                                  size=14, extra=False))
            switch = make_switch(bool(rule.get("enabled", True)),
                                 lambda v: self.on_toggle and self.on_toggle(v))
            switch.pos_hint = {"center_y": 0.5}
            header.add_widget(switch)
            header.add_widget(Widget(size_hint_x=None, width=dp(4)))
        header.add_widget(close_button(c, lambda: self.on_close and self.on_close()))

        body = BoxLayout(orientation="horizontal", padding=(dp(20), dp(16), dp(20), dp(16)),
                         spacing=dp(18))
        left = BoxLayout(orientation="vertical", spacing=dp(10))
        left.add_widget(sentence_block(c, "WHEN", cap(info["when"]),
                                       tap=lambda: self.on_change and self.on_change(1)))
        left.add_widget(sentence_block(c, "THEN", info["then"],
                                       tap=lambda: self.on_change and self.on_change(2)))
        if can_wait:
            left.add_widget(Widget(size_hint_y=None, height=dp(4)))
            left.add_widget(kicker("WAIT BETWEEN RUNS", c))
            seg, _show = segmented(c, [w[1] for w in am.WAITS],
                                   am.wait_index(rule.get("cooldown")),
                                   lambda i: self.on_wait and self.on_wait(am.WAITS[i][0]))
            left.add_widget(seg)
        left.add_widget(Widget())

        right = BoxLayout(orientation="vertical", size_hint_x=None, width=dp(250),
                          spacing=dp(10))
        facts = BoxLayout(orientation="vertical", size_hint_y=None,
                          padding=(dp(14), dp(4)))
        paint(facts, c["card"], dp(16))
        rows = [("Last ran", am.ago(rule.get("last_fired")) or "Never", c["good"]
                 if rule.get("last_fired") else c["muted"]),
                ("Comes from", source["label"], c["text"]),
                ("Made by", source["create_event"] or "-", c["muted"])]
        for i, (k, v, col) in enumerate(rows):
            row = BoxLayout(orientation="horizontal", size_hint_y=None, height=dp(40))
            row.add_widget(label(k, c, size=13, color="muted", bold=True,
                                 size_hint_x=None, width=dp(84)))
            row.add_widget(label(v, c, size=12.5 if i == 2 else 13.5, color=col,
                                 extra=i < 2, bold=i == 2, halign="right", shorten=True))
            facts.add_widget(row)
            if i < len(rows) - 1:
                line = Widget(size_hint_y=None, height=1)
                paint(line, c["line"])
                facts.add_widget(line)
        facts.height = dp(8) + dp(40) * len(rows) + (len(rows) - 1)
        right.add_widget(facts)
        run = wide_button(c, "Run now", "\ue037", c["accent"], c["on_accent"])
        run.tap_callback = lambda: self.on_run and self.on_run()
        right.add_widget(run)
        right.add_widget(Widget())
        delete = wide_button(c, "Delete", "\ue872", with_alpha(c["danger"], 0.14),
                             c["danger"], height=dp(46))
        delete.tap_callback = lambda: self.on_delete and self.on_delete()
        right.add_widget(delete)

        body.add_widget(left)
        body.add_widget(right)
        frame(self, header, body)


def wide_button(colors, text, icon, fill, fg, height=dp(48)):
    """A full-width pill with its icon and words centred."""
    btn = KitTapBox(orientation="horizontal", size_hint_y=None, height=height,
                    spacing=dp(8))
    shape = paint(btn, fill, height / 2.0)
    btn.fill_shape = shape
    btn.add_widget(Widget())
    if icon:
        mark = Label(text=icon, font_name="MaterialIcons", font_size=sp(19), color=fg,
                     size_hint_x=None, width=dp(22))
        btn.add_widget(mark)
    btn.add_widget(hug(text, colors, size=15, color=fg))
    btn.add_widget(Widget())
    return btn


# ── Long list picker ────────────────────────────────────────────────────────

class LongPicker(KitSheet):
    """Every choice of a field with too many for tiles (e.g. HA entities)."""

    def __init__(self, colors, title, options, current, on_pick, on_close, **kw):
        super().__init__(**kw)
        self.colors = c = colors
        self.sheet_color = c["sheet"]
        self.line_color = c["line"]
        header = BoxLayout(orientation="horizontal", height=dp(64), spacing=dp(10),
                           padding=(dp(20), 0, dp(12), 0))
        header.add_widget(label(title, c, size=17, extra=True))
        header.add_widget(close_button(c, on_close))
        rv = RecycleView(do_scroll_x=False, bar_width=dp(3),
                         bar_color=with_alpha(c["accent"], 0.6),
                         scroll_type=["bars", "content"])
        lay = RecycleBoxLayout(orientation="vertical", default_size=(None, dp(52)),
                               default_size_hint=(1, None), size_hint_y=None,
                               padding=(dp(16), dp(8)))
        lay.bind(minimum_height=lay.setter("height"))
        rv.add_widget(lay)
        rv.viewclass = "AutoPickRow"
        rv.data = [{
            "text": text, "sub": value if value.lower() != text.lower() else "",
            "selected": value == str(current), "card_color": c["card"],
            "sel_fill": with_alpha(c["accent"], 0.14), "accent_color": c["accent"],
            "text_color": c["text"], "muted_color": c["muted"],
            "tap_callback": (lambda v=value: on_pick(v)),
        } for value, text in options]
        index = next((i for i, (v, _t) in enumerate(options) if v == str(current)), 0)
        if index and len(options) > 1:
            Clock.schedule_once(lambda dt: setattr(
                rv, "scroll_y", max(0.0, 1.0 - index / float(len(options) - 1))), 0.05)
        frame(self, header, rv)


# ── Create / edit sheet ─────────────────────────────────────────────────────

STEP_WHEN, STEP_THEN, STEP_CHECK = 1, 2, 3


class CreateSheet(KitSheet):
    """New automation (or a change to one) in three steps: When, Then, Check.

    The When step is drawn from the source's create-event definition, so this
    sheet knows nothing about any particular screen. The screen supplies:

    ``sources``     -- automodel.source_info dicts to choose from
    ``load``        -- load(source_key, done): calls done(definition) on the main
                       thread (definitions may touch the network, so off-thread)
    ``describe``    -- describe(source_key, values) -> trigger sentence
    ``catalogue``   -- catalogue(kind, source_key, values) -> action choices
    ``ask``         -- ask(field, current, set_value): opens a keypad, keyboard
                       or long list and calls set_value(value)

    and assigns on_save(source_key, payload), on_test(event), on_close().
    """

    def __init__(self, colors, sources, load, describe, catalogue, ask,
                 rule=None, source_key=None, step=STEP_WHEN, **kw):
        super().__init__(**kw)
        self.colors = colors
        self.sheet_color = colors["sheet"]
        self.line_color = colors["line"]
        self.on_save = self.on_test = self.on_close = None
        self._sources = sources
        self._load = load
        self._describe = describe
        self._catalogue = catalogue
        self._ask = ask
        self._rule = rule
        self._editing = rule is not None
        self.source_key = source_key or (sources[0]["key"] if sources else None)
        self._definition = None
        self._fields = []
        self._values = {}
        self._event = (rule or {}).get("event")
        self._wait = (rule or {}).get("cooldown") or 0
        self._picker = None
        self._source_rows = []
        self.step = step
        self._build()
        self._pick_source(self.source_key, keep_values=True)

    # Frame

    def _build(self):
        c = self.colors
        header = BoxLayout(orientation="horizontal", height=dp(64), spacing=dp(12),
                           padding=(dp(20), 0, dp(12), 0))
        header.add_widget(hug("Change automation" if self._editing else "New automation", c))
        header.add_widget(Widget())
        self._step_marks = []
        for n, text in ((1, "When"), (2, "Then"), (3, "Check")):
            box = BoxLayout(orientation="horizontal", size_hint_x=None, spacing=dp(7))
            box.bind(minimum_width=box.setter("width"))
            dot = KitTokenPill(text=str(n), font_size=sp(12), pos_hint={"center_y": 0.5})
            word = hug(text, c, size=13.5)
            box.add_widget(dot)
            box.add_widget(word)
            self._step_marks.append((dot, word))
            header.add_widget(box)
        header.add_widget(Widget(size_hint_x=None, width=dp(4)))
        header.add_widget(close_button(c, self._close))

        self._body = BoxLayout()

        footer = BoxLayout(orientation="horizontal", height=dp(66), spacing=dp(10),
                           padding=(dp(20), 0, dp(12), 0))
        self._hint = label("", c, size=13, color="muted", bold=True, shorten=True,
                           shorten_from="right")
        footer.add_widget(self._hint)
        fill = with_alpha(c["text"], 0.08)
        self._back_btn = KitButton(text="Back", fill_color=fill, label_color=c["text"],
                                   pos_hint={"center_y": 0.5})
        self._back_btn.tap_callback = self._back
        self._test_btn = KitButton(text="Test", fill_color=fill, label_color=c["text"],
                                   pos_hint={"center_y": 0.5})
        self._test_btn.tap_callback = self._test
        self._next_btn = KitButton(text="Next", fill_color=c["accent"],
                                   label_color=c["on_accent"], pos_hint={"center_y": 0.5})
        self._next_btn.tap_callback = self._next
        for btn in (self._back_btn, self._test_btn, self._next_btn):
            footer.add_widget(btn)
        frame(self, header, self._body, footer)

    def _show_step(self):
        c = self.colors
        for n, (dot, word) in enumerate(self._step_marks, start=1):
            on = n == self.step
            done = n < self.step
            dot.fill_color = c["accent"] if on else with_alpha(c["text"], 0.10)
            dot.color = c["on_accent"] if on else (c["text"] if done else c["muted"])
            word.color = c["text"] if (on or done) else c["muted"]
        self._body.clear_widgets()
        self._picker = None
        self._field_box = None
        if self.step == STEP_WHEN:
            self._body.add_widget(self._when_view())
        elif self.step == STEP_THEN:
            self._body.add_widget(self._then_view())
        else:
            self._body.add_widget(self._check_view())
        self._back_btn.opacity = 0 if self.step == STEP_WHEN else 1
        self._back_btn.disabled = self.step == STEP_WHEN
        self._test_btn.opacity = 1 if self.step == STEP_CHECK else 0
        self._test_btn.disabled = self.step != STEP_CHECK
        self._next_btn.text = "Save" if self.step == STEP_CHECK else "Next"
        self._refresh_footer()

    # Step 1: When

    def _pick_source(self, key, keep_values=False):
        self.source_key = key
        self._definition = None
        self._fields = []
        if self.step == STEP_WHEN and getattr(self, "_field_box", None) is not None \
                and self._field_box.parent is not None:
            for k, r in self._source_rows:
                r.selected = k == key
            self._render_fields()
            self._refresh_footer()
        else:
            self._show_step()

        def loaded(definition, k=key):
            if k != self.source_key or self.parent is None:
                return
            self._definition = definition or {}
            self._fields = am.with_window(am.form_fields(self._definition), self._source())
            self._values = am.initial_values(self._fields, self._rule if keep_values else None)
            if self.step == STEP_WHEN:
                self._render_fields()
            self._refresh_footer()
        self._load(key, loaded)

    def _source(self):
        return next((s for s in self._sources if s["key"] == self.source_key), None)

    def _scroller(self):
        return ScrollView(do_scroll_x=False, bar_width=dp(3),
                          bar_color=with_alpha(self.colors["accent"], 0.6),
                          scroll_type=["bars", "content"])

    def _when_view(self):
        """The source list (built once per step) and the field panel beside it,
        which _render_fields redraws on its own."""
        c = self.colors
        row = BoxLayout(orientation="horizontal")
        self._source_rows = []
        if not self._editing:
            rail = self._scroller()
            rail.size_hint_x = None
            rail.width = dp(232)
            col = BoxLayout(orientation="vertical", size_hint_y=None,
                            padding=(dp(10), dp(8)), spacing=dp(2))
            col.bind(minimum_height=col.setter("height"))
            col.add_widget(kicker("   WHEN", c))
            for s in self._sources:
                r = KitKindRow(label=s["label"], glyph=glyph(s["icon"]),
                               selected=s["key"] == self.source_key,
                               accent_color=c["accent"], sel_fill=with_alpha(c["accent"], 0.16),
                               tile_color=with_alpha(hue(s["category"]), 0.17),
                               hue_color=hue(s["category"], c, fg=True),
                               text_color=c["text"], size_hint_y=None, height=dp(44))
                r.tap_callback = lambda k=s["key"]: self._pick_source(k)
                self._source_rows.append((s["key"], r))
                col.add_widget(r)
            rail.add_widget(col)
            row.add_widget(rail)
            divider = Widget(size_hint_x=None, width=1)
            paint(divider, c["line"])
            row.add_widget(divider)
            Clock.schedule_once(lambda dt: self._show_selected_source(rail), 0)

        scroll = self._scroller()
        box = BoxLayout(orientation="vertical", size_hint_y=None, spacing=dp(8),
                        padding=(dp(14), dp(10), dp(14), dp(12)))
        box.bind(minimum_height=box.setter("height"))
        scroll.add_widget(box)
        row.add_widget(scroll)
        self._field_scroll, self._field_box = scroll, box
        self._render_fields()
        return row

    def _show_selected_source(self, rail):
        for k, r in self._source_rows:
            if k == self.source_key:
                rail.scroll_to(r, padding=dp(8), animate=False)
                return

    def _render_fields(self):
        """Redraw the field panel: one section per field asked now."""
        c = self.colors
        box = self._field_box
        box.clear_widgets()
        self._tiles = {}
        if self._definition is None:
            self._shown_names = None
            box.add_widget(label("Loading...", c, size=14, color="muted",
                                 size_hint_y=None, height=dp(40)))
            return
        source = self._source() or {"icon": "autorenew", "category": "devices"}
        fields = am.visible_fields(self._fields, self._values)
        self._shown_names = [f["name"] for f in fields]
        if not fields:
            box.add_widget(label("This one needs no choices. Press Next.", c, size=14,
                                 color="muted", size_hint_y=None, height=dp(40)))
        for field in fields:
            box.add_widget(self._field_section(field, source))

    def _field_section(self, field, source):
        c = self.colors
        sec = BoxLayout(orientation="vertical", size_hint_y=None, spacing=dp(6))
        sec.bind(minimum_height=sec.setter("height"))
        title = field["label"].upper() + ("" if field["required"] else "  (OPTIONAL)")
        sec.add_widget(kicker(" " + title, c))
        grid = GridLayout(cols=2, spacing=dp(8), size_hint_y=None)
        grid.bind(minimum_height=grid.setter("height"))
        current = self._values.get(field["name"])
        tile_args = dict(card_color=with_alpha(c["text"], 0.05),
                         sel_fill=with_alpha(c["accent"], 0.14), accent_color=c["accent"],
                         tile_color=with_alpha(hue(source["category"]), 0.17),
                         hue_color=hue(source["category"], c, fg=True),
                         text_color=c["text"], muted_color=c["muted"])
        tiles = self._tiles.setdefault(field["name"], [])
        if field["kind"] == am.FIELD_OPTION and len(field["options"]) <= am.TILE_LIMIT:
            for value, text in field["options"]:
                tile = KitChoiceTile(label=text, verb="", glyph=glyph(source["icon"]),
                                     selected=current is not None and str(current) == value,
                                     **tile_args)
                tile.tap_callback = lambda v=value, f=field: self._set_value(f, v)
                tile.choice_value = value
                tiles.append(tile)
                grid.add_widget(tile)
        else:
            shown = am.value_label(field, current)
            if field["kind"] == am.FIELD_OPTION:
                icon, prompt = "list", "Choose..."
            elif field["kind"] == am.FIELD_NUMBER:
                icon, prompt = "dialpad", "Tap to set"
            else:
                icon, prompt = "edit", "Tap to type"
            tile = KitChoiceTile(label=shown or prompt, verb=field["help"] or field["label"],
                                 glyph=glyph(icon), selected=bool(shown), **tile_args)
            tile.tap_callback = lambda f=field: self._ask(
                f, self._values.get(f["name"]), lambda v, f=f: self._set_value(f, v))
            tile.prompt = prompt
            tiles.append(tile)
            grid.add_widget(tile)
        sec.add_widget(grid)
        return sec

    def _set_value(self, field, value):
        """Mark the choice in place; redraw the panel only when the fields
        asked change (Sunset hides Time), keeping the scroll position."""
        self._values[field["name"]] = value
        if self.step != STEP_WHEN or getattr(self, "_field_box", None) is None:
            self._refresh_footer()
            return
        names = [f["name"] for f in am.visible_fields(self._fields, self._values)]
        if names != self._shown_names:
            scroll_y = self._field_scroll.scroll_y
            self._render_fields()
            self._field_scroll.scroll_y = scroll_y
        else:
            for tile in self._tiles.get(field["name"], []):
                if hasattr(tile, "choice_value"):
                    tile.selected = value is not None and str(value) == tile.choice_value
                else:
                    shown = am.value_label(field, value)
                    tile.label = shown or tile.prompt
                    tile.selected = bool(shown)
        self._refresh_footer()

    # Step 2: Then

    def _then_view(self):
        self._picker = ActionPicker(
            self.colors, lambda kind: self._catalogue(kind, self.source_key, self._values),
            select_event=self._event, title="THEN", ask=self._ask_number)
        self._picker.on_pick = self._picked
        return self._picker

    def _ask_number(self, spec, current, done):
        """The picker's custom value (a timer's length, a question) on the
        field keypad or keyboard."""
        from components.ActionPicker import actionmodel as acts
        if spec.get("kind") == acts.ASK_OPTION:
            field = {"kind": am.FIELD_OPTION, "label": spec["title"], "unit": "",
                     "help": "", "options": list(spec["options"])}
            self._ask(field, current, done)
            return
        text = spec.get("kind") == acts.ASK_TEXT
        field = {"kind": am.FIELD_TEXT if text else am.FIELD_NUMBER, "label": spec["title"],
                 "unit": spec["unit"], "help": acts.ask_hint(spec), "options": None}

        def checked(value):
            value = value.strip() if text and isinstance(value, str) else value
            if value is None or not acts.ask_ok(spec, value):
                from util.helpers import toast
                toast(acts.ask_hint(spec), "warning", 3)
                return
            done(value)
        self._ask(field, current, checked)

    def _picked(self, choice):
        if choice is not None:
            self._event = choice["event"]
            self._event_text = choice["description"]
        self._refresh_footer()

    # Step 3: Check

    def _check_view(self):
        c = self.colors
        source = self._source() or {"icon": "autorenew", "category": "devices"}
        box = BoxLayout(orientation="vertical", padding=(dp(20), dp(16), dp(20), dp(12)),
                        spacing=dp(10))
        box.add_widget(sentence_block(c, "WHEN", cap(self._when_sentence()),
                                      icon=source["icon"], hue_name=source["category"]))
        from components.ActionPicker import actionmodel as acts
        kind = acts.kind_of_event(self._event)
        icon = acts.kind_glyph(kind)
        then = sentence_block(c, "THEN", cap(self._then_sentence()),
                              icon=icon, hue_name=acts.kind_hue(kind))
        box.add_widget(then)
        if am.has_wait(self._fields):
            box.add_widget(Widget(size_hint_y=None, height=dp(2)))
            box.add_widget(kicker("WAIT BETWEEN RUNS", c))
            seg, _show = segmented(c, [w[1] for w in am.WAITS], am.wait_index(self._wait),
                                   self._set_wait)
            box.add_widget(seg)
        box.add_widget(Widget())
        return box

    def _set_wait(self, index):
        self._wait = am.WAITS[index][0]

    def _when_sentence(self):
        try:
            return am.when_text(self._describe(self.source_key, self._values))
        except Exception:
            return "this happens"

    def _then_sentence(self):
        from components.ActionPicker.actionmodel import describe_action
        return getattr(self, "_event_text", None) or describe_action(self._event)

    # Footer

    def _ready(self):
        if self.step == STEP_WHEN:
            return self._definition is not None and not am.missing(self._fields, self._values)
        if self.step == STEP_THEN:
            return bool(self._event)
        return True

    def _refresh_footer(self):
        if self.step == STEP_WHEN:
            if self._definition is None:
                text = ""
            else:
                need = am.missing(self._fields, self._values)
                text = ("Pick: " + ", ".join(need)) if need else \
                    "Reads so far: When " + self._when_sentence()
        elif self.step == STEP_THEN:
            text = ("Then " + self._then_sentence()) if self._event else \
                "Pick what happens. Knob: turn to move, press to pick"
        else:
            text = "Test runs the action once without saving"
        self._hint.text = text
        self._next_btn.opacity = 1 if self._ready() else 0.4

    def _next(self):
        if not self._ready():
            return
        if self.step < STEP_CHECK:
            self.step += 1
            self._show_step()
            return
        self._save()

    def _back(self):
        if self.step == STEP_THEN and self._picker is not None and self._picker.back():
            return
        if self.step > STEP_WHEN:
            self.step -= 1
            self._show_step()

    def _save(self):
        source = self._source()
        if source is None or self.on_save is None:
            return
        payload = am.build_payload(
            source["create_event"], self._definition, self._fields, self._values,
            self._event, wait=self._wait,
            rule_id=(self._rule or {}).get("id") if self._editing else None)
        window = None
        if source.get("can_window"):
            window = am.window_values(self._values)
            for k in window:     # create events that don't declare them may not take them
                if k not in (self._definition or {}):
                    payload.pop(k, None)
        self.on_save(self.source_key, payload, window)

    def _test(self):
        if self._event and self.on_test is not None:
            self.on_test(self._event)

    def _close(self):
        if self.on_close is not None:
            self.on_close()

    # Knob: the Then step's picker; elsewhere a press means Next.

    def knob_turn(self, direction):
        if self._picker is not None:
            self._picker.knob_turn(direction)

    def knob_press(self):
        if self._picker is not None:
            if self._picker.knob_press():
                self._next()
            return
        self._next()
