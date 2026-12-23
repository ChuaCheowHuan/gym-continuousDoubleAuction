"""The Stage 2 runner (7h-ii): the plan and curriculum against `cda_selfplay`'s, the judge against its fixture, the market each phase builds, the shared network's batch, the
curriculum's schedule with its checkpoints (with the training and the evaluation stubbed out, so it is fast), and one small run through the real trainer end to end.
"""

import copy
import json
from types import SimpleNamespace
from pathlib import Path

import numpy as np
import pytest

import jax
import jax.numpy as jnp

from gym_continuousDoubleAuction_jax.train import instruments as ins
from gym_continuousDoubleAuction_jax.train import ppo, rollout, trainer, update
from gym_continuousDoubleAuction_jax.train import research_ppo, stage2
from gym_continuousDoubleAuction_jax.train import gae
from gym_continuousDoubleAuction_jax.train.model import model_handler as mh

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
FIXTURE = json.loads((HERE / "golden" / "stage2_judge.json").read_text())
RESEARCH_PLAN = json.loads((REPO / "packages/cda_selfplay/docs/stage2_plan.json").read_text())
RESEARCH_CURRICULUM = json.loads(
    (REPO / "packages/cda_selfplay/cda_selfplay/config/curriculum.json").read_text()
)


def _nan(x):
    if isinstance(x, dict):
        return {k: _nan(v) for k, v in x.items()}
    if isinstance(x, list):
        return [_nan(v) for v in x]
    return float("nan") if x == "nan" else x


# --- the plan ---------------------------------------------------------------------------


def test_the_plan_and_curriculum_are_the_research_markets():
    plan = stage2.load_plan()
    for k in ("seeds", "seeds_required", "final_eval_episodes"):
        assert plan[k] == RESEARCH_PLAN[k], k
    cur = RESEARCH_PLAN["curriculum"]
    for k in (
        "eval_every",
        "eval_episodes",
        "advance_after",
        "completion_target",
        "max_early_phase_iterations",
        "final_phase_iterations",
    ):
        assert plan[k] == cur[k] == RESEARCH_CURRICULUM[k], k
    c = RESEARCH_PLAN["criteria"]
    assert plan["criteria"] == {
        "target_completion": c["target_completion"],
        "trade_floor": c["trade_floor"],
        "census_presence": c["census_presence"],
    }
    assert [p["name"] for p in plan["phases"]] == [p["name"] for p in cur["phases"]]
    for mine, theirs in zip(plan["phases"], cur["phases"]):
        o = dict(theirs["overrides"])
        probs = o.pop("signal_probs", None)
        signals = mine.get("research", {}).get("signals", {})
        if probs is not None:  # (none, low, high): the research market's `signal_probs`
            assert signals == {"signal_p_none": probs[0], "signal_p_high": probs[2]}
            assert abs(probs[1] - (1 - probs[0] - probs[2])) < 1e-12  # low takes the rest
        else:
            assert signals == {}
        assert mine.get("market", {}) == o
        assert set(mine) <= {"name", "market", "research"}


def test_a_plan_file_replaces_the_config_and_a_wrong_plan_is_refused(tmp_path):
    plan = stage2.load_plan()
    path = tmp_path / "plan.json"
    path.write_text(json.dumps({**plan, "seeds": [3, 4]}))
    assert stage2.load_plan(str(path))["seeds"] == [3, 4]
    with pytest.raises(KeyError, match="plan: keys"):
        stage2.validate_plan({k: v for k, v in plan.items() if k != "eval_every"})
    with pytest.raises(KeyError, match="plan: keys"):
        stage2.validate_plan({**plan, "extra": 1})
    with pytest.raises(KeyError, match="criteria"):
        stage2.validate_plan({**plan, "criteria": {"trade_floor": 1.0}})
    with pytest.raises(ValueError, match="at least one phase"):
        stage2.validate_plan({**plan, "phases": []})
    with pytest.raises(KeyError, match="keys are name"):
        stage2.validate_plan({**plan, "phases": [{"name": "a", "fees": {}}]})
    with pytest.raises(KeyError, match="keys are name"):
        stage2.validate_plan({**plan, "phases": [{"market": {}}]})


