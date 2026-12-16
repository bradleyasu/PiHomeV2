"""Vestaboard: words to tiles and back. Kivy-free, tested in tests/test_model.py.

A board is a grid of character codes: 3 rows of 15 on a Note, 6 of 22 on a
Flagship. The size comes from the board (a read returns its grid), so nothing
here assumes one. Codes, from Vestaboard's character table:

    0 blank, 1-26 A-Z, 27-35 1-9, 36 0, punctuation 37-60, 62 degree (Flagship)
    or heart (Note), 63-70 colour tiles (red, orange, yellow, green, blue,
    violet, white, black). 71 (filled) is not offered over the local API.

Text takes colour tiles inline as ``{red}`` (or ``{r}``), and ``|`` starts a
new line. Everything else wraps on its own.
"""

import re
import time

NOTE = (3, 15)
FLAGSHIP = (6, 22)
DEFAULT_SIZE = NOTE

BLANK = 0
DEGREE = 62
COLOR_CODES = {"red": 63, "orange": 64, "yellow": 65, "green": 66, "blue": 67,
               "violet": 68, "white": 69, "black": 70}
COLOR_NAMES = {v: k for k, v in COLOR_CODES.items()}
SHORT_COLORS = {"r": "red", "o": "orange", "y": "yellow", "g": "green", "b": "blue",
                "v": "violet", "p": "violet", "purple": "violet", "w": "white", "k": "black"}
RAINBOW = (63, 64, 65, 66, 67, 68)

# How the screen draws a colour tile (and the palette Write offers).
TILE_HEX = {63: "#D6463A", 64: "#E8873A", 65: "#F0C93E", 66: "#4FA35B", 67: "#3D7CC9",
            68: "#8A5BC2", 69: "#F2EFEA", 70: "#141210"}

_CHARS = {" ": 0, "!": 37, "@": 38, "#": 39, "$": 40, "(": 41, ")": 42, "-": 44, "+": 46,
          "&": 47, "=": 48, ";": 49, ":": 50, "'": 52, '"': 53, "%": 54, ",": 55, ".": 56,
          "/": 59, "?": 60}
for _i, _ch in enumerate("ABCDEFGHIJKLMNOPQRSTUVWXYZ"):
    _CHARS[_ch] = _i + 1
for _i, _ch in enumerate("123456789"):
    _CHARS[_ch] = 27 + _i
_CHARS["0"] = 36
CODE_CHAR = {v: k for k, v in _CHARS.items()}

# Close enough when a word has no tile of its own.
_SUBST = {"‘": "'", "’": "'", "“": '"', "”": '"', "–": "-",
          "—": "-", "…": "...", "_": "-", "*": "+", "[": "(", "]": ")", "{": "(",
          "}": ")", "<": "(", ">": ")", "~": "-", "`": "'"}

ALIGNS = ("center", "left")
BORDERS = ("none", "edge", "rainbow")
TRANSITIONS = {"None": None, "Wave": "column", "Drift": "reverse-column",
               "Curtain": "edges-to-center", "Row": "row", "Diagonal": "diagonal",
               "Random": "random"}
SPEEDS = {"Fast": 20, "Normal": 60, "Slow": 150}       # ms between transition steps
MAX_TEXT = 200
MAX_QUICK = 12

_TOKEN = re.compile(r"\{([a-z]+)\}", re.I)


def color_code(name):
    """'red', 'R', '{red}', 63 -> 63; anything else -> None."""
    if isinstance(name, bool):
        return None
    if isinstance(name, int):
        return name if name in COLOR_NAMES else None
    key = str(name or "").strip().strip("{}").lower()
    key = SHORT_COLORS.get(key, key)
    return COLOR_CODES.get(key)


def tokens(text, cols=DEFAULT_SIZE[1]):
    """Text -> a list of codes and '\\n' breaks. Unknown characters are dropped."""
    out = []
    text = str(text or "")[:MAX_TEXT]
    pos = 0
    for m in _TOKEN.finditer(text):
        out += _chars(text[pos:m.start()], cols)
        code = color_code(m.group(1))
        if code is not None:
            out.append(code)
        pos = m.end()
    out += _chars(text[pos:], cols)
    return out


