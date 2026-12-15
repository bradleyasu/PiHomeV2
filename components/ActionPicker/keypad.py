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


def ask_number(layer, colors, spec, current, done, kicker="Action"):
    from screens.Settings.settings import SettingsSheet
    from util.helpers import toast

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
