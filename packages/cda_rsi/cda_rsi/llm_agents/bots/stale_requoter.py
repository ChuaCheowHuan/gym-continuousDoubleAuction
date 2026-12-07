"""Keeps one bid and one offer about two ticks from the mid, and requotes when they go stale.

Family: market_making. If it has no bid it bids two ticks out, no offer it offers two ticks
out; if its bid or offer has drifted more than four ticks from the mid it cancels that side.
"""


class Bot:
    def reset(self, seed):
        self.t = 0

    def act(self, view):
        self.t += 1
        bids = [o for o in view["orders"] if o[0] > 0]
        asks = [o for o in view["orders"] if o[0] < 0]
        if any(abs(o[1]) > 4 for o in bids):
            return {"action": "cancel_buys"}
        if any(abs(o[1]) > 4 for o in asks):
            return {"action": "cancel_sells"}
        pos = view["position"]
        if not bids and pos < 40:
            return {"action": "buy", "order": "limit", "ticks": 2, "offset": "join"}
        if not asks and pos > -40:
            return {"action": "sell", "order": "limit", "ticks": 2, "offset": "join"}
        return {"action": "pass"}
