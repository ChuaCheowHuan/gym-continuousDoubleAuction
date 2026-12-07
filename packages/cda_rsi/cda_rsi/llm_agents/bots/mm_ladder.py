"""Market maker that builds a ladder of quotes one to four ticks deep.

Family: market_making. Walks the ladder 1, 2, 3, 4 ticks, alternating sides, and cancels a
side once it holds more than six resting orders there. With more than 35 contracts it stops
adding to the growing side.
"""


class Bot:
    def reset(self, seed):
        self.t = 0

    def act(self, view):
        self.t += 1
        bids = sum(1 for o in view["orders"] if o[0] > 0)
        asks = sum(1 for o in view["orders"] if o[0] < 0)
        if bids > 6:
            return {"action": "cancel_buys"}
        if asks > 6:
            return {"action": "cancel_sells"}
        side = "buy" if self.t % 2 else "sell"
        pos = view["position"]
        if (side == "buy" and pos > 35) or (side == "sell" and pos < -35):
            return {"action": "pass"}
        rung = 1 + (self.t // 2) % 4
        return {"action": side, "order": "limit", "ticks": rung, "offset": "join"}
