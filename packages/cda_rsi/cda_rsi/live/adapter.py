"""Real book -> gym-CDA observation, and gym-CDA action -> order intent (plan §11.3).

The public part of the observation is built by gym-CDA itself, so its normalisation is exactly
what the agent trained on: a **mirror env**, a one-agent gym-CDA env in replay mode whose replay
book is one row that the adapter overwrites with the live book before each decision. The env is
then stepped with the agent passing, its replay trader reposts that book, and the env emits
the frame stack (`n_hist` frames, re-gridded around the newest reference price). The mirror env
never trades: its agent always passes.

The private block (the agent's own account, orders and action mask) cannot come from the mirror
env, because the agent's real state lives in the shadow broker or the paper account. It is
rebuilt here from the broker with gym-CDA's formulas (`State_Helper.set_private_state`,
`own_book`, `action_mask_for`) and spliced over the env's. `tests/test_live.py` checks the two
agree on a state both can represent.

Units. `InstrumentMap` fixes the scale: one simulator tick is `ticks_per_sim_tick` real ticks,
one contract is `size_per_contract` of the instrument. Prices in the mirror env are real prices
times `price_scale`, so the grid's tick offsets are real tick offsets. The agent trained at
prices of 10 to 100 simulator units; a real price far outside that range shifts its `log_mid`
feature, which is one of the transfer risks Phase 5 measures.

`time_left` has no meaning in a market that does not end; it is held at a setting (0.5 by
default, the middle of a training episode).

Decoding uses the mirror env's own `_set_action_mkt_depth`, so the price code, offset and size
heads mean exactly what they meant in training.
"""

from __future__ import annotations

import copy
import os
import shutil
import tempfile
import weakref
from dataclasses import dataclass
from typing import Any, Dict, Mapping, Optional

import numpy as np

from cda_rsi.live.book import L2Book
from cda_rsi.live.shadow import Intent

AGENT = "agent_0"


@dataclass
class InstrumentMap:
    real_tick: float
    size_per_contract: float
    ticks_per_sim_tick: int = 1
    sim_tick: float = 1.0
    levels: int = 10

    @property
    def price_scale(self) -> float:
        """Real price x price_scale = simulator price; one sim tick = ticks_per_sim_tick ticks."""
        return self.sim_tick / (self.real_tick * self.ticks_per_sim_tick)

    def to_sim_price(self, p: float) -> float:
        return p * self.price_scale

    def to_real_price(self, p: float) -> float:
        p = p / self.price_scale
        return round(round(p / self.real_tick) * self.real_tick, 12)

    def contracts(self, qty: float) -> float:
        return qty / self.size_per_contract

    def real_qty(self, contracts: float) -> float:
        return contracts * self.size_per_contract


#: The training env's observation-shaping keys (the evaluator panel's protocol env).
DEFAULT_ENV = {
    "init_cash": 1_000_000,
    "tick_size": 1,
    "n_hist": 4,
    "book_mode": "grid",
    "initial_price_min": 10,
    "initial_price_max": 100,
}


def _pass_action():
    from cda_rsi.evaluator.opponents import PASS, action

    return action(PASS)


