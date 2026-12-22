"""Signals (7b): what each agent is told about the hidden value, as in `cda_selfplay`'s market.

Each agent draws a quality for the episode, none, low or high, and sees the hidden value plus fresh normal
noise of that quality's sd (nothing at all for none), refreshed every step. The observation carries the signal
as `(signal - reference price) / signal_sd_low` (0 for none) and the quality as three flags.

`float32`, with the research market's draws: a quality is `jax.random.choice` over `[none, low, high]` with
the probabilities as `float32` (so the draw is the same with 64-bit mode on), from split 0 of the reset key
split eleven ways; a signal's noise is split 6 of the step key split eight ways (`draw_signal`). A recorded
`cda_selfplay` episode is reproduced bit for bit under `jit`, as its step runs (`test_research_signals.py`); evaluated
eagerly, `value + noise x sd` is one rounding more than XLA's fused multiply-add, a last-place difference. Register entry 57.
"""

from typing import NamedTuple

import jax
import jax.numpy as jnp

from ... import config_loader

_F = jnp.float32
NONE, LOW, HIGH = 0, 1, 2

#: The ranges `cda_selfplay.config.RANGE_BOUNDS` allows.
BOUNDS = {
    "signal_p_none": (0.0, 1.0),
    "signal_p_high": (0.0, 1.0),
    "signal_sd_low": (1e-6, 1e5),
    "signal_sd_high": (1e-6, 1e5),
}
#: The observation channels: the scaled signal, then the three quality flags.
CHANNELS = ("signal", "quality_none", "quality_low", "quality_high")


class SignalConfig(NamedTuple):
    signal_p_none: float
    signal_p_high: float
    signal_sd_low: float
    signal_sd_high: float


def from_config(**override) -> SignalConfig:
    """The settings of `tunable_constants.json` -> `jax_research`, any of which an argument overrides; a value
    outside its range, a pair of probabilities above 1 together, a high sd above the low one, or a key that is
    not a setting, is refused by name."""
    group = config_loader.constants("jax_research")
    values = {k: group[k] for k in BOUNDS}
    unknown = set(override) - set(BOUNDS)
    if unknown:
        raise ValueError(
            f"unknown research signal settings {sorted(unknown)}; valid: {sorted(BOUNDS)}"
        )
    values.update(override)
    for name, (low, high) in BOUNDS.items():
        v = values[name]
        if isinstance(v, bool) or not isinstance(v, (int, float)) or not low <= v <= high:
            raise ValueError(f"research.{name} must be a number in [{low}, {high}]; got {v!r}")
    if values["signal_p_none"] + values["signal_p_high"] > 1.0 + 1e-9:
        raise ValueError(
            "research.signal_p_none + research.signal_p_high must be <= 1 (the rest is the low quality); "
            f"got {values['signal_p_none']} + {values['signal_p_high']}"
        )
    if values["signal_sd_high"] > values["signal_sd_low"]:
        raise ValueError(
            "research.signal_sd_high must not exceed research.signal_sd_low (a high-quality signal is the "
            f"less noisy); got {values['signal_sd_high']} > {values['signal_sd_low']}"
        )
    return SignalConfig(**{k: float(v) for k, v in values.items()})


def probabilities(cfg: SignalConfig) -> jax.Array:
    """`[none, low, high]` as `float32`, normalised, as the research market builds them."""
    p_none, p_high = _F(cfg.signal_p_none), _F(cfg.signal_p_high)
    p_low = jnp.maximum(_F(1.0) - p_none - p_high, _F(0.0))
    probs = jnp.stack([p_none, p_low, p_high])
    return probs / jnp.maximum(probs.sum(), _F(1e-9))


def draw_quality(cfg: SignalConfig, key, n: int) -> jax.Array:
    """`n` agents' qualities (`NONE`, `LOW`, `HIGH`), int32."""
    return jax.random.choice(key, 3, (n,), p=probabilities(cfg)).astype(jnp.int32)


def signal(cfg: SignalConfig, key, value, quality) -> jax.Array:
    """What each agent sees of `value` (ticks, or price units: the same unit as the reference price)
    with `key`'s noise: `value + noise x sd`, and 0 for the none quality."""
    sd = jnp.where(quality == HIGH, _F(cfg.signal_sd_high), _F(cfg.signal_sd_low))
    noisy = jnp.asarray(value, _F) + jax.random.normal(key, quality.shape, _F) * sd
    return jnp.where(quality == NONE, _F(0.0), noisy)


def draw_signal(cfg: SignalConfig, step_key, value, quality) -> jax.Array:
    """A step's signals: the noise is split 6 of the step key split eight ways, as the research market does."""
    return signal(cfg, jax.random.split(step_key, 8)[6], value, quality)


def block(cfg: SignalConfig, sig, quality, reference) -> jax.Array:
    """The observation channels `[n, 4]` (`CHANNELS`): the signal's distance from `reference` in units of
    `signal_sd_low` (0 for none) and the three quality flags."""
    ref = jnp.asarray(reference, _F)
    scaled = jnp.where(quality == NONE, _F(0.0), (sig - ref) / _F(cfg.signal_sd_low))
    return jnp.stack(
        [scaled] + [(quality == q).astype(_F) for q in (NONE, LOW, HIGH)],
        axis=1,
    )
