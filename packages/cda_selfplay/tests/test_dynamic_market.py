"""Per-episode variation of the core market (episode_ranges), off by default.

* with no range set, every episode takes the base values;
* each range draws inside its ends and varies;
* with every range on at once, accounting and each seat's own cap hold after every
  step, and every resting price sits on the episode's tick grid;
* an episode ends at its drawn length; volatile regimes raise the value's volatility.
"""

from __future__ import annotations

import numpy as np
import pytest

jax = pytest.importorskip("jax")

import jax.numpy as jnp  # noqa: E402

from cda_selfplay import book as jb  # noqa: E402
from cda_selfplay import config as cfgmod  # noqa: E402
from cda_selfplay import market as mk  # noqa: E402

CFG = cfgmod.load()

#: key -> (range to test, how to read the drawn value from EpisodeParams)
CASES = {
    "value_step_sd": ((1.0, 8.0), lambda e: e.value_step_sd),
    "jump_prob": ((0.0, 0.01), lambda e: e.jump_prob),
    "jump_sd": ((10.0, 80.0), lambda e: e.jump_sd),
    "regime_switch_prob": ((0.0, 0.05), lambda e: e.regime_switch_prob),
    "regime_high_mult": ((1.0, 4.0), lambda e: e.regime_high_mult),
    "signal_p_none": ((0.1, 0.5), lambda e: e.signal_probs[..., 0]),
    "signal_p_high": ((0.1, 0.4), lambda e: e.signal_probs[..., 2]),
    "signal_sd_low": ((20.0, 60.0), lambda e: e.signal_sd_low),
    "signal_sd_high": ((4.0, 12.0), lambda e: e.signal_sd_high),
    "maker_fee_bps": ((0.0, 40.0), lambda e: e.maker_fee_bps),
    "taker_fee_bps": ((10.0, 80.0), lambda e: e.taker_fee_bps),
    "tick_size": ((1, 3), lambda e: e.tick_size),
    "position_cap": ((10, 50), lambda e: e.cap[..., 0]),
    "quote_size": ((1, 10), lambda e: e.quote_size),
    "max_market_order": ((5, 30), lambda e: e.max_market_order),
    "episode_len": ((128, 512), lambda e: e.episode_len),
    "random_order_prob_max": ((0.0, 1.0), lambda e: e.random_order_prob_max),
    "random_max_size": ((1, 20), lambda e: e.random_max_size),
    "random_max_offset": ((1, 8), lambda e: e.random_max_offset),
    "risk_max": ((0.0, 0.0001), lambda e: e.risk_max),
    "target_prob": ((0.0, 1.0), lambda e: e.target_prob),
    "target_max": ((5, 40), lambda e: e.target_max),
    "target_penalty": ((0.0, 0.1), lambda e: e.target_penalty),
    "deadline_min_frac": ((0.1, 0.9), lambda e: e.deadline_min_frac),
    "capital_mult": ((0.2, 2.0), lambda e: e.capital),
}

ALL_ON = {k: list(v[0]) for k, v in CASES.items()}
ALL_ON.update({"fee_tier_spread": [0.0, 0.5], "pro_rata_prob": [0.0, 1.0]})


def _draws(cfg, n=300, seed=0):
    return jax.vmap(lambda k: mk.draw_episode(cfg, k))(
        jax.random.split(jax.random.PRNGKey(seed), n)
    )


def test_no_range_means_base_values_in_every_episode():
    ep = _draws(CFG, 50)
    assert np.allclose(np.asarray(ep.value_step_sd), CFG.value_step_sd)
    assert np.allclose(np.asarray(ep.taker_fee_bps), CFG.taker_fee_bps)
    assert np.all(np.asarray(ep.cap) == CFG.position_cap)
    assert np.all(np.asarray(ep.episode_len) == CFG.episode_len)
    assert np.all(np.asarray(ep.tick_size) == CFG.tick_size)
    assert np.all(np.asarray(ep.pro_rata) == 0)
    assert np.allclose(np.asarray(ep.fee_mult), 1.0)
    assert np.allclose(np.asarray(ep.signal_probs), np.array(CFG.signal_probs), atol=1e-6)


@pytest.mark.parametrize("name", sorted(CASES))
def test_each_range_draws_inside_its_ends_and_varies(name):
    (lo, hi), read = CASES[name]
    cfg = cfgmod.load(episode_ranges={name: [lo, hi]})
    v = np.asarray(read(_draws(cfg)), dtype=float)
    assert v.min() >= lo - 1e-6 and v.max() <= hi + 1e-6, (v.min(), v.max())
    assert v.std() > 0


