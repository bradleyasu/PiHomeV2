"""Hex automations: when a game ends, run an event.

Any game, or only when a person (or PiHome) wins. Values for the action:
$winner, $loser, $moves, $size, $minutes. Kivy-free; tests in tests/.
"""

from util.phlog import PIHOME_LOGGER
from util.rulestore import RuleStore

KEY = "hexgame"
WINNERS = {"": "Anyone wins", "person": "A person wins", "pihome": "PiHome wins"}


def wants(rule, winner_kind):
    want = str(rule.get("winner") or "")
    return not want or want == winner_kind


def describe(rule):
    want = str(rule.get("winner") or "")
    if want == "person":
        return "A person wins a game of Hex"
    if want == "pihome":
        return "PiHome wins a game of Hex"
    return "A game of Hex ends"


def validate(rule):
    rule["winner"] = str(rule.get("winner") or "")
    if rule["winner"] not in WINNERS:
        return "winner must be one of: " + ", ".join(repr(k) for k in WINNERS)
    return None


RULES = RuleStore(
    key=KEY, label="Hex", path="cache/hexgame_rules.json", describe=describe,
    create_event="hexgame_alert", owner="screens.HexGame.hexgame",
    examples=[{"winner": "", "event": {"type": "toast", "title": "Hex", "icon": "emoji_events",
                              "message": "$winner beat $loser in $moves moves", "level": "success"}},
              {"winner": "person", "event": {"type": "sfx", "name": "success"}}],
)


def values(game):
    return {"winner": game.name(game.winner), "loser": game.name(game.loser()),
            "moves": str(len(game.history)), "size": "%dx%d" % (game.size, game.size),
            "minutes": str(game.minutes())}


def on_game_over(game):
    """Called once when a game is won. Returns how many rules fired."""
    kind = game.kind(game.winner)
    fired = 0
    for rule in RULES.list()["body"]["rules"]:
        if wants(rule, kind) and RULES.fire(rule, values(game)):
            fired += 1
    if fired:
        PIHOME_LOGGER.info(f"Hex: {fired} automation(s) for {game.name(game.winner)}'s win")
    return fired
