"""The JAX run driver (Phase 5f): episode statistics, the NAV audit, the progress record, the loop with
its league, checkpoints and restore, evaluation, and the command line.

The statistics are checked against an independent replay of a real trajectory in plain numpy; the pieces
with a gym-CDA counterpart (`_json_safe`, the iteration line, the evaluation summary and table) against
what gym-CDA's own functions answered (`golden/run_cases.json`, written by `golden/generate_train.py` (tag `rllib-final`)); the NAV audit against money that really is, and is not, conserved.
"""

import functools
import json
import logging
import math
import os
import shutil

import numpy as np
import pytest

import jax
import jax.numpy as jnp

from frozen import digest, load
from gym_continuousDoubleAuction_jax.envs import continuousDoubleAuction_env as ce
from gym_continuousDoubleAuction_jax.envs.account import money
from gym_continuousDoubleAuction_jax.train import cli, evaluate, ppo, progress, rollout, trainer
from gym_continuousDoubleAuction_jax.train import train as tr
from gym_continuousDoubleAuction_jax.train.callbk import activity, capacity, nav_audit
from gym_continuousDoubleAuction_jax.train.callbk import league as jl
from gym_continuousDoubleAuction_jax.train.model import model_handler as mh

logging.getLogger("gym_continuousDoubleAuction_jax").setLevel(logging.CRITICAL)

ENV = {"num_of_agents": 4, "init_cash": 20000, "max_step": 10}


def _setup(env_config=None, n_envs=6):
    env = ce.continuousDoubleAuctionEnv(dict(ENV, **(env_config or {})))
    mcfg = mh.model_config(env.obs_dim, fcnet_hiddens=[16, 16])
    cfg = ppo.from_config(10 * n_envs, minibatch_size=20, num_epochs=1)
    tx = ppo.optimizer(cfg)
    store = jl.ChampionStore(mh.init(mcfg, jax.random.PRNGKey(0)), 2)
    st = trainer.init(
        env, mcfg, cfg, tx, jax.random.PRNGKey(1), 2, frozen=store.stack(), n_envs=n_envs
    )
    return env, mcfg, cfg, tx, store, st


@pytest.fixture(scope="module")
def played():
    """Two consecutive iterations of 15 steps (episodes of 10 span the boundary), and their trajectories."""
    env, mcfg, cfg, tx, store, st = _setup()
    draw = jl.make_reseat(2, 4)
    index, prob = jl.League(2, 2, **_league_kw()).pool_arrays(store, 2)
    it = jax.jit(
        lambda s: trainer.iteration(
            env,
            mcfg,
            cfg,
            tx,
            s,
            15,
            functools.partial(draw, index=index, prob=prob),
            return_traj=True,
        )
    )
    st, _, t1 = it(st)
    st, _, t2 = it(st)
    return env, t1, t2


def _league_kw(**kw):
    base = dict(
        std_dev_multiplier=0.3, max_champions=2, min_iterations_between_champions=0,
        original_opponent_weight=1.0, champion_weight=2.0, min_champion_trades=0.0,
        promotion_reference="pooled",
    )  # fmt: skip
    return dict(base, **kw)


def _replay(trajs, n_envs, n_seats):
    """The episodes that ended in `trajs`, by an explicit loop: [(env, seat, module, return, activity)]."""
    ret = np.zeros((n_envs, n_seats))
    act = np.zeros((n_envs, n_seats, 3))
    out = []
    for traj in trajs:
        T = traj.reward.shape[0]
        for t in range(T):
            for e in range(n_envs):
                for s in range(n_seats):
                    if bool(traj.reported[t, e, s]):
                        ret[e, s] += float(traj.reward[t, e, s])
                        act[e, s] += np.asarray(traj.activity[t, e, s])
                if bool(traj.done[t, e]):
                    for s in range(n_seats):
                        out.append((e, s, int(traj.module[t, e, s]), ret[e, s], tuple(act[e, s])))
                    ret[e], act[e] = 0.0, 0.0
    return out


def test_episode_statistics_equal_an_explicit_replay_across_iterations(played):
    env, t1, t2 = played
    expect = _replay([t1, t2], 6, 4)
    assert len(expect) > 0 and any(m == rollout.RANDOM for _, _, m, _, _ in expect)
    tally = activity.new_tally(6, 4)
    got = []
    for traj in (t1, t2):
        tally, ended = activity.finish(tally, traj)
        mask = np.asarray(ended.ended)
        t_idx, e_idx, s_idx = np.nonzero(mask)
        for t, e, s in zip(t_idx, e_idx, s_idx):
            got.append(
                (e, s, int(ended.module[t, e, s]), float(ended.ret[t, e, s]),
                 tuple(np.asarray(ended.activity[t, e, s]).tolist()))
            )  # fmt: skip
    key = lambda r: (r[0], r[1], r[2], round(r[3], 9), r[4])  # noqa: E731
    assert sorted(map(key, got)) == sorted(map(key, expect))
    # one pass over both trajectories gives the same totals as two passes carrying the tally
    both = jax.tree_util.tree_map(lambda a, b: jnp.concatenate([a, b]), t1, t2)
    _, one = activity.finish(activity.new_tally(6, 4), both)
    assert int(np.asarray(one.ended).sum()) == len(expect)


