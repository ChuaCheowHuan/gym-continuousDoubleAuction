"""The JAX league against gym-CDA's `League` (Phase 5d).

gym-CDA's league was driven through a fake `Algorithm` (which records the modules it is asked to
add and remove, and can be told to fail; `golden/generate_train.py` (tag `rllib-final`)), the JAX league is driven
through its `ChampionStore`, with the same long random sequences of iterations: returns with NaN
and None, trade counts, cooldowns, eviction, both promotion references, weights of zero, snapshots
that fail. After every iteration the assessment, the champion history, the pool, the counters and
the sidecar must equal gym-CDA's, stored as a digest per iteration in `golden/league_cases.json`.
The sidecar reconciliation is compared on random sidecars and present-module lists; the opponent
draw against the frequencies gym-CDA's mapping function produced.
"""

import functools
import logging

import numpy as np
import pytest

import jax
import jax.numpy as jnp

from frozen import digest, load
from gym_continuousDoubleAuction_jax.train import returns as jreturns
from gym_continuousDoubleAuction_jax.train import rollout
from gym_continuousDoubleAuction_jax.train.callbk import league as jl
from gym_continuousDoubleAuction_jax.train.callbk import league_stats as js
from gym_continuousDoubleAuction_jax.train.policy import policy_handler as ph

logging.getLogger("gym_continuousDoubleAuction_jax").setLevel(logging.CRITICAL)
CASES = "league_cases.json"
METRIC = jl.MODULE_TRADES_METRIC


class Store:
    """The JAX store, recording what it holds and able to fail on request."""

    def __init__(self, n_slots):
        template = {"w": jnp.zeros(3)}
        self.inner = jl.ChampionStore(template, n_slots)
        self.fail_add = False

    def add(self, champion_id, params):
        if self.fail_add:
            raise RuntimeError("add failed")
        return self.inner.add(champion_id, params)

    def remove(self, champion_id):
        return self.inner.remove(champion_id)

    def slot_of(self, champion_id):
        return self.inner.slot_of(champion_id)

    def held(self):
        return {c for c in self.inner.slots if c}


SETTINGS = [
    dict(std_dev_multiplier=0.5, max_champions=2, min_iterations_between_champions=2, original_opponent_weight=1.0, champion_weight=3.0, min_champion_trades=0.0, promotion_reference="pooled"),
    dict(std_dev_multiplier=1.0, max_champions=3, min_iterations_between_champions=0, original_opponent_weight=0.0, champion_weight=2.0, min_champion_trades=2.0, promotion_reference="excluding_baselines"),
    dict(std_dev_multiplier=0.3, max_champions=1, min_iterations_between_champions=3, original_opponent_weight=1.0, champion_weight=0.0, min_champion_trades=1.0, promotion_reference="excluding_baselines"),
]  # fmt: skip
SEEDS = (0, 1)
ITERATIONS = range(1, 160)


def _scenario(rng, ids, trainable):
    returns = {}
    for m in ids:
        roll = rng.random()
        returns[m] = (
            None if roll < 0.06 else (float("nan") if roll < 0.12 else float(rng.normal(0, 3)))
        )
    if rng.random() < 0.1:  # no spread at all: the best sits exactly on the threshold
        returns = {m: 4.0 for m in ids}
    for m in trainable:  # make a promotion likely now and then
        if rng.random() < 0.3 and returns.get(m) is not None:
            returns[m] = 15.0 + float(rng.random())
    trades = {m: (float(rng.integers(0, 6)) if rng.random() < 0.9 else float("nan")) for m in ids}
    results = {METRIC: trades} if rng.random() < 0.9 else {}
    return returns, results


def league_answer(assessment, league, held):
    """What one iteration leaves, as both sides build it: the assessment (state, promoted, idle,
    mean), the league's state and id counter, and the modules held."""
    summary = None
    if assessment is not None:
        mean = assessment.mean
        summary = [
            assessment.state,
            assessment.promoted,
            assessment.idle,
            None if mean != mean else mean,
        ]
    return [summary, league.state(), league.champion_id_counter, sorted(held)]


