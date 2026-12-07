"""Leans toward the side of the book that is thin within 5 ticks of the mid.

Family: book. When the asks within 5 ticks hold under half the bids' volume, it bids at the
touch (it expects the price to lift); the mirror for thin bids. Otherwise it cancels its
quotes now and then and waits.
"""


def near(levels, ticks=5):
    return sum(s for d, s in levels if d <= ticks)


class Bot:
    def reset(self, seed):
        self.t = 0

    def act(self, view):
        self.t += 1
        b, a = near(view["bids"]), near(view["asks"])
        pos = view["position"]
        if a * 2 < b and pos < 40:
            return {"action": "buy", "order": "limit", "ticks": 0, "offset": "join"}
        if b * 2 < a and pos > -40:
            return {"action": "sell", "order": "limit", "ticks": 0, "offset": "join"}
        if self.t % 7 == 0:
            return {"action": "cancel_buys" if (self.t // 7) % 2 else "cancel_sells"}
        return {"action": "pass"}
