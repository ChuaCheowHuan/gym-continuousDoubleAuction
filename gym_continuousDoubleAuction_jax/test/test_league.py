"""The JAX league against gym-CDA's `League` (Phase 5d).

gym-CDA's league is driven through a fake `Algorithm` (which records the modules it is asked to
add and remove, and can be told to fail), the JAX league through its `ChampionStore`, with the
same long random sequences of iterations: returns with NaN and None, trade counts, cooldowns,
eviction, both promotion references, weights of zero, snapshots that fail. After every iteration
the assessment, the champion history, the pool, the counters and the sidecar must be equal. The
sidecar reconciliation is compared on random sidecars and present-module lists; the opponent draw
against the frequencies gym-CDA's mapping function produces.
"""

import functools
import logging
import math
from types import SimpleNamespace
from unittest import mock

import numpy as np
import pytest

import jax
import jax.numpy as jnp

from ray.rllib.core import COMPONENT_LEARNER, COMPONENT_RL_MODULE

from gym_continuousDoubleAuction.train.callbk import league as gym_league
from gym_continuousDoubleAuction.train.callbk import league_stats as gym_stats
from gym_continuousDoubleAuction.train.callbk.activity import MODULE_TRADES_METRIC as GYM_METRIC
from gym_continuousDoubleAuction.train import returns as gym_returns
from gym_continuousDoubleAuction.train.policy import policy_handler as gym_ph
from gym_continuousDoubleAuction_jax.train import returns as jreturns
from gym_continuousDoubleAuction_jax.train import rollout
from gym_continuousDoubleAuction_jax.train.callbk import league as jl
from gym_continuousDoubleAuction_jax.train.callbk import league_stats as js
from gym_continuousDoubleAuction_jax.train.policy import policy_handler as ph

logging.getLogger("gym_continuousDoubleAuction").setLevel(logging.CRITICAL)
logging.getLogger("gym_continuousDoubleAuction_jax").setLevel(logging.CRITICAL)


class FakeAlgorithm:
    """Just enough of an RLlib `Algorithm` for `League.create_snapshot` and `remove_oldest`."""

    def __init__(self):
        self.modules = set()
        self.fail_add = False
        self.learner_group = SimpleNamespace(get_state=self._get_state)
        self.env_runner = SimpleNamespace(module=_AnyModule())
        self.env_runner_group = SimpleNamespace(
            foreach_env_runner=lambda fn, local_env_runner: fn(
                SimpleNamespace(set_state=lambda s: None)
            )
        )
        self.eval_env_runner_group = None

    @staticmethod
    def _get_state(components):
        pid = components.rsplit("/", 1)[1]
        return {COMPONENT_LEARNER: {COMPONENT_RL_MODULE: {pid: f"state of {pid}"}}}

    def add_module(self, module_id, module_spec, new_agent_to_module_mapping_fn):
        if self.fail_add:
            raise RuntimeError("add_module failed")
        self.modules.add(module_id)

    def remove_module(self, module_id, new_agent_to_module_mapping_fn):
        self.modules.discard(module_id)

    def set_state(self, state):
        pass


class _AnyModule(dict):
    def __getitem__(self, key):
        return object()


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
    results = {GYM_METRIC: trades} if rng.random() < 0.9 else {}
    return returns, results


@pytest.mark.parametrize("settings", range(len(SETTINGS)))
@pytest.mark.parametrize("seed", [0, 1])
def test_a_long_run_of_iterations_leaves_both_leagues_in_the_same_state(settings, seed):
    cfg = SETTINGS[settings]
    nt, nr = 2, 3
    gym = gym_league.League(nt, nr, **cfg)
    mine = jl.League(nt, nr, **cfg)
    alg, store = FakeAlgorithm(), Store(cfg["max_champions"] + 1)
    rng = np.random.default_rng(seed)
    seen = dict(promoted=0, refused=0, evicted=0, failed=0, cooldown=0, idle=0)
    with mock.patch.object(
        gym_league.RLModuleSpec, "from_module", return_value=SimpleNamespace(inference_only=True)
    ):
        for it in range(1, 160):
            ids = list(gym.available_modules)
            assert ids == mine.available_modules
            returns, results = _scenario(rng, ids, [ph.policy_id(i) for i in range(nt)])
            fail = rng.random() < 0.07
            alg.fail_add, store.fail_add = fail, fail
            before = len(gym.champion_history)
            a = gym.assess(alg, dict(returns), results, it)
            b = mine.assess(store, lambda m: {"w": jnp.ones(3)}, dict(returns), results, it)
            assert (a is None) == (b is None), it
            if a is not None:
                assert a.state == b.state, (it, a.state, b.state)
                assert a.promoted == b.promoted and a.idle == b.idle
                assert (a.mean == b.mean) or (math.isnan(a.mean) and math.isnan(b.mean))
                seen["promoted"] += a.promoted
                seen["refused"] += a.state["refused_passive"]
                seen["idle"] += a.state["idle_modules"] > 0
            assert gym.state() == mine.state(), it
            assert gym.champion_id_counter == mine.champion_id_counter
            assert alg.modules == store.held(), it  # the modules held are the champions in history
            seen["failed"] += fail and a is not None and a.promoted == 0
            seen["evicted"] += len(gym.champion_history) < before + (a.promoted if a else 0)
    assert seen["promoted"] >= 3 and seen["idle"] > 5, seen
    if settings == 0:
        assert seen["evicted"] >= 1, seen
    if settings in (1, 2):
        assert seen["refused"] >= 1, seen


