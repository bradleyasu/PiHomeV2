"""What an alert says and how it behaves, without Kivy.

An alert is a sheet that rises from the bottom (questions, errors, warnings),
or, when it only says OK and is news (info, success), a card that drops in at
the top and leaves the screen usable. ``msgbox.py`` draws them from this.
"""

ERROR, WARNING, INFO, SUCCESS = 0, 1, 2, 3
OK, YES_NO = 0, 1

SHEET, BANNER = "sheet", "banner"

LEVEL_KEYS = {ERROR: "danger", WARNING: "warn", INFO: "info", SUCCESS: "good"}
LEVEL_GLYPHS = {ERROR: "error", WARNING: "warning", INFO: "info", SUCCESS: "check_circle"}

_LEVEL_NAMES = {
    "error": ERROR, "danger": ERROR,
    "warning": WARNING, "warn": WARNING,
    "info": INFO,
    "success": SUCCESS, "done": SUCCESS, "good": SUCCESS,
}
_BUTTON_NAMES = {"ok": OK, "yes_no": YES_NO, "yesno": YES_NO, "yes/no": YES_NO}

MAX_TITLE = 60
MAX_MESSAGE = 320
MAX_LABEL = 22
MAX_SOURCE = 40


def ascii_text(text, limit=None):
    """Nunito only draws ASCII: swap the usual offenders, drop the rest."""
    s = str(text if text is not None else "")
    for a, b in (("—", "-"), ("–", "-"), ("‘", "'"), ("’", "'"),
                 ("“", '"'), ("”", '"'), ("…", "..."), ("•", "*"),
                 ("°", " deg"), ("→", "->")):
        s = s.replace(a, b)
    s = "".join(ch for ch in s if ch == "\n" or 32 <= ord(ch) < 127).strip()
    if limit and len(s) > limit:
        s = s[:limit - 3].rstrip() + "..."
    return s


def level_of(value):
    """0-3, a numeric string, or a name ("warning", "done"...). Default info."""
    if isinstance(value, bool):
        return INFO
    if isinstance(value, (int, float)):
        return int(value) if int(value) in LEVEL_KEYS else INFO
    s = str(value or "").strip().lower()
    if s.isdigit():
        return level_of(int(s))
    return _LEVEL_NAMES.get(s, INFO)


def buttons_of(value):
    if isinstance(value, bool):
        return OK
    if isinstance(value, (int, float)):
        return YES_NO if int(value) == YES_NO else OK
    s = str(value or "").strip().lower()
    if s.isdigit():
        return buttons_of(int(s))
    return _BUTTON_NAMES.get(s, OK)


def timeout_answer_of(value):
    """What a question's timeout means: "yes", "no" or "" (just close)."""
    s = str(value or "").strip().lower()
    return s if s in ("yes", "no") else ""


def style_for(level, buttons):
    """News that only says OK drops in at the top; anything else is a sheet."""
    if buttons == OK and level in (INFO, SUCCESS):
        return BANNER
    return SHEET


def button_labels(buttons, yes_label=None, no_label=None):
    """[(answer, label)], quiet first, the main one last."""
    yes = ascii_text(yes_label, MAX_LABEL)
    no = ascii_text(no_label, MAX_LABEL)
    if buttons == YES_NO:
        return [("no", no or "No"), ("yes", yes or "Yes")]
    return [("ok", yes or "OK")]


def initial_focus(buttons):
    """The knob starts on the safe answer: No for a question, else OK."""
    return 0


def move_focus(index, direction, count):
    if count <= 0:
        return 0
    return max(0, min(count - 1, index + (1 if direction > 0 else -1)))


def format_left(seconds):
    s = max(0, int(round(seconds)))
    if s >= 3600:
        h, m = divmod(s // 60, 60)
        return "%d hr %d min" % (h, m) if m else "%d hr" % h
    return "%d:%02d" % divmod(s, 60)


def countdown_text(remaining, buttons, answer="", labels=None):
    """'Closes in 0:12', and for a question what then happens."""
    text = "Closes in " + format_left(remaining)
    if buttons == YES_NO and answer:
        named = dict(labels or button_labels(buttons))
        text += ", then " + named.get(answer, answer.capitalize())
    return text


def kicker(source):
    return ascii_text(source, MAX_SOURCE).upper()


def more_text(waiting):
    return "+%d more" % waiting if waiting > 0 else ""


def normalize(title, message, timeout=0, level=INFO, buttons=OK, yes_label=None,
              no_label=None, source=None, timeout_answer=None):
    """Everything the widgets need, cleaned. Pure: safe to test."""
    lvl = level_of(level)
    btns = buttons_of(buttons)
    try:
        secs = max(0.0, float(timeout or 0))
    except (TypeError, ValueError):
        secs = 0.0
    labels = button_labels(btns, yes_label, no_label)
    return {
        "title": ascii_text(title, MAX_TITLE),
        "message": ascii_text(message, MAX_MESSAGE),
        "timeout": secs,
        "level": lvl,
        "level_key": LEVEL_KEYS[lvl],
        "glyph": LEVEL_GLYPHS[lvl],
        "buttons": btns,
        "labels": labels,
        "kicker": kicker(source),
        "answer": timeout_answer_of(timeout_answer) if btns == YES_NO else "",
        "style": style_for(lvl, btns),
    }
