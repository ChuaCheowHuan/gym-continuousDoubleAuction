"""Instruments, each checked on a case whose answer is known (docs/instruments.md)."""

from __future__ import annotations

import functools

import numpy as np
import pytest

jax = pytest.importorskip("jax")

import jax.numpy as jnp  # noqa: E402

from cda_selfplay import config as cfgmod  # noqa: E402
from cda_selfplay import instruments as ins  # noqa: E402
from cda_selfplay import market as mk  # noqa: E402

CFG = cfgmod.load()
L = CFG.learning_seats
MID_BIN = CFG.target_bins // 2


def _random_actions(cfg, key):
    dims = mk.action_dims(cfg)
    ks = jax.random.split(key, 3)
    return jnp.stack(
        [jax.random.randint(ks[h], (cfg.learning_seats,), 0, dims[h]) for h in range(3)], axis=1
    ).astype(jnp.int32)


def _scripted(cfg, s, key, role):
    """Seat 0 plays `role`; every other learning seat acts at random."""
    a = _random_actions(cfg, key)
    fee = cfg.start_price * cfg.taker_fee_bps / 1e4
    if role == "maker":  # flat, quoting one tick either side
        return a.at[0].set(jnp.array([MID_BIN, 1, 1], jnp.int32))
    if role == "told":
        ref = mk.ref_price(s.book, s.last).astype(jnp.float32)
        edge = s.value - ref
        hold = jnp.round(
            (s.pos[0] + cfg.position_cap) / (2 * cfg.position_cap) * (cfg.target_bins - 1)
        )
        tgt = jnp.where(edge > 3 * fee, cfg.target_bins - 1, jnp.where(edge < -3 * fee, 0, hold))
        return a.at[0].set(jnp.array([tgt, 0, 0]).astype(jnp.int32))
    if role == "executor":  # straight to its own target, no quotes
        frac = (s.target[0] + cfg.position_cap) / (2 * cfg.position_cap)
        tgt = jnp.round(frac * (cfg.target_bins - 1))
        return a.at[0].set(jnp.array([tgt, 0, 0]).astype(jnp.int32))
    return a


@functools.partial(jax.jit, static_argnums=(0, 1, 2))
def _run(cfg, role, n_env, key):
    k0, k1 = jax.random.split(key)
    states = jax.vmap(lambda k: mk.reset(cfg, k))(jax.random.split(k0, n_env))

    def one(states, k):
        ks = jax.random.split(k, n_env)
        acts = jax.vmap(lambda s, kk: _scripted(cfg, s, kk, role))(states, ks)
        states, _, _, _ = jax.vmap(lambda s, a: mk.step(cfg, s, a))(states, acts)
        return states, None

    states, _ = jax.lax.scan(one, states, jax.random.split(k1, cfg.episode_len))
    return states


def _first(states, i=0):
    return jax.tree.map(lambda x: x[i], states)


# --- accounting and attribution -------------------------------------------------


def test_accounting_holds_and_a_tampered_ledger_raises():
    s = _run(CFG, "random", 8, jax.random.PRNGKey(0))
    ins.check_accounting(s)
    ins.check_positions(s)
    with pytest.raises(ins.AccountingAlarm):
        ins.check_accounting(s._replace(cash=s.cash.at[:, 0].add(25.0)))
    with pytest.raises(ins.PositionAlarm):
        ins.check_positions(s._replace(pos=s.pos.at[:, 0].set(CFG.position_cap + 1)))


def test_attribution_adds_up_and_is_zero_sum():
    s = _run(CFG, "told", 8, jax.random.PRNGKey(1))
    att = ins.attribution(s)
    assert np.allclose(att.trading - att.fees + att.rule, att.nav, atol=1e-3)
    # No marking or liquidation rule in the core: rule P&L is rounding only.
    assert np.max(np.abs(att.rule)) < 1.0
    # Trading is zero-sum before fees, pair by pair.
    pair = att.by_counterparty
    assert np.allclose(pair, -np.swapaxes(pair, -1, -2), atol=1e-2)
    assert np.allclose(att.trading.sum(-1), 0.0, atol=1e-1)
    assert not np.any(ins.rule_pnl_alarm(att, 0))
    by = ins.pnl_by_class(att, 0, np.array([0] * L + [1] * CFG.random_seats))
    assert np.allclose(by[0] + by[1], att.trading[:, 0], atol=1e-2)


