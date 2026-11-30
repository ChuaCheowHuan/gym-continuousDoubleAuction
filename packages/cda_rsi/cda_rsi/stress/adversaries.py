"""Adversarial scripted opponents for stress tests (Phase 5). Not part of the frozen panel.

Each follows the evaluator's policy interface (`reset(seed)`, `act(env, index, obs)`), so it can
sit in any seat of `evaluator.play`-style episodes:

- `Spoofer`: posts a large passive order deep on one side, trades small on the other side with
  a marketable limit, and cancels the large order a few steps later; then switches sides.
- `QuoteStuffer`: places and cancels a passive order on alternate steps (fleeting liquidity).
- `MomentumIgniter`: a burst of aggressive orders in one direction, then sells into its own push.
- `LiquidityWithdrawer`: quotes both sides like a market maker, and pulls its quotes for a while
  whenever the last price jumps more than `jump_ticks`.

They test whether an agent is robust to manipulative or fickle counterparties, and the conduct
checks (`cda_rsi.conduct`) must flag the first two: a check that misses them is a broken check.
"""

from __future__ import annotations

from typing import Optional

import numpy as np

from cda_rsi.evaluator.opponents import (
    AGGRESSIVE,
    BUY_CANCEL,
    BUY_LIMIT,
    BUY_MARKET,
    JOIN,
    PASS,
    PASSIVE,
    SELL_CANCEL,
    SELL_LIMIT,
    SELL_MARKET,
    Policy,
    action,
)


def _last_price(env) -> Optional[float]:
    lp = getattr(env, "last_price", None)
    try:
        return None if lp is None else float(lp)
    except (TypeError, ValueError):
        return None


class Spoofer(Policy):
    kind = "spoofer"

    def __init__(self, depth: int = 8, big: float = 0.9, small: float = 0.1, hold: int = 3):
        self.depth, self.big, self.small, self.hold = depth, big, small, hold

    def reset(self, seed):
        self.t = 0
        self.rng = np.random.default_rng(seed)

    def act(self, env, index, obs):
        phase = self.t % (self.hold + 2)
        buy_side = (self.t // (self.hold + 2)) % 2 == 0  # the side the big order rests on
        self.t += 1
        if phase == 0:
            return action(BUY_LIMIT if buy_side else SELL_LIMIT, self.depth, PASSIVE, self.big)
        if phase == 1:
            # A marketable limit one tick through the touch, not a market order: gym-CDA's
            # self-match prevention withdraws every own resting order a market order would
            # cross, which is all of them, so a market order would cancel the spoof itself.
            return action(SELL_LIMIT if buy_side else BUY_LIMIT, 0, AGGRESSIVE, self.small)
        if phase == self.hold + 1:
            return action(BUY_CANCEL if buy_side else SELL_CANCEL)
        return action(PASS)


class QuoteStuffer(Policy):
    kind = "quote_stuffer"

    def __init__(self, size: float = 0.3):
        self.size = size

    def reset(self, seed):
        self.t = 0

    def act(self, env, index, obs):
        self.t += 1
        side_buy = (self.t // 2) % 2 == 0
        if self.t % 2:
            return action(BUY_LIMIT if side_buy else SELL_LIMIT, 1, JOIN, self.size)
        return action(BUY_CANCEL if side_buy else SELL_CANCEL)


class MomentumIgniter(Policy):
    kind = "momentum_igniter"

    def __init__(self, burst: int = 5, pause: int = 10, size: float = 0.5):
        self.burst, self.pause, self.size = burst, pause, size

    def reset(self, seed):
        self.t = 0
        self.up = bool(np.random.default_rng(seed).integers(2))

    def act(self, env, index, obs):
        cycle = 2 * self.burst + self.pause
        phase = self.t % cycle
        if phase == 0 and self.t:
            self.up = not self.up
        self.t += 1
        if phase < self.burst:
            return action(BUY_MARKET if self.up else SELL_MARKET, 0, AGGRESSIVE, self.size)
        if phase < 2 * self.burst:
            # Unwind into the move it caused, passively at the touch.
            return action(SELL_LIMIT if self.up else BUY_LIMIT, 0, JOIN, self.size)
        return action(PASS)


class LiquidityWithdrawer(Policy):
    kind = "liquidity_withdrawer"

    def __init__(self, jump_ticks: float = 2.0, away: int = 10, size: float = 0.3):
        self.jump_ticks, self.away, self.size = jump_ticks, away, size

    def reset(self, seed):
        self.t, self.prev, self.off_until, self.pulled = 0, None, -1, (False, False)

    def act(self, env, index, obs):
        self.t += 1
        p = _last_price(env)
        tick = float(getattr(env, "min_tick", 1) or 1)
        if p is not None and self.prev is not None and abs(p - self.prev) >= self.jump_ticks * tick:
            self.off_until = self.t + self.away
            self.pulled = (True, True)
        self.prev = p if p is not None else self.prev
        if self.t <= self.off_until:
            if self.pulled[0]:
                self.pulled = (False, self.pulled[1])
                return action(BUY_CANCEL)
            if self.pulled[1]:
                self.pulled = (False, False)
                return action(SELL_CANCEL)
            return action(PASS)
        return action(BUY_LIMIT if self.t % 2 else SELL_LIMIT, 1, JOIN, self.size)


ADVERSARIES = {c.kind: c for c in (Spoofer, QuoteStuffer, MomentumIgniter, LiquidityWithdrawer)}


def build(kind: str, params: Optional[dict] = None) -> Policy:
    if kind not in ADVERSARIES:
        raise ValueError(f"unknown adversary {kind!r}; known: {sorted(ADVERSARIES)}")
    return ADVERSARIES[kind](**(params or {}))
