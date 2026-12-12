"""The baseline seats (Priority 1 of the 2026-12-04 plan): scripted rules a candidate is scored as.

They are evaluator seats (Approval 1, given 2026-12-04), so `score` gives them an official
record under the evaluator's digest, like any panel opponent or trained module. A candidate
spec names one as `{"kind": "oracle" | "large_print" | "predictor" | "gated_predictor",
"params": {...}}`.

Every rule trades market orders of a fixed number of `contracts`, keeps `|position|` within
`max_position`, and in its last `flatten_last` steps only reduces the position. In a settled
market (`terminal_valuation: "settlement"`) flattening is optional, since the position is paid
at the fundamental; under liquidation it is not.

**`oracle` reads the hidden fundamental** (`env.exogenous`): it is the ceiling, never a
candidate. Its record says `reads_hidden_state`, and the sanity gate refuses it.

**Public means public.** `large_print` and `predictor` touch the env only through
`PublicView`: the book (bids, asks and the tape of prints), `env.min_tick`, the mark and last
price, the step counter and horizon, the order-size settings and the seat's own trader. Nothing
else: not `env.exogenous`, not `info`, not another trader's account. `gated_predictor` reads
the same view, plus how many aggressing orders other traders sent each step (a count of the
same prints). cda_rsi's
`tests/test_baseline.py` plays them through an env proxy that raises on any other attribute.

Prints are grouped by aggressing order, the way an exchange's aggregated-trade feed groups the
fills of one taker order (Binance `aggTrade`): one market order that fills against three resting
orders is one print of the summed size. The grouping key is the initiator's trader id, which is
also how a seat recognises, and skips, its own prints.
"""

from __future__ import annotations

from collections import deque
import json
from typing import Any, Deque, Dict, List, Optional, Sequence, Tuple

import numpy as np

from cda_rsi.evaluator.opponents import BUY_MARKET, PASS, SELL_MARKET, Policy, action

#: Rolling windows, in steps, of the flow features (the plan's 1, 4 and 16).
WINDOWS: Tuple[int, ...] = (1, 4, 16)
#: Background noise orders are at most `noise_traders.max_size` (10) contracts; informed ones
#: are larger (gym-CDA docs/31), up to the volume at the touch.
LARGE = 10
#: Book levels per side in the depth imbalance.
DEPTH = 5


def mid_of(env) -> float:
    """The L1 midpoint, else the env's mark (last trade, then a lone quote), else its anchor."""
    bid, ask = env.LOB.get_best_bid(), env.LOB.get_best_ask()
    if bid is not None and ask is not None:
        return (float(bid) + float(ask)) / 2.0
    mark = env.mark_price()
    return float(mark) if mark is not None else float(env.last_price)


def contracts_to_size(env, contracts: int, order_type: str = "market") -> float:
    """The `size` action that gym-CDA turns into `contracts` (clipped to what it can produce).

    gym-CDA: contracts = rint(size * mul) + min_size, size in [0, 1], mul = (max - min) / 2.
    """
    mul = float(env.mkt_size_mul if order_type == "market" else env.limit_size_mul)
    if mul <= 0:
        return 0.0
    return float(np.clip((int(contracts) - int(env.min_size)) / mul, 0.0, 1.0))


def size_to_contracts(env, size: float, order_type: str = "market") -> int:
    mul = float(env.mkt_size_mul if order_type == "market" else env.limit_size_mul)
    return int(np.rint(float(np.clip(size, 0.0, 1.0)) * mul)) + int(env.min_size)


def prints_since(tape, start: int, own_id: Optional[int]) -> List[Tuple[int, float]]:
    """`(trader id, signed size)` per aggressing order in `tape[start:]`, own prints dropped.

    Fills from the same initiator in a row are one order: a seat sends one action per step and
    a background trader one order, so within a step that is exact.
    """
    out: List[Tuple[int, float]] = []
    last_key = None
    for i in range(start, len(tape)):
        rec = tape[i]
        init = rec.get("init_party") or {}
        who = init.get("ID")
        sign = 1.0 if init.get("side") == "bid" else -1.0
        qty = float(rec.get("quantity", 0) or 0)
        key = (who, sign)
        if out and key == last_key:
            out[-1] = (out[-1][0], out[-1][1] + sign * qty)
        else:
            out.append((who, sign * qty))
        last_key = key
    if own_id is not None:
        out = [p for p in out if p[0] != own_id]
    return out


