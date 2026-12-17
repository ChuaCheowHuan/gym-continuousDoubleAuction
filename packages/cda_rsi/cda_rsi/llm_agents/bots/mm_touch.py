"""Market maker that joins the touch when the spread pays for it.

Family: market_making. With a spread of two ticks or more it joins the best bid or ask,
alternating; with a one-tick spread it backs off one tick. Past 30 contracts it quotes only the
side that reduces the position. Cancels both sides every 16 steps, one per step.
"""


class Bot:
    def reset(self, seed):
        self.t = 0

    def act(self, view):
        self.t += 1
        k = self.t % 16
        if k == 0:
            return {"action": "cancel_buys"}
        if k == 1 and self.t > 1:
            return {"action": "cancel_sells"}
        pos = view["position"]
        spread = view["spread_ticks"]
        ticks = 0 if spread is not None and spread >= 2 else 1
        if pos > 30:
            return {"action": "sell", "order": "limit", "ticks": 0, "offset": "join"}
        if pos < -30:
            return {"action": "buy", "order": "limit", "ticks": 0, "offset": "join"}
        side = "buy" if self.t % 2 else "sell"
        return {"action": side, "order": "limit", "ticks": ticks, "offset": "join"}
