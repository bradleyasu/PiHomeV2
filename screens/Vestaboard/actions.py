"""Vestaboard in the "Then" step of an automation (util/screenactions.py).

Type a message (a keyboard opens), show a saved quick message, put back what a
timed message replaced, or clear the board. The pure part takes plain data and
is tested in tests/test_model.py.
"""

from screens.Vestaboard import vbmodel as m

# A tile that asks for the words on the keyboard.
MESSAGE_ASK = {"field": "text", "kind": "text", "title": "What should the board say?",
               "max": 120, "verb": "Type it", "label": "{n}",
               "description": 'Show "{n}" on the Vestaboard'}


def _service():
    from screens.Vestaboard.services.vb_service import VESTABOARD
    return VESTABOARD


def build_choices(quick):
    out = [{"label": "Show a message", "verb": "Type it", "glyph": "sms",
            "event": {"type": "vestaboard_message", "text": ""},
            "description": "Show words on the Vestaboard", "ask": dict(MESSAGE_ASK)},
           {"label": "Show it for 15 min", "verb": "Then put back", "glyph": "restore",
            "event": {"type": "vestaboard_message", "text": "", "minutes": 15},
            "description": "Show words, then put back what was there",
            "ask": dict(MESSAGE_ASK, description='Show "{n}" for 15 min')}]
    for q in quick or []:
        out.append({"label": q["name"], "verb": "Quick message", "glyph": "push_pin",
                    "event": {"type": "vestaboard_quick", "id": q["id"], "name": q["name"]},
                    "description": 'Show the "%s" quick message' % q["name"]})
    out.append({"label": "Celebrate", "verb": "Rainbow border", "glyph": "celebration",
                "event": {"type": "vestaboard_message", "text": "", "border": "rainbow"},
                "description": "Words with a rainbow down both sides",
                "ask": dict(MESSAGE_ASK, description='Celebrate: "{n}"')})
    out.append({"label": "Put it back", "verb": "Undo a timed message", "glyph": "undo",
                "event": {"type": "vestaboard_restore"},
                "description": "Put back what was on the Vestaboard"})
    out.append({"label": "Clear the board", "verb": "All blank", "glyph": "clear",
                "event": {"type": "vestaboard_clear"}, "description": "Clear the Vestaboard"})
    return out


def choices():
    return build_choices(_service().quick)


def describe(event):
    return m.describe_message(event)