class Tape:
    """Per-step flow from the tape: signed volume of all prints and of large prints, the signed
    count of aggressing orders, and the traded volume (panel version 6: the count and the volume
    make flow features that do not scale with order size)."""

    def __init__(self, large: float = LARGE, keep: int = max(WINDOWS)):
        self.large = float(large)
        self.keep = int(keep)
        self.reset()

    def reset(self) -> None:
        self._tape_id: Optional[int] = None
        self._cursor = 0
        #: Per step: (signed all, signed large, signed count, traded volume).
        self.steps: Deque[Tuple[float, float, float, float]] = deque(maxlen=self.keep)
        #: Other traders' aggressing orders read by the last `update`.
        self.last_count = 0
        self.cum_all = 0.0
        self.cum_large = 0.0
        self.cum_count = 0.0
        self.cum_volume = 0.0

    def update(self, tape, own_id: Optional[int]) -> Tuple[float, float]:
        """Read the prints since the last call; return this step's (signed all, signed large)."""
        if id(tape) != self._tape_id or len(tape) < self._cursor:
            self._tape_id, self._cursor = id(tape), 0
        prints = prints_since(tape, self._cursor, own_id)
        self._cursor = len(tape)
        self.last_count = len(prints)
        signed_all = sum(q for _, q in prints)
        signed_large = sum(q for _, q in prints if abs(q) > self.large)
        signed_count = float(sum(1 if q > 0 else -1 for _, q in prints if q != 0))
        volume = float(sum(abs(q) for _, q in prints))
        self.steps.append((signed_all, signed_large, signed_count, volume))
        self.cum_all += signed_all
        self.cum_large += signed_large
        self.cum_count += signed_count
        self.cum_volume += volume
        return signed_all, signed_large

    def window(self, n: int, large: bool) -> float:
        k = 1 if large else 0
        return float(sum(s[k] for s in list(self.steps)[-n:]))

    def count(self, n: int) -> float:
        """Buy-initiated minus sell-initiated orders over the last `n` steps."""
        return float(sum(s[2] for s in list(self.steps)[-n:]))

    def flow_norm(self, n: int) -> float:
        """Signed volume over traded volume in the last `n` steps, in [-1, 1]; 0 if none."""
        rows = list(self.steps)[-n:]
        vol = sum(s[3] for s in rows)
        return float(sum(s[0] for s in rows) / vol) if vol > 0 else 0.0


class PublicView:
    """One seat's public reading of the env, updated once per step by `observe`."""

    FEATURES: Tuple[str, ...] = (
        *(f"large_{w}" for w in WINDOWS),
        *(f"flow_{w}" for w in WINDOWS),
        "large_cum",
        "flow_cum",
        "touch_imbalance",
        "depth_imbalance",
        "spread_ticks",
        "mid_move_ticks",
        "time_left",
        # Panel version 6: flow that does not scale with order size.
        *(f"count_{w}" for w in WINDOWS),
        "count_cum",
        *(f"flow_norm_{w}" for w in WINDOWS),
        "flow_norm_cum",
    )

    def __init__(self, large: float = LARGE):
        self.tape = Tape(large)
        self.reset()

    def reset(self) -> None:
        self.tape.reset()
        self.first_mid: Optional[float] = None
        self.last: Dict[str, Any] = {}

    def observe(self, env, index: int) -> Dict[str, Any]:
        """Read the book and the prints since the last call; return the step's public state."""
        own = env.traders[index]
        lob = env.LOB
        tick = float(env.min_tick)
        self.tape.update(lob.tape, own.ID)
        bid, ask = lob.get_best_bid(), lob.get_best_ask()
        mid = mid_of(env)
        if self.first_mid is None:
            self.first_mid = mid

        def vols(tree, prices: Sequence) -> List[float]:
            return [float(tree.get_price_list(p).volume) for p in prices[:DEPTH]]

        bids = vols(lob.bids, list(reversed(lob.bids.prices)))
        asks = vols(lob.asks, list(lob.asks.prices))

        def imb(a: float, b: float) -> float:
            return (a - b) / (a + b) if a + b > 0 else 0.0

        horizon = max(1, int(env.episode_horizon))
        feats = {
            **{f"large_{w}": self.tape.window(w, True) for w in WINDOWS},
            **{f"flow_{w}": self.tape.window(w, False) for w in WINDOWS},
            "large_cum": self.tape.cum_large,
            "flow_cum": self.tape.cum_all,
            "touch_imbalance": imb(bids[0] if bids else 0.0, asks[0] if asks else 0.0),
            "depth_imbalance": imb(sum(bids), sum(asks)),
            "spread_ticks": (float(ask) - float(bid)) / tick
            if bid is not None and ask is not None
            else 0.0,
            "mid_move_ticks": (mid - self.first_mid) / tick,
            "time_left": max(0, horizon - int(env.t_step)) / horizon,
            **{f"count_{w}": self.tape.count(w) for w in WINDOWS},
            "count_cum": self.tape.cum_count,
            **{f"flow_norm_{w}": self.tape.flow_norm(w) for w in WINDOWS},
            "flow_norm_cum": self.tape.cum_all / self.tape.cum_volume
            if self.tape.cum_volume > 0
            else 0.0,
        }
        self.last = {
            "features": feats,
            "mid": mid,
            "bid": None if bid is None else float(bid),
            "ask": None if ask is None else float(ask),
            "tick": tick,
            "position": int(own.acc.net_position),
            "steps_left": max(0, horizon - int(env.t_step)),
        }
        return self.last

    def vector(self, names: Optional[Sequence[str]] = None) -> np.ndarray:
        """The features in `names` order (default `FEATURES`)."""
        f = self.last["features"]
        return np.array([f[k] for k in (names or self.FEATURES)], dtype=np.float64)


