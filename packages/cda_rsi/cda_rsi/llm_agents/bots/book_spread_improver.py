"""Improves the touch by one tick when the spread is wide, then pulls the order.

Family: book. With a spread of three ticks or more it steps one tick inside on alternating
sides (an aggressive offset at the touch). On the next step it cancels that side if its order
is still resting.
"""


class Bot:
    def reset(self, seed):
        self.t = 0
        self.pending = None

    def act(self, view):
        self.t += 1
        if self.pending is not None:
            side = self.pending
            self.pending = None
            if any(o[0] == (1 if side == "buy" else -1) for o in view["orders"]):
                return {"action": "cancel_buys" if side == "buy" else "cancel_sells"}
        spread = view["spread_ticks"]
        if spread is None or spread < 3:
            return {"action": "pass"}
        pos = view["position"]
        side = "buy" if self.t % 2 else "sell"
        if abs(pos) > 30:
            side = "sell" if pos > 0 else "buy"
        self.pending = side
        return {"action": side, "order": "limit", "ticks": 0, "offset": "aggressive"}
