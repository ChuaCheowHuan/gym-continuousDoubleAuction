"""The JAX reward and episode status equal gym-CDA's `RewardModel` and `EpisodeStatus`.

Real gym-CDA traders after random steps, with their per-step counters, previous NAV, peak NAV and
drawdown set to varied values (gym-CDA clears the counters by the end of a step), go through both
implementations and the rewards, the six terms and the drawdown carried to the next step are
compared. For the episode status the same bankrupt traders are terminated in both and the books,
the escrow returned and the flags are compared.
"""

from decimal import Decimal

import numpy as np
import pytest

import jax
import jax.numpy as jnp

from gym_continuousDoubleAuction.envs.continuousDoubleAuction_env import continuousDoubleAuctionEnv
from gym_continuousDoubleAuction.envs.exchg.reward_helper import RewardModel
from gym_continuousDoubleAuction_jax.envs.account import money
from gym_continuousDoubleAuction_jax.envs.exchg import done_helper as dh
from gym_continuousDoubleAuction_jax.envs.exchg import reward_helper as rh
from worldkit import accs_from_gym, book_from_gym

UNIT = money.UNIT
_reward = jax.jit(lambda cfg, accs, dd: rh.set_reward(cfg, accs, dd), static_argnums=())
_reward_nav = jax.jit(lambda cfg, accs, dd, nav, prev: rh.set_reward(cfg, accs, dd, nav, prev))


def _env(agents=5, seed=0, steps=15):
    env = continuousDoubleAuctionEnv({"num_of_agents": agents})
    env.reset(seed=seed)
    for _ in range(steps):
        env.step({a: env.action_spaces[a].sample() for a in env.agents})
    return env


def _units(x):
    return Decimal(int(x)) / UNIT


def test_the_reward_coefficients_are_read_from_the_same_config_as_gym_cda():
    model, cfg = RewardModel(), rh.from_config()
    assert [getattr(model, k) for k in rh.RewardConfig._fields] == list(cfg)
    with pytest.raises(ValueError, match="unknown"):
        rh.from_config(nonsense=1)


@pytest.mark.parametrize("seed", [0, 1, 2])
def test_the_reward_and_its_terms_equal_gym_cdas_for_every_trader(seed):
    env = _env(seed=seed)
    rng = np.random.default_rng(seed)
    branches = dict(loss=0, gain=0, deeper=0, recovered=0, override=0)
    for trial in range(30):
        coefs = {
            "order_penalty": float(rng.choice([0.0, 1e-5, 3e-3])),
            "trade_penalty": float(rng.choice([0.0, 2e-5, 4e-3])),
            "drawdown_penalty": float(rng.choice([0.0, 0.2, 1.7])),
            "passive_bonus": float(rng.choice([0.0, 2e-5, 5e-3])),
            "loss_multiplier": float(rng.choice([1.0, 1.5, 2.25])),
            "dead_action_penalty": float(rng.choice([0.0, 0.01])),
        }
        model, cfg = RewardModel(**coefs), rh.from_config(**coefs)
        dd_prev = []
        for tr in env.agent_traders:
            acc = tr.acc
            start = Decimal(acc.init_nav)
            acc.prev_nav = (
                start + Decimal(int(rng.integers(-300, 300))) * Decimal("0.01") * start / 100
            )
            acc.nav = (
                acc.prev_nav + Decimal(int(rng.integers(-400, 400))) / Decimal(1000) * start / 10
            )
            acc.max_nav = max(acc.nav, acc.prev_nav) + Decimal(int(rng.integers(0, 3))) * start / 50
            if trial % 3 == 0:  # a NAV above the recorded peak: the drawdown floors at zero
                acc.max_nav = acc.nav - start / 100
            acc.drawdown = float(int(rng.integers(0, 5)) * 123457) / UNIT * 1e3
            acc.order_step_placed = int(rng.integers(0, 4))
            acc.num_trades_step = int(rng.integers(0, 4))
            acc.num_passive_fills_step = int(rng.integers(0, 4))
            acc.num_unmatched_step = int(rng.integers(0, 3))
            dd_prev.append(round(acc.drawdown * UNIT))
        accs = accs_from_gym(env.traders)
        nav = prev = None
        if trial % 5 == 4:  # a terminal or liquidation valuation overrides both
            branches["override"] += 1
            nav_d = [
                Decimal(t.acc.nav) - Decimal(int(rng.integers(0, 40))) for t in env.agent_traders
            ]
            prev_d = [
                Decimal(t.acc.prev_nav) - Decimal(int(rng.integers(0, 90)))
                for t in env.agent_traders
            ]
            nav, prev = (
                jnp.array([money.to_units(x) for x in v], jnp.int64) for v in (nav_d, prev_d)
            )
        dd = jnp.array(dd_prev, jnp.int64)
        res = _reward_nav(cfg, accs, dd, nav, prev) if nav is not None else _reward(cfg, accs, dd)
        for i, tr in enumerate(env.agent_traders):
            nav_i = None if nav is None else nav_d[i]
            prev_i = None if prev is None else prev_d[i]
            prev_dd, out = float(tr.acc.drawdown), {}
            model.set_reward(out, tr, nav_i, prev_i)
            want, terms = out[f"agent_{tr.ID}"], tr.acc.reward_terms
            got = np.asarray(res.reward)[i]
            assert abs(got - want) < 1e-12, (trial, i, got, want)
            for k, name in enumerate(rh.TERMS):
                assert abs(np.asarray(res.terms)[i, k] - terms[name]) < 1e-12, (trial, i, name)
            assert abs(int(res.drawdown[i]) - round(float(tr.acc.drawdown) * UNIT)) <= 1
            change = float(tr.acc.drawdown) - prev_dd
            nav_change = float(
                (nav_i if nav_i is not None else tr.acc.nav)
                - (prev_i if prev_i is not None else tr.acc.prev_nav)
            )
            branches["loss" if nav_change < 0 else "gain"] += 1
            branches["deeper" if change > 0 else "recovered"] += change != 0 or 0
    assert all(v > 5 for v in branches.values()), branches


