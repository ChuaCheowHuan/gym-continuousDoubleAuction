"""The scripted opponents of the frozen panel, and the wrapper that seats a trained module.

Every policy here has the same two calls:

- `reset(seed)` at the start of an episode, so a seeded episode repeats exactly;
- `act(env, index, obs)` for one step, returning a gym-CDA `Dict` action.

Scripted policies read the market from the env itself (last trade, reference price, their own
account). That is allowed because they are part of the evaluator, not candidates: the trained
module only ever sees its observation.

Action codes (gym-CDA docs/06): `category` 0 pass; 1-4 buy market, limit, modify, cancel;
5-8 sell market, limit, modify, cancel. In grid mode `price` j is j ticks from the reference
price on the passive side, and `price_offset` 0/1/2 is passive/join/aggressive by one tick.
`size` is a fraction: a limit order is `rint(size * 499.5) + 1` contracts, a market order
`rint(size * 49.5) + 1`.
"""

from __future__ import annotations

from collections import deque
from typing import Any, Dict, Optional

import numpy as np

PASS = 0
BUY_MARKET, BUY_LIMIT, BUY_MODIFY, BUY_CANCEL = 1, 2, 3, 4
SELL_MARKET, SELL_LIMIT, SELL_MODIFY, SELL_CANCEL = 5, 6, 7, 8
PASSIVE, JOIN, AGGRESSIVE = 0, 1, 2


def action(category: int, price: int = 0, offset: int = JOIN, size: float = 0.0, slot: int = 0):
    """One gym-CDA action dict, in the dtypes `action_space.sample()` returns."""
    return {
        "category": np.int64(category),
        "order_slot": np.int64(slot),
        "price": np.int64(price),
        "price_offset": np.int64(offset),
        "size": np.array([size], dtype=np.float32),
    }


def position(env, index: int) -> int:
    return int(env.traders[index].acc.net_position)


class Policy:
    """A seat's behaviour for one episode."""

    #: Short label for tables.
    kind = "policy"

    def reset(self, seed: int) -> None:  # pragma: no cover - trivial default
        pass

    def act(self, env, index: int, obs) -> Dict[str, Any]:
        raise NotImplementedError


class Idle(Policy):
    """Always passes. The "do nothing" reference every score is read against."""

    kind = "idle"

    def act(self, env, index, obs):
        return action(PASS)


class Random(Policy):
    """Uniform over the action space: gym-CDA's own baseline."""

    kind = "random"

    def __init__(self):
        self._space = None
        self._seed = 0

    def reset(self, seed):
        self._seed = seed
        self._space = None

    def act(self, env, index, obs):
        if self._space is None:
            # A copy per seat, seeded here, so seats do not share one stream and the episode
            # repeats under the same seed.
            import copy

            self._space = copy.deepcopy(env.action_spaces[env.agents[0]])
            self._space.seed(self._seed)
        return self._space.sample()


