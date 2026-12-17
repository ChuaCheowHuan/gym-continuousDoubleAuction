"""Fades a fast move: after the mid moves 3 ticks in 4 steps, trades against it once.

Family: mean_reversion. The fade is a market order. It then holds for 16 steps and works the
position back to flat with limit orders at the touch.
"""

from collections import deque


class Bot:
    def reset(self, seed):
        self.mids = deque(maxlen=5)
        self.hold = 0

    def act(self, view):
        self.mids.append(view["mid"])
        pos = view["position"]
        if self.hold > 0:
            self.hold -= 1
            return {"action": "pass"}
        if len(self.mids) == 5:
            move = (self.mids[-1] - self.mids[0]) / view["tick"]
            if move >= 3 and pos > -30:
                self.hold = 16
                return {"action": "sell", "order": "market"}
            if move <= -3 and pos < 30:
                self.hold = 16
                return {"action": "buy", "order": "market"}
        if pos:
            return {"action": "sell" if pos > 0 else "buy", "order": "limit", "ticks": 0}
        return {"action": "pass"}
