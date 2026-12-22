"""The told seat of the known-truth market K1 (Phase 7g-ii/7h): `research.told`.

Seat 0 is told the hidden value (quality HIGH, its signal the value) and every other agent has no signal; seat 0 has no risk or target and takes part
even if the episode's draw would have it sit out. The overlay applies this to the research state at every reset (`exchg_helper.reset_from`), so a run's
automatic resets are told-value episodes too. It needs the signals, need and action overlays; set `signals.signal_sd_high` to its smallest (1e-6) for the
signal to be the value.
"""

import jax.numpy as jnp

from . import signals as sg


def told(res):
    """The research state with seat 0 told the value and given no need."""
    quality = jnp.full(res.quality.shape, sg.NONE, jnp.int32).at[0].set(sg.HIGH)
    signal = jnp.where(quality == sg.HIGH, res.value.value.astype(jnp.float32), 0.0)
    traits = res.traits._replace(
        risk=res.traits.risk.at[0].set(0.0), has_target=res.traits.has_target.at[0].set(False)
    )
    active = None if res.active is None else res.active.at[0].set(True)
    return res._replace(quality=quality, signal=signal, traits=traits, active=active)
