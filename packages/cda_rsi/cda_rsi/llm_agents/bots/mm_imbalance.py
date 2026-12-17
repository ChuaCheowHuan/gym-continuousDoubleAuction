"""Market maker that leans its quotes toward the heavier side of the book.

Family: market_making. Compares the volume of the top three levels each side. When bids are
heavier it quotes its bid at the touch and its ask two ticks out, and the mirror when asks are
heavier; with a balanced book it quotes one tick out on both. Cancels a side every 12 steps.
"""


def depth(levels, n=3):
    return sum(size for _, size in levels[:n])


class Bot:
    def reset(self, seed):
        self.t = 0

    def act(self, view):
        self.t += 1
        if self.t % 12 == 0:
            return {"action": "cancel_buys" if (self.t // 12) % 2 else "cancel_sells"}
        b, a = depth(view["bids"]), depth(view["asks"])
        total = b + a
        imb = (b - a) / total if total else 0.0
        side = "buy" if self.t % 2 else "sell"
        pos = view["position"]
        if abs(pos) > 40:
            side = "sell" if pos > 0 else "buy"
        if imb > 0.2:
            ticks = 0 if side == "buy" else 2
        elif imb < -0.2:
            ticks = 0 if side == "sell" else 2
        else:
            ticks = 1
        return {"action": side, "order": "limit", "ticks": ticks, "offset": "join"}