@pytest.mark.parametrize("settings", range(len(SETTINGS)))
@pytest.mark.parametrize("seed", SEEDS)
def test_a_long_run_of_iterations_leaves_both_leagues_in_the_same_state(settings, seed):
    stored = load(CASES)[f"long/{settings}/{seed}"]
    cfg = SETTINGS[settings]
    nt, nr = 2, 3
    mine = jl.League(nt, nr, **cfg)
    store = Store(cfg["max_champions"])
    rng = np.random.default_rng(seed)
    for it, want in zip(ITERATIONS, stored["iterations"], strict=True):
        ids = list(mine.available_modules)
        returns, results = _scenario(rng, ids, [ph.policy_id(i) for i in range(nt)])
        store.fail_add = rng.random() < 0.07
        b = mine.assess(store, lambda m: {"w": jnp.ones(3)}, dict(returns), results, it)
        got = league_answer(b, mine, store.held())
        assert digest(got) == want, (it, got)
    seen = stored["seen"]
    assert seen["promoted"] >= 3 and seen["idle"] > 5, seen
    if settings == 0:
        assert seen["evicted"] >= 1, seen
    if settings in (1, 2):
        assert seen["refused"] >= 1, seen


FAIL_RETURNS = {"policy_0": 20.0, "policy_1": 0.0, "policy_2": -1.0, "policy_3": -2.0}


def test_a_failed_snapshot_spends_its_id_and_changes_nothing_else():
    mine, store = jl.League(2, 2, **SETTINGS[0]), Store(3)
    store.fail_add = True
    mine.assess(
        store, lambda m: {"w": jnp.ones(3)}, dict(FAIL_RETURNS), {METRIC: {"policy_0": 9.0}}, 1
    )
    assert digest(mine.state()) == load(CASES)["failed_snapshot"]
    assert mine.champion_history == [] and mine.champion_id_counter == 1 and store.held() == set()
    assert mine.available_modules == ["policy_0", "policy_1", "policy_2", "policy_3"]


FULL_LEAGUE = dict(
    SETTINGS[0], max_champions=1, min_iterations_between_champions=0, std_dev_multiplier=0.3
)


def test_a_failing_snapshot_into_a_full_league_evicts_nothing():
    mine, store = jl.League(2, 2, **FULL_LEAGUE), Store(2)
    for it, want in zip((1, 2), load(CASES)["full_league"], strict=True):
        # the first fills the league (one champion), the second fails
        returns_it = dict(FAIL_RETURNS, **{c["id"]: 0.0 for c in mine.champion_history})
        store.fail_add = it == 2
        mine.assess(store, lambda m: {"w": jnp.ones(3)}, dict(returns_it), {}, it)
        assert digest(mine.state()) == want
    assert [c["id"] for c in mine.champion_history] == ["champion_1"]
    assert store.held() == {"champion_1"} and mine.champion_id_counter == 2


def restore_trials():
    """The 60 seeded restores: (sidecar, present modules, the league's history, its counter)."""
    rng = np.random.default_rng(3)
    out = []
    for trial in range(60):
        history = [
            {"id": f"champion_{k}", "source_policy": "policy_0", "iteration": k, "return": float(k)}
            for k in sorted(
                rng.choice(np.arange(1, 9), size=int(rng.integers(0, 5)), replace=False)
            )
        ]
        sidecar = {
            "champion_history": history,
            "champion_id_counter": int(rng.integers(0, 10)),
            "training_iteration": int(rng.integers(0, 50)),
        }
        present = None
        if rng.random() < 0.8:
            present = [f"policy_{i}" for i in range(4)] + [
                f"champion_{int(k)}"
                for k in rng.choice(np.arange(1, 11), size=int(rng.integers(0, 5)), replace=False)
            ]
        own = (  # a league that disagrees with the sidecar
            [{"id": "champion_99", "source_policy": "policy_1", "iteration": 1, "return": 1.0}]
            if trial % 3 == 0
            else []
        )
        out.append((sidecar, present, own, int(trial % 4)))
    return out