def test_a_failed_snapshot_spends_its_id_and_changes_nothing_else():
    cfg = SETTINGS[0]
    gym, mine = gym_league.League(2, 2, **cfg), jl.League(2, 2, **cfg)
    alg, store = FakeAlgorithm(), Store(3)
    returns = {"policy_0": 20.0, "policy_1": 0.0, "policy_2": -1.0, "policy_3": -2.0}
    alg.fail_add = store.fail_add = True
    with mock.patch.object(
        gym_league.RLModuleSpec, "from_module", return_value=SimpleNamespace(inference_only=True)
    ):
        gym.assess(alg, dict(returns), {GYM_METRIC: {"policy_0": 9.0}}, 1)
    mine.assess(
        store, lambda m: {"w": jnp.ones(3)}, dict(returns), {GYM_METRIC: {"policy_0": 9.0}}, 1
    )
    assert gym.state() == mine.state()
    assert mine.champion_history == [] and mine.champion_id_counter == 1 and store.held() == set()
    assert mine.available_modules == ["policy_0", "policy_1", "policy_2", "policy_3"]


def test_a_failing_snapshot_into_a_full_league_evicts_nothing():
    cfg = dict(
        SETTINGS[0], max_champions=1, min_iterations_between_champions=0, std_dev_multiplier=0.3
    )
    gym, mine = gym_league.League(2, 2, **cfg), jl.League(2, 2, **cfg)
    alg, store = FakeAlgorithm(), Store(2)
    returns = {"policy_0": 20.0, "policy_1": 0.0, "policy_2": -1.0, "policy_3": -2.0}
    patch = mock.patch.object(
        gym_league.RLModuleSpec, "from_module", return_value=SimpleNamespace(inference_only=True)
    )
    with patch:
        for it in (1, 2):  # the first fills the league (one champion), the second fails
            returns_it = dict(returns, **{c["id"]: 0.0 for c in gym.champion_history})
            alg.fail_add = store.fail_add = it == 2
            gym.assess(alg, dict(returns_it), {}, it)
            mine.assess(store, lambda m: {"w": jnp.ones(3)}, dict(returns_it), {}, it)
            assert gym.state() == mine.state()
    assert [c["id"] for c in mine.champion_history] == ["champion_1"]
    assert store.held() == {"champion_1"} and mine.champion_id_counter == 2


def test_restore_reconciles_the_same_repairs_as_gym_cdas():
    rng = np.random.default_rng(3)
    cfg = SETTINGS[0]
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
                f"champion_{k}"
                for k in rng.choice(np.arange(1, 11), size=int(rng.integers(0, 5)), replace=False)
            ]
        gym, mine = gym_league.League(2, 2, **cfg), jl.League(2, 2, **cfg)
        for lg in (gym, mine):  # a league that disagrees with the sidecar
            lg.champion_history = (
                [{"id": "champion_99", "source_policy": "policy_1", "iteration": 1, "return": 1.0}]
                if trial % 3 == 0
                else []
            )
            lg.champion_count = len(lg.champion_history)
            lg.champion_id_counter = int(trial % 4)
        a, b = gym.restore(dict(sidecar), present), mine.restore(dict(sidecar), present)
        assert a == b, (trial, a, b)
        assert gym.state() == mine.state(), trial


