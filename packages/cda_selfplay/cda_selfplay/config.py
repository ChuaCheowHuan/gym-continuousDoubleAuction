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

#: Keys that may vary per episode: (lowest, highest allowed, integer?). A range's ends
#: must fall inside these bounds; position_cap and episode_len must also stay within
#: their base values, which size the arrays.
RANGE_BOUNDS = {
    "value_step_sd": (0.0, 1e4, False),
    "jump_prob": (0.0, 1.0, False),
    "jump_sd": (0.0, 1e5, False),
    "regime_switch_prob": (0.0, 1.0, False),
    "regime_high_mult": (1.0, 100.0, False),
    "signal_p_none": (0.0, 1.0, False),
    "signal_p_high": (0.0, 1.0, False),
    "signal_sd_low": (1e-6, 1e5, False),
    "signal_sd_high": (1e-6, 1e5, False),
    "maker_fee_bps": (0.0, 1000.0, False),
    "taker_fee_bps": (0.0, 1000.0, False),
    "fee_tier_spread": (0.0, 0.99, False),
    "tick_size": (1, 100, True),
    "position_cap": (1, 10_000, True),
    "quote_size": (1, 10_000, True),
    "max_market_order": (1, 20_000, True),
    "episode_len": (8, 100_000, True),
    "random_order_prob_max": (0.0, 1.0, False),
    "random_max_size": (1, 10_000, True),
    "random_max_offset": (1, 1_000, True),
    "risk_max": (0.0, 1.0, False),
    "target_prob": (0.0, 1.0, False),
    "target_max": (0, 10_000, True),
    "target_penalty": (0.0, 1e3, False),
    "deadline_min_frac": (1e-6, 1.0, False),
    "pro_rata_prob": (0.0, 1.0, False),
    "capital_mult": (0.01, 100.0, False),
}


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
    progress_coefficient: float
    progress_window: int
    urgency_window: int
    relative_window: int
    gap_quote_window: int
    deadline_min_frac: float
    maker_fee_bps: float
    taker_fee_bps: float
    position_cap: int
    target_bins: int
    quote_offsets: Tuple[int, ...]
    paired_offset: int
    quote_size: int
    max_market_order: int
    random_order_prob_max: float
    random_max_size: int
    random_max_offset: int
    book_capacity: int
    depth_levels: int
    tape_len: int
    reward_scale: float
    capital_mult: float
    regime_switch_prob: float
    regime_high_mult: float
    fee_tier_spread: float
    tick_size: int
    pro_rata_prob: float
    #: The per-episode ranges switched on, as (key, low, high); empty by default.
    episode_ranges: Tuple[Tuple[str, float, float], ...]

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
        check("progress_coefficient", 0 <= self.progress_coefficient <= 1e3)
        check("progress_window", type(self.progress_window) is int and self.progress_window > 0)
        check("urgency_window", type(self.urgency_window) is int and self.urgency_window >= 0)
        check("relative_window", type(self.relative_window) is int and self.relative_window >= 0)
        check("gap_quote_window", type(self.gap_quote_window) is int and self.gap_quote_window >= 0)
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
        check(
            "paired_offset",
            type(self.paired_offset) is int
            and (self.paired_offset == 0 or self.paired_offset > max(self.quote_offsets)),
        )
        check("max_market_order", 1 <= self.max_market_order <= 2 * self.position_cap)
        check("random_order_prob_max", 0 <= self.random_order_prob_max <= 1)
        check("random_max_size", self.random_max_size >= 1)
        check("random_max_offset", self.random_max_offset >= 1)
        check("book_capacity", self.book_capacity >= 4 * (self.learning_seats + self.random_seats))
        check("depth_levels", 1 <= self.depth_levels <= 100)
        check("tape_len", 1 <= self.tape_len <= 256)
        check("reward_scale", self.reward_scale > 0)
        check("capital_mult", 0.01 <= self.capital_mult <= 100)
        check("regime_switch_prob", 0 <= self.regime_switch_prob <= 1)
        check("regime_high_mult", 1 <= self.regime_high_mult <= 100)
        check("fee_tier_spread", 0 <= self.fee_tier_spread <= 0.99)
        check("tick_size", 1 <= self.tick_size <= 100)
        check("pro_rata_prob", 0 <= self.pro_rata_prob <= 1)
        seen = set()
        for name, lo, hi in self.episode_ranges:
            if name not in RANGE_BOUNDS or name in seen:
                raise ValueError(
                    f"core_market: episode_ranges has unknown or repeated key {name!r}"
                )
            seen.add(name)
            bmin, bmax, is_int = RANGE_BOUNDS[name]
            if name == "position_cap":
                bmax = self.position_cap
            if name == "episode_len":
                bmax = self.episode_len
            ok = bmin <= lo <= hi <= bmax and (not is_int or (lo == int(lo) and hi == int(hi)))
            if not ok:
                raise ValueError(
                    f"core_market: episode_ranges[{name!r}]=[{lo}, {hi}] is out of range"
                )

    def range_of(self, name: str):
        """(low, high) if `name` varies per episode, else None."""
        for key, lo, hi in self.episode_ranges:
            if key == name:
                return lo, hi
        return None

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
    ranges = raw.get("episode_ranges")
    if not isinstance(ranges, dict):
        raise KeyError("core_market: episode_ranges must be an object of key: null or [low, high]")
    unknown_r = set(ranges) - set(RANGE_BOUNDS)
    if unknown_r:
        raise KeyError(f"core_market: unknown episode_ranges keys {sorted(unknown_r)}")
    picked = []
    for name, value in ranges.items():
        if value is None:
            continue
        if not (isinstance(value, (list, tuple)) and len(value) == 2):
            raise ValueError(f"core_market: episode_ranges[{name!r}] must be null or [low, high]")
        picked.append((name, float(value[0]), float(value[1])))
    raw["episode_ranges"] = tuple(sorted(picked))
    return MarketConfig(**raw)


