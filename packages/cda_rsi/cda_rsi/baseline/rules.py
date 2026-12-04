"""The baseline seats. Each is an evaluator `Policy` (`reset(seed)`, `act(env, index, obs)`).

They are defined here, outside the frozen evaluator, and are seated only by this package's
unofficial scorer (`score.py`) and dataset builder (`dataset.py`). The evaluator itself never
builds them: making one an official seat is Approval 1 of the priorities plan.

Every rule trades market orders of a fixed number of `contracts`, keeps `|position|` within
`max_position`, and in its last `flatten_last` steps only reduces the position. In a settled
market (`terminal_valuation: "settlement"`) flattening is optional, since the position is paid
at the fundamental; under liquidation it is not.
"""

from __future__ import annotations

import json
from typing import Any, Dict

import numpy as np

from cda_rsi.baseline.public import PublicView, contracts_to_size
from cda_rsi.evaluator.opponents import BUY_MARKET, PASS, SELL_MARKET, Policy, action


class _Rule(Policy):
    kind = "rule"

    def __init__(self, contracts: int = 6, max_position: int = 200, flatten_last: int = 0):
        self.contracts = int(contracts)
        self.max_position = int(max_position)
        self.flatten_last = int(flatten_last)
        self.view = PublicView()

    def reset(self, seed):
        self.view.reset()

    def _order(self, env, state: Dict[str, Any], want: int) -> Dict[str, Any]:
        """A market order in direction `want` (+1 buy, -1 sell, 0 none), within the limits."""
        pos = state["position"]
        if 0 < state["steps_left"] <= self.flatten_last:
            want = -int(np.sign(pos)) if pos else 0
            size = min(self.contracts, abs(pos))
        else:
            room = self.max_position - pos if want > 0 else self.max_position + pos
            size = min(self.contracts, max(0, room))
        if want == 0 or size < 1:
            return action(PASS)
        side = BUY_MARKET if want > 0 else SELL_MARKET
        return action(side, size=contracts_to_size(env, size))


class Oracle(_Rule):
    """Trades on the hidden fundamental: the ceiling, not a candidate (it reads `env.exogenous`).

    Buys when the expected settlement value is at least `threshold` ticks above the ask, sells on
    the mirror; the same rule as Phase 1's informed seat, in contracts. Passes in a market
    without a fundamental.
    """

    kind = "oracle"

    def __init__(self, threshold: float = 1.0, **kw):
        super().__init__(**kw)
        self.threshold = float(threshold)

    def act(self, env, index, obs):
        state = self.view.observe(env, index)
        exo = getattr(env, "exogenous", None)
        if exo is None:
            return action(PASS)
        value = exo.expected_settlement(env, exo.value)
        edge = self.threshold * state["tick"]
        want = 0
        if state["ask"] is not None and value - state["ask"] >= edge:
            want = 1
        elif state["bid"] is not None and state["bid"] - value >= edge:
            want = -1
        return self._order(env, state, want)


class LargePrint(_Rule):
    """Follows large prints: buys after net buying in prints above `large` contracts.

    The signal is the signed volume of other traders' prints larger than `large` contracts over
    the last `window` steps; at `trigger` contracts or more it buys, at `-trigger` or less it
    sells. The hypothesis (plan P1, option B): background informed orders are larger than noise
    orders, so large-print flow carries the mispricing.
    """

    kind = "large_print"

    def __init__(self, large: float = 10, window: int = 4, trigger: float = 1.0, **kw):
        super().__init__(**kw)
        self.view = PublicView(large=large)
        self.window = int(window)
        self.trigger = float(trigger)

    def act(self, env, index, obs):
        state = self.view.observe(env, index)
        signal = self.view.tape.window(self.window, large=True)
        want = 1 if signal >= self.trigger else -1 if signal <= -self.trigger else 0
        return self._order(env, state, want)


class Predictor(_Rule):
    """Trades a ridge model's predicted mispricing (expected settlement minus mid, in ticks).

    Buys when the predicted value (mid plus the prediction) is at least `threshold` ticks above
    the ask, sells on the mirror. `model` is what `dataset.fit` returns (or its JSON path).
    """

    kind = "predictor"

    def __init__(self, model: Any = None, threshold: float = 1.0, **kw):
        super().__init__(**kw)
        if isinstance(model, str):
            with open(model) as fh:
                model = json.load(fh)
        if model is None:
            raise ValueError("predictor needs a fitted model (dataset.fit)")
        self.model = model
        self.threshold = float(threshold)
        if list(model["features"]) != list(PublicView.FEATURES):
            raise ValueError("the model was fitted on other features than PublicView.FEATURES")
        self._mu = np.asarray(model["mu"])
        self._sd = np.asarray(model["sd"])
        self._w = np.asarray(model["w"])
        self._b = float(model["intercept"])

    def predict(self) -> float:
        return float(((self.view.vector() - self._mu) / self._sd) @ self._w + self._b)

    def act(self, env, index, obs):
        state = self.view.observe(env, index)
        value = state["mid"] + self.predict() * state["tick"]
        edge = self.threshold * state["tick"]
        want = 0
        if state["ask"] is not None and value - state["ask"] >= edge:
            want = 1
        elif state["bid"] is not None and state["bid"] - value >= edge:
            want = -1
        return self._order(env, state, want)


RULES = {cls.kind: cls for cls in (Oracle, LargePrint, Predictor)}
#: The rules that read only public data; `Oracle` reads the fundamental.
PUBLIC = ("large_print", "predictor")


def build(spec: Dict[str, Any]) -> Policy:
    """A seat from a spec: `{"kind": <rule>, "params": {...}}`, or any evaluator scripted kind."""
    kind = spec["kind"]
    if kind in RULES:
        return RULES[kind](**(spec.get("params") or {}))
    from cda_rsi.evaluator import panel as panel_mod

    return panel_mod.build_policy(spec, deterministic=False)


def describe(spec: Dict[str, Any]) -> str:
    params = dict(spec.get("params") or {})
    if isinstance(params.get("model"), dict):
        params["model"] = "<fitted>"
    inner = ",".join(f"{k}={v}" for k, v in sorted(params.items()))
    return f"{spec['kind']}({inner})"


def spec(kind: str, **params) -> Dict[str, Any]:
    if kind not in RULES:
        raise ValueError(f"unknown baseline {kind!r}; known: {sorted(RULES)}")
    return {"name": kind, "kind": kind, "params": params}