class MarketMaker(Policy):
    """Quotes both sides around the reference price, skewed against inventory.

    Each step it quotes one side, alternating, `half_spread` ticks from the reference. Past
    `max_inventory` contracts it quotes only the side that reduces the position, at the
    reference. Every `refresh_every` steps it cancels all its orders on one side, so stale
    quotes do not pile up.
    """

    kind = "market_maker"

    def __init__(
        self,
        half_spread: int = 1,
        size: float = 0.02,
        max_inventory: int = 50,
        refresh_every: int = 8,
    ):
        self.half_spread = int(half_spread)
        self.size = float(size)
        self.max_inventory = int(max_inventory)
        self.refresh_every = int(refresh_every)
        self._t = 0

    def reset(self, seed):
        self._t = 0

    def act(self, env, index, obs):
        self._t += 1
        pos = position(env, index)
        if self.refresh_every and self._t % self.refresh_every == 0:
            return action(BUY_CANCEL if (self._t // self.refresh_every) % 2 else SELL_CANCEL)
        if pos > self.max_inventory:
            return action(SELL_LIMIT, price=0, offset=JOIN, size=self.size)
        if pos < -self.max_inventory:
            return action(BUY_LIMIT, price=0, offset=JOIN, size=self.size)
        side = BUY_LIMIT if self._t % 2 else SELL_LIMIT
        return action(side, price=self.half_spread, offset=JOIN, size=self.size)


class _PriceHistory(Policy):
    """Shared state for the two price-following rules: the last trades, one per step."""

    def __init__(self, window: int):
        self.window = int(window)
        self._prices: deque = deque(maxlen=self.window + 1)

    def reset(self, seed):
        self._prices = deque(maxlen=self.window + 1)

    def _observe(self, env) -> Optional[float]:
        self._prices.append(float(env.last_price))
        return None if len(self._prices) <= self.window else self._prices[-1]

    def _flatten(self, pos, size):
        """An order that reduces `pos`, or None when the position is inside the limit."""
        if pos > self.max_inventory:
            return action(SELL_MARKET, size=size)
        if pos < -self.max_inventory:
            return action(BUY_MARKET, size=size)
        return None


class Momentum(_PriceHistory):
    """Buys after the price rose `threshold` ticks over `lookback` steps, sells after it fell."""

    kind = "momentum"

    def __init__(
        self, lookback: int = 8, threshold: float = 2, size: float = 0.1, max_inventory: int = 60
    ):
        super().__init__(lookback)
        self.threshold = float(threshold)
        self.size = float(size)
        self.max_inventory = int(max_inventory)

    def act(self, env, index, obs):
        now = self._observe(env)
        pos = position(env, index)
        forced = self._flatten(pos, self.size)
        if forced is not None:
            return forced
        if now is None:
            return action(PASS)
        tick = float(getattr(env, "min_tick", 1) or 1)
        move = (now - self._prices[0]) / tick
        if move >= self.threshold:
            return action(BUY_MARKET, size=self.size)
        if move <= -self.threshold:
            return action(SELL_MARKET, size=self.size)
        return action(PASS)


class MeanReversion(_PriceHistory):
    """Fades a move: sells `threshold` ticks above the `window` mean, buys as far below it.

    It trades with a limit order one tick through the reference price, so it usually crosses
    the spread but never sweeps the book.
    """

    kind = "mean_reversion"

    def __init__(
        self, window: int = 16, threshold: float = 2, size: float = 0.02, max_inventory: int = 60
    ):
        super().__init__(window)
        self.threshold = float(threshold)
        self.size = float(size)
        self.max_inventory = int(max_inventory)

    def act(self, env, index, obs):
        now = self._observe(env)
        pos = position(env, index)
        forced = self._flatten(pos, 0.1)
        if forced is not None:
            return forced
        if now is None:
            return action(PASS)
        tick = float(getattr(env, "min_tick", 1) or 1)
        deviation = (now - float(np.mean(list(self._prices)[:-1]))) / tick
        if deviation >= self.threshold:
            return action(SELL_LIMIT, price=0, offset=AGGRESSIVE, size=self.size)
        if deviation <= -self.threshold:
            return action(BUY_LIMIT, price=0, offset=AGGRESSIVE, size=self.size)
        return action(PASS)


class Module(Policy):
    """A trained RLlib module (a candidate or a frozen league snapshot) in one seat.

    Actions are drawn the way gym-CDA's `train.evaluate` draws them: `forward_inference`,
    sampled from the module's distribution (or its mode when `deterministic`), unsquashed into
    the space's bounds, since gym-CDA trains with RLlib's default `normalize_actions=True`.

    A stateful module (lstm) carries its recurrent state in `memory` from step to step, and
    `reset` empties it, so each episode starts from the module's initial state (gym-CDA issue
    #401; needs gym-CDA with `act(..., memory=)`). A stateless module is called exactly as
    before, with no `memory`.
    """

    kind = "module"

    def __init__(self, module, deterministic: bool = False, normalize: bool = True):
        self.module = module
        self.deterministic = bool(deterministic)
        self.normalize = bool(normalize)
        self.memory: Dict[str, Any] = {}

    def reset(self, seed):
        import torch

        torch.manual_seed(seed)
        space = getattr(self.module, "action_space", None)
        if space is not None:
            space.seed(seed)
        self.memory = {}

    def act(self, env, index, obs):
        from gym_continuousDoubleAuction.train.evaluate import act

        obs = fit_observation(env, obs, _input_width(self.module))
        if self.module.is_stateful():
            return act(
                self.module, obs, self.deterministic, self.normalize, clip=False, memory=self.memory
            )
        return act(self.module, obs, self.deterministic, self.normalize, clip=False)


def _input_width(module) -> Optional[int]:
    space = getattr(module, "observation_space", None)
    shape = getattr(space, "shape", None)
    return int(shape[0]) if shape else None


def fit_observation(env, obs, width: Optional[int]):
    """`obs` as a module whose input is `width` floats was trained to read it.

    The protocol's env shows the newest `trade_history` prints between the book stack and the
    private block (gym-CDA's recent-trade block, Approval 3 of the 2026-12-04 priorities plan).
    The block is newest first, so a module trained with fewer prints, or with none (every
    checkpoint before it, the league snapshots among them), reads the newest prints it knows
    and nothing else. Any other mismatch is refused rather than fed in.
    """
    if width is None or len(obs) == width:
        return obs
    stack = int(env.n_hist) * int(env.snapshot_dim)
    tape = int(getattr(env, "tape_dim", 0))
    private = len(obs) - stack - tape
    keep = width - stack - private
    from gym_continuousDoubleAuction.envs.exchg.state_helper import TRADE_HISTORY_FIELDS

    if 0 <= keep <= tape and keep % len(TRADE_HISTORY_FIELDS) == 0:
        return np.concatenate([obs[: stack + keep], obs[stack + tape :]])
    raise ValueError(
        f"a module reading {width} floats cannot play an env emitting {len(obs)} "
        f"({stack} book, {tape} recent trades, {private} private)"
    )


#: `kind` in the panel file -> class. A new scripted opponent is added here and in panel.json.
SCRIPTED = {cls.kind: cls for cls in (Idle, Random, MarketMaker, Momentum, MeanReversion)}


def scripted(kind: str, params: Optional[dict] = None) -> Policy:
    """A panel opponent, or a baseline seat (`baselines.py`: oracle, large_print, predictor)."""
    if kind not in SCRIPTED:
        from cda_rsi.evaluator import baselines  # imports this module: not at the top

        if kind in baselines.RULES:
            return baselines.build(kind, params)
        known = sorted(SCRIPTED) + sorted(baselines.RULES)
        raise ValueError(f"unknown scripted policy {kind!r}; known: {known}")
    return SCRIPTED[kind](**(params or {}))
