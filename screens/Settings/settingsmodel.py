"""Settings data, kept free of Kivy so it can be unit-tested.

Manifests stay the source of truth: every screen's ``settings`` array becomes a
*section* (a tile on the Settings hub). A section's ``title`` entries split it
into *groups* (the cards on its page).

Optional manifest fields read here (all have fallbacks):

* ``glyph`` (or the older ``settingsIcon``) - MaterialIcons name for the section's tile.
* ``settingsSplit`` - true: each ``title`` entry becomes its own section on the
  hub (used by General, whose titles are Display & lock, Weather, ...). A title
  entry may then carry an ``icon``.
* On a setting: ``keyboard`` ("number" or "ip") for a keypad instead of the
  full keyboard, and ``secret`` (true/false) to mask or show the value. Without
  ``secret``, keys that look like passwords, tokens and keys are masked.
"""

import re

GROUP_PIHOME = "This PiHome"
GROUP_SCREENS = "Screens"

TONE_GOOD = "good"
TONE_WARN = "warn"
TONE_MUTED = "muted"

_SECRET_KEY = re.compile(r"(password|passwd|token|secret|api_?key|access_code|cookie|csrf|pair_key|(^|_)pin$)")
_TRUE = ("1", "true", "yes", "on")

SEGMENT_MAX = 4          # options with this many choices or fewer become a segmented control
SEGMENT_CHARS = 30       # ...if their labels fit in this many characters together


def is_true(raw):
    return str(raw or "").strip().lower() in _TRUE


_HEX = re.compile(r"^#[0-9a-fA-F]{6}$")
PIN_MAX = 8


class Setting:
    """One editable setting (not a title)."""

    def __init__(self, item):
        self.item = item
        self.type = item.get("type", "string")
        self.title = item.get("title", "")
        self.desc = item.get("desc", "")
        self.section = item.get("section", "")
        self.key = item.get("key", "")
        self.options = list(item.get("options") or [])

    @property
    def secret(self):
        if "secret" in self.item:
            return is_true(self.item["secret"]) if isinstance(self.item["secret"], str) else bool(self.item["secret"])
        return self.type == "string" and bool(_SECRET_KEY.search(self.key.lower()))

    @property
    def keypad(self):
        """"number", "ip", "pin" (digits only) or "" (the full keyboard)."""
        kind = str(self.item.get("keyboard", "")).strip().lower()
        if kind in ("number", "ip", "pin"):
            return kind
        return "number" if self.type == "numeric" else ""

    @property
    def segmented(self):
        """Options with a few short choices, or a bool with two ``labels``."""
        if self.bool_labels:
            return True
        return (self.type == "options" and self.style != "swatches"
                and 0 < len(self.options) <= SEGMENT_MAX
                and sum(len(o) for o in self.options) <= SEGMENT_CHARS)

    @property
    def bool_labels(self):
        """A bool's ``labels``, ``[on, off]`` (e.g. ``["Dark", "Light"]``), or None."""
        labels = self.item.get("labels")
        if (self.type == "bool" and isinstance(labels, list) and len(labels) == 2
                and all(isinstance(x, str) and x.strip() for x in labels)):
            return [labels[0].strip(), labels[1].strip()]
        return None

    @property
    def style(self):
        """"swatches" for options drawn as picture tiles, else ""."""
        style = str(self.item.get("style", "")).strip().lower()
        return "swatches" if style == "swatches" and self.type == "options" and self.options else ""

    @property
    def swatch_colors(self):
        """One "#RRGGBB" per option (None where missing or malformed)."""
        raw = self.item.get("swatches") or []
        out = []
        for i in range(len(self.options)):
            c = raw[i] if i < len(raw) else None
            out.append(c if isinstance(c, str) and _HEX.match(c) else None)
        return out

    @property
    def is_enable_switch(self):
        return self.type == "bool" and self.key == "enabled"

    def ident(self):
        return (self.section, self.key)


class Group:
    def __init__(self, title=""):
        self.title = title
        self.settings = []


class Section:
    """A tile on the hub and the page behind it."""

    def __init__(self, sid, label, icon, group, order, manifest_id="", widgets=()):
        self.id = sid
        self.label = label
        self.icon = icon
        self.group = group
        self.order = order
        self.manifest_id = manifest_id
        self.widgets = list(widgets)
        self.groups = []

    @property
    def settings(self):
        return [s for g in self.groups for s in g.settings]

    @property
    def enable_switch(self):
        """The section's own Enabled switch (shown in the page header), if any."""
        for s in self.settings:
            if s.is_enable_switch:
                return s
        return None


def _groups_from(items):
    groups = [Group()]
    for item in items:
        if item.get("type") == "title":
            groups.append(Group(item.get("title", "")))
        elif item.get("section") and item.get("key"):
            groups[-1].settings.append(Setting(item))
    return [g for g in groups if g.settings]