def prepared(league, own, counter):
    league.champion_history = [dict(c) for c in own]
    league.champion_count = len(league.champion_history)
    league.champion_id_counter = counter
    return league


def test_restore_reconciles_the_same_repairs_as_gym_cdas():
    stored = load(CASES)["restore"]
    for trial, ((sidecar, present, own, counter), want) in enumerate(
        zip(restore_trials(), stored, strict=True)
    ):
        mine = prepared(jl.League(2, 2, **SETTINGS[0]), own, counter)
        b = mine.restore(dict(sidecar), present)
        assert digest([b, mine.state()]) == want, (trial, b)


def stats_inputs():
    """The 200 seeded cases of the league-stats test: (returns, trade results)."""
    rng = np.random.default_rng(5)
    out = []
    for _ in range(200):
        returns = {
            f"policy_{i}": [None, float("nan"), float(rng.normal()), "x", True][
                int(rng.integers(0, 5))
            ]
            for i in range(5)
        }
        res = (
            {METRIC: {"policy_0": rng.choice([1.0, float("nan"), "bad", None, 3])}}
            if rng.random() < 0.7
            else {METRIC: 5}
        )
        out.append((returns, res))
    return out


TRAINABLE = ["policy_0", "policy_1", "policy_2"]
RETURN_VALUES = (None, float("nan"), 3, "2.5", "x", True, 0.0, [1])


def stats_answer(split, best, trades):
    return [sorted(split.idle), split.valid, best, trades]


def test_the_league_stats_and_the_return_rule_equal_gym_cdas():
    stored = load(CASES)["stats"]
    for (returns, res), want in zip(stats_inputs(), stored["cases"], strict=True):
        b = js.split_returns({k: v for k, v in returns.items() if not isinstance(v, str)})
        got = stats_answer(
            b, js.best_trainable(returns, TRAINABLE), js.candidate_trades(res, "policy_0", METRIC)
        )
        assert digest(got) == want, got
    usable = [jreturns.usable_return(v) for v in RETURN_VALUES]
    assert digest([None if u != u else u for u in usable]) == stored["usable"]
    assert [jreturns.format_return(v) for v in RETURN_VALUES] == stored["formatted"]
    assert METRIC == stored["metric"]
    assert [ph.POLICY_PREFIX, ph.CHAMPION_PREFIX] == stored["prefixes"]
    assert ph.baseline_policy_ids(8, 2) == stored["baselines"]
    assert ph.trainable_policy_ids(2) == stored["trainable"]


POOL = dict(SETTINGS[0], champion_weight=3.0, original_opponent_weight=1.0)


def test_the_pool_weights_are_the_probabilities_of_gym_cdas_mapping_function():
    stored = load(CASES)["pool"]
    mine = jl.League(2, 3, **POOL)
    mine.available_modules += ["champion_1", "champion_2"]
    ids, prob = mine.pool_weights()
    np.testing.assert_allclose([stored["frequencies"][m] for m in ids], prob, atol=0.015)
    assert stored["trainable_seat"] == "policy_1"  # a trainable seat keeps its module
    zero = dict(POOL, champion_weight=0.0, original_opponent_weight=0.0)
    lg = jl.League(2, 3, **zero)
    lg.available_modules += ["champion_1"]
    ids0, prob0 = lg.pool_weights()
    assert np.allclose(prob0, 1 / len(ids0))
    only = jl.League(2, 3, **dict(POOL, original_opponent_weight=0.0))
    only.available_modules += ["champion_1"]
    assert dict(zip(*only.pool_weights()))["champion_1"] == 1.0
    assert jl.League(2, 0, **POOL).pool_weights()[0] == []


LEAGUE_KEYS = (
    "std_dev_multiplier",
    "max_champions",
    "min_iterations_between_champions",
    "original_opponent_weight",
    "champion_weight",
    "min_champion_trades",
    "promotion_reference",
)


