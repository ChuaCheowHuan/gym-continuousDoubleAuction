"""The JAX reward and episode status equal gym-CDA's `RewardModel` and `EpisodeStatus`.

Real gym-CDA traders after random steps, with their per-step counters, previous NAV, peak NAV and
drawdown set to varied values (gym-CDA clears the counters by the end of a step), went through
gym-CDA's reward; the accounts and its rewards, six terms and carried drawdown are stored in
`golden/reward_cases.json` (`golden/generate_env.py` (tag `rllib-final`)), and the JAX reward must match. For the
episode status the same bankrupt traders are terminated in both and the books, the escrow
returned and the flags are compared.
"""

import numpy as np
import pytest

import jax
import jax.numpy as jnp

from frozen import load, unpack
from gym_continuousDoubleAuction_jax.envs.account import money
from gym_continuousDoubleAuction_jax.envs.exchg import done_helper as dh
from gym_continuousDoubleAuction_jax.envs.exchg import reward_helper as rh
from worldkit import state_from_packed

UNIT = money.UNIT
CASES = "reward_cases.json"
REWARD_SEEDS, TRIALS = (0, 1, 2), 15
BANKRUPT_SEEDS = (0, 1, 2)
_reward = jax.jit(lambda cfg, accs, dd: rh.set_reward(cfg, accs, dd), static_argnums=())
_reward_nav = jax.jit(lambda cfg, accs, dd, nav, prev: rh.set_reward(cfg, accs, dd, nav, prev))


def test_the_reward_coefficients_are_read_from_the_same_config_as_gym_cda():
    assert list(rh.from_config()) == load(CASES)["coefficients"]
    with pytest.raises(ValueError, match="unknown"):
        rh.from_config(nonsense=1)


def trial_coefficients(rng):
    """The reward coefficients of one trial, drawn as the test draws them."""
    return {
        "order_penalty": float(rng.choice([0.0, 1e-5, 3e-3])),
        "trade_penalty": float(rng.choice([0.0, 2e-5, 4e-3])),
        "drawdown_penalty": float(rng.choice([0.0, 0.2, 1.7])),
        "passive_bonus": float(rng.choice([0.0, 2e-5, 5e-3])),
        "loss_multiplier": float(rng.choice([1.0, 1.5, 2.25])),
        "dead_action_penalty": float(rng.choice([0.0, 0.01])),
    }


@pytest.mark.parametrize("seed", REWARD_SEEDS)
def test_the_reward_and_its_terms_equal_gym_cdas_for_every_trader(seed):
    stored = dict(load(CASES)[f"reward/{seed}"])
    stored["branches"] = dict(stored["branches"])
    assert len(stored["trials"]) == TRIALS
    for trial, case in enumerate(stored["trials"]):
        cfg = rh.from_config(**case["coefs"])
        _, accs = state_from_packed(case["state"])
        dd = jnp.array(case["dd"], jnp.int64)
        if case["nav"] is not None:  # a terminal or liquidation valuation overrides both
            nav, prev = (jnp.array(case[k], jnp.int64) for k in ("nav", "prev"))
            res = _reward_nav(cfg, accs, dd, nav, prev)
        else:
            res = _reward(cfg, accs, dd)
        terms = unpack(case["terms"])
        for i, want in enumerate(case["reward"]):
            got = np.asarray(res.reward)[i]
            assert abs(got - want) < 1e-12, (trial, i, got, want)
            for k, name in enumerate(rh.TERMS):
                assert abs(np.asarray(res.terms)[i, k] - terms[i, k]) < 1e-12, (trial, i, name)
            assert abs(int(res.drawdown[i]) - case["drawdown"][i]) <= 1
    branches = stored["branches"]  # every fifth trial overrides the valuation
    assert branches.pop("override") == TRIALS // 5 and all(v > 5 for v in branches.values()), (
        branches
    )


def test_the_loss_multiplier_weights_only_losses_and_the_terms_add_up_to_the_reward():
    """A JAX invariant on accounts gym-CDA's traders reached."""
    _, accs = state_from_packed(load(CASES)["loss_base"])
    init = int(accs.init_nav[0])
    cfg = rh.from_config(loss_multiplier=2.0, drawdown_penalty=0.0)
    for delta, factor in ((-1000, 2.0), (1000, 1.0)):
        nav = init + delta * UNIT
        a = accs._replace(
            prev_nav=accs.prev_nav.at[0].set(init),
            nav=accs.nav.at[0].set(nav),
            max_nav=accs.max_nav.at[0].set(nav),
        )
        res = _reward(cfg, a, jnp.zeros(accs.cash.shape[0], jnp.int64))
        change = delta * UNIT / float(init)
        assert abs(float(res.terms[0, 0]) - change * factor) < 1e-12
        assert abs(float(res.reward[0]) - float(res.terms[0].sum())) < 1e-12


def _snapshot(book):
    return sorted(
        [s, int(book.price[s, j]), int(book.qty[s, j]), int(book.owner[s, j])]
        for s in (0, 1)
        for j in range(book.qty.shape[1])
        if int(book.qty[s, j]) > 0
    )


@pytest.mark.parametrize("seed", BANKRUPT_SEEDS)
def test_a_bankrupt_trader_is_terminated_once_and_its_orders_are_cancelled(seed):
    stored = load(CASES)[f"bankrupt/{seed}"]
    book, accs = state_from_packed(stored["state"], cap=256)
    got = jax.jit(dh.set_done)(book, accs, jnp.array(stored["done0"]))
    bankrupt = stored["bankrupt"]
    assert _snapshot(got.book) == stored["book_after"]
    assert np.asarray(got.accs.cash).tolist() == stored["cash"]
    assert np.asarray(got.accs.cash_on_hold).tolist() == stored["hold"]
    newly = sorted(int(i) for i in np.flatnonzero(np.asarray(got.newly)))
    assert newly == stored["newly"] == sorted(bankrupt)
    assert sorted(int(i) for i in np.flatnonzero(np.asarray(got.done))) == stored["done"]
    assert any(s[3] in bankrupt for s in _snapshot(book)), (
        "the bankrupt traders had nothing resting"
    )
    assert not any(s[3] in bankrupt for s in _snapshot(got.book))


#: (t_step, horizon, traders already out) for the end-of-episode test
ALL_DONE_CASES = ((0, 64, 0), (62, 64, 1), (63, 64, 2), (5, 64, 4), (0, 1, 0))


def test_the_episode_ends_when_every_trader_is_out_or_the_horizon_is_reached():
    stored = load(CASES)["all_done"]
    n = stored["n"]
    for (t_step, horizon, n_out), want in zip(ALL_DONE_CASES, stored["cases"], strict=True):
        done = jnp.array([i < n_out for i in range(n)])
        got = dh.set_all_done(jnp.zeros(n, bool), done, jnp.ones(n, bool), t_step, horizon)
        assert bool(got.all_terminated) == want["all_terminated"]
        assert bool(got.all_truncated) == want["all_truncated"]
        # per agent too: at the horizon every agent going into the step is terminated (#506)
        assert [bool(got.terminated[i]) for i in range(n)] == want["terminated"]
        assert np.flatnonzero(np.asarray(got.agents)).tolist() == want["agents"]
    assert np.asarray(dh.is_live(jnp.zeros(n, bool))).tolist() == stored["is_live"]
