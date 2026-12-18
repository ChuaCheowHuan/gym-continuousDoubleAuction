"""The core market's settings, read from `config/core_market.json` and nowhere else.

Every field is required in the file, unknown keys raise, and every number is
range-checked, so a typo fails loudly instead of silently changing the market.
The dataclass is frozen and hashable, so a market built from it can be `jit`-ed
with the config as a static argument.
"""

from __future__ import annotations

import dataclasses
import json
from importlib import resources
from typing import Tuple


@dataclasses.dataclass(frozen=True)
class MarketConfig:
    learning_seats: int
    learning_seats_min: int
    random_seats: int
    random_seats_min: int
    episode_len: int
    start_price: int
    start_cash: float
    value_step_sd: float
    jump_prob: float
    jump_sd: float
    signal_probs: Tuple[float, float, float]
    signal_sd_low: float
    signal_sd_high: float
    risk_max: float
    target_prob: float
    target_max: int
    target_penalty: float
    deadline_min_frac: float
    maker_fee_bps: float
    taker_fee_bps: float
    position_cap: int
    target_bins: int
    quote_offsets: Tuple[int, ...]
    quote_size: int
    max_market_order: int
    random_order_prob_max: float
    random_max_size: int
    random_max_offset: int
    book_capacity: int
    depth_levels: int
    tape_len: int
    reward_scale: float

    def __post_init__(self) -> None:
        def check(name, ok):
            if not ok:
                raise ValueError(f"core_market: {name}={getattr(self, name)!r} is out of range")

        check("learning_seats", 1 <= self.learning_seats <= 64)
        check("random_seats", 0 <= self.random_seats <= 16)
        check("learning_seats_min", 1 <= self.learning_seats_min <= self.learning_seats)
        check("random_seats_min", 0 <= self.random_seats_min <= self.random_seats)
        check("episode_len", 8 <= self.episode_len <= 100_000)
        check("start_price", 10 <= self.start_price <= 100_000)
        check("start_cash", self.start_cash > 0)
        check("value_step_sd", self.value_step_sd >= 0)
        check("jump_prob", 0 <= self.jump_prob <= 1)
        check("jump_sd", self.jump_sd >= 0)
        check(
            "signal_probs",
            len(self.signal_probs) == 3
            and all(p >= 0 for p in self.signal_probs)
            and abs(sum(self.signal_probs) - 1) < 1e-9,
        )
        check("signal_sd_low", self.signal_sd_low > 0)
        check("signal_sd_high", 0 < self.signal_sd_high <= self.signal_sd_low)
        check("risk_max", self.risk_max >= 0)
        check("target_prob", 0 <= self.target_prob <= 1)
        check("target_max", 0 <= self.target_max <= self.position_cap)
        check("target_penalty", self.target_penalty >= 0)
        check("deadline_min_frac", 0 < self.deadline_min_frac <= 1)
        check("maker_fee_bps", 0 <= self.maker_fee_bps <= 1000)
        check("taker_fee_bps", 0 <= self.taker_fee_bps <= 1000)
        check("position_cap", 1 <= self.position_cap <= 10_000)
        check("target_bins", self.target_bins >= 2)
        check(
            "quote_offsets",
            len(self.quote_offsets) >= 2
            and self.quote_offsets[0] == 0
            and all(o > 0 for o in self.quote_offsets[1:]),
        )
        check("quote_size", 1 <= self.quote_size <= self.position_cap)
        check("max_market_order", 1 <= self.max_market_order <= 2 * self.position_cap)
        check("random_order_prob_max", 0 <= self.random_order_prob_max <= 1)
        check("random_max_size", self.random_max_size >= 1)
        check("random_max_offset", self.random_max_offset >= 1)
        check("book_capacity", self.book_capacity >= 4 * (self.learning_seats + self.random_seats))
        check("depth_levels", 1 <= self.depth_levels <= 100)
        check("tape_len", 1 <= self.tape_len <= 256)
        check("reward_scale", self.reward_scale > 0)

    @property
    def n_seats(self) -> int:
        return self.learning_seats + self.random_seats


def load(path: str | None = None, **overrides) -> MarketConfig:
    """Read the config file (the packaged one by default), then apply `overrides`."""
    if path is None:
        text = resources.files("cda_selfplay").joinpath("config/core_market.json").read_text()
    else:
        with open(path, encoding="utf-8") as fh:
            text = fh.read()
    raw = {k: v for k, v in json.loads(text).items() if not k.startswith("_")}
    fields = {f.name for f in dataclasses.fields(MarketConfig)}
    unknown = (set(raw) | set(overrides)) - fields
    if unknown:
        raise KeyError(f"core_market: unknown keys {sorted(unknown)}")
    raw.update(overrides)
    missing = fields - set(raw)
    if missing:
        raise KeyError(f"core_market: missing keys {sorted(missing)}")
    for name in ("signal_probs", "quote_offsets"):
        raw[name] = tuple(raw[name])
    return MarketConfig(**raw)
