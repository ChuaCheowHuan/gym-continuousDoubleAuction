"""Market maker that widens the side that would grow its inventory.

Family: market_making. Quotes one side per step, alternating, two ticks from the reference.
Each 15 contracts of inventory move the growing side one tick further out and the reducing
side one tick in. Cancels one side every 10 steps.
"""

import numpy as np


class Bot:
    def reset(self, seed):
        self.rng = np.random.default_rng(seed)
        self.t = 0

    def act(self, view):
        self.t += 1
        if self.t % 10 == 0:
            return {"action": "cancel_buys" if (self.t // 10) % 2 else "cancel_sells"}
        pos = view["position"]
        lean = int(abs(pos) // 15)
        side = "buy" if self.t % 2 else "sell"
        grows = (side == "buy" and pos > 0) or (side == "sell" and pos < 0)
        ticks = 2 + lean if grows else max(0, 2 - lean)
        return {"action": side, "order": "limit", "ticks": min(ticks, 8), "offset": "join"}
