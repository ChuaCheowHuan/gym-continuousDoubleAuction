"""Market maker that quotes against the recent order flow.

Family: market_making. Sums the signs of other traders' prints over the last 8 steps. After
net buying it offers at the touch and bids three ticks down (it expects to sell into the
buyers); after net selling the mirror; otherwise it quotes one tick out. Cancels a side every
9 steps.
"""


class Bot:
    def reset(self, seed):
        self.t = 0

    def act(self, view):
        self.t += 1
        if self.t % 9 == 0:
            return {"action": "cancel_buys" if (self.t // 9) % 2 else "cancel_sells"}
        flow = 0
        for qty, _, age, own in view["prints"]:
            if not own and age < 8:
                flow += 1 if qty > 0 else -1
        side = "buy" if self.t % 2 else "sell"
        pos = view["position"]
        if abs(pos) > 40:
            side = "sell" if pos > 0 else "buy"
        if flow >= 2:
            ticks = 0 if side == "sell" else 3
        elif flow <= -2:
            ticks = 0 if side == "buy" else 3
        else:
            ticks = 1
        return {"action": side, "order": "limit", "ticks": ticks, "offset": "join"}
