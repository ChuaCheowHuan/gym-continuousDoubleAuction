"""Counts up and down moves of the mid; trades with a clear majority.

Family: trend. Over the last 16 mid changes, if at least 10 of the non-zero ones are up it
buys with a market order, at least 10 down it sells; then it waits 6 steps. It keeps within
25 contracts.
"""

from collections import deque


class Bot:
    def reset(self, seed):
        self.moves = deque(maxlen=16)
        self.prev = None
        self.wait = 0

    def act(self, view):
        mid = view["mid"]
        if self.prev is not None and mid != self.prev:
            self.moves.append(1 if mid > self.prev else -1)
        self.prev = mid
        if self.wait > 0:
            self.wait -= 1
            return {"action": "pass"}
        ups = sum(1 for m in self.moves if m > 0)
        downs = len(self.moves) - ups
        pos = view["position"]
        if ups >= 10 and pos < 25:
            self.wait = 6
            return {"action": "buy", "order": "market"}
        if downs >= 10 and pos > -25:
            self.wait = 6
            return {"action": "sell", "order": "market"}
        return {"action": "pass"}
