"""The Themes screen's model: the themes on disk, their names and colours,
and using one. No Kivy, so it can be tested under a bare ``python3``::

    python3 screens/ThemeScreen/tests/test_view.py
"""

import configparser
import glob
import os
import shutil

THEMES_DIR = "screens/ThemeScreen/themes"
DEFAULT = "default"

# Names .title() gets wrong.
NAMES = {"crt_terminal": "CRT Terminal", "y2k": "Y2K"}

# Every (section, key-base) the app resolves; each needs a _light and _dark
# variant. An incomplete theme silently falls back to the built-in palette.
TOKEN_BASES = [
    ("colors", "primary"), ("colors", "secondary"),
    ("backgrounds", "primary"), ("backgrounds", "secondary"),
    ("backgrounds", "surface"), ("backgrounds", "border"),
    ("accent", "primary"),
    ("text", "primary"), ("text", "secondary"), ("text", "danger"), ("text", "success"),
    ("buttons", "primary"), ("buttons", "secondary"), ("buttons", "danger"),
    ("buttons", "success"), ("buttons", "primary_accent"), ("buttons", "secondary_accent"),
    ("switch", "active"), ("switch", "inactive"),
    ("alerts", "danger"), ("alerts", "warning"), ("alerts", "info"), ("alerts", "success"),
]
REQUIRED = {(s, "%s_%s" % (k, m)) for s, k in TOKEN_BASES for m in ("light", "dark")}

# The colours a preview tile draws: name -> (section, key base).
PREVIEW = {
    "bg": ("backgrounds", "primary"), "header": ("backgrounds", "secondary"),
    "surface": ("backgrounds", "surface"), "line": ("backgrounds", "border"),
    "text": ("text", "primary"), "muted": ("text", "secondary"),
    "accent": ("accent", "primary"), "switch": ("switch", "active"),
    "good": ("alerts", "success"), "warn": ("alerts", "warning"),
    "danger": ("alerts", "danger"),
}
FALLBACK = "#888888"


def display_name(name):
    return NAMES.get(name, name.replace("_", " ").title())


def hex_rgba(value):
    value = (value or "").strip().lstrip("#")
    try:
        if len(value) == 3:
            value = "".join(ch * 2 for ch in value)
        r, g, b = (int(value[i:i + 2], 16) / 255.0 for i in (0, 2, 4))
        a = int(value[6:8], 16) / 255.0 if len(value) == 8 else 1.0
        return [r, g, b, a]
    except (ValueError, IndexError):
        return hex_rgba(FALLBACK)


def load_theme(path, dark):
    """One theme file -> {"name", "label", "missing", "colors": {...}} or None."""
    name = os.path.splitext(os.path.basename(path))[0]
    cp = configparser.ConfigParser()
    cp.optionxform = str
    try:
        cp.read(path)
    except Exception:
        return None
    have = {(s, k) for s in cp.sections() for k in cp[s]}
    mode = "dark" if dark else "light"
    colors = {}
    for key, (section, base) in PREVIEW.items():
        colors[key] = hex_rgba(cp.get(section, "%s_%s" % (base, mode), fallback=FALLBACK))
    return {"name": name, "label": display_name(name), "missing": len(REQUIRED - have),
            "colors": colors}


def load_themes(dark, directory=None):
    """Every theme, Default first, then by name."""
    themes = []
    for path in glob.glob(os.path.join(directory or THEMES_DIR, "*.ini")):
        theme = load_theme(path, dark)
        if theme is not None:
            themes.append(theme)
    themes.sort(key=lambda t: (t["name"] != DEFAULT, t["label"].lower()))
    return themes


def find(themes, name):
    for i, theme in enumerate(themes):
        if theme["name"] == name:
            return i
    return -1


def step(themes, index, direction):
    """The knob: the next tile, wrapping."""
    if not themes:
        return 0
    return (index + (1 if direction > 0 else -1)) % len(themes)


def apply_theme(name, theme_file, directory=None):
    """Copy a theme over the live theme file. Raises FileNotFoundError."""
    src = os.path.join(directory or THEMES_DIR, "%s.ini" % name)
    if not os.path.isfile(src):
        raise FileNotFoundError(name)
    shutil.copyfile(src, theme_file)