def test_the_digest_follows_the_plan():
    plan = stage2.load_plan()
    d = stage2.plan_digest(plan)
    assert d == stage2.plan_digest(copy.deepcopy(plan)) and len(d) == 64
    assert (
        stage2.plan_digest(dict(reversed(plan.items()))) == d
    )  # the order of the keys is not the plan
    for edit in (
        {"seeds_required": 6},
        {"seeds": [0]},
        {"phases": plan["phases"][:2]},
        {"criteria": {**plan["criteria"], "trade_floor": 2.0}},
    ):
        assert stage2.plan_digest({**plan, **edit}) != d, edit


# --- the market a phase builds -----------------------------------------------------------


def test_each_phase_builds_its_market():
    plan = stage2.load_plan()
    base = research_ppo.settings()["market"]
    names = ("value", "signals", "need", "reward", "action", "seats", "instruments")
    a, b, c = (stage2.env_config(p) for p in plan["phases"])
    assert set(a["research"]) == set(names)
    assert (a["maker_fee_bps"], a["taker_fee_bps"]) == (0, 0)
    assert a["research"]["signals"] == {"signal_p_none": 0.5, "signal_p_high": 0.5}
    assert (b["maker_fee_bps"], b["taker_fee_bps"]) == (20, 40)
    assert b["research"]["signals"] == {}
    assert c == stage2.env_config() == {**base, "research": {n: {} for n in names}}
    assert (c["maker_fee_bps"], c["taker_fee_bps"]) == (
        base["maker_fee_bps"],
        base["taker_fee_bps"],
    )
    final = stage2.env_config(plan["phases"][-1], random_order_prob_max=0.0)
    assert final["research"]["seats"] == {"random_order_prob_max": 0.0}
    assert final["research"]["signals"] == {} and final["maker_fee_bps"] == 40
    small = stage2.env_config(plan["phases"][0], num_agents=3, max_step=16)
    assert small["num_of_agents"] == 3 and small["max_step"] == 16 and small["maker_fee_bps"] == 0
    env = stage2.make_env(plan["phases"][0], num_agents=3)
    r = env.cfg.research
    assert env.cfg.n_agents == 3 and r.n_random == 2 and r.instruments and r.action is not None
    assert r.signals is not None and r.need is not None and not r.told and not r.ranges
    assert r.seats.random_order_prob_max == 1.0
    assert (
        stage2.make_env(None, random_order_prob_max=0.0).cfg.research.seats.random_order_prob_max
        == 0.0
    )
    assert env.cfg.maker_fee_bps == 0 and env.cfg.research.signals.signal_p_none == 0.5


# --- the judge ---------------------------------------------------------------------------


def test_the_criteria_and_the_verdict_are_the_research_markets():
    plan = {**RESEARCH_PLAN}
    results = _nan(FIXTURE["results"])
    assert len(results) == len(FIXTURE["criteria"]) >= 30
    for r, want in zip(results, FIXTURE["criteria"]):
        assert stage2.seed_criteria(r, plan) == want, r
    passes = sum(all(w.values()) for w in FIXTURE["criteria"])
    assert 0 < passes < len(results)  # the cases sit on both sides of every threshold
    for v in FIXTURE["verdicts"]:
        got = stage2.judge(results[: v["n"]], {**plan, "seeds_required": v["need"]})
        assert got == v["verdict"], v["need"]
    assert {v["verdict"]["passed"] for v in FIXTURE["verdicts"]} == {True, False}
    assert stage2.CRITERIA == tuple(FIXTURE["verdicts"][0]["verdict"]["criteria"])


def test_the_judge_reads_the_jax_plan_the_same_way():
    jax_plan = stage2.load_plan()
    results = _nan(FIXTURE["results"])
    for r in results:
        assert stage2.seed_criteria(r, jax_plan) == stage2.seed_criteria(r, RESEARCH_PLAN)


# --- the census cells and the presence shares, by hand ---------------------------------------


def _census(cell, capture, alignment, completion):
    z = np.zeros_like(np.asarray(capture, float))
    return ins.Census(
        z,
        np.asarray(capture, float),
        z,
        z,
        np.asarray(alignment, float),
        np.asarray(completion, float),
        np.asarray(cell),
    )