def test_the_loss_multiplier_weights_only_losses_and_the_terms_add_up_to_the_reward():
    env = _env()
    tr = env.agent_traders[0]
    acc = tr.acc
    acc.prev_nav = Decimal(acc.init_nav)
    cfg = rh.from_config(loss_multiplier=2.0, drawdown_penalty=0.0)
    for delta, factor in ((-1000, 2.0), (1000, 1.0)):
        acc.nav = Decimal(acc.init_nav) + delta
        acc.max_nav = Decimal(acc.nav)
        res = _reward(cfg, accs_from_gym(env.traders), jnp.zeros(len(env.traders), jnp.int64))
        change = delta / float(acc.init_nav)
        assert abs(float(res.terms[0, 0]) - change * factor) < 1e-12
        assert abs(float(res.reward[0]) - float(res.terms[0].sum())) < 1e-12


def _snapshot(book):
    return sorted(
        (s, int(book.price[s, j]), int(book.qty[s, j]), int(book.owner[s, j]))
        for s in (0, 1)
        for j in range(book.qty.shape[1])
        if int(book.qty[s, j]) > 0
    )


def _crowd(env, rng, n=80):
    for _ in range(n):
        side = "bid" if rng.random() < 0.5 else "ask"
        price = 100 - int(rng.integers(1, 20)) if side == "bid" else 100 + int(rng.integers(1, 20))
        owner = int(rng.integers(0, len(env.agent_traders)))
        tr = env.agent_traders[owner]
        order = {"type": "limit", "side": side, "price": price,
                 "quantity": int(rng.integers(1, 5)), "trade_id": owner}  # fmt: skip
        env.LOB.process_order(order, False, False)
        # gym-CDA's trader escrows what it rests; mirror it so the cancel has something to return
        tr.acc.cash_on_hold += Decimal(price) * order["quantity"]
        tr.acc.cash -= Decimal(price) * order["quantity"]


@pytest.mark.parametrize("seed", [0, 1, 2])
def test_a_bankrupt_trader_is_terminated_once_and_its_orders_are_cancelled(seed):
    env = _env(seed=seed, steps=10)
    rng = np.random.default_rng(seed)
    _crowd(env, rng)
    bankrupt = [0, 2] if seed != 1 else [1]
    for i in bankrupt:
        env.agent_traders[i].acc.nav = Decimal(int(rng.integers(-50, 0)))
    env.agent_traders[bankrupt[0]].acc.nav = Decimal(0)  # NAV of exactly zero is bankrupt
    env.done_set.add("agent_3")  # one trader already out in an earlier step
    env.agent_traders[3].acc.nav = Decimal(-5)  # still bankrupt, but not terminated again
    book, accs = book_from_gym(env.LOB, cap=256), accs_from_gym(env.traders)
    done0 = jnp.array(
        [f"agent_{t.ID}" in env.done_set for t in env.agent_traders]
        + [False] * (len(env.traders) - len(env.agent_traders))
    )
    got = jax.jit(dh.set_done)(book, accs, done0)
    flags, dones = {}, {}
    for tr in env.agent_traders:
        dones = env.set_done(dones, tr)
    want_book, want_accs = book_from_gym(env.LOB, cap=256), accs_from_gym(env.traders)
    assert _snapshot(got.book) == _snapshot(want_book)
    np.testing.assert_array_equal(np.asarray(got.accs.cash), np.asarray(want_accs.cash))
    np.testing.assert_array_equal(
        np.asarray(got.accs.cash_on_hold), np.asarray(want_accs.cash_on_hold)
    )
    newly = {f"agent_{i}" for i in np.flatnonzero(np.asarray(got.newly))}
    assert newly == {k for k, v in dones.items() if v} == {f"agent_{i}" for i in bankrupt}
    assert {f"agent_{i}" for i in np.flatnonzero(np.asarray(got.done))} == env.done_set
    assert any(s[3] in bankrupt for s in _snapshot(book)), (
        "the bankrupt traders had nothing resting"
    )
    assert not any(s[3] in bankrupt for s in _snapshot(got.book))
    assert flags == {}


def test_the_episode_ends_when_every_trader_is_out_or_the_horizon_is_reached():
    env = _env(agents=4, steps=3)
    n = len(env.agent_traders)
    status = env.episode_status
    for t_step, horizon, n_out in ((0, 64, 0), (62, 64, 1), (63, 64, 2), (5, 64, 4), (0, 1, 0)):
        status.done_set = {f"agent_{i}" for i in range(n_out)}
        agents0 = [f"agent_{i}" for i in range(n)]
        term, trunc, agents = status.set_all_done({}, list(agents0), n, t_step, horizon)
        done = jnp.array([f"agent_{i}" in status.done_set for i in range(n)])
        got = dh.set_all_done(jnp.zeros(n, bool), done, jnp.ones(n, bool), t_step, horizon)
        assert bool(got.all_terminated) == term["__all__"]
        assert bool(got.all_truncated) == trunc["__all__"]
        # per agent too: at the horizon every agent going into the step is terminated (#506)
        assert {f"agent_{i}": bool(got.terminated[i]) for i in range(n)} == {
            a: v for a, v in term.items() if a != "__all__"
        }
        assert [f"agent_{i}" for i in np.flatnonzero(np.asarray(got.agents))] == agents
        assert np.asarray(dh.is_live(done)).tolist() == [env.is_live(t) for t in env.agent_traders]
