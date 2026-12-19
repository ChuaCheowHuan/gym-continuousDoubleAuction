"""Stage 1b market checks on the JAX core market (build plan, Stage 1b; judge.md 1 and 2).

* the config rejects unknown keys and out-of-range values;
* conservation: positions sum to zero and cash plus fees sums to zero after every
  step, and no seat passes the position cap;
* K1: a seat told the hidden value earns after fees, and more than any other seat;
* a random seat's trading P&L is zero up to noise, so it loses about the fees;
* the fee-to-edge rule: the value moves at least five round-trip taker fees over an
  episode, on average, at the packaged settings.
"""

from __future__ import annotations

import functools

import numpy as np
import pytest

jax = pytest.importorskip("jax")

import jax.numpy as jnp  # noqa: E402

from cda_selfplay import config as cfgmod  # noqa: E402
from cda_selfplay import market as mk  # noqa: E402

CFG = cfgmod.load()


def test_config_rejects_unknown_and_out_of_range():
    with pytest.raises(KeyError):
        cfgmod.load(not_a_key=1)
    with pytest.raises(ValueError):
        cfgmod.load(taker_fee_bps=-1.0)
    with pytest.raises(ValueError):
        cfgmod.load(signal_probs=(0.5, 0.5, 0.5))
    assert CFG.n_seats == CFG.learning_seats + CFG.random_seats


def _random_actions(cfg, key):
    dims = mk.action_dims(cfg)
    ks = jax.random.split(key, 3)
    return jnp.stack(
        [jax.random.randint(ks[h], (cfg.learning_seats,), 0, dims[h]) for h in range(3)], axis=1
    ).astype(jnp.int32)


def _told_actions(cfg, s, key):
    """Seat 0 is told the value; the rest act at random.

    Every trade the told seat makes is worth more than its fee in expectation: it buys
    only when the value is more than three taker fees above the reference price, and
    sells only when it is that far below. Otherwise it holds, because flattening inside
    the band would trade with no edge and pay the fee.
    """
    a = _random_actions(cfg, key)
    ref = mk.ref_price(s.book, s.last).astype(jnp.float32)
    edge = s.value - ref
    fee = cfg.start_price * cfg.taker_fee_bps / 1e4
    hold = jnp.round((s.pos[0] + cfg.position_cap) / (2 * cfg.position_cap) * (cfg.target_bins - 1))
    tgt = jnp.where(edge > 3 * fee, cfg.target_bins - 1, jnp.where(edge < -3 * fee, 0, hold))
    return a.at[0].set(jnp.array([tgt, 0, 0]).astype(jnp.int32))


@functools.partial(jax.jit, static_argnums=(0, 1, 2))
def _episodes(cfg, told, n_env, key):
    k0, k1 = jax.random.split(key)
    states = jax.vmap(lambda k: mk.reset(cfg, k))(jax.random.split(k0, n_env))

    def one(carry, k):
        states = carry
        ks = jax.random.split(k, n_env)
        if told:
            acts = jax.vmap(lambda s, kk: _told_actions(cfg, s, kk))(states, ks)
        else:
            acts = jax.vmap(lambda kk: _random_actions(cfg, kk))(ks)
        states, _, _, pnl = jax.vmap(lambda s, a: mk.step(cfg, s, a))(states, acts)
        resid = jnp.abs(jnp.sum(states.cash, axis=1) + jnp.sum(states.fees_paid, axis=1))
        stats = (
            jnp.max(jnp.abs(jnp.sum(states.pos, axis=1))),
            jnp.max(jnp.abs(states.pos)),
            jnp.max(resid),
        )
        return states, stats

    states, stats = jax.lax.scan(one, states, jax.random.split(k1, cfg.episode_len))
    return states, jax.vmap(mk.nav)(states), stats


def test_conservation_and_cap_every_step():
    cfg = cfgmod.load(episode_len=64)
    states, pnl, (possum, posmax, resid) = _episodes(cfg, False, 16, jax.random.PRNGKey(0))
    assert int(jnp.max(possum)) == 0
    assert int(jnp.max(posmax)) <= cfg.position_cap
    # float32 money: allow a fraction of a tick per fill
    trades = int(jnp.max(states.trades))
    assert trades > 100
    assert float(jnp.max(resid)) <= 0.05 * trades
    assert int(jnp.max(states.book.overflow)) == 0
    # Settled P&L plus fees sums to zero, because positions sum to zero.
    total = jnp.sum(pnl, axis=1) + jnp.sum(states.fees_paid, axis=1)
    assert float(jnp.max(jnp.abs(total))) <= 0.05 * trades + 1e-3 * cfg.start_price


