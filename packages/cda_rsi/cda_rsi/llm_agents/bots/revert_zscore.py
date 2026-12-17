"""Mean reversion on the z-score of the mid over 48 steps.

Family: mean_reversion. Above +1.5 standard deviations it offers at the touch, below -1.5 it
bids at the touch; inside +-0.3 it works its position back toward flat one tick out.
"""

import math
from collections import deque


class Bot:
    def reset(self, seed):
        self.mids = deque(maxlen=48)

    def act(self, view):
        mid = view["mid"]
        self.mids.append(mid)
        n = len(self.mids)
        if n < 16:
            return {"action": "pass"}
        mean = sum(self.mids) / n
        var = sum((m - mean) ** 2 for m in self.mids) / n
        sd = math.sqrt(var)
        if sd <= 0:
            return {"action": "pass"}
        z = (mid - mean) / sd
        pos = view["position"]
        if z > 1.5 and pos > -40:
            return {"action": "sell", "order": "limit", "ticks": 0, "offset": "join"}
        if z < -1.5 and pos < 40:
            return {"action": "buy", "order": "limit", "ticks": 0, "offset": "join"}
        if abs(z) < 0.3 and pos:
            return {"action": "sell" if pos > 0 else "buy", "order": "limit", "ticks": 1}
        return {"action": "pass"}