def test_module_stats_group_by_the_module_that_played_the_seat(played):
    env, t1, t2 = played
    _, ended = activity.finish(activity.new_tally(6, 4), t1)
    name = activity.module_ids(2, 4, ["champion_3", None])
    assert name(rollout.RANDOM, 3) == "policy_3" and name(1, 0) == "policy_1"
    assert name(2, 0) == "champion_3" and name(3, 0) is None
    stats = activity.module_stats(ended, name)
    by_hand = {}
    for _e, s, m, r, a in _replay([t1], 6, 4):
        by_hand.setdefault(name(m, s), []).append((r, a))
    assert set(stats) == set(by_hand)
    for module, rows in by_hand.items():
        assert stats[module]["episodes"] == len(rows)
        assert math.isclose(
            stats[module]["return"], np.mean([r for r, _ in rows]), rel_tol=1e-9, abs_tol=1e-12
        )
        assert math.isclose(stats[module]["trades"], np.mean([a[0] for _, a in rows]))
    returns, results = activity.league_inputs(stats, ["policy_0", "policy_1", "champion_9"])
    assert returns["champion_9"] is None  # played no episode: reported idle
    assert set(results) == {activity.MODULE_TRADES_METRIC}


def test_money_is_conserved_in_a_real_rollout_with_and_without_fees(played):
    def audited(extra):
        env, mcfg, cfg, tx, store, st = _setup(extra)
        draw = jl.make_reseat(2, 4)
        index, prob = jl.League(2, 2, **_league_kw()).pool_arrays(store, 2)
        _, _, traj = jax.jit(
            lambda s: trainer.iteration(
                env,
                mcfg,
                cfg,
                tx,
                s,
                25,
                functools.partial(draw, index=index, prob=prob),
                return_traj=True,
            )
        )(st)
        assert int(nav_audit.violations(traj)) == 0 and int(nav_audit.worst(traj)) == 0
        assert int(traj.done.sum()) > 0
        return env

    audited({})
    env = audited({"maker_fee_bps": 5, "taker_fee_bps": 10})
    # the fees are really in the ledger, so a residual that left them out would not read 0
    state, _, _ = env.reset(jax.random.PRNGKey(0))
    step = jax.jit(env.step)
    for t in range(60):
        state, out = step(
            state, env.sample_action(jax.random.PRNGKey(t)), jax.random.PRNGKey(900 + t)
        )
    assert int(state.accs.fees_paid.sum()) > 0
    assert int(ce.nav_residual(state.accs)) == 0
    assert (
        int(state.accs.nav.sum() - state.accs.init_nav.sum()) != 0
    )  # without the fees it would not


def test_the_residual_of_every_step_function_reads_nav_that_should_not_be_there():
    env = ce.continuousDoubleAuctionEnv(ENV)
    state, _, _ = env.reset(jax.random.PRNGKey(0))
    bent = state._replace(accs=state.accs._replace(nav=state.accs.nav.at[0].add(5)))
    act = env.sample_action(jax.random.PRNGKey(1))
    key = jax.random.PRNGKey(2)
    assert int(env.step_auto(state, act, key)[1].nav_residual) == 0
    assert int(env.step_auto(bent, act, key)[1].nav_residual) == 5
    states = jax.tree_util.tree_map(lambda a, b: jnp.stack([a, b, a]), state, bent)
    acts = jax.tree_util.tree_map(lambda a: jnp.stack([a, a, a]), act)
    out = env.step_batch(states, acts, jax.random.split(key, 3))[1]
    assert np.asarray(out.nav_residual).tolist() == [0, 5, 0]


def test_a_seat_that_is_out_of_the_episode_adds_nothing_to_its_tally(played):
    _, t1, _ = played
    live = jnp.asarray(np.random.default_rng(0).random(t1.reported.shape) < 0.6)
    quiet = t1._replace(reported=live)
    noisy = quiet._replace(
        reward=jnp.where(live, t1.reward, 123.0),
        activity=jnp.where(live[..., None], t1.activity, 9),
    )
    t1 = quiet
    _, clean = activity.finish(activity.new_tally(6, 4), t1)
    _, dirty = activity.finish(activity.new_tally(6, 4), noisy)
    np.testing.assert_array_equal(np.asarray(clean.ret), np.asarray(dirty.ret))
    np.testing.assert_array_equal(np.asarray(clean.activity), np.asarray(dirty.activity))


