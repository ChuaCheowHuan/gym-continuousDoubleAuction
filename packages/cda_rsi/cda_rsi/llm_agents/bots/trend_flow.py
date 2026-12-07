"""Follows the direction of other traders' prints, counted by number, not size.

Family: trend. Counts buyer- minus seller-initiated prints by others in the last 6 steps. At
three or more net in one direction it joins it with an aggressive limit order; a cooldown of
4 steps follows. Near the end of the episode it only reduces.
"""


class Bot:
    def reset(self, seed):
        self.cool = 0

    def act(self, view):
        self.cool -= 1
        pos = view["position"]
        if view["steps_left"] < 40:
            if pos > 0:
                return {"action": "sell", "order": "limit", "ticks": 0, "offset": "join"}
            if pos < 0:
                return {"action": "buy", "order": "limit", "ticks": 0, "offset": "join"}
            return {"action": "pass"}
        if self.cool > 0:
            return {"action": "pass"}
        net = 0
        for qty, _, age, own in view["prints"]:
            if not own and age < 6:
                net += 1 if qty > 0 else -1
        if net >= 3 and pos < 35:
            self.cool = 4
            return {"action": "buy", "order": "limit", "ticks": 0, "offset": "aggressive"}
        if net <= -3 and pos > -35:
            self.cool = 4
            return {"action": "sell", "order": "limit", "ticks": 0, "offset": "aggressive"}
        return {"action": "pass"}
