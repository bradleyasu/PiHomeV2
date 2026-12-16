"""What the app menu shows, and in what order. Kivy-free, so it is unit-tested.

Manifest fields read here (all optional):

* ``glyph`` - MaterialIcons name for the app's icon ("print"). Falls back to
  ``settingsIcon``, then to the ``icon`` image, then to a generic icon.
* ``category`` - one of :data:`CATEGORIES`. Picks the tile's tint and its group
  in the menu. Anything else lands in "more".
* ``iconStyle`` - ``"glyph"`` (default) or ``"brand"``: draw the ``icon`` image
  as the whole tile, untinted (a brand's own logo). A missing or remote image
  falls back to the glyph.
"""

import json
import os

CATEGORIES = ("devices", "media", "plan", "fun", "system")
CATEGORY_MORE = "more"
CATEGORY_LABELS = {
    "devices": "Home & devices",
    "media": "Listen & watch",
    "plan": "Plan & go",
    "fun": "Food & fun",
    "system": "System",
    CATEGORY_MORE: "More",
}
# Tile tints: one hue per group, the same in both themes (the menu is always dark).
CATEGORY_HUES = {
    "devices": "#9FD0F0",
    "media": "#F0A57F",
    "plan": "#A8E0B4",
    "fun": "#F0D98A",
    "system": "#C9C0B5",
    CATEGORY_MORE: "#B8B0A6",
}
_ORDER = {c: i for i, c in enumerate(CATEGORIES + (CATEGORY_MORE,))}

ICON_GLYPH = "glyph"
ICON_BRAND = "brand"
ICON_STYLES = (ICON_GLYPH, ICON_BRAND)
DEFAULT_GLYPH = "apps"

HOME_ID = "_home"
RECENTS_MAX = 8
HISTORY_MAX = 20


def hex_rgba(value, alpha=1.0):
    value = value.lstrip("#")
    return (int(value[0:2], 16) / 255.0, int(value[2:4], 16) / 255.0,
            int(value[4:6], 16) / 255.0, alpha)


class AppEntry:
    __slots__ = ("id", "label", "screen_dir", "glyph", "icon", "icon_style",
                 "category", "index", "hidden", "requires_pin")

    def __init__(self, id, label, screen_dir="", glyph="", icon="", icon_style=ICON_GLYPH,
                 category=CATEGORY_MORE, index=9999, hidden=False, requires_pin=False):
        self.id = id
        self.label = label
        self.screen_dir = screen_dir
        self.glyph = glyph
        self.icon = icon
        self.icon_style = icon_style
        self.category = category
        self.index = index
        self.hidden = hidden
        self.requires_pin = requires_pin

    @property
    def hue(self):
        return CATEGORY_HUES.get(self.category, CATEGORY_HUES[CATEGORY_MORE])

    def __repr__(self):
        return "AppEntry(%r)" % self.id


def entry_from_manifest(screen_dir, manifest):
    """An :class:`AppEntry` for one manifest, or None when it has no id."""
    app_id = manifest.get("id")
    if not app_id:
        return None
    category = str(manifest.get("category") or "").strip().lower()
    if category not in CATEGORIES:
        category = CATEGORY_MORE
    style = str(manifest.get("iconStyle") or "").strip().lower()
    if style not in ICON_STYLES:
        style = ICON_GLYPH
    glyph = manifest.get("glyph") or manifest.get("settingsIcon") or ""
    try:
        index = int(manifest.get("index", 9999))
    except (TypeError, ValueError):
        index = 9999
    return AppEntry(
        id=app_id,
        label=str(manifest.get("label") or app_id),
        screen_dir=screen_dir,
        glyph=str(glyph).strip(),
        icon=str(manifest.get("icon") or "").strip(),
        icon_style=style,
        category=category,
        index=index,
        hidden=bool(manifest.get("hidden", False)),
        requires_pin=bool(manifest.get("requires_pin", False)),
    )