# --- the seats ----------------------------------------------------------------------------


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
        # A model names its features; they are read by name, so a model fitted before a
        # feature was added (panel version 5's, 13 features) plays exactly as it did.
        self._names = tuple(model["features"])
        unknown = sorted(set(self._names) - set(PublicView.FEATURES))
        if unknown:
            raise ValueError(f"the model uses features PublicView does not have: {unknown}")
        self._mu = np.asarray(model["mu"])
        self._sd = np.asarray(model["sd"])
        self._w = np.asarray(model["w"])
        self._b = float(model["intercept"])

    def predict(self) -> float:
        return float(((self.view.vector(self._names) - self._mu) / self._sd) @ self._w + self._b)

    def _want(self, state: Dict[str, Any]) -> int:
        """+1 buy, -1 sell, 0 none: the predicted value against the touch."""
        value = state["mid"] + self.predict() * state["tick"]
        edge = self.threshold * state["tick"]
        if state["ask"] is not None and value - state["ask"] >= edge:
            return 1
        if state["bid"] is not None and state["bid"] - value >= edge:
            return -1
        return 0

    def act(self, env, index, obs):
        state = self.view.observe(env, index)
        return self._order(env, state, self._want(state))


class GatedPredictor(Predictor):
    """The predictor with a public sit-out gate and a persistence filter.

    The gate is the market's activity: the mean number of aggressing orders other traders sent
    per step over the last `gate_window` steps (a count of prints, no sizes or trader IDs
    beyond telling its own prints apart). Below `min_prints` the seat sends no order, and for
    the first `warmup` steps it waits while the window fills. A
    signal must also point the same way `persist` steps in a row before it trades. The
    position limit and `flatten_last` apply as in every rule, so the end-of-episode unwind runs
    whether the gate is open or not.

    With `hold_ticks` set, the unwind is signal-aware: in the last `flatten_last` steps the seat
    keeps its position while the predictor still points the position's way by at least
    `hold_ticks` ticks, and unwinds otherwise. In a settled market a backed position is paid at
    the fundamental; where nothing backs it, it is sold before the end (2026-12-12 diagnosis:
    G2's no-harm loss was mostly inventory sold at the book at the end). `None` (the default)
    is the plain unwind.

    With `min_prints` 0, `warmup` 0 and `persist` 1 it plays exactly as `predictor` (a test
    checks this). The settings are searched by `cda_rsi.gate_search`; the 2026-12-07 scratch
    rule was `gate_window` 32, `min_prints` 1.0 to 1.5 and `warmup` 16.
    """

    kind = "gated_predictor"

    def __init__(
        self,
        gate_window: int = 32,
        min_prints: float = 0.0,
        warmup: int = 0,
        persist: int = 1,
        hold_ticks: Optional[float] = None,
        **kw,
    ):
        super().__init__(**kw)
        self.hold_ticks = None if hold_ticks is None else float(hold_ticks)
        self.gate_window = int(gate_window)
        self.min_prints = float(min_prints)
        self.warmup = int(warmup)
        self.persist = int(persist)
        if self.gate_window < 1 or self.persist < 1 or self.warmup < 0 or self.min_prints < 0:
            raise ValueError("gate_window and persist are at least 1; warmup, min_prints >= 0")
        self.reset(None)

    def reset(self, seed):
        super().reset(seed)
        self.counts: Deque[int] = deque(maxlen=self.gate_window)
        self.steps_seen = 0
        self.streak = (0, 0)  # (direction, steps in a row)

    def activity(self) -> float:
        """Other traders' aggressing orders per step over the window."""
        return float(np.mean(self.counts)) if self.counts else 0.0

    def gate_open(self) -> bool:
        return self.steps_seen > self.warmup and self.activity() >= self.min_prints

    def _order(self, env, state: Dict[str, Any], want: int) -> Dict[str, Any]:
        pos = state["position"]
        if (
            self.hold_ticks is not None
            and pos
            and 0 < state["steps_left"] <= self.flatten_last
            and self.predict() * np.sign(pos) >= self.hold_ticks
        ):
            return action(PASS)
        return super()._order(env, state, want)

    def act(self, env, index, obs):
        state = self.view.observe(env, index)
        self.counts.append(self.view.tape.last_count)
        self.steps_seen += 1
        want = self._want(state)
        side, run = self.streak
        self.streak = (want, run + 1 if want == side else 1)
        if want and (self.streak[1] < self.persist or not self.gate_open()):
            want = 0
        return self._order(env, state, want)


#: `kind` in a candidate spec -> class.
RULES = {cls.kind: cls for cls in (Oracle, LargePrint, Predictor, GatedPredictor)}
#: The rules that read only public data.
PUBLIC = ("large_print", "predictor", "gated_predictor")
#: The rules that read state no trader sees (the fundamental): ceilings, never candidates.
HIDDEN = ("oracle",)


def build(kind: str, params: Optional[dict] = None) -> Policy:
    return RULES[kind](**(params or {}))