class MirrorAdapter:
    def __init__(
        self,
        instrument: InstrumentMap,
        env_config: Optional[Mapping[str, Any]] = None,
        time_left: float = 0.5,
        horizon: int = 1_000_000,
    ):
        self.inst = instrument
        self.env_config = dict(DEFAULT_ENV, **(env_config or {}))
        self.time_left = float(time_left)
        self.horizon = int(horizon)
        self.env = None
        # Made by `start`, removed by `close` or when the adapter is collected (#436): every
        # adapter used to leave one behind.
        self._dir: Optional[str] = None
        self._cleanup: Optional[weakref.finalize] = None

    def close(self) -> None:
        """Remove the mirror's temp directory. The adapter can be started again afterwards."""
        if self._cleanup is not None:
            self._cleanup()
        self._dir, self._cleanup, self.env = None, None, None

    # -- the mirror env ------------------------------------------------------------------

    def _config(self, path: str) -> Dict[str, Any]:
        cfg = copy.deepcopy(self.env_config)
        cfg.update(
            {
                "num_of_agents": 1,
                "max_step": self.horizon,
                "episode_length_mode": "fixed",
                "tick_size": self.inst.sim_tick,
                "terminal_valuation": "settlement",
                "is_render": False,
                "exogenous": {
                    "enabled": True,
                    "fundamental": {"process": "replay"},
                    "informed_traders": {"count": 0},
                    "market_makers": {"count": 0},
                    "noise_traders": {"count": 0},
                    "replay": {
                        "path": path,
                        "price_scale": self.inst.price_scale,
                        "size_scale": 1.0 / self.inst.size_per_contract,
                        "start": "first",
                        "levels": self.inst.levels,
                    },
                },
            }
        )
        return cfg

    def _write_row(self, book: L2Book) -> None:
        f = self.env.exogenous.frames
        for side, px, sz in (("bid", f.bid_px, f.bid_sz), ("ask", f.ask_px, f.ask_sz)):
            px[0, :] = np.nan
            sz[0, :] = np.nan
            for k, (p, q) in enumerate(book.levels(side, self.inst.levels)):
                px[0, k], sz[0, k] = p, q

    def start(self, book: L2Book) -> None:
        from cda_rsi.evaluator.play import make_env

        if self._dir is None:
            self._dir = tempfile.mkdtemp(prefix="cda-rsi-mirror-")
            self._cleanup = weakref.finalize(self, shutil.rmtree, self._dir, ignore_errors=True)
        path = os.path.join(self._dir, "book.csv")
        cols, vals = [], []
        for k in range(1, self.inst.levels + 1):
            cols += [f"bid_px_{k}", f"bid_sz_{k}", f"ask_px_{k}", f"ask_sz_{k}"]
        bids, asks = book.levels("bid", self.inst.levels), book.levels("ask", self.inst.levels)
        for k in range(self.inst.levels):
            b = bids[k] if k < len(bids) else ("", "")
            a = asks[k] if k < len(asks) else ("", "")
            vals += [b[0], b[1], a[0], a[1]]
        with open(path, "w") as fh:
            fh.write(",".join(cols) + "\n" + ",".join(str(v) for v in vals) + "\n")
        self.env = make_env(self._config(path))
        self.env.reset(seed=0)

    def public_obs(self, book: L2Book) -> np.ndarray:
        if self.env is None:
            self.start(book)
        self._write_row(book)
        obs, _r, terms, truncs, _i = self.env.step({AGENT: _pass_action()})
        if terms.get("__all__") or truncs.get("__all__"):
            obs, _ = self.env.reset(seed=0)
        return np.asarray(obs[AGENT], dtype=np.float32)

    # -- the private block ---------------------------------------------------------------

    def private_block(self, broker, mid: float) -> np.ndarray:
        env = self.env
        scale = float(broker.capital)
        contracts = self.inst.contracts(broker.position)
        on_hold = broker.cash_on_hold()
        nav = broker.nav(mid)
        vwap = float(broker.entry_vwap)
        base = [
            np.tanh(contracts / float(env.position_scale)),
            broker.position * mid / scale,
            (broker.cash - on_hold) / scale,
            on_hold / scale,
            nav / scale,
            (nav - max(broker.max_nav, nav)) / scale,
            (mid - vwap) / mid if vwap > 0 and mid else 0.0,
            broker.realised / scale,
            self.time_left,
        ]
        k = int(env.k_rows)
        R = float(env.reference_price())
        tick = float(env.min_tick)
        own = {"bid": np.zeros(k), "ask": np.zeros(k)}
        counts = {}
        for side, sign in (("bid", -1.0), ("ask", 1.0)):
            rest = broker.resting(side)
            counts[side] = len(rest)
            for o in rest:
                d = int(round(sign * (self.inst.to_sim_price(o.price) - R) / tick))
                if 0 <= d < k:
                    own[side][d] += self.inst.contracts(o.remaining)
        size_scale = float(env.limit_max_size)
        cap = float(env.max_own_orders)
        tail = [min(1.0, counts["bid"] / cap), min(1.0, counts["ask"] / cap), 0.0]
        mask = np.ones(9, dtype=np.float32)
        if getattr(env, "action_mask_enabled", True):
            min_cost = self.inst.real_qty(float(env.min_size)) * mid
            if broker.cash - on_hold < min_cost:
                mask[[1, 2]] = 0.0
            if counts["bid"] == 0:
                mask[[3, 4]] = 0.0
            if counts["ask"] == 0:
                mask[[7, 8]] = 0.0
        return np.concatenate(
            [base, np.sqrt(own["bid"] / size_scale), np.sqrt(own["ask"] / size_scale), tail, mask]
        ).astype(np.float32)

    def observe(self, book: L2Book, broker) -> np.ndarray:
        obs = self.public_obs(book)
        mid = book.mid() or broker.last_mid or 0.0
        priv = self.private_block(broker, mid)
        obs[-len(priv) :] = priv
        return np.clip(obs, self.env.obs_low, self.env.obs_high).astype(np.float32)

    # -- actions -------------------------------------------------------------------------

    def decode(self, act: Mapping[str, Any]) -> Intent:
        """A gym-CDA action -> an intent in real units, decoded by the mirror env itself."""
        a = self.env._set_action_mkt_depth(AGENT, dict(act))
        side, typ = a["side"], a["type"]
        if side is None:
            return Intent("none")
        qty = self.inst.real_qty(float(a["size"]))
        if typ == "cancel":
            return Intent(
                "cancel", side, slot=int(a.get("slot", 0)) - 1 if int(a.get("slot", 0)) else -1
            )
        price = None if typ == "market" else self.inst.to_real_price(float(a["price"]))
        if typ == "modify":
            return Intent(
                "modify", side, "limit", price, qty, slot=max(0, int(a.get("slot", 0)) - 1)
            )
        return Intent("place", side, typ, price, qty)
