"""The hidden value (7a): a random walk in ticks with jumps and calm/volatile regimes, as in `cda_selfplay`'s
market (`market.step`, decision 25).

Each step the regime flips with probability `regime_switch_prob`; then, with `vol` the regime's multiplier
(`regime_high_mult` while volatile, else 1), the value moves by a normal draw of sd `value_step_sd x vol`
and, with probability `jump_prob`, a jump of sd `jump_sd x vol`.

The arithmetic is `float32` and the draws are the research market's: the step key is split eight ways and
the regime, jump, jump size and value draws are splits 7, 3, 4 and 2 (`draw`), so a recorded path of
`cda_selfplay` is reproduced bit for bit (`test_research_value.py`). That is why this module is not `float64`
like the exchange: it is meant to reproduce those results. Register entry 56.
"""

from typing import NamedTuple

import jax
import jax.numpy as jnp

from ... import config_loader

_F = jnp.float32

#: Each setting's allowed range, as `cda_selfplay.config.RANGE_BOUNDS` has it.
BOUNDS = {
    "value_step_sd": (0.0, 1e4),
    "jump_prob": (0.0, 1.0),
    "jump_sd": (0.0, 1e5),
    "regime_switch_prob": (0.0, 1.0),
    "regime_high_mult": (1.0, 100.0),
}


class ValueConfig(NamedTuple):
    value_step_sd: float
    jump_prob: float
    jump_sd: float
    regime_switch_prob: float
    regime_high_mult: float


class ValueState(NamedTuple):
    value: jax.Array  # float32, ticks
    regime: jax.Array  # bool: volatile


class Draws(NamedTuple):
    u_regime: jax.Array
    u_jump: jax.Array
    z_jump: jax.Array
    z_value: jax.Array


def from_config(**override) -> ValueConfig:
    """The settings of `tunable_constants.json` -> `jax_research`, any of which an argument overrides; a
    value outside its range, or a key that is not a setting, is refused by name."""
    group = config_loader.constants("jax_research")
    values = {k: group[k] for k in BOUNDS}
    unknown = set(override) - set(BOUNDS)
    if unknown:
        raise ValueError(
            f"unknown research value settings {sorted(unknown)}; valid: {sorted(BOUNDS)}"
        )
    values.update(override)
    for name, (low, high) in BOUNDS.items():
        v = values[name]
        if isinstance(v, bool) or not isinstance(v, (int, float)) or not low <= v <= high:
            raise ValueError(f"research.{name} must be a number in [{low}, {high}]; got {v!r}")
    return ValueConfig(**{k: float(v) for k, v in values.items()})


def reset(start_price) -> ValueState:
    """The value at an episode's start, in a calm regime."""
    return ValueState(jnp.asarray(start_price, _F), jnp.asarray(False))


def draw(key) -> Draws:
    """A step's draws from its key, as the research market takes them (see the module docstring)."""
    k = jax.random.split(key, 8)
    return Draws(
        u_regime=jax.random.uniform(k[7], (), _F),
        u_jump=jax.random.uniform(k[3], (), _F),
        z_jump=jax.random.normal(k[4], (), _F),
        z_value=jax.random.normal(k[2], (), _F),
    )


def advance(cfg: ValueConfig, state: ValueState, draws: Draws) -> ValueState:
    """One step of the value (the draws given, so it is a pure function)."""
    regime = jnp.where(draws.u_regime < cfg.regime_switch_prob, ~state.regime, state.regime)
    vol = jnp.where(regime, _F(cfg.regime_high_mult), _F(1.0))
    jump = jnp.where(draws.u_jump < cfg.jump_prob, draws.z_jump * _F(cfg.jump_sd) * vol, _F(0.0))
    value = state.value + draws.z_value * _F(cfg.value_step_sd) * vol + jump
    return ValueState(value.astype(_F), regime)


def path(cfg: ValueConfig, key, start_price, n_steps: int):
    """`n_steps` steps from `start_price`, one key per step split off `key`. Returns (values, regimes) of
    length `n_steps`, the value after each step."""

    def body(state, k):
        state = advance(cfg, state, draw(k))
        return state, (state.value, state.regime)

    _, (values, regimes) = jax.lax.scan(body, reset(start_price), jax.random.split(key, n_steps))
    return values, regimes