def test_validation_and_config_are_gym_cdas():
    with pytest.raises(ValueError, match="promotion_reference"):
        jl.League(2, 2, **dict(SETTINGS[0], promotion_reference="nope"))
    for bad in (-1.0, float("inf"), True, "3"):
        with pytest.raises(ValueError, match="champion_weight"):
            jl.League(2, 2, **dict(SETTINGS[0], champion_weight=bad))
    lg = jl.League.from_config(2, 6)
    want = load(CASES)["train_config"]  # gym-CDA's TrainConfig()
    for k in LEAGUE_KEYS:
        assert getattr(lg, k) == want[k], k
    with pytest.raises(ValueError, match="unknown league settings"):
        jl.League.from_config(2, 6, nonsense=1)


def test_the_store_holds_champions_in_fixed_slots_and_the_reseat_draws_from_the_pool():
    template = {"w": jnp.zeros((2, 2))}
    store = jl.ChampionStore(template, 2)  # and one spare slot
    a = store.add("champion_1", {"w": jnp.ones((2, 2))})
    b = store.add("champion_2", {"w": 2 * jnp.ones((2, 2))})
    assert (a, b) == (0, 1) and store.stack()["w"].shape == (3, 2, 2)
    store.remove("champion_1")
    assert store.add("champion_3", {"w": 3 * jnp.ones((2, 2))}) == 0  # a freed slot is reused
    with pytest.raises(ValueError):
        store.add("champion_3", template)
    store.add("champion_4", template)
    with pytest.raises(RuntimeError, match="no free"):
        store.add("champion_5", template)
    assert (
        np.asarray(store.stack()["w"][0]).max() == 3.0
        and np.asarray(store.stack()["w"][1]).max() == 2.0
    )
    store.remove("champion_2")
    assert store.slots[1] is None and np.asarray(store.stack()["w"][1]).max() == 2.0

    lg = jl.League(2, 3, **dict(SETTINGS[0], champion_weight=3.0))
    st = jl.ChampionStore(template, 1)
    st.add("champion_1", template)
    lg.available_modules.append("champion_1")
    lg.champion_history = [
        {"id": "champion_1", "source_policy": "policy_0", "iteration": 1, "return": 1.0}
    ]
    index, prob = lg.pool_arrays(st, 2)
    assert (
        index.tolist() == [rollout.RANDOM] * 3 + [2 + 0, rollout.RANDOM]
        and abs(float(prob.sum()) - 1.0) < 1e-6
    )
    assert float(prob[4]) == 0.0  # the free slot is never drawn
    draw = jax.jit(jl.make_reseat(2, 8), static_argnums=1)(jax.random.PRNGKey(0), 4000, index, prob)
    seats = np.asarray(draw.module)
    assert (seats[:, :2] == [[0, 1]]).all()
    other = seats[:, 2:].ravel()
    assert set(np.unique(other)) <= {
        rollout.RANDOM,
        2,
    }  # baselines and the one champion, never the free slot
    np.testing.assert_allclose((other == 2).mean(), 3.0 / (3.0 + 3 * 1.0), atol=0.02)


