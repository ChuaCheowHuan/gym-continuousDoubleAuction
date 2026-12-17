"""Joins bursts of trading: many prints in one step, mostly one way.

Family: tape. When at least 3 prints by others arrived in the last step and three quarters of
them were on one side, it trades that way with a market order. It then flattens with limit
orders at the touch after 12 steps.
"""


class Bot:
    def reset(self, seed):
        self.since = 0

    def act(self, view):
        self.since += 1
        last = [q for q, _, age, own in view["prints"] if age == 0 and not own]
        pos = view["position"]
        if len(last) >= 3:
            ups = sum(1 for q in last if q > 0)
            if ups * 4 >= 3 * len(last) and pos < 30:
                self.since = 0
                return {"action": "buy", "order": "market"}
            if (len(last) - ups) * 4 >= 3 * len(last) and pos > -30:
                self.since = 0
                return {"action": "sell", "order": "market"}
        if self.since > 12 and pos:
            return {"action": "sell" if pos > 0 else "buy", "order": "limit", "ticks": 0}
        return {"action": "pass"}
