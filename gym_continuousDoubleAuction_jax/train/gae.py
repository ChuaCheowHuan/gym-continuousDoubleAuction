"""Generalised advantage estimation: the counterpart of RLlib's `compute_value_targets` and the
standardisation its `GeneralAdvantageEstimation` connector applies.

The recursion runs backwards over the time axis (the first axis; the rest are batch axes). A step
that `terminated` has no successor, so its target does not bootstrap; a step that is `truncated`
(it ends a chunk of an episode that did not end) bootstraps from `next_values`, the value of the
state after it, but the recursion does not carry across the boundary. Both flags stop it.
`next_values[t]` is the value of the state after step `t`: the next row of `values` inside a chunk,
and the bootstrap value (of the observation the chunk stopped at) at its end.
"""

import jax
import jax.numpy as jnp


def value_targets(values, next_values, rewards, terminated, truncated, gamma, lambda_):
    """(value targets, advantages), each shaped like `values`; advantages are targets less values."""
    terminated = terminated.astype(values.dtype)
    truncated = truncated.astype(values.dtype)
    non_terminal = 1.0 - terminated
    propagate = non_terminal * (1.0 - truncated)
    delta = rewards + gamma * non_terminal * next_values - values

    def step(running, x):
        d, p = x
        running = d + gamma * lambda_ * p * running
        return running, running

    _, adv = jax.lax.scan(step, jnp.zeros_like(delta[0]), (delta, propagate), reverse=True)
    return adv + values, adv


def standardize(advantages, mask=None, floor=1e-4):
    """`(a - mean) / max(floor, std)` over the valid entries (population standard deviation)."""
    if mask is None:
        mean, std = jnp.mean(advantages), jnp.std(advantages)
    else:
        m = mask.astype(advantages.dtype)
        n = jnp.maximum(m.sum(), 1.0)
        mean = (advantages * m).sum() / n
        std = jnp.sqrt((((advantages - mean) ** 2) * m).sum() / n)
    return (advantages - mean) / jnp.maximum(floor, std)