def test_a_promoted_champion_plays_in_the_rollout_through_the_trainer():
    from gym_continuousDoubleAuction_jax.envs.continuousDoubleAuction_env import (
        continuousDoubleAuctionEnv,
    )
    from gym_continuousDoubleAuction_jax.train import ppo, trainer
    from gym_continuousDoubleAuction_jax.train.model import model_handler as mh

    env = continuousDoubleAuctionEnv({"num_of_agents": 4, "init_cash": 20000, "max_step": 4})
    mcfg = mh.model_config(env.obs_dim, fcnet_hiddens=[16, 16])
    cfg = ppo.from_config(8 * 4, minibatch_size=16, num_epochs=1)
    tx = ppo.optimizer(cfg)
    lg = jl.League(2, 2, **dict(SETTINGS[0], std_dev_multiplier=0.3, min_champion_trades=0.0))
    store = jl.ChampionStore(mh.init(mcfg, jax.random.PRNGKey(0)), 2)
    st = trainer.init(env, mcfg, cfg, tx, jax.random.PRNGKey(1), 2, frozen=store.stack(), n_envs=8)
    returns = {"policy_0": 9.0, "policy_1": 0.0, "policy_2": -1.0, "policy_3": -2.0}
    out = lg.assess(store, lambda m: st.modules[int(m.split("_")[1])].params, returns, {}, 1)
    assert out.promoted == 1 and store.slots == ["champion_1", None, None]
    snap = jax.tree_util.tree_map(np.asarray, st.modules[0].params)
    st = st._replace(frozen=store.stack())
    draw = jl.make_reseat(2, 4)
    it = jax.jit(
        lambda s, index, prob: trainer.iteration(
            env, mcfg, cfg, tx, s, 8, functools.partial(draw, index=index, prob=prob)
        )
    )
    index, prob = lg.reseat_arrays(store, len(store.slots))
    seen = set()
    for _ in range(3):
        st, _ = it(st, index, prob)
        seen |= set(np.unique(np.asarray(st.seating.module[:, 2:])).tolist())
    assert (
        2 in seen and rollout.RANDOM in seen
    )  # the champion's slot and the baseline are both drawn
    assert 3 not in seen  # the free slot never
    held = jax.tree_util.tree_map(np.asarray, store.stack())
    for a, b in zip(jax.tree_util.tree_leaves(snap), jax.tree_util.tree_leaves(held)):
        np.testing.assert_array_equal(
            a, b[0]
        )  # the champion is the module as it was, however it trains on
    moved = [
        float(np.abs(a - b).max())
        for a, b in zip(
            jax.tree_util.tree_leaves(snap), jax.tree_util.tree_leaves(st.modules[0].params)
        )
    ]
    assert max(moved) > 0


# --- the head-to-head gate, the payoff matrix and Elo (issue #509, JAX only) -----------------------

_GATE_CFG = dict(SETTINGS[0], std_dev_multiplier=0.0, min_iterations_between_champions=0)


def _gate_league(gate):
    league, store = jl.League(2, 2, **_GATE_CFG), Store(3)
    returns = {"policy_0": 5.0, "policy_1": 1.0, "policy_2": 0.0, "policy_3": 0.0}
    out = league.assess(store, lambda m: {"w": jnp.ones(3)}, returns, {}, 1, gate=gate)
    return league, out


def test_a_candidate_the_gate_refuses_is_not_promoted_and_one_it_passes_is():
    asked = []

    def refuse(candidate):
        asked.append(candidate)
        return False, {"candidate": -0.1, "champions": 0.2}

    league, out = _gate_league(refuse)
    assert asked == ["policy_0"] and out.promoted == 0 and league.champion_count == 0
    assert out.state["refused_head_to_head"] == 1
    assert out.state["gate"] == {"candidate": -0.1, "champions": 0.2}
    league, out = _gate_league(lambda c: (True, {"reason": "no champions"}))
    assert out.promoted == 1 and out.state["refused_head_to_head"] == 0
    # without a gate the state is gym-CDA's (the parity tests above compare it key for key)
    _, out = _gate_league(None)
    assert out.promoted == 1 and "refused_head_to_head" not in out.state


def test_elo_orders_a_clear_ranking_and_keeps_the_total():
    from gym_continuousDoubleAuction_jax.train.callbk import league_eval as le

    ids = ["a", "b", "c"]
    payoff = {"a": {"b": 0.3, "c": 0.4}, "b": {"a": -0.3, "c": 0.1}, "c": {"a": -0.4, "b": -0.1}}
    r = le.elo(payoff, ids, k=32.0, start=1500.0)
    assert r["a"] > r["b"] > r["c"] and abs(sum(r.values()) - 3 * 1500.0) < 1e-9
    even = le.elo({"a": {"b": 0.0}, "b": {"a": 0.0}}, ["a", "b"], k=32.0, start=1500.0)
    assert even == {"a": 1500.0, "b": 1500.0}


