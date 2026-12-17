"""hexgame_alert / hexgame_alerts_list / hexgame_alert_remove: run an event
when a game of Hex ends (anyone wins, a person wins, or PiHome wins)."""

from screens.HexGame import hexrules as hr
from util.ruleevents import rule_events


def _fields(td):
    return {"winner": td("option", False, "Who has to win", options=dict(hr.WINNERS), label="When",
                         default="")}


HexAlert, HexAlertsList, HexAlertRemove = rule_events(
    "hexgame", lambda: hr.RULES, _fields, validate=hr.validate,
    doc="Run an event when a game of Hex ends. winner: '' (anyone), 'person' or 'pihome'. "
        "$winner, $loser, $moves, $size, $minutes.")