def _chars(text, cols):
    out = []
    for ch in text:
        if ch in "|\n":
            out.append("\n")
            continue
        if ch == "°":
            # The degree tile exists on a Flagship; a Note shows a heart there.
            if cols >= FLAGSHIP[1]:
                out.append(DEGREE)
            continue
        if ch in ("♥", "❤"):
            if cols < FLAGSHIP[1]:
                out.append(DEGREE)
            continue
        ch = _SUBST.get(ch, ch)
        for c in ch.upper():
            if c in _CHARS:
                out.append(_CHARS[c])
            elif c in "\t\r":
                out.append(0)
    return out


def _words(line):
    """Split a run of codes into words (lists of codes), on blanks."""
    words, cur = [], []
    for c in line:
        if c == BLANK:
            if cur:
                words.append(cur)
                cur = []
        else:
            cur.append(c)
    if cur:
        words.append(cur)
    return words


def wrap(codes, width):
    """Codes with '\\n' breaks -> lines no wider than ``width``."""
    lines = []
    para = []
    for c in codes + ["\n"]:
        if c != "\n":
            para.append(c)
            continue
        cur = []
        for word in _words(para):
            while len(word) > width:                   # a word longer than a line
                if cur:
                    lines.append(cur)
                    cur = []
                lines.append(word[:width])
                word = word[width:]
            if not word:
                continue
            if cur and len(cur) + 1 + len(word) > width:
                lines.append(cur)
                cur = []
            cur = cur + [BLANK] + word if cur else list(word)
        lines.append(cur)
        para = []
    # Blank lines at the end say nothing.
    while len(lines) > 1 and not lines[-1]:
        lines.pop()
    return lines