def test_a_broken_ledger_is_counted_and_a_strict_run_stops(played):
    env, t1, _ = played
    bad = t1._replace(residual=jnp.where(t1.done, 5, 0).astype(t1.residual.dtype))
    n = int(t1.done.sum())
    assert n > 0 and int(nav_audit.violations(bad)) == n and int(nav_audit.worst(bad)) == 5
    # a residual on a step that is not the episode's end is not counted as an episode
    mid = t1._replace(residual=jnp.where(~t1.done, 5, 0).astype(t1.residual.dtype))
    assert int(nav_audit.violations(mid)) == 0
    assert nav_audit.check(4, 0.0, True) is None
    with pytest.raises(nav_audit.NavConservationError, match="3 episode"):
        nav_audit.check(4, 3.0, True, 2 * money.UNIT, money.UNIT)
    assert issubclass(nav_audit.NavConservationError, AssertionError)
    message = nav_audit.check(4, 3.0, False)
    assert "strict_nav_check is off" in message and "iteration 4" in message


CASES = "run_cases.json"


def json_values():
    """The values of the `_json_safe` test; a type and a slice are converted but not compared."""
    return [
        1, True, None, "x", 1.5, float("nan"), float("inf"), np.float32(2.5), np.int64(3),
        np.arange(3), np.array([[1.0, np.nan]]), jnp.asarray(2.0), jnp.arange(2), (1, [2, {"a": np.float64(1)}]),
        {1: np.bool_(True)}, {3, 4}, object, slice(1),
    ]  # fmt: skip


#: the iteration line's inputs: iteration 3 of 9, 4,096 steps, the returns and one explained variance
ITERATION_RETURNS = {"policy_0": 12.34, "policy_1": float("nan"), "policy_2": None}
ITERATION_VF = {"policy_0": 3.8e-05}


def test_json_safe_and_the_iteration_line_equal_gym_cdas(tmp_path):
    stored = load(CASES)
    wants = iter(stored["json_safe"])
    for v in json_values():
        got = progress.json_safe(v)
        if not isinstance(v, (type, slice)):
            assert json.dumps(got) == next(wants), v
    path = str(tmp_path / "a" / "progress.jsonl")
    assert progress.append_progress({"i": 1, "x": np.float32(1.5), "n": float("nan")}, path)
    assert progress.append_progress({"i": 2}, path)
    with open(path) as fh:
        rows = [json.loads(line) for line in fh]
    assert rows == [{"i": 1, "x": 1.5, "n": None}, {"i": 2}]
    blocker = tmp_path / "file"
    blocker.write_text("x")
    assert (
        progress.append_progress({"i": 1}, str(blocker / "sub" / "p.jsonl")) is False
    )  # a warning, not a raise

    got = progress.format_iteration(3, 9, 4096, ITERATION_RETURNS, ITERATION_VF)
    assert got == stored["iteration_line"]


def evaluation_episodes():
    """The five seeded episodes of the evaluation-summary test."""
    rng = np.random.default_rng(0)
    episodes = []
    for _ in range(5):
        agents = []
        for i in range(4):
            agents.append(
                {
                    "agent": f"agent_{i}", "module": ["policy_0", "policy_1", "champion_1", "policy_3"][i],
                    "return": float(rng.normal()), "nav_change_frac": float(rng.normal() / 10) if i else None,
                    "num_trades": float(rng.integers(0, 40)), "pass_fraction": 0.3, "passive_fill_share": 0.5,
                    "rejection_fraction": float(rng.random()), "unmatched_fraction": float(rng.random()),
                    "terminated": bool(rng.integers(0, 2)),
                }
            )  # fmt: skip
        episodes.append({"steps": 10, "agents": agents})
    return episodes


def test_the_evaluation_summary_and_table_equal_gym_cdas():
    stored = load(CASES)["evaluation"]
    mine = evaluate.summarise(evaluation_episodes())
    theirs = stored["summary"]  # a digest of each of gym-CDA's values, by module and key
    assert set(mine) == set(theirs)
    for module in theirs:
        for key in mine[module]:
            assert digest(mine[module][key]) == theirs[module][key], (module, key)
    table = evaluate.render(mine).splitlines()
    assert len(table) == stored["table_lines"] == 2 + len(mine)
    assert table[2].split("|")[1].strip() == stored["first_cell"]


