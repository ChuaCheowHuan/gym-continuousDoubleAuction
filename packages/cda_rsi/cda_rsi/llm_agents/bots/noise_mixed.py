"""A noisy trader: random side, mostly market orders, some limit orders a few ticks out.

Family: noise. Each step it trades with probability 0.3; then 60% market orders, the rest
limit orders 1 to 4 ticks out. Past 40 contracts it trades only to reduce.
"""

import numpy as np


class Bot:
    def reset(self, seed):
        self.rng = np.random.default_rng(seed)

    def act(self, view):
        r = self.rng
        if r.random() >= 0.3:
            return {"action": "pass"}
        side = "buy" if r.random() < 0.5 else "sell"
        pos = view["position"]
        if pos > 40:
            side = "sell"
        elif pos < -40:
            side = "buy"
        if r.random() < 0.6:
            return {"action": side, "order": "market"}
        return {"action": side, "order": "limit", "ticks": int(r.integers(1, 5))}
