"""Joins a best level whose queue is short, on the side with the shorter queue.

Family: book. If the best bid or best ask holds fewer than 6 contracts it joins the shorter of
the two at the touch; it cancels a side every 6 steps so its orders stay near the top.
"""


class Bot:
    def reset(self, seed):
        self.t = 0

    def act(self, view):
        self.t += 1
        if self.t % 6 == 0:
            return {"action": "cancel_buys" if (self.t // 6) % 2 else "cancel_sells"}
        if not view["bids"] or not view["asks"]:
            return {"action": "pass"}
        qb, qa = view["bids"][0][1], view["asks"][0][1]
        pos = view["position"]
        if min(qb, qa) >= 6:
            return {"action": "pass"}
        side = "buy" if qb <= qa else "sell"
        if (side == "buy" and pos > 35) or (side == "sell" and pos < -35):
            side = "sell" if side == "buy" else "buy"
        return {"action": side, "order": "limit", "ticks": 0, "offset": "join"}