def test_an_episode_is_played_and_its_rows_report_each_seat():
    env, mcfg, cfg, tx, store, st = _setup()
    stack = trainer.stack_params(st.modules, st.frozen)
    name = activity.module_ids(2, 4, [None, None])
    row = [0, 1, rollout.RANDOM, rollout.RANDOM]
    ep = evaluate.roll_episode(env, mcfg, stack, row, jax.random.PRNGKey(3), module_name=name)
    assert ep["steps"] == 10 and [r["module"] for r in ep["agents"]] == [
        "policy_0",
        "policy_1",
        "policy_2",
        "policy_3",
    ]
    assert all(r["rejection_fraction"] <= 1 and r["num_trades"] >= 0 for r in ep["agents"])
    # only a bankruptcy counts as terminated: the horizon terminates every solvent seat (#506)
    assert all(r["terminated"] == (r["nav_change_frac"] <= -1) for r in ep["agents"])
    assert ep == evaluate.roll_episode(
        env, mcfg, stack, row, jax.random.PRNGKey(3), module_name=name
    )  # seeded
    summary = evaluate.evaluate(env, mcfg, stack, row, 3, jax.random.PRNGKey(0), module_name=name)
    assert set(summary) == {"policy_0", "policy_1", "policy_2", "policy_3"}
    assert summary["policy_0"]["agent_episodes"] == 3


def test_an_episodes_nav_change_is_what_its_rewards_paid():
    """With no charge in the reward but the change in NAV, the two are the same number, whatever
    `terminal_valuation` pays an open position at."""
    free = dict.fromkeys(("order_penalty", "trade_penalty", "drawdown_penalty", "passive_bonus"), 0)
    env = ce.continuousDoubleAuctionEnv(
        {"num_of_agents": 4, "init_cash": 20000, "max_step": 10}
        | {"terminal_valuation": "liquidation"}
        | free
    )
    mcfg = mh.model_config(env.obs_dim, fcnet_hiddens=[16, 16])
    stack = jax.tree_util.tree_map(lambda x: x[None], mh.init(mcfg, jax.random.PRNGKey(0)))
    ep = evaluate.roll_episode(env, mcfg, stack, [rollout.RANDOM] * 4, jax.random.PRNGKey(3))
    paid = [r["return"] for r in ep["agents"]]
    np.testing.assert_allclose([r["nav_change_frac"] for r in ep["agents"]], paid, atol=1e-9)
    assert sum(paid) < -1e-6  # the book takes its share, which the market price would not show


def test_an_evaluated_episode_is_written_to_the_episode_record(tmp_path):
    pytest.importorskip("pyarrow")
    import pyarrow.parquet as pq

    from gym_continuousDoubleAuction_jax.train import episode_record as er

    env, mcfg, cfg, tx, store, st = _setup()
    stack = trainer.stack_params(st.modules, st.frozen)
    rec = er.EpisodeRecorder(str(tmp_path), run_id="e")
    name = activity.module_ids(2, 4, [None, None])
    evaluate.roll_episode(
        env, mcfg, stack, [0, 1, -1, -1], jax.random.PRNGKey(1), rec, "ep0", name, 7
    )
    rec.close()
    table = pq.read_table(str(next(tmp_path.glob("*.parquet"))))
    rows = table.to_pylist()
    assert len(rows) == 10 * 4 and {r["episode_complete"] for r in rows} == {True}
    assert {r["module_id"] for r in rows} == {"policy_0", "policy_1", "policy_2", "policy_3"}
    assert {r["iteration"] for r in rows} == {7}
    last = [r for r in rows if r["step"] == 9]
    assert abs(sum(r["nav"] for r in last) - 4 * 20000) < 1e-6  # money conserved in the file


# --- the driver ------------------------------------------------------------------------------------


def _cfg(tmp_path, **kw):
    base = dict(
        num_agents=4, num_trained_agents=2, max_step=16, num_episodes_per_iter=4, num_iters=3,
        chkpt_freq=2, chkpt_keep=2, log_base_dir=str(tmp_path), run_id="r", num_envs=8, seed=0,
        env_overrides={"init_cash": 20000}, ppo_overrides={"minibatch_size": 32, "num_epochs": 1},
        league_overrides={"std_dev_multiplier": 0.0, "min_champion_trades": 0.0, "min_iterations_between_champions": 0},
    )  # fmt: skip
    return tr.RunConfig(**dict(base, **kw))