def test_capital_and_fee_tiers_differ_between_seats():
    cfg = cfgmod.load(episode_ranges={"capital_mult": [0.2, 2.0], "fee_tier_spread": [0.3, 0.3]})
    ep = mk.draw_episode(cfg, jax.random.PRNGKey(1))
    assert np.asarray(ep.capital).std() > 0
    assert np.all(
        np.asarray(ep.cap) == np.maximum(np.round(cfg.position_cap * np.asarray(ep.capital)), 1)
    )
    fm = np.asarray(ep.fee_mult)
    assert fm.std() > 0 and fm.min() >= 0.7 - 1e-6 and fm.max() <= 1.3 + 1e-6


def test_pro_rata_share_follows_its_probability():
    cfg = cfgmod.load(pro_rata_prob=0.5)
    share = float(np.asarray(_draws(cfg, 1000).pro_rata).mean())
    assert 0.4 < share < 0.6


def _random_actions(cfg, key):
    dims = mk.action_dims(cfg)
    ks = jax.random.split(key, 3)
    return jnp.stack(
        [jax.random.randint(ks[h], (cfg.learning_seats,), 0, dims[h]) for h in range(3)], axis=1
    ).astype(jnp.int32)


def test_everything_on_keeps_accounting_caps_and_the_tick_grid():
    ranges = dict(ALL_ON, episode_len=[64, 128])
    cfg = cfgmod.load(
        episode_ranges=ranges, learning_seats_min=2, random_seats_min=0, episode_len=128
    )
    n = 24
    states = jax.vmap(lambda k: mk.reset(cfg, k))(jax.random.split(jax.random.PRNGKey(2), n))

    @jax.jit
    def run(states, key):
        def one(states, k):
            acts = jax.vmap(lambda kk: _random_actions(cfg, kk))(jax.random.split(k, n))
            states, _, _, _ = jax.vmap(lambda s, a: mk.step(cfg, s, a))(states, acts)
            over_cap = jnp.max(jnp.abs(states.pos) - states.ep.cap)
            resid = jnp.max(
                jnp.abs(jnp.sum(states.cash, axis=1) + jnp.sum(states.fees_paid, axis=1))
            )
            possum = jnp.max(jnp.abs(jnp.sum(states.pos, axis=1)))
            return states, (over_cap, resid, possum)

        return jax.lax.scan(one, states, jax.random.split(key, cfg.episode_len))

    states, (over_cap, resid, possum) = run(states, jax.random.PRNGKey(3))
    assert int(jnp.max(over_cap)) <= 0
    assert int(jnp.max(possum)) == 0
    trades = int(jnp.max(states.trades))
    assert trades > 50
    assert float(jnp.max(resid)) <= 0.05 * trades
    assert int(jnp.max(states.book.overflow)) == 0
    # Every resting price sits on its episode's tick grid.
    tick = np.asarray(states.ep.tick_size)[:, None, None]
    live = np.asarray(states.book.qty) > 0
    prices = np.asarray(states.book.price)
    assert np.all((prices % tick == 0) | ~live)
    assert len(set(np.asarray(states.ep.tick_size).tolist())) > 1
    assert 0 < int(np.asarray(states.ep.pro_rata).sum()) < n


def test_an_episode_ends_at_its_drawn_length():
    cfg = cfgmod.load(episode_ranges={"episode_len": [64, 128]})
    s = mk.reset(cfg, jax.random.PRNGKey(4))
    length = int(s.ep.episode_len)
    for i in range(length):
        s, _, done, _ = mk.step(cfg, s, _random_actions(cfg, jax.random.PRNGKey(i)))
        assert bool(done) == (i + 1 == length)


def test_volatile_regimes_raise_the_value_volatility():
    def value_moves(cfg):
        s = jax.vmap(lambda k: mk.reset(cfg, k))(jax.random.split(jax.random.PRNGKey(5), 64))

        @jax.jit
        def run(s):
            def one(s, k):
                acts = jax.vmap(lambda kk: _random_actions(cfg, kk))(jax.random.split(k, 64))
                s2, _, _, _ = jax.vmap(lambda st, a: mk.step(cfg, st, a))(s, acts)
                return s2, s2.value - s.value

            return jax.lax.scan(one, s, jax.random.split(jax.random.PRNGKey(6), 128))[1]

        return float(jnp.std(run(s)))

    base = cfgmod.load(episode_len=128)
    hot = cfgmod.load(episode_len=128, regime_switch_prob=0.1, regime_high_mult=4.0)
    assert value_moves(hot) > 1.5 * value_moves(base)


def test_pro_rata_episodes_use_pro_rata_matching():
    """With pro-rata, a market order shares a level between two resting orders."""
    book = jb.empty(8)
    book, *_ = jb.submit(book, jb.ASK, jb.LIMIT, 100, 6, 1, jb.PRO_RATA)
    book, *_ = jb.submit(book, jb.ASK, jb.LIMIT, 100, 6, 2, jb.PRO_RATA)
    _, fills, _, _ = jb.submit(book, jb.BID, jb.MARKET, 0, 4, 3, jb.PRO_RATA)
    by_owner = {int(o): int(q) for o, q in zip(fills.owner, fills.qty) if q > 0}
    assert by_owner == {1: 2, 2: 2}