@pytest.fixture(scope="module")
def evaluation():
    from gym_continuousDoubleAuction_jax.envs.continuousDoubleAuction_env import (
        continuousDoubleAuctionEnv,
    )
    from gym_continuousDoubleAuction_jax.train.callbk import league_eval as le
    from gym_continuousDoubleAuction_jax.train.model import model_handler as mh

    env = continuousDoubleAuctionEnv({"num_of_agents": 4, "init_cash": 20000, "max_step": 12})
    mcfg = mh.model_config(env.obs_dim, fcnet_hiddens=[16, 16])
    sets = [mh.init(mcfg, jax.random.PRNGKey(i)) for i in range(4)]
    stack = jax.tree_util.tree_map(
        lambda *x: jnp.stack(x), *sets
    )  # 2 trainable, then 2 champion slots
    return le.Evaluator(env, mcfg), stack


def test_fixed_seat_episodes_conserve_money_and_are_seeded(evaluation):
    ev, stack = evaluation
    rows = np.array([[0, 2, 3, 2], [1, 3, 2, rollout.RANDOM]])
    nav = ev.play(stack, rows, jax.random.PRNGKey(5))
    assert nav.shape == (2, 4) and np.abs(nav.sum(axis=1)).max() < 1e-9  # no fees: NAV is conserved
    assert np.array_equal(nav, ev.play(stack, rows, jax.random.PRNGKey(5)))


def test_a_match_is_scored_at_what_the_last_step_pays():
    """Not at the market price, which the players' own orders move: with no charge in the reward but
    the change in NAV, a seat's score is the sum of its rewards."""
    from gym_continuousDoubleAuction_jax.envs.continuousDoubleAuction_env import (
        continuousDoubleAuctionEnv,
    )
    from gym_continuousDoubleAuction_jax.train.callbk import league_eval as le
    from gym_continuousDoubleAuction_jax.train.model import model_handler as mh

    free = dict.fromkeys(("order_penalty", "trade_penalty", "drawdown_penalty", "passive_bonus"), 0)
    env = continuousDoubleAuctionEnv(
        {"num_of_agents": 4, "max_step": 12, "terminal_valuation": "settlement"}
        | {"exogenous": {"enabled": True}, "initial_price_min": 1000, "initial_price_max": 2000}
        | free
    )
    mcfg = mh.model_config(env.obs_dim, fcnet_hiddens=[16, 16])
    stack = jax.tree_util.tree_map(lambda x: x[None], mh.init(mcfg, jax.random.PRNGKey(0)))
    rows, key = jnp.full((3, 4), rollout.RANDOM), jax.random.PRNGKey(5)
    got = le.Evaluator(env, mcfg).play(stack, rows, key)

    # the same episodes, step by step, adding up the rewards
    a = env.cfg.action

    def body(carry, k):
        states, obs = carry
        k_act, k_step = jax.random.split(k)
        actions = rollout.act(mcfg, stack, obs, rows, k_act, a.size_low, a.size_high)[0]
        sent = env.action_from(rollout.env_actions(a, mcfg.heads, actions, rows))
        states, out = jax.vmap(env.step)(states, sent, jax.random.split(k_step, 3))
        return (states, out.obs), out.reward

    k_reset, k_run = jax.random.split(key)
    states, obs, _ = env.reset_batch(jax.random.split(k_reset, 3))
    (states, _), rewards = jax.jit(
        lambda c: jax.lax.scan(body, c, jax.random.split(k_run, 12)),
    )((states, obs))
    paid = np.asarray(rewards).sum(axis=0)
    np.testing.assert_allclose(got, paid, atol=1e-9)
    # the test can tell the two apart: at the market price the scores are different numbers
    accs = states.accs
    marked = np.asarray(accs.nav[:, :4]) / np.asarray(accs.init_nav[:, :4]) - 1
    assert np.abs(marked - paid).max() > 1e-6


