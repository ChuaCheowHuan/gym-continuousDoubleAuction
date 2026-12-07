"""Takes liquidity when the top of the book is lopsided.

Family: book. Imbalance of the top two levels' volume, (bids - asks) / (bids + asks). Above
+0.6 it buys with a market order, below -0.6 it sells, then waits 5 steps. Within 30 contracts.
"""


class Bot:
    def reset(self, seed):
        self.wait = 0

    def act(self, view):
        if self.wait > 0:
            self.wait -= 1
            return {"action": "pass"}
        b = sum(s for _, s in view["bids"][:2])
        a = sum(s for _, s in view["asks"][:2])
        if b + a == 0:
            return {"action": "pass"}
        imb = (b - a) / (b + a)
        pos = view["position"]
        if imb > 0.6 and pos < 30:
            self.wait = 5
            return {"action": "buy", "order": "market"}
        if imb < -0.6 and pos > -30:
            self.wait = 5
            return {"action": "sell", "order": "market"}
        return {"action": "pass"}
