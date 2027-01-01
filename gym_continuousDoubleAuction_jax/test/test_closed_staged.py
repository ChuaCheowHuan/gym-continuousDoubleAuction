"""The runner of `experiments/20261231-closed-staged/` (issue #613): the plan's settings reach the run,
its scores and verdicts are right, and the tiny configuration trains and scores end to end."""

import importlib.util
import json
import subprocess
from pathlib import Path

import numpy as np
import pytest

import jax
import jax.numpy as jnp

from gym_continuousDoubleAuction_jax.train import rollout
from gym_continuousDoubleAuction_jax.train import train as tr
from gym_continuousDoubleAuction_jax.train.callbk import activity
from gym_continuousDoubleAuction_jax.train.callbk import league as jl
from gym_continuousDoubleAuction_jax.train.callbk import league_eval

HERE = Path(__file__).resolve().parents[2] / "experiments" / "20261231-closed-staged"
spec = importlib.util.spec_from_file_location("closed_staged", HERE / "run.py")
run = importlib.util.module_from_spec(spec)
spec.loader.exec_module(run)
PLAN = run.read_json(HERE / "config.json")
SMOKE = run.read_json(HERE / "smoke.json")


def _same(a, b):
    for x, y in zip(jax.tree_util.tree_leaves(a), jax.tree_util.tree_leaves(b), strict=True):
        np.testing.assert_array_equal(np.asarray(x), np.asarray(y))


def test_the_plans_settings_reach_the_run_and_the_draw_is_half_and_half(tmp_path):
    rc = run.run_config(PLAN, tmp_path, 0)
    env = rc.env_config()
    for key, value in PLAN["env"].items():
        assert env[key] == value, key
    assert (
        rc.train_batch_size == 262_144 and rc.ppo_overrides["entropy_decay_steps"] == 192 * 262_144
    )
    league = jl.League.from_config(1, 1, **rc.league_overrides)
    store = jl.ChampionStore({"w": jnp.zeros(1)}, league.max_champions)
    index, prob = league.pool_arrays(store, len(store.slots))
    assert index[np.asarray(prob) > 0].tolist() == [rollout.RANDOM]
    league.assess(store, lambda m: {"w": jnp.ones(1)}, {"policy_0": 1.0, "policy_1": 0.0},
                  {jl.MODULE_TRADES_METRIC: {"policy_0": 5.0}}, 65)  # fmt: skip
    index, prob = league.pool_arrays(store, len(store.slots))
    assert sorted(index[np.asarray(prob) > 0].tolist()) == [
        rollout.RANDOM,
        1 + store.slot_of("champion_1"),
    ]
    np.testing.assert_allclose(np.asarray(prob)[np.asarray(prob) > 0], [0.5, 0.5])


def test_a_game_against_a_replaced_champion_still_counts_as_a_champion_game(tmp_path):
    # four games end, two against the random trader and two against a champion whose slot is free
    # again by now, so the statistics have no id for it
    opponent = np.asarray([rollout.RANDOM, rollout.RANDOM, 1, 1])
    module = np.stack([np.zeros(4, int), opponent], axis=1)[None]
    ended = activity.Ended(
        np.ones((1, 4, 2), bool), np.zeros((1, 4, 2)), np.zeros((1, 4, 2, 3), int), module
    )
    stats = activity.module_stats(ended, activity.module_ids(1, 2, [None, "champion_2"]))
    assert set(stats) == {"policy_0", "policy_1"}
    (tmp_path / "s0").mkdir()
    record = {"training_iteration": 25, "league": None, "module_stats": stats}
    (tmp_path / "s0" / "progress.jsonl").write_text(json.dumps(record) + "\n")
    assert run.history(PLAN, tmp_path, 0, 16)[1][0]["champion_share"] == 0.5


def test_one_game_gives_both_valuations_as_the_evaluator_gives_them(tmp_path):
    env, mcfg, params = run.start_networks(SMOKE, tmp_path, 0)
    player = run.Player(env, mcfg, SMOKE["score"]["script_size"])
    rows = np.asarray(run.swapped(0, rollout.RANDOM, 6))
    key = jax.random.PRNGKey(3)
    got = player.play([params], rows, key)
    stack = jax.tree_util.tree_map(lambda x: x[None], params)
    for name, e in (("mid", player.env), ("book", player.book_env)):
        np.testing.assert_array_equal(
            got[name], league_eval.Evaluator(e, mcfg).play(stack, rows, key)
        )
    assert not np.array_equal(got["mid"], got["book"])  # or the comparison says nothing
    script = player.play([params], np.asarray(run.swapped(run.SCRIPT, rollout.RANDOM, 4)), key)
    seat = np.asarray([0, 1, 0, 1])
    steps, buys, sales, _ = script["count"][np.arange(4), seat].sum(axis=0)
    assert buys + sales == steps and buys > 0 and sales > 0  # it always quotes, on both sides


def test_the_untrained_network_is_the_one_the_run_started_with(tmp_path):
    rc = run.run_config(SMOKE, tmp_path, 0, num_iters=0)
    state = tr.train(rc)[0]
    _same(run.start_networks(SMOKE, tmp_path, 0)[2], state.modules[0].params)