def sections_from_manifests(manifests):
    """Sections in hub order from ``(dir_name, manifest)`` pairs."""
    out = []
    for dir_name, m in manifests:
        items = m.get("settings")
        if not items or (m.get("hidden") and not m.get("settingsLabel")):
            continue
        label = m.get("settingsLabel") or m.get("label") or dir_name
        order = m.get("settingsIndex", 9999)
        widgets = [w.get("id") for w in m.get("widgets", []) if isinstance(w, dict) and w.get("id")]
        if m.get("settingsSplit"):
            # One section per title entry; settings before the first title join the first.
            chunks, current = [], None
            for item in items:
                if item.get("type") == "title":
                    current = {"title": item.get("title", ""), "icon": item.get("icon"), "items": []}
                    chunks.append(current)
                else:
                    if current is None:
                        current = {"title": label, "icon": (m.get("glyph") or m.get("settingsIcon")), "items": []}
                        chunks.append(current)
                    current["items"].append(item)
            for i, chunk in enumerate(chunks):
                sec = Section("%s:%d" % (dir_name, i), chunk["title"], chunk["icon"] or "settings",
                              GROUP_PIHOME, (order, i), m.get("id", ""))
                sec.groups = _groups_from(chunk["items"])
                if sec.groups:
                    out.append(sec)
            continue
        sec = Section(dir_name, label, (m.get("glyph") or m.get("settingsIcon")) or "settings", GROUP_SCREENS,
                      (order, 0), m.get("id", ""), widgets)
        sec.groups = _groups_from(items)
        if sec.groups:
            out.append(sec)
    out.sort(key=lambda s: (0 if s.group == GROUP_PIHOME else 1, s.order, s.label.lower()))
    return out


def section_status(section, get, widget_status=None):
    """``(text, tone)`` for a hub tile.

    *get(section, key)* reads a raw config value. *widget_status(id)* returns a
    Home widget's status ("ok" | "needs_setup" | "offline"), when the section's
    screen declares widgets; their status is the best signal of whether it works.
    """
    enable = section.enable_switch
    if enable is not None and not is_true(get(enable.section, enable.key)):
        return "Off", TONE_MUTED
    if section.widgets and widget_status is not None:
        states = [widget_status(w) for w in section.widgets]
        if "needs_setup" in states:
            return "Needs setup", TONE_WARN
        if states and all(s == "offline" for s in states):
            return "Offline", TONE_MUTED
        if "ok" in states:
            return "On", TONE_GOOD
    # Two or more text settings, none filled in: never set up. (One empty field,
    # like an optional PIN, says nothing.)
    strings = [s for s in section.settings if s.type == "string"]
    if len(strings) >= 2 and all(not str(get(s.section, s.key) or "").strip() for s in strings):
        return "Not set up", TONE_WARN
    if enable is not None:
        return "On", TONE_GOOD
    n = len(section.settings)
    return ("%d setting" % n) if n == 1 else ("%d settings" % n), TONE_MUTED


def display_value(setting, raw):
    """How a value reads on its row (strings and numbers; switches draw themselves)."""
    raw = "" if raw is None else str(raw)
    if not raw.strip():
        return "Not set"
    if setting.secret:
        return "*" * min(8, max(4, len(raw)))
    text = " ".join(raw.split())
    return text if len(text) <= 28 else text[:26] + "..."


def option_value(setting, raw):
    """The current option, or the first when the stored value isn't one of them."""
    if raw in setting.options:
        return raw
    return setting.options[0] if setting.options else ""


def keypad_accepts(kind, text, ch):
    """Whether the keypad may add *ch* to *text*."""
    if ch.isdigit():
        return kind != "pin" or len(text) < PIN_MAX
    if ch == ".":
        if kind == "ip":
            return text.count(".") < 3 and not text.endswith(".") and text != ""
        return kind == "number" and "." not in text
    if ch == "-":
        return kind == "number" and text == ""
    return False


def search(sections, query, limit=12):
    """Settings whose title, description or section name match *query*.

    Returns ``[(section, setting)]``, best first: title matches, then section
    name, then description. Every word of the query must match somewhere.
    """
    words = [w for w in query.lower().split() if w]
    if not words:
        return []
    scored = []
    for si, sec in enumerate(sections):
        for ti, s in enumerate(sec.settings):
            title, label, desc = s.title.lower(), sec.label.lower(), s.desc.lower()
            hay = " ".join((title, label, desc, s.key.lower()))
            if not all(w in hay for w in words):
                continue
            if all(w in title for w in words):
                rank = 0
            elif all(w in title or w in label for w in words):
                rank = 1
            else:
                rank = 2
            scored.append((rank, si, ti, sec, s))
    scored.sort(key=lambda t: t[:3])
    return [(sec, s) for _, _, _, sec, s in scored[:limit]]
