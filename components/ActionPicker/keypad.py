"""A number keypad for the picker's custom values (``ask``), for hosts that
have no field editor of their own (the Bluetooth bind sheet).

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

    def save(text):
        close()
        n = parse_number(text)
        if n is None or not am.ask_ok(spec, n):
            toast("Pick a number from %s to %s" % (am.format_number(spec["min"]),
                                                  am.format_number(spec["max"])), "warning", 3)
            return
        done(n)

    title = spec["title"] + (" (%s)" % spec["unit"] if spec["unit"] else "")
    setting = SimpleNamespace(title=title, secret=False, keypad="number",
                              desc="From %s to %s" % (am.format_number(spec["min"]),
                                                      am.format_number(spec["max"])))
    entry = SettingsSheet(SimpleNamespace(label=kicker), setting,
                          "" if current is None else am.format_number(current),
                          colors, save, close)
    holder["entry"] = entry
    layer.add_widget(entry)
    return entry