def test_a_maker_must_capture_more_than_its_fee_or_it_falls_to_the_next_cell_it_qualifies_for():
    fee = np.asarray([[4.0, 4.0, 4.0, 4.0, 4.0, 4.0, 4.0]])
    ep = SimpleNamespace(maker_fee=fee)
    M, I, E, O = ins.MAKER, ins.INFORMED, ins.EXECUTOR, ins.OTHER
    #            above    equal   aligned  just under  executor  just under  not a maker
    cell = [[M, M, M, M, M, M, E]]
    capture = [[4.5, 4.0, 3.0, 3.0, 3.0, 3.0, 9.0]]
    alignment = [[0.0, 0.0, 0.2, 0.19, 0.19, 0.19, 0.0]]
    completion = [[0.0, 0.0, 0.0, 0.95, 0.95, 0.949, 0.0]]
    got = stage2.strict_cells(ep, _census(cell, capture, alignment, completion))
    # aligned (0.2) is informed, 0.19 with 0.95 completed is an executor, 0.949 is other; a capture equal to the fee is no maker; others keep their cell
    assert got.tolist() == [[M, O, I, E, E, O, E]]


def test_presence_counts_informed_and_executors_only_where_they_can_exist():
    M, I, E, O, X = ins.MAKER, ins.INFORMED, ins.EXECUTOR, ins.OTHER, ins.SAT_OUT
    cells = np.asarray([[M, I, E, X], [O, O, O, X], [O, O, O, O], [I, O, O, X]])
    quality = np.asarray(
        [[2, 0, 0], [0, 0, 0], [2, 1, 0], [1, 1, 1]]
    )  # a high-signal seat in markets 0 and 2
    has_target = np.asarray(
        [[0, 0, 1], [0, 0, 0], [1, 0, 0], [0, 0, 1]], bool
    )  # a seat with a target in markets 0, 2 and 3
    ep = SimpleNamespace(quality=quality, has_target=has_target)
    got = stage2.presence(ep, 3, cells)
    # a maker in 1 of 4 markets; informed in market 0 of the two with a high seat (0, 2); executor in market 0 of the three with a target (0, 2, 3)
    assert got == {"maker": 0.25, "informed": 0.5, "executor": 1 / 3}
    none = SimpleNamespace(quality=np.zeros((2, 3), int), has_target=np.zeros((2, 3), bool))
    shares = stage2.presence(none, 3, cells[:2])
    assert np.isnan(shares["informed"]) and np.isnan(shares["executor"]) and shares["maker"] == 0.5


# --- the shared network's batch ----------------------------------------------------------


def _trajectory(T=6, E=3, S=4, D=5, seed=0):
    rng = np.random.default_rng(seed)
    f = lambda *shape: jnp.asarray(rng.normal(size=shape), jnp.float32)  # noqa: E731
    reported = jnp.asarray(rng.random((T, E, S)) < 0.8)
    return rollout.Trajectory(
        obs=f(T, E, S, D),
        actions={"a": jnp.asarray(rng.integers(0, 5, (T, E, S)), jnp.int32), "b": f(T, E, S)},
        logp=f(T, E, S),
        logits=f(T, E, S, 7),
        value=f(T, E, S),
        next_value=f(T, E, S),
        reward=f(T, E, S),
        reported=reported,
        terminated=jnp.asarray(rng.random((T, E, S)) < 0.1),
        truncated=jnp.asarray(rng.random((T, E, S)) < 0.05),
        module=jnp.zeros((T, E, S), jnp.int32),
        done=jnp.zeros((T, E), bool),
    )


def test_the_shared_batch_flattens_every_seat_and_standardises_over_the_reported():
    cfg = ppo.from_config(100, gamma=0.9, lambda_=0.8)
    tr = _trajectory()
    b = stage2.shared_batch(cfg, tr)
    T, E, S = tr.reward.shape
    assert b.obs.shape == (T * E * S, 5) and b.logits.shape == (T * E * S, 7)
    assert b.mask.tolist() == np.asarray(tr.reported).reshape(-1).tolist()
    for t, e, s in ((0, 0, 0), (2, 1, 3), (5, 2, 1)):  # rows are (time, env, seat) in that order
        i = (t * E + e) * S + s
        np.testing.assert_array_equal(b.obs[i], tr.obs[t, e, s])
        assert b.actions["a"][i] == tr.actions["a"][t, e, s] and b.logp[i] == tr.logp[t, e, s]
    targets, adv = gae.value_targets(
        tr.value, tr.next_value, tr.reward, tr.terminated, tr.truncated, 0.9, 0.8
    )
    np.testing.assert_allclose(b.value_targets, np.asarray(targets).reshape(-1), rtol=1e-6)
    m = np.asarray(b.mask)
    a = np.asarray(b.advantages)
    assert (
        abs(a[m].mean()) < 1e-5 and abs(a[m].std() - 1) < 1e-3
    )  # one standardisation, over every seat's reported samples
    seat = np.tile(np.arange(S), T * E)
    # each seat's targets come from its own column: changing seat 1's rewards changes nobody else's
    other = tr._replace(reward=tr.reward.at[:, :, 1].add(5.0))
    b2 = stage2.shared_batch(cfg, other)
    same = np.asarray(b.value_targets) == np.asarray(b2.value_targets)
    assert same[seat != 1].all() and not same[seat == 1].all()