def test_the_league_stats_and_the_return_rule_equal_gym_cdas():
    rng = np.random.default_rng(5)
    for _ in range(200):
        returns = {
            f"policy_{i}": [None, float("nan"), float(rng.normal()), "x", True][
                int(rng.integers(0, 5))
            ]
            for i in range(5)
        }
        a, b = (
            gym_stats.split_returns({k: v for k, v in returns.items() if not isinstance(v, str)}),
            js.split_returns({k: v for k, v in returns.items() if not isinstance(v, str)}),
        )
        assert a.idle == b.idle and a.valid == b.valid
        trainable = ["policy_0", "policy_1", "policy_2"]
        ca, cb = gym_stats.best_trainable(returns, trainable), js.best_trainable(returns, trainable)
        assert ca == cb
        res = (
            {GYM_METRIC: {"policy_0": rng.choice([1.0, float("nan"), "bad", None, 3])}}
            if rng.random() < 0.7
            else {GYM_METRIC: 5}
        )
        got = js.candidate_trades(res, "policy_0", GYM_METRIC)
        want = gym_stats.candidate_trades(res, "policy_0", GYM_METRIC)
        assert (got is None and want is None) or got == want
    for v in (None, float("nan"), 3, "2.5", "x", True, 0.0, [1]):
        assert jreturns.usable_return(v) == gym_returns.usable_return(v) or (
            jreturns.usable_return(v) is None and gym_returns.usable_return(v) is None
        )
        assert jreturns.format_return(v) == gym_returns.format_return(v)
    assert jl.MODULE_TRADES_METRIC == GYM_METRIC
    assert (ph.POLICY_PREFIX, ph.CHAMPION_PREFIX) == (gym_ph.POLICY_PREFIX, gym_ph.CHAMPION_PREFIX)
    assert ph.baseline_policy_ids(8, 2) == gym_ph.baseline_policy_ids(8, 2)
    assert ph.trainable_policy_ids(2) == gym_ph.trainable_policy_ids(2)


def test_the_pool_weights_are_the_probabilities_of_gym_cdas_mapping_function():
    cfg = dict(SETTINGS[0], champion_weight=3.0, original_opponent_weight=1.0)
    gym, mine = gym_league.League(2, 3, **cfg), jl.League(2, 3, **cfg)
    for lg in (gym, mine):
        lg.available_modules += ["champion_1", "champion_2"]
    ids, prob = mine.pool_weights()
    fn = gym_league.League.get_mapping_fn(gym)
    n = 12000
    counts = {m: 0 for m in ids}
    for i in range(n):
        counts[fn("agent_5", SimpleNamespace(id_=f"episode-{i}"))] += 1
    np.testing.assert_allclose([counts[m] / n for m in ids], prob, atol=0.015)
    assert (
        fn("agent_1", SimpleNamespace(id_="x")) == "policy_1"
    )  # a trainable seat keeps its module
    zero = dict(cfg, champion_weight=0.0, original_opponent_weight=0.0)
    lg = jl.League(2, 3, **zero)
    lg.available_modules += ["champion_1"]
    ids0, prob0 = lg.pool_weights()
    assert np.allclose(prob0, 1 / len(ids0))
    only = jl.League(2, 3, **dict(cfg, original_opponent_weight=0.0))
    only.available_modules += ["champion_1"]
    assert dict(zip(*only.pool_weights()))["champion_1"] == 1.0
    assert jl.League(2, 0, **cfg).pool_weights()[0] == []


def test_validation_and_config_are_gym_cdas():
    with pytest.raises(ValueError, match="promotion_reference"):
        jl.League(2, 2, **dict(SETTINGS[0], promotion_reference="nope"))
    for bad in (-1.0, float("inf"), True, "3"):
        with pytest.raises(ValueError, match="champion_weight"):
            jl.League(2, 2, **dict(SETTINGS[0], champion_weight=bad))
    lg = jl.League.from_config(2, 6)
    from gym_continuousDoubleAuction.train.config import TrainConfig

    cfg = TrainConfig()
    for k in (
        "std_dev_multiplier",
        "max_champions",
        "min_iterations_between_champions",
        "original_opponent_weight",
        "champion_weight",
        "min_champion_trades",
        "promotion_reference",
    ):
        assert getattr(lg, k) == getattr(cfg, k), k
    with pytest.raises(ValueError, match="unknown league settings"):
        jl.League.from_config(2, 6, nonsense=1)


def test_the_store_holds_champions_in_fixed_slots_and_the_reseat_draws_from_the_pool():
    template = {"w": jnp.zeros((2, 2))}
    store = jl.ChampionStore(template, 3)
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
    assert (
        float(np.abs(np.asarray(store.stack()["w"][1])).max()) == 0.0
    )  # a freed slot holds nothing

    lg = jl.League(2, 3, **dict(SETTINGS[0], champion_weight=3.0))
    st = jl.ChampionStore(template, 2)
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
    assert out.promoted == 1 and store.slots == ["champion_1", None]
    snap = jax.tree_util.tree_map(np.asarray, st.modules[0].params)
    st = st._replace(frozen=store.stack())
    draw = jl.make_reseat(2, 4)
    it = jax.jit(
        lambda s, index, prob: trainer.iteration(
            env, mcfg, cfg, tx, s, 8, functools.partial(draw, index=index, prob=prob)
        )
    )
    index, prob = lg.reseat_arrays(store, 2)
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