# --- the census ---------------------------------------------------------------------


def test_census_finds_the_maker_the_informed_and_the_executor():
    maker = ins.census(_run(CFG, "maker", 8, jax.random.PRNGKey(2)), CFG)
    assert np.mean(maker.cell[:, 0] == ins.MAKER) >= 0.75, maker.cell[:, 0]
    assert np.all(maker.two_sided[:, 0] > 0.9) and np.all(maker.spread_capture[:, 0] > 0)

    told = ins.census(_run(CFG, "told", 8, jax.random.PRNGKey(3)), CFG)
    assert np.mean(told.cell[:, 0] == ins.INFORMED) >= 0.75, (told.cell[:, 0], told.alignment[:, 0])

    cfg_t = cfgmod.load(target_prob=1.0)
    ex_s = _run(cfg_t, "executor", 8, jax.random.PRNGKey(4))
    ex = ins.census(ex_s, cfg_t)
    assert np.all(ex.completion[:, 0] >= 0.95), ex.completion[:, 0]
    assert np.mean(ex.cell[:, 0] == ins.EXECUTOR) >= 0.75, ex.cell[:, 0]


def test_random_seats_are_not_informed_and_sat_out_seats_are_marked():
    """Random learning seats are not informed. They can meet the maker thresholds by
    chance (both sides posted in about 64% of steps, and any passive fill away from
    the mid shows positive capture), which is why Stage 2 judges the census against a
    random-population baseline (docs/stage1b.md section 7)."""
    cfg = cfgmod.load(learning_seats_min=2)
    c = ins.census(_run(cfg, "random", 8, jax.random.PRNGKey(5)), cfg)
    assert np.mean(c.cell[:, :L] == ins.INFORMED) < 0.1
    assert np.any(c.cell == ins.SAT_OUT)


def test_census_pass_needs_every_named_cell_in_most_markets():
    cells = np.full((10, L + CFG.random_seats), ins.OTHER)
    cells[:, 0], cells[:, 1], cells[:, 2] = ins.MAKER, ins.INFORMED, ins.EXECUTOR
    ok, details = ins.census_pass(cells, L)
    assert ok and details["present_share"]["maker"] == 1.0
    cells[:5, 1] = ins.OTHER
    assert not ins.census_pass(cells, L)[0]


# --- stylized facts and the trade floor --------------------------------------------


def test_stylized_facts_pass_on_clustered_heavy_tails_and_fail_on_a_dead_market():
    rng = np.random.default_rng(0)
    n = 4000
    sig = np.ones(n)
    r = np.zeros(n)
    for t in range(1, n):  # GARCH(1,1)-like returns: heavy tails, clustered volatility
        sig[t] = np.sqrt(0.05 + 0.15 * r[t - 1] ** 2 + 0.8 * sig[t - 1] ** 2)
        r[t] = sig[t] * rng.standard_normal()
    bounce = r - 0.6 * np.concatenate([[0], r[:-1]])  # adds a negative lag-1 autocorrelation
    mid = np.cumsum(bounce)
    imb = np.concatenate([[0], np.diff(mid)]) + rng.normal(0, 1, n)
    facts = ins.stylized_facts(mid, imb)
    ok = ins.facts_in_bands(facts)
    assert ok["kurtosis"] and ok["vol_clustering"] and ok["bounce"] and ok["flow_moves_price"], (
        facts
    )
    dead = ins.facts_in_bands(ins.stylized_facts(np.full(500, 1000.0), np.zeros(500)))
    assert not any(dead.values())