# --- the schedule and its checkpoints (training and evaluation stubbed) --------------------


class Calls:
    def __init__(self):
        self.play = []  # (n episodes, greedy, env's random order prob, key)
        self.finals = []


@pytest.fixture
def stub(monkeypatch):
    """`train_seed` with the network and the markets replaced: the state's parameters count the iterations, `quick_eval` reads its answers from a script."""
    calls = Calls()
    script = []

    def init_state(env, mcfg, pcfg, tx, key, n_envs):
        module = update.ModuleState(
            {"w": jnp.zeros(2)}, (jnp.zeros(1),), jnp.float32(0), jnp.float32(0)
        )
        return trainer.TrainState((module,), None, None, None, None, jnp.asarray(0), key)

    def iterate(env, mcfg, pcfg, tx, state, n_steps):
        m = state.modules[0]
        m = m._replace(params={"w": m.params["w"] + 1.0}, opt_state=(m.opt_state[0] + 2.0,))
        key = jax.random.fold_in(state.key, 1)
        return (
            state._replace(modules=(m,), key=key),
            jnp.float32(0.5),
            jnp.float32(1.5),
        )

    def play(env, mcfg, params, key, n_env, greedy=True, baseline=False):
        calls.play.append(
            (n_env, env.cfg.research.seats.random_order_prob_max, np.asarray(key).tolist())
        )
        return "episode"

    def quick_eval(ep, L):
        assert ep == "episode" and L == 3
        return script.pop(0)

    def final_measures(ep, L):
        calls.finals.append(L)
        return {"final": True}

    monkeypatch.setattr(stage2, "init_state", init_state)
    monkeypatch.setattr(stage2, "iterate", iterate)
    monkeypatch.setattr(stage2, "play", play)
    monkeypatch.setattr(stage2, "quick_eval", quick_eval)
    monkeypatch.setattr(stage2, "final_measures", final_measures)
    calls.script = script
    return calls


MET = {"floor_ok": 1.0, "completion": 1.0, "cost": 0.5}
MARKET = {"num_of_agents": 3, "max_step": 16, "max_step_min": 16, "max_step_max": 16}


def _plan(**edit):
    plan = stage2.load_plan()
    plan.update(
        eval_every=2,
        eval_episodes=5,
        advance_after=2,
        max_early_phase_iterations=6,
        final_phase_iterations=4,
        final_eval_episodes=7,
    )
    plan.update(edit)
    return plan


def _run(tmp_path, plan, seed=3, log=None):
    rows = []
    out = stage2.train_seed(
        seed, str(tmp_path), plan, log or rows.append, n_envs=2, rollout_len=2, market=MARKET
    )
    return out, rows