def test_the_gate_passes_by_its_margin_and_with_no_champions(evaluation):
    from gym_continuousDoubleAuction_jax.train.callbk import league_eval as le

    ev, stack = evaluation
    key = jax.random.PRNGKey(7)
    passed, detail = le.gate(ev, stack, 0, [], key, episodes=2, margin=0.0)
    assert passed and detail == {"reason": "no champions"}
    passed, detail = le.gate(ev, stack, 0, [2, 3], key, episodes=2, margin=float("inf"))
    assert not passed and set(detail) >= {"candidate", "champions", "margin", "episodes"}
    assert le.gate(ev, stack, 0, [2, 3], key, episodes=2, margin=-float("inf"))[0]


def test_the_payoff_matrix_covers_every_pair_of_champions(evaluation):
    from gym_continuousDoubleAuction_jax.train.callbk import league_eval as le

    ev, stack = evaluation
    m = le.payoff(ev, stack, [2, 3], ["policy_4", "policy_5"], jax.random.PRNGKey(9), episodes=2)
    assert set(m) == {"policy_4", "policy_5"} and set(m["policy_4"]) == {"policy_5"}
    assert abs(m["policy_4"]["policy_5"] + m["policy_5"]["policy_4"]) < 1e-9  # two players, no fees


# --- a full league (issue #616) --------------------------------------------------------------------


def _full_league(max_champions):
    league = jl.League(2, 2, **dict(FULL_LEAGUE, max_champions=max_champions))
    return league, jl.ChampionStore({"w": jnp.zeros(3)}, max_champions)


def _promote(league, store, iteration):
    """One iteration that clears the threshold; the champion's weights are its iteration."""
    weights = lambda m: {"w": jnp.full(3, float(iteration))}  # noqa: E731
    return league.assess(store, weights, dict(FAIL_RETURNS), {METRIC: {"policy_0": 9.0}}, iteration)


@pytest.mark.parametrize("max_champions", (1, 2))
def test_a_promotion_into_a_full_league_replaces_the_oldest(max_champions):
    league, store = _full_league(max_champions)
    for iteration in range(1, 7):
        assert _promote(league, store, iteration).promoted == 1
        newest = range(max(1, iteration - max_champions + 1), iteration + 1)
        ids = [f"champion_{k}" for k in newest]
        assert [c["id"] for c in league.champion_history] == ids
        assert league.champion_count == len(ids) and league.available_modules[4:] == ids
        assert sorted(c for c in store.slots if c) == ids
        for k, champion_id in zip(newest, ids):
            assert float(store.params[store.slot_of(champion_id)]["w"][0]) == k


def test_a_removed_champion_keeps_its_weights_until_its_slot_is_used_and_is_never_drawn():
    league, store = _full_league(1)
    _promote(league, store, 1)
    old = store.slot_of("champion_1")
    _promote(league, store, 2)
    # games under way still name the old slot: its weights are there, and the draw is not
    assert store.slots[old] is None and float(store.stack()["w"][old, 0]) == 1.0
    index, prob = league.pool_arrays(store, len(store.slots))
    assert 2 + old not in np.asarray(index)[np.asarray(prob) > 0].tolist()
    seats = jl.make_reseat(2, 4)(jax.random.PRNGKey(0), 2000, index, prob).module
    assert 2 + old not in np.unique(np.asarray(seats)).tolist()
    _promote(league, store, 3)  # the next promotion takes the slot over
    assert store.slot_of("champion_3") == old and float(store.stack()["w"][old, 0]) == 3.0


def test_a_failed_snapshot_of_a_full_league_changes_nothing():
    league, store = _full_league(1)
    _promote(league, store, 1)
    _promote(league, store, 2)
    assert "champion_2" in store.slots  # the league is full, and has replaced a champion
    before = (league.champion_history, store.slots[:], np.asarray(store.stack()["w"]))
    before = (list(before[0]), before[1], before[2])

    def fail(module_id):
        raise RuntimeError("no parameters")

    league.assess(store, fail, dict(FAIL_RETURNS), {METRIC: {"policy_0": 9.0}}, 3)
    assert league.champion_history == before[0] and store.slots == before[1]
    assert league.available_modules[4:] == ["champion_2"]
    np.testing.assert_array_equal(np.asarray(store.stack()["w"]), before[2])
