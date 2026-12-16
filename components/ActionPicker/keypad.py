"""A keypad (or keyboard, for a text ``ask``) for the picker's custom values,
for hosts that have no field editor of their own (the Bluetooth bind sheet).

    picker = ActionPicker(..., ask=lambda spec, current, done:
                          ask_number(layer, colors, spec, current, done))

``layer`` is the screen's own overlay layer (never the app root: see the
Settings sheet's note), ``colors`` a sheet_colors()-style dict.
"""

from types import SimpleNamespace

from components.ActionPicker import actionmodel as am


def parse_number(text):
    try:
        n = float(str(text).strip())
    except (TypeError, ValueError):
        return None
    return int(n) if n == int(n) else n


def ask_choice(layer, colors, spec, current, done):
    """A sheet of choice tiles for an option ``ask`` (a setting's value)."""
    from kivy.metrics import dp
    from kivy.uix.boxlayout import BoxLayout
    from kivy.uix.gridlayout import GridLayout
    from kivy.uix.scrollview import ScrollView
    from kivy.uix.widget import Widget
    from components.Sheet.sheetkit import (KitChoiceTile, KitCircleButton, KitSheet, glyph,
                                           hue, label, with_alpha)

    sheet = KitSheet(sheet_color=colors["sheet"], line_color=colors["line"])

    def close(*_):
        if sheet.parent is not None:
            sheet.parent.remove_widget(sheet)

    def pick(value):
        close()
        done(value)

    card = sheet.ids.card
    col = BoxLayout(orientation="vertical", size_hint=(None, None),
                    padding=(dp(20), dp(10), dp(12), dp(12)), spacing=dp(8))
    head = BoxLayout(orientation="horizontal", size_hint_y=None, height=dp(52), spacing=dp(10))
    head.add_widget(label(spec["title"], colors, size=17, extra=True))
    x = KitCircleButton(glyph=glyph("close"), fill_color=with_alpha(colors["text"], 0.08),
                        label_color=colors["text"], size_hint=(None, None), size=(dp(40), dp(40)),
                        pos_hint={"center_y": 0.5})
    x.tap_callback = close
    head.add_widget(x)
    col.add_widget(head)
    scroll = ScrollView(do_scroll_x=False, bar_width=dp(3))
    grid = GridLayout(cols=2, spacing=dp(8), size_hint_y=None, padding=(0, 0, dp(8), 0))
    grid.bind(minimum_height=grid.setter("height"))
    for value, text in spec["options"]:
        tile = KitChoiceTile(label=text, verb="", glyph=glyph("settings"),
                             selected=current is not None and str(current) == value,
                             card_color=with_alpha(colors["text"], 0.05),
                             sel_fill=with_alpha(colors["accent"], 0.14),
                             accent_color=colors["accent"],
                             tile_color=with_alpha(hue("system"), 0.17),
                             hue_color=hue("system", colors, fg=True),
                             text_color=colors["text"], muted_color=colors["muted"],
                             size_hint_y=None, height=dp(64))
        tile.tap_callback = lambda v=value: pick(v)
        grid.add_widget(tile)
    scroll.add_widget(grid)
    col.add_widget(scroll)
    card.add_widget(col)

    def place(*_):
        col.pos, col.size = card.pos, card.size
    card.bind(pos=place, size=place)
    place()
    layer.add_widget(sheet)
    return sheet


def ask_number(layer, colors, spec, current, done, kicker="Action"):
    from screens.Settings.settings import SettingsSheet
    from util.helpers import toast

    if spec.get("kind") == am.ASK_OPTION:
        return ask_choice(layer, colors, spec, current, done)

    holder = {}

    def close():
        entry = holder.get("entry")
        if entry is not None and entry.parent is not None:
            entry.parent.remove_widget(entry)

    text_kind = spec.get("kind") == am.ASK_TEXT

    def save(text):
        close()
        n = text.strip() if text_kind else parse_number(text)
        if n is None or not am.ask_ok(spec, n):
            toast(am.ask_hint(spec), "warning", 3)
            return
        done(n)

    title = spec["title"] + (" (%s)" % spec["unit"] if spec["unit"] else "")
    setting = SimpleNamespace(title=title, secret=False, desc=am.ask_hint(spec),
                              keypad="" if text_kind else "number")
    entry = SettingsSheet(SimpleNamespace(label=kicker), setting,
                          "" if current is None else am.format_value(spec, current),
                          colors, save, close)
    holder["entry"] = entry
    layer.add_widget(entry)
    return entry