@dataclasses.dataclass(frozen=True)
class PPOConfig:
    """The core PPO loop's settings, from `config/ppo.json` (L0.1)."""

    hidden: int
    lr: float
    max_grad_norm: float
    gamma: float
    gae_lambda: float
    clip: float
    vf_clip: float
    vf_coef: float
    ent_coef: float
    target_aux_coef: float
    epochs: int
    minibatches: int
    n_envs: int
    rollout_len: int

    def __post_init__(self) -> None:
        def check(name, ok):
            if not ok:
                raise ValueError(f"ppo: {name}={getattr(self, name)!r} is out of range")

        check("hidden", 8 <= self.hidden <= 4096)
        check("lr", 0 < self.lr < 1)
        check("max_grad_norm", self.max_grad_norm > 0)
        check("gamma", 0 < self.gamma <= 1)
        check("gae_lambda", 0 <= self.gae_lambda <= 1)
        check("clip", 0 < self.clip < 1)
        check("vf_clip", self.vf_clip > 0)
        check("vf_coef", self.vf_coef >= 0)
        check("ent_coef", self.ent_coef >= 0)
        check("target_aux_coef", 0 <= self.target_aux_coef < float("inf"))
        check("epochs", 1 <= self.epochs <= 100)
        check("minibatches", 1 <= self.minibatches <= 4096)
        check("n_envs", 1 <= self.n_envs <= 65536)
        check("rollout_len", 1 <= self.rollout_len <= 100_000)


def load_ppo(path: str | None = None, **overrides) -> PPOConfig:
    """Read the PPO config file (the packaged one by default), then apply `overrides`."""
    if path is None:
        text = resources.files("cda_selfplay").joinpath("config/ppo.json").read_text()
    else:
        with open(path, encoding="utf-8") as fh:
            text = fh.read()
    raw = {k: v for k, v in json.loads(text).items() if not k.startswith("_")}
    fields = {f.name for f in dataclasses.fields(PPOConfig)}
    unknown = (set(raw) | set(overrides)) - fields
    if unknown:
        raise KeyError(f"ppo: unknown keys {sorted(unknown)}")
    raw.update(overrides)
    missing = fields - set(raw)
    if missing:
        raise KeyError(f"ppo: missing keys {sorted(missing)}")
    return PPOConfig(**raw)
