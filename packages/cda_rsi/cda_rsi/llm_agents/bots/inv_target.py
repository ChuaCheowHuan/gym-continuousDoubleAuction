"""Trades toward a random target position, then flattens before the end.

Family: inventory. The target, from -30 to 30 contracts, is drawn at reset and redrawn every
128 steps. It moves toward it with limit orders at the touch, one tick through when more than
10 contracts away. In the last 64 steps the target is 0.
"""

import numpy as np


class Bot:
    def reset(self, seed):
        self.rng = np.random.default_rng(seed)
        self.target = int(self.rng.integers(-30, 31))
        self.t = 0

    def act(self, view):
        self.t += 1
        if self.t % 128 == 0:
            self.target = int(self.rng.integers(-30, 31))
        target = 0 if view["steps_left"] < 64 else self.target
        gap = target - view["position"]
        if gap == 0:
            return {"action": "pass"}
        offset = "aggressive" if abs(gap) > 10 else "join"
        side = "buy" if gap > 0 else "sell"
        return {"action": side, "order": "limit", "ticks": 0, "offset": offset}