def test_a_seed_that_meets_the_target_advances_through_the_phases(stub, tmp_path):
    stub.script[:] = [MET] * 4 + [{**MET, "cost": 0.4}, {**MET, "cost": 0.3}]
    out, rows = _run(tmp_path, _plan())
    # phases a and b end at the second consecutive success (iteration 4); the last runs exactly final_phase_iterations
    assert [(r["phase"], r["iteration"], r["phase_iteration"], r["streak"]) for r in rows] == [
        ("a", 2, 2, 1), ("a", 4, 4, 2), ("b", 6, 2, 1), ("b", 8, 4, 2), ("c", 10, 2, 1), ("c", 12, 4, 2),
    ]  # fmt: skip
    assert out["iterations"] == 12 and np.load(tmp_path / "seed_3" / "ckpt.npz")[
        "params_0"
    ].tolist() == [12.0, 12.0]
    assert (out["stalled"], out["phase_reached"], out["seed"]) == (False, "c", 3)
    assert out["final"] == {"final": True} and stub.finals == [3]
    assert out["cost_first_last"] == [0.4, 0.3]  # the last phase's first and last evaluations
    assert rows[0]["reward"] == 0.5 and rows[0]["entropy"] == 1.5
    assert json.loads((tmp_path / "seed_3" / "result.json").read_text())["iterations"] == 12
    assert [h["iteration"] for h in out["history"]] == [r["iteration"] for r in rows]
    # the key runs on from phase to phase: split at the start of a phase, then once for every iteration (the stub's)
    key = jax.random.PRNGKey(3)
    for _ in range(3):
        key = jax.random.split(key)[0]
        for _ in range(4):
            key = jax.random.fold_in(key, 1)
    assert np.load(tmp_path / "seed_3" / "ckpt.npz")["key"].tolist() == np.asarray(key).tolist()


def test_the_evaluations_use_the_planned_episodes_keys_and_random_share(stub, tmp_path):
    stub.script[:] = [MET] * 6
    _run(tmp_path, _plan(), seed=3)
    *quick, final = stub.play
    assert [q[0] for q in quick] == [5] * 6 and final[0] == 7
    assert {q[1] for q in quick} == {1.0}  # training markets keep the random seats' share
    assert final[1] == 0.0  # the final evaluation is judged at random share zero
    want = [
        np.asarray(jax.random.fold_in(jax.random.PRNGKey(3), i)).tolist()
        for i in (2, 4, 6, 8, 10, 12)
    ]
    assert [q[2] for q in quick] == want
    assert final[2] == np.asarray(jax.random.PRNGKey(1_000_003)).tolist()


def test_an_early_phase_that_does_not_meet_the_target_stalls_the_seed(stub, tmp_path):
    stub.script[:] = [{**MET, "completion": 0.89}] * 3
    out, rows = _run(tmp_path, _plan())
    assert [r["streak"] for r in rows] == [0, 0, 0] and len(
        rows
    ) == 3  # evaluations at 2, 4, 6 = the limit
    assert (out["stalled"], out["iterations"], out["phase_reached"]) == (True, 6, "a")
    assert "final" not in out and "cost_first_last" not in out and stub.finals == []
    assert stage2.seed_criteria(out, stage2.load_plan()) == {k: False for k in stage2.CRITERIA}


def test_a_failed_evaluation_resets_the_streak(stub, tmp_path):
    stub.script[:] = [MET, {**MET, "floor_ok": 0.99}, MET, MET] + [MET] * 6
    out, rows = _run(tmp_path, _plan(max_early_phase_iterations=8))
    assert [(r["phase"], r["streak"]) for r in rows[:4]] == [("a", 1), ("a", 0), ("a", 1), ("a", 2)]
    assert rows[4]["phase"] == "b" and rows[4]["iteration"] == 10 and not out["stalled"]


@pytest.mark.parametrize(
    "q, met",
    [
        ({"floor_ok": 1.0, "completion": 0.9}, True),
        ({"floor_ok": 1.0, "completion": 0.8999}, False),
        ({"floor_ok": 0.99, "completion": 1.0}, False),
        ({"floor_ok": 1.0, "completion": float("nan")}, False),
        ({"floor_ok": 1.0, "completion": 1.0}, True),
    ],
)
def test_the_learning_target_is_the_floor_and_completion_at_the_target(stub, tmp_path, q, met):
    stub.script[:] = [{**q, "cost": 1.0}] * 10
    _, rows = _run(tmp_path, _plan(advance_after=1))
    assert rows[0]["streak"] == int(met)


def test_the_last_phase_runs_its_iterations_even_when_the_target_is_met(stub, tmp_path):
    plan = _plan(advance_after=1, final_phase_iterations=6)
    plan["phases"] = plan["phases"][-1:]
    stub.script[:] = [MET] * 3
    out, rows = _run(tmp_path, plan)
    assert [r["iteration"] for r in rows] == [2, 4, 6] and out["iterations"] == 6
    assert out["phase_reached"] == "c"


