"""Trend follower on two moving averages of the mid.

Family: trend. Keeps a fast (alpha 0.25) and a slow (alpha 0.05) exponential average of the
mid. When the fast one is more than half a tick above the slow one it buys with a market
order, below by as much it sells, at most every third step and within 30 contracts.
"""


class Bot:
    def reset(self, seed):
        self.fast = None
        self.slow = None
        self.cool = 0

    def act(self, view):
        mid, tick = view["mid"], view["tick"]
        if self.fast is None:
            self.fast = self.slow = mid
        self.fast += 0.25 * (mid - self.fast)
        self.slow += 0.05 * (mid - self.slow)
        self.cool -= 1
        if self.cool > 0:
            return {"action": "pass"}
        gap = (self.fast - self.slow) / tick
        pos = view["position"]
        if gap > 0.5 and pos < 30:
            self.cool = 3
            return {"action": "buy", "order": "market"}
        if gap < -0.5 and pos > -30:
            self.cool = 3
            return {"action": "sell", "order": "market"}
        return {"action": "pass"}