def load_entries(pattern_dir="./screens"):
    """Every enabled screen's :class:`AppEntry`, keyed by screen id."""
    out = {}
    try:
        dirs = sorted(os.listdir(pattern_dir))
    except OSError:
        return out
    for d in dirs:
        path = os.path.join(pattern_dir, d, "manifest.json")
        if not os.path.isfile(path):
            continue
        try:
            with open(path) as f:
                manifest = json.load(f)
        except (OSError, ValueError):
            continue
        if manifest.get("disabled"):
            continue
        entry = entry_from_manifest(d, manifest)
        if entry is not None:
            out[entry.id] = entry
    return out


def menu_entries(entries):
    """The apps the menu lists, grouped by category, then alphabetically, so
    an app is always in the same place in its group. A manifest's ``index``
    doesn't move it: those were picked one screen at a time and read as random."""
    shown = [e for e in entries if not e.hidden and e.id != HOME_ID]
    return sorted(shown, key=lambda e: (_ORDER.get(e.category, 99), e.label.lower(), e.id))


def resolve_icon(entry, glyph_for, image_ok):
    """``(ICON_BRAND, path)`` or ``(ICON_GLYPH, char)`` for one entry.

    *glyph_for(name)* turns a MaterialIcons name into its character ("" if
    unknown). *image_ok(path)* says whether a local image can be drawn.
    """
    icon = entry.icon
    local = bool(icon) and not icon.startswith(("http://", "https://"))
    if entry.icon_style == ICON_BRAND and local and image_ok(icon):
        return ICON_BRAND, icon
    char = glyph_for(entry.glyph) if entry.glyph else ""
    if char:
        return ICON_GLYPH, char
    return ICON_GLYPH, glyph_for(DEFAULT_GLYPH)


def grid_columns(count, rows=3, min_cols=8, max_cols=12):
    """Columns for *count* apps so they fit in *rows* without scrolling."""
    if count <= 0:
        return min_cols
    need = -(-count // rows)
    return max(min_cols, min(max_cols, need))


def push_recent(recents, app_id, valid=None, limit=RECENTS_MAX):
    """*recents* with *app_id* moved to the front. Home and unknown ids are skipped."""
    if not app_id or app_id == HOME_ID or (valid is not None and app_id not in valid):
        return list(recents)
    out = [app_id] + [r for r in recents if r != app_id]
    return out[:limit]


def push_history(history, previous, current, valid=None, limit=HISTORY_MAX):
    """Where Back goes: *history* after leaving *previous* for *current*.

    Going Home starts over, since Home is the root. Screens that aren't in
    *valid* (hidden prompts, the restart screen) are never returned to.
    """
    if current == HOME_ID:
        return []
    if not previous or previous == current or (valid is not None and previous not in valid):
        return list(history)
    out = [h for h in history if h != current] + [previous]
    return out[-limit:]


def pop_back(history, current, valid=None):
    """``(target, history)`` for Back from *current*. Falls back to Home."""
    out = list(history)
    while out:
        target = out.pop()
        if target != current and (valid is None or target in valid):
            return target, out
    return HOME_ID, []


def recent_entries(recents, entries_by_id, current=None, limit=4):
    """The recent apps to show, skipping the one on screen."""
    out = []
    for app_id in recents:
        entry = entries_by_id.get(app_id)
        if entry is None or entry.hidden or app_id == current:
            continue
        out.append(entry)
        if len(out) >= limit:
            break
    return out


def status_widget(widgets, screen_dir):
    """The widget id whose value is an app's status line: its first chip by priority.

    *widgets* is a list of ``(id, screen_dir, size, priority)``.
    """
    mine = [w for w in widgets if w[1] == screen_dir and w[2] in ("chip", "wide")]
    if not mine:
        return None
    mine.sort(key=lambda w: (w[2] != "chip", w[3]))
    return mine[0][0]


def status_line(content):
    """``(text, tone)`` from :func:`util.homewidgets.chip_content`, or None for nothing useful."""
    if not content:
        return None
    text = str(content.get("value") or "").strip()
    if not text or text == "--":
        return None
    if len(text) > 24:
        text = text[:22].rstrip() + "..."
    return text, content.get("tone") or "default"