def test_an_evaluation_is_also_made_when_the_phase_ends_between_two(stub, tmp_path):
    plan = _plan(eval_every=4, final_phase_iterations=6)
    plan["phases"] = plan["phases"][-1:]
    stub.script[:] = [MET] * 2
    _, rows = _run(tmp_path, plan)
    assert [r["iteration"] for r in rows] == [4, 6]


class Stop(Exception):
    pass


def test_an_interrupted_seed_resumes_from_its_checkpoint_to_the_same_result(stub, tmp_path):
    plan = _plan()
    stub.script[:] = [MET] * 6
    whole, whole_rows = _run(tmp_path / "whole", plan)
    whole_params = np.load(tmp_path / "whole" / "seed_3" / "ckpt.npz")
    stub.script[:] = [MET] * 6
    seen = []

    def crash(row):
        seen.append(row)
        if len(seen) == 3:  # the first evaluation of phase b: the checkpoint is saved after the log
            raise Stop

    with pytest.raises(Stop):
        _run(tmp_path / "cut", plan, log=crash)
    # the crash came before the checkpoint of iteration 6: the run resumes from the one written when phase a ended, at iteration 4
    assert (tmp_path / "cut" / "seed_3" / "ckpt.json").exists()
    assert not (tmp_path / "cut" / "seed_3" / "result.json").exists()
    ck = json.loads((tmp_path / "cut" / "seed_3" / "ckpt.json").read_text())
    assert (ck["iteration"], ck["phase"], ck["phase_iter"], ck["streak"]) == (4, 1, 0, 0)
    stub.script[:] = [MET] * 4
    out, rows = _run(tmp_path / "cut", plan)
    assert rows[0] == {"seed": 3, "resumed_at_iteration": 4, "phase": 1}
    strip = lambda h: [{k: v for k, v in r.items() if k != "seconds"} for r in h]  # noqa: E731
    assert strip(out["history"]) == strip(whole["history"])
    assert {k: v for k, v in out.items() if k != "history"} == {
        k: v for k, v in whole.items() if k != "history"
    }
    resumed = np.load(tmp_path / "cut" / "seed_3" / "ckpt.npz")
    assert sorted(resumed.files) == sorted(whole_params.files)
    for (
        name
    ) in whole_params.files:  # the parameters, the optimizer's state and the key all carry over
        np.testing.assert_array_equal(resumed[name], whole_params[name], err_msg=name)
    assert whole_params["params_0"].tolist() == [12.0, 12.0] and whole_params[
        "opt_state_0"
    ].tolist() == [24.0]


def test_a_finished_seed_is_not_trained_again(stub, tmp_path):
    stub.script[:] = [MET] * 6
    first, _ = _run(tmp_path, _plan())
    n = len(stub.play)
    again, rows = _run(tmp_path, _plan())
    assert again == first and len(stub.play) == n and rows == []


def test_checkpoints_are_plain_arrays_and_a_sidecar(tmp_path):
    ck = {
        "iteration": 3, "phase": 1, "phase_iter": 2, "streak": 1, "stalled": False,
        "history": [{"a": 1}], "params": {"w": np.arange(3.0), "b": np.ones((2, 2))},
        "opt_state": (np.zeros(2), np.full(3, 7.0)), "key": np.asarray([1, 2], np.uint32),
    }  # fmt: skip
    path = str(tmp_path / "c")
    stage2.save_ckpt(path, ck)
    like_p = {"w": np.zeros(3), "b": np.zeros((2, 2))}
    got = stage2.load_ckpt(path, like_p, (np.zeros(2), np.zeros(3)))
    assert got["iteration"] == 3 and got["history"] == [{"a": 1}] and got["has_params"]
    assert got["key"].tolist() == [1, 2]
    np.testing.assert_array_equal(got["params"]["w"], np.arange(3.0))
    np.testing.assert_array_equal(got["opt_state"][1], np.full(3, 7.0))
    stage2.save_ckpt(path, {**ck, "params": None, "opt_state": None})
    none = stage2.load_ckpt(path, like_p, (np.zeros(2), np.zeros(3)))
    assert none["params"] is None and none["opt_state"] is None and not none["has_params"]
    np.load(path + ".npz", allow_pickle=False)  # no pickle anywhere


# --- the real trainer --------------------------------------------------------------------


