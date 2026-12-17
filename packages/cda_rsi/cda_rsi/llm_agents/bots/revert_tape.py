"""Fades the last print by another trader with a limit order one tick away.

Family: mean_reversion. A buyer-initiated print brings an offer one tick from the reference,
a seller-initiated one a bid. Each print is faded once. Every 20 steps it cancels a side.
"""


class Bot:
    def reset(self, seed):
        self.t = 0

    def act(self, view):
        self.t += 1
        if self.t % 20 == 0:
            return {"action": "cancel_buys" if (self.t // 20) % 2 else "cancel_sells"}
        pos = view["position"]
        for qty, _, age, own in view["prints"]:
            if own:
                continue
            if age != 0:
                break
            if qty > 0 and pos > -40:
                return {"action": "sell", "order": "limit", "ticks": 1, "offset": "join"}
            if qty < 0 and pos < 40:
                return {"action": "buy", "order": "limit", "ticks": 1, "offset": "join"}
            break
        return {"action": "pass"}