@pytest.fixture(scope="module")
def run(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("run")
    cfg = _cfg(tmp)
    return cfg, tr.train(cfg), tmp


def test_a_run_writes_progress_checkpoints_and_trains(run):
    cfg, (state, league, store, result), tmp = run
    with open(cfg.progress_path) as fh:
        rows = [json.loads(line) for line in fh]
    assert [r["training_iteration"] for r in rows] == [1, 2, 3]
    assert [r["env_steps"] for r in rows] == [64, 128, 192]
    assert all(r[nav_audit.NAV_VIOLATIONS_METRIC] == 0 for r in rows)
    # nothing dropped for lack of room in the book, the batch queue or the tape (#521)
    assert all(r[k] == 0 for r in rows for k in capacity.METRICS)
    assert set(rows[-1]["vf_explained_var"]) == {"policy_0", "policy_1"}
    assert result["training_iteration"] == 3
    # chkpt_freq 2 saves iteration 2, and the run's end saves 3 (a final checkpoint when the last is not on the cadence)
    from gym_continuousDoubleAuction_jax.train import checkpoint as ck

    assert [i for i, _ in ck.list_checkpoints(cfg.checkpoint_dir)] == [2, 3]
    side = ck.read_league_state(ck.list_checkpoints(cfg.checkpoint_dir)[-1][1])
    assert side["training_iteration"] == 3 and "layout" in " ".join(side)
    assert int(state.env_steps) == 192


def test_the_league_promotes_during_a_run_and_the_pool_changes_without_a_recompile(run):
    cfg, (state, league, store, result), tmp = run
    assert league.champion_count >= 1 and any(store.slots)
    slot = next(i for i, s in enumerate(store.slots) if s)
    assert float(jnp.abs(jax.tree_util.tree_leaves(store.params[slot])[0]).sum()) > 0
    assert (
        float(jnp.abs(jax.tree_util.tree_leaves(state.frozen)[0][slot]).sum()) > 0
    )  # the rollout's stack holds it
    assert any(c["id"] == store.slots[slot] for c in league.champion_history)


def test_a_restore_resumes_the_iteration_the_weights_and_the_league(run):
    cfg, (state, league, store, result), tmp = run
    from gym_continuousDoubleAuction_jax.train import checkpoint as ck

    cfg2 = _cfg(tmp, num_iters=5, is_restore=True)
    env, mcfg, pcfg, tx, lg2, st2, s2, _ = tr.build(cfg2)
    s2, start = tr.restore(cfg2, env, mcfg, lg2, st2, s2)
    assert start == 3 and int(s2.env_steps) == 192
    for a, b in zip(
        jax.tree_util.tree_leaves(s2.modules), jax.tree_util.tree_leaves(state.modules)
    ):
        np.testing.assert_array_equal(np.asarray(a), np.asarray(b))
    assert lg2.champion_count == league.champion_count and st2.slots == store.slots
    out = tr.train(cfg2)
    assert out[3]["training_iteration"] == 5 and int(out[0].env_steps) == 320
    assert [i for i, _ in ck.list_checkpoints(cfg.checkpoint_dir)] == [4, 5]  # keep 2
    # at or past the target: nothing runs
    assert tr.train(_cfg(tmp, num_iters=5, is_restore=True))[3] == {}
    # delta counts from the restore
    assert (
        tr.train(_cfg(tmp, num_iters=1, num_iters_is_delta=True, is_restore=True))[3][
            "training_iteration"
        ]
        == 6
    )


def test_a_restore_falls_back_past_a_checkpoint_with_an_unreadable_sidecar(run, tmp_path):
    """Issue #579: the newest save's `league_state.json` is cut short; the one before it is restored,
    and named outright the damaged save is refused."""
    from gym_continuousDoubleAuction_jax.train import checkpoint as ck

    cfg, _, _ = run
    dest = _cfg(tmp_path, is_restore=True)
    shutil.copytree(cfg.checkpoint_dir, dest.checkpoint_dir)
    (before, _), (_, newest) = ck.list_checkpoints(dest.checkpoint_dir)[-2:]
    with open(os.path.join(newest, ck.LEAGUE_STATE_FILE), "w") as fh:
        fh.write("{ trunc")
    env, mcfg, _pcfg, _tx, lg, st, s, _ = tr.build(dest)
    assert tr.restore(dest, env, mcfg, lg, st, s)[1] == before
    named = _cfg(tmp_path, is_restore=True, restore_path=newest)
    with pytest.raises(ck.UnreadableSidecar):
        tr.restore(named, env, mcfg, lg, st, s)


def test_a_restore_under_another_layout_or_without_a_checkpoint_is_refused(run, tmp_path):
    cfg, _, tmp = run
    with pytest.raises(FileNotFoundError):
        tr.train(_cfg(tmp_path, is_restore=True))
    with pytest.raises(ValueError, match="num_of_agents|num_trained_agents|num_of_agents"):
        tr.train(_cfg(tmp, num_agents=6, num_trained_agents=2, is_restore=True, num_iters=9))
    with pytest.raises(ValueError, match="restore_path"):
        tr.train(_cfg(tmp, restore_path=str(tmp)))


def test_a_nav_violation_stops_a_strict_run_and_only_warns_otherwise(tmp_path, monkeypatch, caplog):
    monkeypatch.setattr(nav_audit, "violations", lambda traj: jnp.asarray(2))
    with pytest.raises(nav_audit.NavConservationError, match="iteration 1"):
        tr.train(_cfg(tmp_path / "s", num_iters=2, strict_nav_check=True))
    with caplog.at_level(logging.WARNING, logger="gym_continuousDoubleAuction_jax"):
        out = tr.train(_cfg(tmp_path / "w", num_iters=2, strict_nav_check=False))
    assert out[3]["training_iteration"] == 2 and out[3][nav_audit.NAV_VIOLATIONS_METRIC] == 2.0
    assert any("strict_nav_check is off" in r.getMessage() for r in caplog.records)


def test_run_config_defaults_come_from_train_config_json():
    from gym_continuousDoubleAuction_jax import config_loader

    cfg = tr.RunConfig()
    file = config_loader.load("train_config.json")
    assert (
        cfg.num_agents == file["environment"]["num_agents"]
        and cfg.num_iters == file["run"]["num_iters"]
    )
    assert (
        cfg.chkpt_keep == file["run"]["chkpt_keep"]
        and cfg.strict_nav_check == file["league_self_play"]["strict_nav_check"]
    )
    assert (
        cfg.train_batch_size
        == file["environment"]["max_step"] * file["ppo"]["num_episodes_per_iter"]
    )
    assert cfg.num_envs == trainer.num_envs() and cfg.run_id
    env = cfg.env_config()
    assert (
        env["num_of_agents"] == cfg.num_agents
        and "num_agents" not in env
        and "num_trained_agents" not in env
    )
    assert "n_hist" not in env  # the layout keys are the exchange's own
    assert tr.RunConfig(run_id="x", max_step=5).env_config()["max_step"] == 5
    assert tr.RunConfig(run_id="x").checkpoint_dir.endswith(os.path.join("x", "checkpoints"))


def test_the_command_line_overrides_only_what_it_is_given():
    cfg = cli._parse_args(["--iters", "7", "--agents", "6", "--restore", "--run-id", "z"])
    assert (
        cfg.num_iters == 7 and cfg.num_agents == 6 and cfg.is_restore is True and cfg.run_id == "z"
    )
    file = tr.RunConfig()
    assert (
        cli._parse_args([]).chkpt_freq == file.chkpt_freq
        and cli._parse_args([]).is_restore == file.is_restore
    )


# --- market presets (issue #515) ----------------------------------------------------------------


def test_the_default_market_preset_is_the_closed_market_and_changes_nothing():
    from gym_continuousDoubleAuction_jax import config_loader

    presets = config_loader.constants("jax_market_presets")
    cfg = tr.RunConfig(run_id="x")
    assert cfg.market_preset == presets["default"] == "closed" and presets["closed"] == {}
    raw = {
        k: v
        for k, v in config_loader.group("train_config.json", "environment").items()
        if k not in tr._NOT_ENV and k not in tr._LAYOUT_KEYS
    }
    env = cfg.env_config()
    assert {k: env[k] for k in raw if k != "max_step"} == {
        k: v for k, v in raw.items() if k != "max_step"
    }


def test_the_realistic_preset_sets_the_decided_market_and_keeps_the_rest():
    from gym_continuousDoubleAuction_jax import config_loader

    closed = tr.RunConfig(run_id="x").env_config()
    real = tr.RunConfig(run_id="x", market_preset="realistic").env_config()
    assert (real["initial_price_min"], real["initial_price_max"], real["tick_size"]) == (
        1000,
        2000,
        1,
    )
    assert real["exogenous"]["enabled"] is True and real["terminal_valuation"] == "settlement"
    # cash grows with the price (x20), so an order is the same share of an account as in the closed market
    assert real["init_cash"] == 20 * closed["init_cash"]
    for group in ("noise_traders", "informed_traders", "market_makers"):
        assert real["exogenous"][group]["cash"] == 20 * closed["exogenous"][group]["cash"]
        # a key the preset does not name keeps its value (the merge is deep)
        assert real["exogenous"][group]["count"] == closed["exogenous"][group]["count"]
    assert real["exogenous"]["fundamental"] == closed["exogenous"]["fundamental"]
    # nothing else moves, and the preset changes no layout key (the observation keeps its shape)
    changed = {k for k in closed if closed[k] != real[k]}
    assert changed == {
        "initial_price_min",
        "initial_price_max",
        "init_cash",
        "terminal_valuation",
        "exogenous",
    }
    assert not set(config_loader.constant("jax_market_presets", "realistic")) & set(tr._LAYOUT_KEYS)
    assert (
        ce.continuousDoubleAuctionEnv(real).obs_dim == ce.continuousDoubleAuctionEnv(closed).obs_dim
    )


def test_env_overrides_win_over_the_preset_and_a_bad_preset_is_refused(monkeypatch):
    from gym_continuousDoubleAuction_jax import config_loader

    cfg = tr.RunConfig(
        run_id="x", market_preset="realistic", env_overrides={"initial_price_min": 1500}
    )
    assert cfg.env_config()["initial_price_min"] == 1500
    with pytest.raises(ValueError, match="no_such"):
        tr.RunConfig(run_id="x", market_preset="no_such").env_config()
    presets = dict(config_loader.constants("jax_market_presets"), bad={"n_hist": 2})
    monkeypatch.setattr(config_loader, "constants", lambda g: presets)
    with pytest.raises(ValueError, match="n_hist"):
        tr.RunConfig(run_id="x", market_preset="bad").env_config()


def test_the_command_line_selects_a_market_preset():
    assert cli._parse_args(["--market-preset", "realistic"]).market_preset == "realistic"
    assert cli._parse_args([]).market_preset == tr.RunConfig(run_id="x").market_preset


def _tick_and_book(preset, n_envs=8, steps=128):
    env = ce.continuousDoubleAuctionEnv(
        tr.RunConfig(run_id="x", market_preset=preset, max_step=steps).env_config()
    )
    states, _, _ = jax.vmap(env.reset)(jax.random.split(jax.random.PRNGKey(0), n_envs))

    def one(s, k):
        ka, ks = jax.random.split(k)
        s2, _ = env.step(s, env.sample_action(ka), ks)
        bid = jnp.max(jnp.where(s2.book.qty[0] > 0, s2.book.price[0], -1))
        ask = jnp.min(jnp.where(s2.book.qty[1] > 0, s2.book.price[1], 2**30))
        return s2, (bid, ask)

    run = jax.jit(jax.vmap(lambda s, k: jax.lax.scan(one, s, jax.random.split(k, steps))))
    _, (bid, ask) = run(states, jax.random.split(jax.random.PRNGKey(1), n_envs))
    bid, ask = np.asarray(bid), np.asarray(ask)
    two = (bid > 0) & (ask < 2**30)
    tick_share = 2.0 / (bid + ask)[two]  # one tick (tick_size 1) as a share of the mid
    return float(np.median(tick_share)), float(tick_share.max()), float(two.mean())


def test_the_realistic_market_has_a_fine_tick_and_a_two_sided_book_and_the_closed_one_does_not():
    median, worst, two_sided = _tick_and_book("realistic")
    assert worst < 0.001 and two_sided > 0.9  # every quoted mid: one tick under 0.1% of the price
    median_closed, _, _ = _tick_and_book("closed")
    assert median_closed > 0.005  # the closed market's tick is about 1% of the price


# --- staggered environments (issue #503) ---------------------------------------------------------


def test_the_stagger_puts_every_clock_inside_its_own_horizon():
    env, mcfg, cfg, tx, store, st = _setup(n_envs=32)
    assert not np.asarray(st.states.t_step).any()  # trainer.init itself starts every env together
    staggered = trainer.stagger(st)
    t, h = np.asarray(staggered.states.t_step), np.asarray(staggered.states.horizon)
    assert ((0 <= t) & (t < h)).all() and len(set(t.tolist())) > 4
    # only the clocks move: nothing is played, traded or valued
    same = lambda a, b: all(  # noqa: E731
        np.array_equal(np.asarray(x), np.asarray(y))
        for x, y in zip(jax.tree_util.tree_leaves(a), jax.tree_util.tree_leaves(b))
    )
    assert same(staggered.states._replace(t_step=st.states.t_step), st.states)
    assert same(staggered.obs, st.obs) and not np.array_equal(staggered.key, st.key)


def test_a_tally_leaves_out_an_episode_it_did_not_see_from_the_start():
    from typing import NamedTuple

    class Traj(NamedTuple):  # the fields `finish` reads, as a pytree
        reward: jax.Array
        reported: jax.Array
        done: jax.Array
        activity: jax.Array
        module: jax.Array

    T, E = 6, 2
    done = np.zeros((T, E), bool)
    done[1, 0] = done[4, 0] = done[3, 1] = True
    traj = Traj(
        reward=jnp.ones((T, E, 1)), reported=jnp.ones((T, E, 1), bool), done=jnp.asarray(done),
        activity=jnp.zeros((T, E, 1, 3), jnp.int32), module=jnp.zeros((T, E, 1), jnp.int32),
    )  # fmt: skip
    tally = activity.new_tally(E, 1, whole=jnp.asarray([False, True]))
    tally, ended = activity.finish(tally, traj)
    e = np.asarray(ended.ended)[:, :, 0]
    assert e[:, 0].tolist() == [
        False,
        False,
        False,
        False,
        True,
        False,
    ]  # its first end is left out
    assert e[:, 1].tolist() == [False, False, False, True, False, False]
    assert float(ended.ret[4, 0, 0]) == 3.0 and np.asarray(tally.whole).all()
    assert np.asarray(activity.new_tally(3, 1).whole).all()  # the default: every episode whole


def _assessed(tmp_path, monkeypatch, stagger):
    monkeypatch.setattr(trainer, "stagger_start", lambda: stagger)
    cfg = _cfg(tmp_path, num_iters=8, chkpt_freq=0)
    tr.train(cfg)
    with open(cfg.progress_path, encoding="utf-8") as fh:
        rows = [json.loads(line) for line in fh]
    return [r["training_iteration"] for r in rows if r["league"] is not None]


def test_staggered_environments_give_the_league_an_assessment_every_iteration(
    tmp_path, monkeypatch
):
    """`_cfg`: episodes of 16 steps, 8 environments, 8 steps of each per iteration. In lockstep every
    environment ends on the same iteration, so the league is assessed every other one; staggered,
    an episode ends on every iteration, and the partial first episodes are not counted, so the
    league is assessed on every iteration from the third on."""
    assert _assessed(tmp_path / "lockstep", monkeypatch, False) == [2, 4, 6, 8]
    assert _assessed(tmp_path / "staggered", monkeypatch, True) == [3, 4, 5, 6, 7, 8]


# --- the capacity guard (issue #521) ---------------------------------------------------------------


def test_a_drop_for_lack_of_room_stops_a_strict_run_and_only_warns_otherwise(
    tmp_path, monkeypatch, caplog
):
    monkeypatch.setattr(capacity, "counts", lambda traj: jnp.asarray([3, 0, 1]))
    with pytest.raises(capacity.CapacityError, match="iteration 1"):
        tr.train(_cfg(tmp_path / "s", num_iters=2, strict_nav_check=True))
    with caplog.at_level(logging.WARNING, logger="gym_continuousDoubleAuction_jax"):
        out = tr.train(_cfg(tmp_path / "w", num_iters=2, strict_nav_check=False))
    record = out[3]
    assert [record[k] for k in capacity.METRICS] == [3, 0, 1]
    assert any("book_capacity" in r.getMessage() for r in caplog.records)


def test_the_counts_sum_a_trajectorys_drops():
    from typing import NamedTuple

    class Traj(NamedTuple):
        capacity: jax.Array

    c = np.zeros((4, 3, 3), np.int32)
    c[1, 0, 0], c[2, 2, 0], c[3, 1, 2] = 2, 1, 5
    assert np.asarray(capacity.counts(Traj(jnp.asarray(c)))).tolist() == [3, 0, 5]
    assert capacity.check(4, [0, 0, 0], strict=True) is None


# --- the league's gate and its progress measures (issue #509) --------------------------------------


def test_a_run_gates_promotions_and_records_the_payoff_matrix_and_elo(tmp_path, monkeypatch):
    from gym_continuousDoubleAuction_jax import config_loader

    league = dict(config_loader.constants("jax_league"), payoff_every=1, gate_margin=-1e9)
    real = config_loader.constants
    monkeypatch.setattr(
        config_loader, "constants", lambda g: league if g == "jax_league" else real(g)
    )
    cfg = _cfg(tmp_path, num_iters=6, chkpt_freq=0)
    tr.train(cfg)
    with open(cfg.progress_path, encoding="utf-8") as fh:
        rows = [json.loads(line) for line in fh]
    gated = [r for r in rows if r["league"] is not None and r["league"].get("gate")]
    assert gated and all("refused_head_to_head" in r["league"] for r in gated)
    rated = [r for r in rows if r.get("league_elo")]
    assert rated, "no iteration with two champions recorded a rating"
    last = rated[-1]
    assert set(last["league_elo"]) == set(last["league_payoff"]) == set(last["league"]["champions"])


# --- the batch under a random horizon (issue #522) -------------------------------------------------


@pytest.mark.parametrize("mode", ["fixed", "random"])
def test_an_iteration_collects_what_gym_cdas_does_in_either_episode_length_mode(mode):
    """gym-CDA sizes an iteration by the expected episode length (the mean of the range under a random
    horizon); the JAX run driver used `max_step` in both modes, a third more steps per update at the
    default range of 2,048-4,096 (issue #522)."""
    gym = load(CASES)["train_config"][mode]  # gym-CDA's TrainConfig(episode_length_mode=mode)
    jax_cfg = tr.RunConfig(run_id="x", env_overrides={"episode_length_mode": mode})
    assert jax_cfg.train_batch_size == gym["train_batch_size"]
    if mode == "random":
        lo, hi = gym["max_step_min"], gym["max_step_max"]
        assert jax_cfg.train_batch_size == (lo + hi) // 2 * gym["num_episodes_per_iter"]
        narrow = tr.RunConfig(
            run_id="x",
            env_overrides={"episode_length_mode": "random", "max_step_min": 10, "max_step_max": 20},
        )
        assert narrow.train_batch_size == 15 * narrow.num_episodes_per_iter
