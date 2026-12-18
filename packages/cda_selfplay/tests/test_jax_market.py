"""The benchmark market trades, and conserves positions and cash up to fees."""

from __future__ import annotations

import pytest

jax = pytest.importorskip("jax")

import jax.numpy as jnp  # noqa: E402

from jax_bench import market as mk  # noqa: E402


def test_random_play_trades_and_conserves():
    s = mk.reset(jax.random.PRNGKey(0))
    step = jax.jit(mk.step)
    key = jax.random.PRNGKey(1)
    traded_steps = 0
    for _ in range(300):
        key, k = jax.random.split(key)
        ks = jax.random.split(k, 3)
        actions = jnp.stack(
            [jax.random.randint(ks[h], (mk.N_AGENTS,), 0, mk.ACTION_DIMS[h]) for h in range(3)],
            axis=-1,
        ).astype(jnp.int32)
        before = s.pos
        s, reward, done = step(s, actions)
        traded_steps += int(jnp.any(s.pos != before))
        # Every fill has a buyer and a seller.
        assert int(jnp.sum(s.pos)) == 0
    assert traded_steps > 100, traded_steps
    assert int(s.book.overflow) == 0
    # Cash only leaves the agents as fees.
    fees = mk.N_AGENTS * mk.START_CASH - float(jnp.sum(s.cash))
    assert fees > 0
    assert fees < 0.01 * mk.N_AGENTS * mk.START_CASH
    obs = mk.observe(s, jax.random.PRNGKey(2))
    assert obs.shape == (mk.N_AGENTS, mk.OBS_DIM) == (8, 233)