def test_told_value_seat_earns_most():
    states, pnl, _ = _episodes(CFG, True, 32, jax.random.PRNGKey(1))
    mean = np.asarray(jnp.mean(pnl, axis=0))
    se = np.asarray(jnp.std(pnl, axis=0)) / np.sqrt(pnl.shape[0])
    assert mean[0] > 3 * se[0], (mean[0], se[0])
    assert mean[0] > mean[1:].max(), mean


def test_random_seat_loses_about_the_fees():
    """A random seat's net P&L is a loss of about its fees.

    Its trading P&L before fees is small next to its fees but not exactly zero: half
    its orders rest, and they collect the spread from the random learning seats'
    market orders (measured 2026-12-18: +991 ticks a seat-episode against 5,978 of
    fees). Averaged over every seat it would be exactly zero by construction, since
    the market is zero-sum before fees, so only the random seats are tested.
    """
    cfg = CFG
    states, pnl, _ = _episodes(cfg, False, 64, jax.random.PRNGKey(2))
    L = cfg.learning_seats
    net = float(jnp.mean(pnl[:, L:]))
    fees = float(jnp.mean(states.fees_paid[:, L:]))
    trading = net + fees
    assert fees > 0 and net < 0
    assert abs(trading) < 0.25 * fees, (trading, fees)


def test_fee_to_edge_rule_holds_at_packaged_settings():
    rng = np.random.default_rng(0)
    n, T = 20_000, CFG.episode_len
    walk = rng.normal(0, CFG.value_step_sd, (n, T)).sum(axis=1)
    jumps = (rng.random((n, T)) < CFG.jump_prob) * rng.normal(0, CFG.jump_sd, (n, T))
    move = np.abs(walk + jumps.sum(axis=1)).mean()
    round_trip = 2 * CFG.start_price * CFG.taker_fee_bps / 1e4
    assert move >= 5 * round_trip, (move, round_trip)


def test_observation_shape_and_finite():
    s = mk.reset(CFG, jax.random.PRNGKey(3))
    s, _, _, _ = mk.step(CFG, s, _random_actions(CFG, jax.random.PRNGKey(4)))
    o = mk.observe(CFG, s)
    assert o.shape == (CFG.learning_seats, mk.obs_dim(CFG))
    assert bool(jnp.all(jnp.isfinite(o)))


def test_every_seat_takes_part_by_default():
    s = mk.reset(CFG, jax.random.PRNGKey(5))
    assert bool(jnp.all(s.active))


def test_variable_seat_counts_draw_within_range_and_vary():
    cfg = cfgmod.load(learning_seats_min=2, random_seats_min=0)
    L = cfg.learning_seats
    states = jax.vmap(lambda k: mk.reset(cfg, k))(jax.random.split(jax.random.PRNGKey(6), 200))
    n_l = np.asarray(jnp.sum(states.active[:, :L], axis=1))
    n_r = np.asarray(jnp.sum(states.active[:, L:], axis=1))
    assert n_l.min() >= 2 and n_l.max() <= L and len(set(n_l)) > 3
    assert n_r.min() >= 0 and n_r.max() <= cfg.random_seats and len(set(n_r)) > 1


def test_seats_sitting_out_never_trade_and_accounting_holds():
    cfg = cfgmod.load(episode_len=64, learning_seats_min=2, random_seats_min=0)
    states, pnl, (possum, posmax, resid) = _episodes(cfg, False, 16, jax.random.PRNGKey(7))
    off = ~states.active
    assert bool(jnp.any(off))
    for field in (states.pos, states.cash, states.fees_paid):
        assert float(jnp.max(jnp.abs(jnp.where(off, field, 0)))) == 0.0
    assert int(jnp.max(possum)) == 0
    assert int(jnp.max(posmax)) <= cfg.position_cap
    trades = int(jnp.max(states.trades))
    assert float(jnp.max(resid)) <= 0.05 * max(trades, 1)


