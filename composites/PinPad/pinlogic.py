"""PIN entry rules, Kivy-free (tested in test_pinlogic.py).

The PIN is checked as soon as as many digits as it has are in: there is no
tick button. A wrong PIN clears the entry.
"""

MORE, OK, WRONG = "more", "ok", "wrong"
MAX_LEN = 12

# The keypad, row by row; the knob walks it in this order.
KEYS = ("1", "2", "3", "4", "5", "6", "7", "8", "9", "cancel", "0", "delete")


class PinEntry:
    def __init__(self, pin):
        self.pin = str(pin or "").strip()
        self.code = ""
        self.wrong_count = 0

    @property
    def length(self):
        return max(1, min(len(self.pin), MAX_LEN))

    def add(self, digit):
        if not str(digit).isdigit() or len(self.code) >= self.length:
            return MORE
        self.code += str(digit)
        if len(self.code) < self.length:
            return MORE
        if self.code == self.pin:
            return OK
        self.code = ""
        self.wrong_count += 1
        return WRONG

    def delete(self):
        self.code = self.code[:-1]


def knob_focus(current, direction, count=len(KEYS)):
    """The key the knob moves to; the first turn lands on the first key."""
    if current is None or current < 0:
        return 0
    return max(0, min(count - 1, current + direction))


# "Stay unlocked" setting: after a correct PIN, PIN screens open without
# asking again for this long.
GRACE_OPTIONS = {"Off": 0, "1 minute": 60, "5 minutes": 300, "15 minutes": 900}


def grace_seconds(option):
    return GRACE_OPTIONS.get(str(option or "").strip(), 0)


class UnlockWindow:
    """Remembers a correct PIN for a while. A changed PIN ends the window."""

    def __init__(self):
        self._until = 0.0
        self._pin = None

    def unlocked(self, pin, now):
        return self._pin == pin and now < self._until

    def start(self, pin, seconds, now):
        self._pin, self._until = pin, now + max(0, seconds)

    def end(self):
        self._until = 0.0
