"""What the Nanoleaf screen shows, from what a controller reports.

Kivy-free, so it is tested headlessly (tests/test_view.py). Colours are
(r, g, b) tuples, 0-255, at full brightness: the controller's own brightness
dims the whole wall on top of them, as it does on the real panels.
"""

import colorsys
import math

# Panels that are not lit tiles: Rhythm module, control squares, controller.
SKIP_SHAPES = {1, 3, 12}

# Effects the controller reports for "no effect": a solid colour or per-panel.
PLAIN_EFFECTS = {"*Solid*", "*Static*", "*Dynamic*", ""}

SWATCHES = [(0, 100), (30, 100), (45, 85), (120, 80), (180, 90), (220, 90),
            (280, 70), (320, 70), (20, 90), (330, 80), (160, 60), (260, 40)]

WHITES = [("Warm", 2200), ("Soft", 2700), ("Neutral", 4000), ("Daylight", 6000)]

STATUS_EFFECT_CHARS = 16


def hsv_rgb(hue, sat, value=100):
    r, g, b = colorsys.hsv_to_rgb((hue or 0) % 360 / 360.0, max(0, min(100, sat or 0)) / 100.0,
                                  max(0, min(100, value)) / 100.0)
    return (int(round(r * 255)), int(round(g * 255)), int(round(b * 255)))


def kelvin_rgb(kelvin):
    """The colour of white light at a colour temperature (Tanner Helland's fit)."""
    t = max(1000, min(40000, kelvin)) / 100.0
    if t <= 66:
        r = 255
        g = 99.4708025861 * math.log(t) - 161.1195681661
        b = 0 if t <= 19 else 138.5177312231 * math.log(t - 10) - 305.0447927307
    else:
        r = 329.698727446 * ((t - 60) ** -0.1332047592)
        g = 288.1221695283 * ((t - 60) ** -0.0755148492)
        b = 255

    def clamp(x):
        return int(max(0, min(255, round(x))))
    return (clamp(r), clamp(g), clamp(b))


def rgb_hs(rgb):
    """(hue 0-360, saturation 0-100) of a colour."""
    h, s, _ = colorsys.rgb_to_hsv(rgb[0] / 255.0, rgb[1] / 255.0, rgb[2] / 255.0)
    return h * 360.0, s * 100.0


def _val(state, key, default=None):
    return ((state or {}).get("state") or {}).get(key, {}).get("value", default)


def is_on(state):
    return bool(_val(state, "on", False))


def brightness(state):
    return int(_val(state, "brightness", 100) or 0)


def effect_name(state):
    """The effect playing, or None for a plain colour."""
    name = ((state or {}).get("effects") or {}).get("select") or ""
    return None if name in PLAIN_EFFECTS else name


def panels(state):
    """The lit panels of a state's layout, in layout order."""
    layout = (((state or {}).get("panelLayout") or {}).get("layout") or {})
    return [p for p in layout.get("positionData") or [] if p.get("shapeType") not in SKIP_SHAPES]


def palette_rgbs(palette):
    """An effect's palette ([{hue, saturation, brightness}]) as colours."""
    out = []
    for p in palette or []:
        out.append(hsv_rgb(p.get("hue", 0), p.get("saturation", 0), 100))
    return out


def palettes_from(animations):
    """{effect name: [rgb]} from the controller's requestAll answer."""
    out = {}
    for a in animations or []:
        name = a.get("animName")
        if name:
            out[name] = palette_rgbs(a.get("palette"))
    return out


def wall_colors(state, palettes=None, per_panel=None):
    """{panel id: rgb} for what the wall is showing, as near as we can tell.

    Per-panel colours (a *Static* write) win; a solid colour or white fills
    every panel; an effect spreads its palette over the panels in layout
    order. Panels we know nothing of are left out (drawn unlit).
    """
    ids = [p.get("panelId") for p in panels(state)]
    per_panel = per_panel or {}
    fx = effect_name(state)
    mode = ((state or {}).get("state") or {}).get("colorMode", "")
    fill = None
    pal = []
    if fx:
        pal = (palettes or {}).get(fx) or []
    elif mode == "ct":
        fill = kelvin_rgb(_val(state, "ct", 4000) or 4000)
    elif mode == "hs" or not per_panel:
        fill = hsv_rgb(_val(state, "hue", 0), _val(state, "sat", 0), 100)
    out = {}
    for i, pid in enumerate(ids):
        if pid in per_panel:
            out[pid] = tuple(per_panel[pid])
        elif pal:
            out[pid] = pal[i % len(pal)]
        elif fill is not None:
            out[pid] = fill
    return out


def status(ctrl, state, reachable=True):
    """(text, tone) for the header. tone: good | warn | danger | muted."""
    if ctrl is None:
        return "", "muted"
    if not ctrl.get("token"):
        return "Not paired", "warn"
    if not reachable:
        return "Can't reach it", "danger"
    if state is None:
        return "Connecting", "muted"
    if not is_on(state):
        return "Off", "muted"
    fx = effect_name(state)
    if fx:
        fx = fx.strip()
        if len(fx) > STATUS_EFFECT_CHARS:
            fx = fx[:STATUS_EFFECT_CHARS - 3].rstrip() + "..."
        return "On, %s" % fx, "good"
    return "On", "good"


def off_text(name, state):
    fx = effect_name(state)
    what = ("It was playing %s at %d%%." % (fx.strip(), brightness(state))) if fx else \
        ("It was at %d%%." % brightness(state))
    return "%s is off. %s" % (name, what)


def selection_text(n):
    if n <= 0:
        return "All panels"
    return "1 panel picked" if n == 1 else "%d panels picked" % n


def short_name(name, limit=14):
    name = (name or "").strip()
    return name if len(name) <= limit else name[:limit - 3].rstrip() + "..."


def send_plan(selected, shown, rgb):
    """What a colour tap sends.

    Nothing picked: ("all", rgb), one colour for the whole wall. Some picked:
    ("panels", {id: rgb}) with every panel, the picked ones in the new colour
    and the rest as they are shown, so the wall keeps what you see.
    """
    picked = [pid for pid in selected if pid in shown] if shown else list(selected)
    if not picked:
        return "all", tuple(rgb)
    colors = {pid: tuple(c) for pid, c in shown.items()}
    for pid in picked:
        colors[pid] = tuple(rgb)
    return "panels", colors


def toggle(selected, pid):
    s = list(selected)
    if pid in s:
        s.remove(pid)
    else:
        s.append(pid)
    return s


def effect_rows(effects, palettes, playing):
    """[{name, label, colors, playing}] for the Effects tab, in the controller's order."""
    rows = []
    for name in effects or []:
        rows.append({"name": name, "label": name.strip() or name,
                     "colors": (palettes or {}).get(name) or [], "playing": name == playing})
    return rows


def next_slot(controllers, max_slots=4):
    used = {c.get("slot") for c in controllers}
    for i in range(1, max_slots + 1):
        if i not in used:
            return i
    return None


def found_rows(devices, controllers):
    """Discovered devices as rows, each marked added when its IP is configured."""
    ips = {c.get("ip") for c in controllers}
    rows = []
    for d in devices:
        rows.append({"name": d.get("name") or d.get("ip"), "model": d.get("model") or "Nanoleaf",
                     "ip": d.get("ip"), "added": d.get("ip") in ips})
    return rows