def layout(text, rows=DEFAULT_SIZE[0], cols=DEFAULT_SIZE[1], align="center", border="none",
           color=None):
    """Words -> (grid, info). ``info``: used (tiles with something on), fits (bool),
    lines (how many text lines were needed)."""
    align = align if align in ALIGNS else "center"
    border = border if border in BORDERS else "none"
    edge = border != "none" and cols > 4
    width = cols - 2 if edge else cols
    lines = wrap(tokens(text, cols), width)
    fits = len(lines) <= rows
    lines = lines[:rows]
    grid = [[BLANK] * cols for _ in range(rows)]
    top = max(0, (rows - len(lines)) // 2)
    for i, line in enumerate(lines):
        start = (width - len(line)) // 2 if align == "center" else 0
        start += 1 if edge else 0
        for j, c in enumerate(line):
            grid[top + i][start + j] = c
    if edge:
        base = color_code(color) or COLOR_CODES["violet"]
        for r in range(rows):
            if border == "rainbow":
                grid[r][0] = RAINBOW[r % len(RAINBOW)]
                grid[r][cols - 1] = RAINBOW[(r + 3) % len(RAINBOW)]
            else:
                grid[r][0] = grid[r][cols - 1] = base
    used = sum(1 for row in grid for c in row if c != BLANK)
    return grid, {"used": used, "fits": fits, "lines": len(lines), "total": rows * cols}


def blank(rows=DEFAULT_SIZE[0], cols=DEFAULT_SIZE[1]):
    return [[BLANK] * cols for _ in range(rows)]


def clean_grid(raw, rows=None, cols=None):
    """A grid from outside (a read, an event) or None. With ``rows``/``cols`` it
    is padded or cut to that size; otherwise its own shape must be even."""
    if isinstance(raw, dict):
        raw = raw.get("message", raw.get("characters"))
    if not isinstance(raw, list) or not raw or not all(isinstance(r, list) for r in raw):
        return None
    out = []
    for r in raw:
        row = []
        for c in r:
            if isinstance(c, bool) or not isinstance(c, int) or not 0 <= c <= 71:
                c = BLANK
            row.append(c)
        out.append(row)
    if rows is None or cols is None:
        widths = {len(r) for r in out}
        if len(widths) != 1 or not out[0]:
            return None
        return out
    out = [(r + [BLANK] * cols)[:cols] for r in out[:rows]]
    while len(out) < rows:
        out.append([BLANK] * cols)
    return out


def size_of(grid):
    if not grid or not grid[0]:
        return DEFAULT_SIZE
    return len(grid), len(grid[0])


def line_text(row):
    """One row as text: colour tiles become spaces, ends trimmed."""
    return "".join(CODE_CHAR.get(c, " ") for c in row).strip()


def lines(grid):
    """The rows that say something, as text."""
    return [t for t in (line_text(r) for r in grid or []) if t]


def summary(grid, limit=60):
    """The board in one line: its words joined, or a note about colours."""
    words = " ".join(lines(grid))
    if words:
        return words[:limit]
    if any(c in COLOR_NAMES for r in grid or [] for c in r):
        return "Colour tiles"
    return "Blank"


def is_blank(grid):
    return all(c == BLANK for r in grid or [] for c in r)


def same(a, b):
    return bool(a) and bool(b) and [list(r) for r in a] == [list(r) for r in b]


# ── Messages and quick messages ───────────────────────────────────────

def clean_spec(raw):
    """A message as words and options: {text, align, border, color}, or None."""
    if not isinstance(raw, dict):
        return None
    text = str(raw.get("text") or "")[:MAX_TEXT]
    if not text.strip():
        return None
    align = str(raw.get("align") or "center").lower()
    align = {"centre": "center", "middle": "center"}.get(align, align)
    border = str(raw.get("border") or "none").lower()
    color = raw.get("color")
    code = color_code(color) if color not in (None, "") else None
    return {"text": text, "align": align if align in ALIGNS else "center",
            "border": border if border in BORDERS else "none",
            "color": COLOR_NAMES.get(code, "")}


def spec_grid(spec, rows, cols):
    return layout(spec["text"], rows, cols, spec["align"], spec["border"], spec["color"] or None)


def quick_name(text):
    """A short name for a quick message from its words."""
    plain = _TOKEN.sub(" ", str(text or ""))
    plain = next((part for part in plain.split("|") if part.strip()), "")
    plain = " ".join(plain.split())
    return (plain[:22].rstrip() + "...") if len(plain) > 25 else (plain or "Message")


def clean_quick(items):
    out, seen = [], set()
    for raw in items if isinstance(items, list) else []:
        spec = clean_spec(raw)
        if spec is None:
            continue
        qid = re.sub(r"[^a-z0-9_-]", "", str(raw.get("id") or "").lower())[:24]
        if not qid or qid in seen:
            qid = "q%d" % (len(out) + 1)
            while qid in seen:
                qid += "x"
        seen.add(qid)
        name = " ".join(str(raw.get("name") or "").split())[:24] or quick_name(spec["text"])
        out.append(dict(spec, id=qid, name=name))
        if len(out) >= MAX_QUICK:
            break
    return out


def new_quick_id(items):
    used = {q["id"] for q in items}
    n = len(items) + 1
    while "q%d" % n in used:
        n += 1
    return "q%d" % n


def find_quick(items, key):
    key = str(key or "").strip().lower()
    return next((q for q in items if q["id"] == key or q["name"].lower() == key), None)


# ── Words for people ────────────────────────────────────────────────────────

SOURCE_WORDS = {"pihome": "Sent from PiHome", "automation": "Sent by an automation",
                "elsewhere": "Changed from the Vestaboard app", "restore": "Put back by PiHome",
                "board": "On the board"}


def ago(seconds):
    s = max(0, int(seconds))
    if s < 60:
        return "just now"
    if s < 3600:
        return "%d min ago" % (s // 60)
    if s < 86400:
        h = s // 3600
        return "%d hr ago" % h
    return "%d days ago" % (s // 86400)


def status_line(source, at, now=None):
    words = SOURCE_WORDS.get(source, "On the board")
    if not at:
        return words
    return words + "  -  " + ago((now or time.time()) - at)


def describe_message(event):
    """A stored vestaboard_* event as a sentence, or None."""
    etype = (event or {}).get("type")
    if etype == "vestaboard_message":
        text = quick_name(event.get("text"))
        mins = event.get("minutes")
        tail = ""
        try:
            if mins not in (None, "") and float(mins) > 0:
                tail = " for %s min" % _num(float(mins))
        except (TypeError, ValueError):
            pass
        return 'Show "%s" on the Vestaboard%s' % (text, tail)
    if etype == "vestaboard_clear":
        return "Clear the Vestaboard"
    if etype == "vestaboard_quick":
        return 'Show the "%s" quick message' % str(event.get("name") or event.get("id") or "")
    if etype == "vestaboard_tiles":
        return "Put tiles on the Vestaboard"
    if etype == "vestaboard_restore":
        return "Put back what was on the Vestaboard"
    return None


def _num(v):
    return str(int(v)) if float(v).is_integer() else ("%.1f" % v)


def parse_minutes(value):
    """'15', 15, 0.5 -> seconds; None/''/0 -> None; bad -> ValueError."""
    if value in (None, "", 0, "0"):
        return None
    v = float(value)
    if v < 0 or v > 24 * 60:
        raise ValueError("minutes must be between 0 and 1440")
    return v * 60.0 if v > 0 else None


# ── Home ────────────────────────────────────────────────────────────────────

def chip_payload(grid, source, at, configured=True, error="", now=None):
    if not configured:
        return {"key": "VESTABOARD", "value": "Set up in Settings"}
    if error and not grid:
        return {"key": "VESTABOARD", "value": "Can't reach the board", "tone": "warn"}
    text = lines(grid)
    rows = [{"label": t, "value": ""} for t in text] or [{"label": summary(grid), "value": ""}]
    if at:
        rows.append({"label": SOURCE_WORDS.get(source, "On the board"),
                     "value": ago((now or time.time()) - at)})
    return {"key": "BOARD", "value": summary(grid, 40).title() if text else summary(grid),
            "rows": rows, "actions": [{"id": "clear", "icon": "clear"}]}


def panel_payload(grid, source, at, quick, configured=True, error="", now=None):
    if not configured:
        return {"key": "VESTABOARD", "title": "Set up in Settings",
                "subtitle": "The board's address and token"}
    out = {"key": "VESTABOARD"}
    text = lines(grid)
    if error:
        out["badge"] = {"text": "Offline", "tone": "warn"}
    elif source == "elsewhere":
        out["badge"] = {"text": "From the app", "tone": "accent"}
    out["title"] = text[0].title() if text else summary(grid)
    out["rows"] = [{"label": t.title(), "value": ""} for t in text[1:3]]
    out["subtitle"] = status_line(source, at, now) if at else ""
    actions = [{"id": "quick:" + q["id"], "icon": "push_pin", "label": q["name"][:14].rstrip()} for q in quick[:2]]
    actions.append({"id": "clear", "icon": "clear"})
    out["actions"] = actions
    return out


SAMPLE_CHIP = {"key": "BOARD", "value": "Dinner At 7"}
SAMPLE_PANEL = {"key": "VESTABOARD", "title": "Happy Bday Sam!", "rows": [{"label": "Love You", "value": ""}],
                "subtitle": "Sent from PiHome  -  2 min ago",
                "actions": [{"id": "quick:q1", "icon": "push_pin", "label": "Dinner's ready"},
                            {"id": "clear", "icon": "clear"}]}

# Automations: "When someone changes the board from the Vestaboard app".
CHANGE_TRIGGERS = {"elsewhere": "Is changed from the Vestaboard app"}


def describe_change_rule(rule):
    return "The Vestaboard is changed from its app"
