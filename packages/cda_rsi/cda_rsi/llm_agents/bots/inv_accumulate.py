"""Builds a position in the first third of the episode and unwinds it in the last third.

Family: inventory. The direction is drawn at reset. It adds with passive limit orders one tick
out until it holds 30 contracts, holds through the middle, and from two thirds of the way
through works back to flat at the touch.
"""

import numpy as np


class Bot:
    def reset(self, seed):
        self.dir = 1 if np.random.default_rng(seed).random() < 0.5 else -1
        self.total = None

    def act(self, view):
        left = view["steps_left"]
        if self.total is None:
            self.total = max(1, left)
        done = 1.0 - left / self.total
        pos = view["position"]
        side = "buy" if self.dir > 0 else "sell"
        if done < 1 / 3 and abs(pos) < 30:
            return {"action": side, "order": "limit", "ticks": 1, "offset": "join"}
        if done > 2 / 3 and pos:
            return {"action": "sell" if pos > 0 else "buy", "order": "limit", "ticks": 0}
        return {"action": "pass"}
