"""Breakout trader: buys a new 32-step high of the mid, sells a new low.

Family: trend. On a breakout it trades once with an aggressive limit order at the touch, then
waits 8 steps. Holding a position against the last breakout for 64 steps, it flattens with
passive limit orders.
"""

from collections import deque


class Bot:
    def reset(self, seed):
        self.mids = deque(maxlen=32)
        self.wait = 0
        self.last = 0
        self.held = 0

    def act(self, view):
        mid = view["mid"]
        full = len(self.mids) == 32
        hi = max(self.mids) if self.mids else mid
        lo = min(self.mids) if self.mids else mid
        self.mids.append(mid)
        pos = view["position"]
        self.held = self.held + 1 if pos else 0
        if self.wait > 0:
            self.wait -= 1
            return {"action": "pass"}
        if full and mid > hi and pos < 40:
            self.wait, self.last = 8, 1
            return {"action": "buy", "order": "limit", "ticks": 0, "offset": "aggressive"}
        if full and mid < lo and pos > -40:
            self.wait, self.last = 8, -1
            return {"action": "sell", "order": "limit", "ticks": 0, "offset": "aggressive"}
        if self.held > 64 and pos:
            return {"action": "sell" if pos > 0 else "buy", "order": "limit", "ticks": 1}
        return {"action": "pass"}
