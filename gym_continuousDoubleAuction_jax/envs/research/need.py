"""Need traits (7c): what each agent wants besides profit, as in `cda_selfplay`'s market.

Held in the agent's own reward, drawn per agent per episode:

* **Risk aversion**: uniform in `[0, risk_max]`; each step the reward loses `risk x position^2` (the position after the step).
* **A target**: with probability `target_prob`, a target position and a deadline. The target is drawn from the
  agent's own grid of `target_bins` positions evenly spaced over `[-position_cap, position_cap]`, among the nonzero
  ones within `target_max`, so that it can be met exactly. The deadline is a step uniform from `deadline_min_frac` of
  the episode to its end. At the deadline step the reward loses `target_penalty x |target - position|`.

The two penalties are returned separately and applied in the research market's order, `(x - risk_term) - deadline_term`, so a
recorded reward is reproduced to the last place (the research step may fuse `penalty x shortfall` into the subtraction, one
rounding fewer). The observation has four channels (`CHANNELS`): the risk as a share of
`risk_max`, whether there is a target, the target as a share of the cap, and the time left to the deadline as a share of
the episode.

`float32`, with the research market's draws (the reset key split eleven ways: risk 1, target flag 2, target 3, deadline 4).
Traits and the channels are bit for bit when evaluated eagerly (under `jit` the risk channel can differ in the last place:
XLA turns a division by a constant into a multiplication by its reciprocal).
Register entry 58.
"""

from typing import NamedTuple

import jax
import jax.numpy as jnp

from ... import config_loader
from .action import target_grid

_F = jnp.float32

#: The ranges `cda_selfplay.config.RANGE_BOUNDS` allows, and whether the setting is a whole number.
BOUNDS = {
    "risk_max": (0.0, 1.0, False),
    "target_prob": (0.0, 1.0, False),
    "target_max": (0, 10_000, True),
    "target_penalty": (0.0, 1e3, False),
    "deadline_min_frac": (1e-6, 1.0, False),
    "position_cap": (1, 10_000, True),
}
CHANNELS = ("risk", "has_target", "target", "deadline")


class NeedConfig(NamedTuple):
    risk_max: float
    target_prob: float
    target_max: int
    target_penalty: float
    deadline_min_frac: float
    position_cap: int
    target_bins: int


class Traits(NamedTuple):
    risk: jax.Array  # float32 [n]
    has_target: jax.Array  # bool [n]
    target: jax.Array  # int32 [n]
    deadline: jax.Array  # int32 [n]: the step at which the target is judged


def from_config(**override) -> NeedConfig:
    """The settings of `tunable_constants.json` -> `jax_research`, any of which an argument overrides; a value outside
    its range, a `target_max` above `position_cap`, fewer than two `target_bins`, or a key that is not a setting, is
    refused by name."""
    group = config_loader.constants("jax_research")
    names = tuple(BOUNDS) + ("target_bins",)
    values = {k: group[k] for k in names}
    unknown = set(override) - set(names)
    if unknown:
        raise ValueError(
            f"unknown research need settings {sorted(unknown)}; valid: {sorted(names)}"
        )
    values.update(override)
    for name, (low, high, whole) in BOUNDS.items():
        v = values[name]
        ok = not isinstance(v, bool) and isinstance(v, (int, float)) and low <= v <= high
        if ok and whole:
            ok = v == int(v)
        if not ok:
            raise ValueError(
                f"research.{name} must be a {'whole ' if whole else ''}number in [{low}, {high}]; got {v!r}"
            )
    bins = values["target_bins"]
    if isinstance(bins, bool) or not isinstance(bins, int) or bins < 2:
        raise ValueError(f"research.target_bins must be a whole number >= 2; got {bins!r}")
    if values["target_max"] > values["position_cap"]:
        raise ValueError(
            f"research.target_max ({values['target_max']}) must not exceed research.position_cap ({values['position_cap']})"
        )
    return NeedConfig(
        risk_max=float(values["risk_max"]),
        target_prob=float(values["target_prob"]),
        target_max=int(values["target_max"]),
        target_penalty=float(values["target_penalty"]),
        deadline_min_frac=float(values["deadline_min_frac"]),
        position_cap=int(values["position_cap"]),
        target_bins=int(bins),
    )