def test_market_facts_and_trade_floor_read_the_market():
    s = _run(CFG, "random", 4, jax.random.PRNGKey(6))
    facts = ins.market_facts(_first(s))
    assert set(facts) == set(ins.BANDS)
    rate, ok = ins.trade_floor(s, CFG)
    expected = np.asarray(s.trades) / L / CFG.episode_len * 50
    assert np.allclose(rate, expected) and np.all(ok)


# --- probes --------------------------------------------------------------------------


@functools.partial(jax.jit, static_argnums=(0, 1))
def _obs_rollout(cfg, steps, key):
    s = mk.reset(cfg, key)

    def one(s, k):
        o = mk.observe(cfg, s)
        y = s.value - mk.ref_price(s.book, s.last).astype(jnp.float32)
        s, _, _, _ = mk.step(cfg, s, _random_actions(cfg, k))
        return s, (o, y, s.quality)

    _, out = jax.lax.scan(one, s, jax.random.split(key, steps))
    return out


def test_probe_one_reads_the_value_only_where_a_signal_exists():
    cfg = cfgmod.load(signal_probs=[0.5, 0.0, 0.5])
    obs, y, q = (np.asarray(x) for x in _obs_rollout(cfg, 512, jax.random.PRNGKey(7)))
    high = [i for i in range(L) if q[0, i] == mk.HIGH]
    none = [i for i in range(L) if q[0, i] == mk.NONE]
    assert high and none

    def run(seat):
        X, t = obs[:, seat, :], y
        return ins.probe(X[:300], t[:300], X[300:], t[300:])

    assert run(high[0]).reads, run(high[0])
    assert not run(none[0]).reads, run(none[0])


def test_class_probe_reads_separable_labels_and_not_noise():
    rng = np.random.default_rng(1)
    X = rng.normal(size=(600, 5))
    labels = np.argmax(X[:, :3], axis=1)
    good = ins.probe(X[:400], labels[:400], X[400:], labels[400:], classes=True)
    noise = ins.probe(
        X[:400], rng.integers(0, 3, 400), X[400:], rng.integers(0, 3, 200), classes=True
    )
    assert good.reads and not noise.reads


def test_probe_three_measures():
    rng = np.random.default_rng(2)
    mid = np.cumsum(rng.normal(size=2000))
    lean_good = np.concatenate([mid[16:] - mid[:-16], np.zeros(16)]) + rng.normal(0, 1, 2000)
    assert ins.lean_move(lean_good, mid) > 0.5
    assert abs(ins.lean_move(rng.normal(size=2000), mid)) < 0.1
    mis = rng.normal(size=500)
    assert ins.pos_gap(mis * 10 + rng.normal(size=500), mis) > 0.9
    assert ins.pos_gap(np.zeros(500), mis) == 0.0


# --- plasticity monitors and learned-model alarms -----------------------------------


def test_plasticity_monitors_and_model_alarms():
    rng = np.random.default_rng(3)
    acts = rng.normal(size=(100, 10))
    acts[:, :4] = 0.0
    assert ins.dormant_share(acts) == pytest.approx(0.4)
    norms = ins.grad_norms({"pi": [{"w": np.ones((2, 2)), "b": np.zeros(2)}]})
    assert norms == {"pi/0/w": 2.0, "pi/0/b": 0.0}
    X = rng.normal(size=(400, 6))
    y = X @ rng.normal(size=6)
    assert ins.fixed_probe_fit(X[:300], y[:300], X[300:], y[300:]) > 0.99
    assert ins.collapse_alarm(np.ones((50, 4)))
    assert not ins.collapse_alarm(rng.normal(size=(500, 4)))
    assert ins.model_exploitation_alarm([10.0, 11.0], [5.0, 5.5], real_seed_sd=1.0)
    assert not ins.model_exploitation_alarm([5.2], [5.0], real_seed_sd=1.0)
