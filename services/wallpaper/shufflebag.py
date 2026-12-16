"""A shuffled deck of names (Kivy-free): every name comes up once, in random
order, before any repeats; then it reshuffles, never starting the new round
with the name the last one ended on. Names added mid-round join it; removed
names are skipped."""

import random


class ShuffleBag:
    def __init__(self, rng=None):
        self._rng = rng or random.Random()
        self._left = []          # still to come this round
        self._seen = set()       # dealt this round
        self.last = None

    def next(self, names):
        """The next name from ``names`` (the current list), or None if empty."""
        names = list(dict.fromkeys(names))
        if not names:
            return None
        current = set(names)
        self._left = [n for n in self._left if n in current]
        self._seen &= current
        fresh = [n for n in names if n not in self._seen and n not in self._left]
        if fresh:
            self._left.extend(fresh)
            self._rng.shuffle(self._left)
        if not self._left:
            self._seen = set()
            self._left = list(names)
            self._rng.shuffle(self._left)
            if len(self._left) > 1 and self._left[0] == self.last:
                self._left.append(self._left.pop(0))
        name = self._left.pop(0)
        self._seen.add(name)
        self.last = name
        return name