@pytest.mark.parametrize("step", [1, 2, 3])
def test_inventory_reference_and_deadline_charge(step):
    cfg = cfgmod.load(random_order_prob_max=0.0)
    s = mk.reset(cfg, jax.random.PRNGKey(9))
    # No quotes or fills. Check a partial buy, a completed sell and an untargeted seat.
    s = s._replace(
        t=jnp.int32(step - 1),
        pos=s.pos.at[:3].set(jnp.array([10, -20, 10])),
        has_target=s.has_target.at[:3].set(jnp.array([True, True, False])),
        target=s.target.at[:3].set(jnp.array([30, -20, 30])),
        deadline=s.deadline.at[:3].set(2),
        risk=s.risk.at[:3].set(1e-5),
    )
    actions = jnp.zeros((cfg.learning_seats, 3), dtype=jnp.int32)
    after, reward, _, _ = mk.step(cfg, s, actions)
    np.testing.assert_array_equal(after.pos, s.pos)
    pnl = (mk.nav(after) - mk.nav(s))[:3] * cfg.reward_scale
    expected = np.array([400, 0, 100] if step <= 2 else [100, 400, 100]) * 1e-5
    if step == 2:
        expected[0] += 20 * 0.05
    np.testing.assert_allclose(pnl - reward[:3], expected, atol=1e-6)


def test_urgency_is_signed_clipped_and_only_live_in_final_twenty_steps():
    assert CFG.progress_coefficient == 0 and CFG.target_penalty == 0.05
    s = mk.reset(CFG, jax.random.PRNGKey(18))
    s = s._replace(
        t=jnp.int32(150),
        deadline=150 + jnp.array([21, 20, 11, 1, 0, 1, 1, 1]),
        has_target=jnp.arange(8) != 5,
        target=jnp.array([30, 30, -10, -40, 30, 30, 10, 10]),
        pos=s.pos.at[:8].set(jnp.array([0, 0, 0, 0, 0, 0, 15, 10])),
        ep=s.ep._replace(max_market_order=jnp.int32(10)),
    )
    obs = mk.observe(CFG, s)
    np.testing.assert_allclose(obs[:, -18], [0, 0.05, -0.5, -1, 0, 0, -0.5, 0])
    b = cfgmod.load(urgency_window=0)
    np.testing.assert_array_equal(np.delete(obs, -18, axis=1), mk.observe(b, s))
    assert mk.obs_dim(CFG) == mk.obs_dim(b) + 1


@pytest.mark.parametrize("remaining", [21, 20, 1, 0])
def test_progress_uses_all_fills_in_last_twenty_steps(remaining):
    cfg = cfgmod.load(random_order_prob_max=0.0, progress_coefficient=0.05)
    s = mk.reset(cfg, jax.random.PRNGKey(18))
    # Post bids, then sell into them. Both passive and active fills move inventory.
    actions = jnp.zeros((cfg.learning_seats, 3), dtype=jnp.int32)
    bids = actions.at[:, 0].set(cfg.target_bins // 2).at[:, 1].set(1)
    s = mk.step(cfg, s, bids)[0]
    s = s._replace(
        has_target=jnp.ones_like(s.has_target),
        target=jnp.full_like(s.target, -30),
        deadline=jnp.full_like(s.deadline, s.t + remaining),
    )
    end, reward, _, _ = mk.step(cfg, s, actions)
    pos = np.asarray(end.pos[: cfg.learning_seats])
    assert pos.min() < 0 < pos.max()
    np.testing.assert_array_equal(end.rec.maker_q - end.rec.taker_q, end.pos)
    assert end.rec.taker_q.sum() == end.rec.maker_q.sum() > 0
    gap = np.abs(-30 - pos)
    pnl = (mk.nav(end) - mk.nav(s))[: cfg.learning_seats] * cfg.reward_scale
    expected = pnl - s.risk * (gap if remaining > 0 else pos) ** 2
    if remaining == 1:
        expected -= 0.05 * gap
    if 1 <= remaining <= 20:
        expected += 0.05 * (30 - gap)
    np.testing.assert_allclose(reward, expected, atol=1e-6)
    d = cfgmod.load(random_order_prob_max=0.0)
    b = cfgmod.load(random_order_prob_max=0.0, urgency_window=0)
    np.testing.assert_array_equal(mk.step(d, s, actions)[1], mk.step(b, s, actions)[1])
    if 1 <= remaining <= 20:
        np.testing.assert_allclose(reward - mk.step(d, s, actions)[1], 0.05 * (30 - gap), atol=1e-6)
    untargeted = s._replace(has_target=jnp.zeros_like(s.has_target))
    plain = mk.step(cfg, untargeted, actions)[1]
    np.testing.assert_allclose(plain, pnl - s.risk * pos**2, atol=1e-6)


def test_a_seat_sitting_out_gets_no_reward():
    cfg = cfgmod.load(learning_seats_min=1)
    s = mk.reset(cfg, jax.random.PRNGKey(8))
    s = s._replace(active=s.active.at[0].set(False))
    for i in range(20):
        s, reward, _, _ = mk.step(cfg, s, _random_actions(cfg, jax.random.PRNGKey(100 + i)))
        assert float(reward[0]) == 0.0