def test_the_early_saved_and_final_episodes_never_share_a_seed():
    seeds = [PLAN["early_check"]["seed"], PLAN["score"]["save_seed"], PLAN["score"]["final_seed"]]
    assert len(set(seeds) | set(PLAN["seeds"])) == len(seeds) + len(PLAN["seeds"])


@pytest.mark.parametrize("good, stopped, want", [
    (4, 0, "PASS"), (3, 0, "INCONCLUSIVE"), (3, 1, "INCONCLUSIVE"), (2, 0, "FAIL"), (2, 2, "FAIL"),
])  # fmt: skip
def test_the_verdict_counts_good_seeds_and_a_stopped_seed_is_not_one(
    tmp_path, monkeypatch, good, stopped, want
):
    for seed in range(4):
        (tmp_path / f"s{seed}").mkdir()
        if seed >= 4 - stopped:
            run.write_json(tmp_path / f"s{seed}" / "stop.json", {"reason": "early check"})
            run.write_json(tmp_path / f"s{seed}" / "early_check.json", {"final_over_opening": 0.5})
    monkeypatch.setattr(run, "saves", lambda *a: {PLAN["run"]["num_iters"]: "x"})
    monkeypatch.setattr(run, "score_seed", lambda cfg, out, seed: (
        {"good": seed < good, "final_over_opening": 0.001}, {}))  # fmt: skip
    run.score(PLAN, tmp_path)
    got = run.read_json(tmp_path / "score.json")
    assert got["verdict"] == want and set(got["final_over_opening"]) == {"s0", "s1", "s2", "s3"}
    assert sum("stopped" in s for s in got["seeds"].values()) == stopped


def test_a_crash_is_restarted_once_and_a_finished_or_stopped_seed_is_skipped(tmp_path, monkeypatch):
    codes, started = {0: [1, 0], 1: [run.STOPPED]}, []

    def fake(cmd, **kwargs):
        if "one" not in cmd:
            return subprocess.CompletedProcess(cmd, 0, stdout="cpu")
        seed = int(cmd[cmd.index("--seed") + 1])
        started.append(seed)
        code = codes[seed].pop(0)
        if code == run.STOPPED:
            (tmp_path / f"s{seed}").mkdir()
            run.write_json(tmp_path / f"s{seed}" / "stop.json", {"reason": "time limit"})
        return subprocess.CompletedProcess(cmd, code)

    monkeypatch.setattr(run.subprocess, "run", fake)
    for _ in range(2):
        run.train_all(PLAN, HERE / "config.json", tmp_path, "abc", [0, 1])
    assert started == [0, 0, 1]
    man = run.read_json(tmp_path / "manifest.json")
    assert [a["exit"] for a in man["runs"]["s0"]["attempts"]] == [1, 0]
    assert man["runs"]["s1"]["stopped"] == "time limit" and man["starts"][0]["commit"] == "abc"


def test_the_smoke_run_trains_crowns_replaces_and_scores(tmp_path):
    run.train_one(SMOKE | {"run": SMOKE["run"] | {"num_iters": 6}}, tmp_path, 0)
    (tmp_path / "s0" / "early_check.json").unlink()  # as after a crash between a save and its check
    run.train_one(SMOKE, tmp_path, 0)  # resumes from the last save
    lines = (tmp_path / "s0" / "progress.jsonl").read_text().splitlines()
    assert [json.loads(x)["training_iteration"] for x in lines] == list(range(1, 13))
    matches, at_saves = run.history(SMOKE, tmp_path, 0, SMOKE["run"]["max_step"])
    champions = [m["crowned"] for m in matches if m["crowned"]]
    assert len(champions) >= 2 and all(m["iteration"] and m["match"] for m in matches)
    assert [s["iteration"] for s in at_saves] == [3, 6, 9, 12]
    untrained = run.start_networks(SMOKE, tmp_path, 0)[2]
    loaded = [run.load_champion(tmp_path / "s0" / "champions" / c, untrained) for c in champions]
    assert any(  # a replaced champion is its own copy, not the latest one
        not np.array_equal(a, b)
        for a, b in zip(jax.tree_util.tree_leaves(loaded[0]), jax.tree_util.tree_leaves(loaded[-1]))
    )
    run.score(SMOKE, tmp_path)
    seed = run.read_json(tmp_path / "score.json")["seeds"]["s0"]
    names = {"vs_random", "vs_untrained", "script_vs_random"} | {f"vs_{c}" for c in champions}
    assert set(seed["final"]) == names and set(seed["saves"]) == {"6", "9"}
    rows = np.load(tmp_path / "score_episodes.npz")
    assert len(rows["s0_final_rows"]) == len(names) * SMOKE["score"]["episodes"]
    assert (tmp_path / "s0" / "early_check.json").exists()


@pytest.mark.parametrize("change, word", [
    ({"early_check": dict(SMOKE["early_check"], min_trades=100.0)}, "early check"),
    ({"time_limit_hours": 0}, "time limit"),
])  # fmt: skip
def test_a_seed_the_plan_stops_says_why(tmp_path, change, word):
    with pytest.raises(SystemExit) as exit_:
        run.train_one(SMOKE | change, tmp_path, 0)
    assert exit_.value.code == run.STOPPED
    assert word in json.loads((tmp_path / "s0" / "stop.json").read_text())["reason"]