def grid(cfg: NeedConfig) -> jax.Array:
    """The positions an agent's target is drawn from: `target_bins` evenly spaced over `[-position_cap, position_cap]`."""
    return target_grid(cfg.position_cap, cfg.target_bins)


def draw_traits(cfg: NeedConfig, key, n: int, horizon, cap=None) -> Traits:
    """`n` agents' traits for an episode of `horizon` steps, from the reset key (split eleven ways, as the research market does). `cap`
    is each agent's position cap (an array `[n]`); None is `cfg.position_cap` for everyone."""
    k = jax.random.split(key, 11)
    risk = jax.random.uniform(k[1], (n,), _F) * _F(cfg.risk_max)
    has_target = jax.random.uniform(k[2], (n,), _F) < _F(cfg.target_prob)
    cap = cfg.position_cap if cap is None else cap
    positions = jnp.broadcast_to(target_grid(cap, cfg.target_bins), (n, cfg.target_bins))
    limit = jnp.minimum(jnp.asarray(cfg.target_max), jnp.asarray(cap))[..., None]
    ok = (jnp.abs(positions) <= limit) & (positions != 0)
    score = jnp.where(ok, jax.random.uniform(k[3], positions.shape, _F), _F(-1.0))
    pick = jnp.argmax(score, axis=1)
    drawn = jnp.take_along_axis(positions, pick[:, None], axis=1)[:, 0]
    target = jnp.where(jnp.any(ok, axis=1), drawn, 0).astype(jnp.int32)
    t_end = jnp.asarray(horizon, jnp.int32)
    lo = jnp.floor(_F(cfg.deadline_min_frac) * t_end).astype(jnp.int32)
    deadline = lo + jnp.floor(jax.random.uniform(k[4], (n,), _F) * (t_end - lo + 1)).astype(
        jnp.int32
    )
    return Traits(risk, has_target, target, deadline)


def risk_term(traits: Traits, position) -> jax.Array:
    """The step's inventory penalty `risk x position^2`, `position` being after the step."""
    pl = jnp.asarray(position).astype(_F)
    return traits.risk * pl * pl


def deadline_term(cfg: NeedConfig, traits: Traits, position, step) -> jax.Array:
    """The target penalty: `target_penalty x |target - position|` at the agent's deadline step, else 0. `step` is the
    step count after this step."""
    shortfall = jnp.abs(traits.target - jnp.asarray(position, jnp.int32)).astype(_F)
    at_deadline = traits.has_target & (jnp.asarray(step, jnp.int32) == traits.deadline)
    return jnp.where(at_deadline, _F(cfg.target_penalty) * shortfall, _F(0.0))


def block(cfg: NeedConfig, traits: Traits, elapsed, horizon, cap=None) -> jax.Array:
    """The observation channels `[n, 4]` (`CHANNELS`) after `elapsed` steps of an episode of `horizon`. `cfg` is the configured
    (base) settings, which scale the risk; `cap` each agent's position cap, which scales the target (None is the base cap)."""
    cap = _F(cfg.position_cap) if cap is None else jnp.asarray(cap).astype(_F)
    total = jnp.asarray(horizon, jnp.int32).astype(_F)
    left = jnp.clip(
        traits.deadline - jnp.asarray(elapsed, jnp.int32), 0, jnp.asarray(horizon, jnp.int32)
    )
    return jnp.stack(
        [
            traits.risk / jnp.maximum(_F(cfg.risk_max), _F(1e-12)),
            traits.has_target.astype(_F),
            jnp.where(traits.has_target, traits.target / cap, _F(0.0)),
            jnp.where(traits.has_target, left / total, _F(0.0)),
        ],
        axis=1,
    )