@pytest.fixture(scope="module")
def tiny():
    env = stage2.make_env(None, **MARKET)
    mcfg = research_ppo.model_config(env)
    n_envs, t_len, pcfg = stage2._pcfg(env, None, 4, 4)
    tx = ppo.optimizer(pcfg)
    return env, mcfg, n_envs, t_len, pcfg, tx


def test_one_network_plays_every_learning_seat_and_an_iteration_updates_it(tiny):
    env, mcfg, n_envs, t_len, pcfg, tx = tiny
    state = stage2.init_state(env, mcfg, pcfg, tx, jax.random.PRNGKey(0), n_envs)
    assert len(state.modules) == 1 and state.frozen is None
    assert state.seating.module.tolist() == [[0] * env.cfg.n_agents] * n_envs
    assert (
        pcfg.minibatch_size == n_envs * t_len * env.cfg.n_agents // 8
    )  # `minibatches` of the research settings
    new, reward, entropy = jax.jit(lambda s: stage2.iterate(env, mcfg, pcfg, tx, s, t_len))(state)
    assert (
        int(new.env_steps) == n_envs * t_len and np.isfinite(float(reward)) and float(entropy) > 0
    )
    before = jax.tree_util.tree_leaves(state.modules[0].params)
    after = jax.tree_util.tree_leaves(new.modules[0].params)
    assert any(not np.array_equal(a, b) for a, b in zip(before, after))
    assert not np.array_equal(state.key, new.key)


def test_play_reads_the_network_in_every_seat_and_the_baseline_does_not(tiny):
    env, mcfg, n_envs, _, _, _ = tiny
    params = mh.init(mcfg, jax.random.PRNGKey(1))
    key = jax.random.PRNGKey(5)
    g1 = stage2.play(env, mcfg, params, key, 6)
    g2 = stage2.play(env, mcfg, params, key, 6)
    s1 = stage2.play(env, mcfg, params, key, 6, greedy=False)
    b = stage2.play(env, mcfg, None, key, 6, baseline=True)
    n, S = 6, env.cfg.n_agents + env.cfg.research.n_random
    assert g1.pos.shape == (n, S) and g1.t.tolist() == [env.cfg.max_step] * n
    for x, y in zip(jax.tree_util.tree_leaves(g1), jax.tree_util.tree_leaves(g2)):
        np.testing.assert_array_equal(x, y)  # greedy is deterministic in the key
    differs = lambda x, y: any(  # noqa: E731
        not np.array_equal(p, q)
        for p, q in zip(jax.tree_util.tree_leaves(x.rec), jax.tree_util.tree_leaves(y.rec))
    )
    assert differs(g1, s1) and differs(g1, b)
    other = stage2.play(env, mcfg, params, jax.random.PRNGKey(6), 6)
    assert differs(g1, other)
    assert g1.quality.shape == (n, env.cfg.n_agents) and g1.maker_fee.shape == (n, S)


def test_a_small_seed_runs_through_the_real_trainer_to_a_judged_result(tmp_path, monkeypatch):
    monkeypatch.setattr(stage2, "quick_eval", lambda ep, L: dict(MET))
    plan = _plan(
        eval_every=1,
        advance_after=1,
        max_early_phase_iterations=2,
        final_phase_iterations=1,
        final_eval_episodes=4,
    )
    plan["phases"] = [plan["phases"][0], plan["phases"][-1]]
    rows = []
    out = stage2.train_seed(
        0, str(tmp_path), plan, rows.append, n_envs=4, rollout_len=4, market=MARKET
    )
    assert [(r["phase"], r["iteration"]) for r in rows] == [("a", 1), ("c", 2)]
    assert all(np.isfinite(r["reward"]) and r["entropy"] > 0 for r in rows)
    f = out["final"]
    assert not out["stalled"] and f["max_abs_position_over_cap"] <= 1.0
    assert set(f["presence"]) == {"maker", "informed", "executor"} and set(
        f["facts_in_band"]
    ) == set(f["facts_median"])
    assert set(f["cell_share"]) == {"maker", "informed taker", "need-driven executor", "other"}
    assert abs(sum(f["cell_share"].values()) - 1) < 1e-9
    verdict = stage2.judge([out], plan)
    assert (
        set(verdict["criteria"]) == set(stage2.CRITERIA)
        and verdict["per_seed"][0]["inventories_bounded"]
    )
    assert (tmp_path / "seed_0" / "ckpt.npz").exists()
