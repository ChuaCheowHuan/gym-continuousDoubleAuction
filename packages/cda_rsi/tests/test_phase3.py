"""Phase 3's pieces on known answers: the menu reaching gym-CDA, the budget, tuning, PBT's
exploit and explore, the ES update, the learned rule's features, the mixed-method matrix and the
report. No training here; `CDA_RSI_TRAIN=1` adds one real budgeted run per V-trace algorithm and
a learned-rule run (a few minutes)."""

from __future__ import annotations

import json
import os

import numpy as np
import pytest
import torch

from cda_rsi import noise_floor, phase3, supervise
from cda_rsi.learner import budget as B
from cda_rsi.learner import common, learned_rule, league, menu, meta, pbt, tune

# --------------------------------------------------------------------------- menu


@pytest.mark.parametrize("arm", [a for a in menu.ARMS if menu.available(a)])
def test_every_available_arm_is_a_config_gym_cda_accepts(arm, tmp_path):
    from gym_continuousDoubleAuction.train.config import TrainConfig

    rng = np.random.default_rng(0)
    for params in ({}, menu.sample(arm, rng)):
        path = noise_floor.write_config(menu.materialize(arm, params), str(tmp_path / "c.json"))
        cfg = TrainConfig.from_json(path)
        assert cfg.algorithm == menu.algorithm_of(arm)
        assert cfg.env_config["terminal_valuation"] == "settlement"
        for path_, value in params.items():
            node = {
                "lr": cfg.lr,
                "entropy_coeff": cfg.entropy_coeff,
                "num_epochs": cfg.num_epochs,
            }.get(path_)
            if node is None:
                group, *rest = path_.split(".")
                node = getattr(cfg, group)
                for k in rest:
                    node = node[k]
            assert node == value, path_


def test_the_off_policy_arm_reuses_more_data_than_appo():
    from ray.rllib.algorithms.appo import APPOConfig

    s = menu.materialize("appo_replay")["algorithm_settings"]["appo"]
    default = APPOConfig()
    assert s["circular_buffer_num_batches"] > default.circular_buffer_num_batches
    assert s["circular_buffer_iterations_per_batch"] > default.circular_buffer_iterations_per_batch


def test_the_sac_arm_keeps_gym_cdas_replay_buffer_under_its_settings():
    if not menu.available("sac"):
        pytest.skip("gym-CDA without SAC")
    from gym_continuousDoubleAuction.config_loader import group

    shipped = group("train_config.json", "algorithm")["algorithm_settings"]["sac"]
    block = menu.materialize("sac", {"algorithm_settings.sac.tau": 0.01})["algorithm_settings"][
        "sac"
    ]
    assert block["tau"] == 0.01
    assert block["replay_buffer_config"] == shipped["replay_buffer_config"]


def test_an_arm_whose_algorithm_gym_cda_lacks_is_unavailable(monkeypatch):
    monkeypatch.setattr(menu, "_gym_cda_algorithms", lambda: ("ppo",))
    assert menu.available("ppo") and not menu.available("appo")
    with pytest.raises(RuntimeError, match="gym-CDA with appo"):
        menu.check(["appo"])


def test_a_parameter_outside_the_space_is_refused():
    with pytest.raises(KeyError, match="not in its search space"):
        menu.materialize("ppo", {"clip_param": 0.1})


def test_unknown_or_missing_arms_are_refused(monkeypatch):
    with pytest.raises(KeyError):
        menu.check(["dqn"])
    monkeypatch.setitem(menu.ARMS["ppo"], "requires", "no_such_package_xyz")
    with pytest.raises(RuntimeError, match="no_such_package_xyz"):
        menu.check(["ppo"])


def test_merge_joins_extensions_and_merges_settings():
    a = {"extensions_enabled": ["x"], "extension_settings": {"x": {"k": 1}}, "lr": 1}
    b = {"extensions_enabled": ["y", "x"], "extension_settings": {"y": {"j": 2}}, "lr": 2}
    out = menu.merge(a, b)
    assert out["extensions_enabled"] == ["x", "y"]
    assert out["extension_settings"] == {"x": {"k": 1}, "y": {"j": 2}}
    assert out["lr"] == 2 and a["lr"] == 1


def test_sampling_repeats_and_stays_in_range():
    for arm in menu.ARMS:
        a = menu.sample(arm, np.random.default_rng(5))
        b = menu.sample(arm, np.random.default_rng(5))
        assert a == b
        for path, dim in menu.ARMS[arm]["space"].items():
            if "choice" in dim:
                assert a[path] in dim["choice"]
            else:
                lo, hi = dim.get("log") or dim.get("uniform")
                assert lo <= a[path] <= hi


def test_perturb_moves_every_value_within_range():
    rng = np.random.default_rng(1)
    p = menu.sample("appo_replay", rng)
    q = menu.perturb("appo_replay", p, rng)
    assert set(q) == set(p)
    assert q["lr"] in (
        pytest.approx(min(p["lr"] * 1.2, 1e-3)),
        pytest.approx(max(p["lr"] / 1.2, 1e-5)),
    )
    choices = menu.ARMS["appo_replay"]["space"][
        "algorithm_settings.appo.circular_buffer_num_batches"
    ]["choice"]
    key = "algorithm_settings.appo.circular_buffer_num_batches"
    assert abs(choices.index(q[key]) - choices.index(p[key])) <= 1


# --------------------------------------------------------------------------- learned rule


def test_ppo_weights_give_ppos_objective():
    r = torch.tensor([0.5, 0.9, 1.0, 1.1, 1.6])
    a = torch.tensor([1.0, -2.0, 0.5, 3.0, -1.0])
    phi = learned_rule.features(r, a, 0.2)
    w = torch.tensor(learned_rule.PPO_WEIGHTS)
    ppo = torch.minimum(r * a, torch.clamp(r, 0.8, 1.2) * a)
    assert torch.allclose((phi * w).sum(-1), ppo)
    assert phi.shape == (5, len(learned_rule.FEATURES))
    assert torch.allclose(phi[:, 3], torch.log(r) * a)
    assert torch.all(phi[:, 4] <= 0) and torch.all(phi[:, 5] <= 0)


def test_the_learned_rule_is_validated():
    class Cfg:
        algorithm = "ppo"

    learned_rule.validate(dict(learned_rule.DEFAULTS), Cfg())
    with pytest.raises(ValueError, match="list of 6"):
        learned_rule.validate({"weights": [1.0], "modules": None}, Cfg())
    with pytest.raises(ValueError, match="finite"):
        learned_rule.validate({"weights": [float("nan")] * 6, "modules": None}, Cfg())
    Cfg.algorithm = "appo"
    with pytest.raises(ValueError, match="PPO only"):
        learned_rule.validate(dict(learned_rule.DEFAULTS), Cfg())


def test_gym_cda_finds_both_extensions_and_their_algorithms():
    from gym_continuousDoubleAuction.train import extensions

    extensions.available.cache_clear()
    assert {"rsi_learned_rule", "rsi_curriculum"} <= set(extensions.available())
    if "algorithms" in extensions.Extension.__dataclass_fields__:
        assert extensions.load("rsi_learned_rule").algorithms == ("ppo",)
        assert set(extensions.load("rsi_curriculum").algorithms) == {"ppo", "appo", "impala"}


def test_the_learned_rule_cannot_train_under_appo(tmp_path):
    from gym_continuousDoubleAuction.train.config import TrainConfig

    over = menu.merge(menu.materialize("learned_rule"), {"algorithm": "appo"})
    path = noise_floor.write_config(over, str(tmp_path / "c.json"))
    with pytest.raises(ValueError):
        TrainConfig.from_json(path)


# --------------------------------------------------------------------------- budget


def _progress(path, rows, trained=None):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "a") as fh:
        for it, steps, secs in rows:
            row = {
                "training_iteration": it,
                "num_env_steps_sampled_lifetime": steps,
                "time_this_iter_s": secs,
            }
            if trained is not None:
                row["learners"] = {
                    "__all_modules__": {"num_module_steps_trained_lifetime": trained(it)}
                }
            fh.write(json.dumps(row) + "\n")


def test_progress_rows_accumulate_wall_and_survive_a_cut_line(tmp_path):
    path = tmp_path / "seed0" / "progress.jsonl"
    _progress(str(path), [(1, 100, 2.0), (2, 250, 3.0)])
    with open(path, "a") as fh:
        fh.write('{"training_iteration": 3, "num_env')  # cut by an interruption
    _progress(str(path), [(2, 250, 3.0), (3, 400, 1.5)])  # a restore re-logging iteration 2
    rows = B.progress_rows(str(tmp_path), "seed0")
    assert [r["iteration"] for r in rows] == [1, 2, 3]
    assert [r["wall_s"] for r in rows] == [2.0, 5.0, 6.5]


def test_progress_rows_count_the_steps_the_learner_trained(tmp_path):
    # APPO's learner runs behind its sampler: its first iterations can train nothing.
    _progress(str(tmp_path / "seed0" / "progress.jsonl"), [(1, 1500, 2.0), (2, 3050, 2.0)])
    assert [r["trained_steps"] for r in B.progress_rows(str(tmp_path), "seed0")] == [0, 0]
    _progress(
        str(tmp_path / "seed1" / "progress.jsonl"),
        [(1, 2048, 2.0), (2, 4096, 2.0)],
        trained=lambda it: 8320.0 * it,
    )
    assert [r["trained_steps"] for r in B.progress_rows(str(tmp_path), "seed1")] == [8320, 16640]


def test_select_takes_the_last_checkpoint_within_the_budget():
    rows = [
        {"iteration": 1, "env_steps": 100, "wall_s": 2.0},
        {"iteration": 2, "env_steps": 250, "wall_s": 5.0},
        {"iteration": 3, "env_steps": 400, "wall_s": 6.5},
    ]
    assert B.select(rows, env_steps=300)["iteration"] == 2
    assert B.select(rows, env_steps=400)["iteration"] == 3
    assert B.select(rows, wall_s=6.0)["iteration"] == 2
    assert B.select(rows, env_steps=50) is None
    with pytest.raises(ValueError):
        B.select(rows, env_steps=1, wall_s=1)


def test_a_budget_needs_both_steps_and_wall_clock():
    b = B.Budget(env_steps=300, wall_s=10.0)
    assert not b.reached(400, 5.0) and not b.reached(200, 20.0) and b.reached(300, 10.0)
    assert B.Budget(env_steps=300).reached(300, 0.0)


def test_train_to_budget_trains_in_chunks_then_restores_and_stops(tmp_path, monkeypatch):
    calls = []

    def fake_run(cmd, log_path, **kw):
        calls.append(cmd)
        it = len(calls)
        _progress(str(tmp_path / "seed3" / "progress.jsonl"), [(it, 100 * it, 1.0)])
        os.makedirs(tmp_path / "chkpt" / f"iter_{it:05d}", exist_ok=True)
        return supervise.Outcome("ok", 0, 1.0)

    monkeypatch.setattr(B.supervise, "run", fake_run)
    tier = {"agents": 4, "max_step": 64, "iters": 1}
    rows = B.train_to_budget(
        str(tmp_path), 3, "c.json", B.Budget(250), tier, 2, 1, str(tmp_path / "log")
    )
    assert len(calls) == 3 and rows[-1]["env_steps"] == 300
    assert "--restore" not in calls[0] and calls[1][-2:] == ["--restore", "--iters-is-delta"]
    assert B.train_to_budget(
        str(tmp_path), 3, "c.json", B.Budget(250), tier, 2, 1, str(tmp_path / "log")
    )
    assert len(calls) == 3  # already past the budget: nothing trained


# --------------------------------------------------------------------------- tuning


def test_every_arm_gets_the_same_trials_and_trial_zero_is_its_defaults():
    a = tune.trials_for("ppo", 4, 7)
    assert len(a) == len(tune.trials_for("appo", 4, 7)) == 4
    assert a[0] == {} and a == tune.trials_for("ppo", 4, 7)
    assert a[1] != tune.trials_for("ppo", 4, 8)[1]


def test_best_skips_unscored_trials(tmp_path):
    res = {
        "trials": {
            "ppo/trial0": {"arm": "ppo", "trial": 0, "params": {}, "fitness": 0.01},
            "ppo/trial1": {"arm": "ppo", "trial": 1, "params": {"lr": 1e-4}, "fitness": 0.02},
            "ppo/trial2": {"arm": "ppo", "trial": 2, "params": {"lr": 1e-3}, "fitness": None},
        }
    }
    assert tune.best(res, "ppo")["trial"] == 1
    common.write_json(res, str(tmp_path / tune.RESULTS))
    assert tune.best_params(str(tmp_path), ["ppo", "appo"]) == {"ppo": {"lr": 1e-4}, "appo": {}}


def test_an_untrained_trial_is_not_a_test_of_its_settings():
    res = {
        "trials": {
            "appo/trial0": {
                "arm": "appo",
                "trial": 0,
                "params": {},
                "fitness": 0.01,
                "trained_steps": 0,
            },
            "appo/trial1": {
                "arm": "appo",
                "trial": 1,
                "params": {"lr": 1e-4},
                "fitness": 0.001,
                "trained_steps": 512,
            },
        }
    }
    assert tune.best(res, "appo")["trial"] == 1
    res["trials"]["appo/trial1"]["trained_steps"] = 0
    assert tune.best(res, "appo") is None


# --------------------------------------------------------------------------- PBT


def _ckpt(path, trainable=2):
    os.makedirs(path, exist_ok=True)
    with open(os.path.join(path, "league_state.json"), "w") as fh:
        json.dump({"num_trainable": trainable}, fh)
    return str(path)


def test_the_initial_population_covers_every_arm():
    state = pbt.initial(["ppo", "appo", "impala"], pbt.settings({"population": 5}))
    assert [L["arm"] for L in state["lineages"]] == ["ppo", "appo", "impala", "ppo", "appo"]
    assert [L["params"] for L in state["lineages"][:3]] == [{}, {}, {}]


def test_exploit_copies_a_better_lineages_method_weights_and_perturbed_settings(tmp_path):
    cfg = pbt.settings({"population": 4, "truncation": 0.25, "resample": 0.0})
    state = pbt.initial(["ppo", "appo"], cfg)
    L = state["lineages"]
    fitness = {0: 0.01, 1: 0.05, 2: None, 3: 0.02}  # lineage 2 broke an invariant
    ckpts = {i: _ckpt(tmp_path / f"c{i}") for i in range(4)}
    events = pbt.exploit_explore(L, fitness, ckpts, 0, cfg)
    assert len(events) == 1 and events[0]["child"] == 2 and events[0]["parent"] == 1
    child = L[2]
    assert child["arm"] == "appo" and child["run"] == 1 and child["run_start_gen"] == 1
    assert set(child["init_from"]) == {"policy_0", "policy_1"}
    assert child["init_from"]["policy_0"].endswith(
        os.path.join("c1", "learner_group", "learner", "rl_module", "policy_0")
    )
    assert set(child["params"]) == set(menu.ARMS["appo"]["space"])


def test_arm_shares_follow_the_history():
    state = {
        "lineages": [
            {"history": [{"arm": "ppo"}, {"arm": "appo"}]},
            {"history": [{"arm": "appo"}, {"arm": "appo"}]},
        ]
    }
    assert pbt.arm_shares(state) == [{"appo": 0.5, "ppo": 0.5}, {"appo": 1.0}]


def test_pbt_settings_refuse_an_unknown_key():
    with pytest.raises(KeyError):
        pbt.settings({"pop": 3})


# --------------------------------------------------------------------------- ES


def test_candidates_are_antithetic_pairs():
    eps = np.array([[1.0, 0.0], [0.0, 2.0]])
    c = meta.candidates([0.5, 0.5], eps, 0.1)
    assert np.allclose(c, [[0.6, 0.5], [0.4, 0.5], [0.5, 0.7], [0.5, 0.3]])


def test_ranks_are_centred_and_unfit_ranks_lowest():
    r = meta.centred_ranks([0.3, None, 0.1, 0.2])
    assert np.allclose(r, [0.5, -0.5, -1 / 6, 1 / 6])


def test_the_update_moves_towards_the_better_side():
    eps = np.array([[1.0, 0.0, 0.0, 0.0, 0.0, 0.0]])
    cfg = meta.settings({"pairs": 1, "lr": 0.1, "sigma": 0.1})
    theta = meta.update(list(learned_rule.PPO_WEIGHTS), eps, [0.2, 0.1], cfg)
    assert theta[0] > 0 and theta[1:] == learned_rule.PPO_WEIGHTS[1:]
    back = meta.update(list(learned_rule.PPO_WEIGHTS), eps, [0.1, 0.2], cfg)
    assert back[0] == -theta[0]


def test_generation_zero_starts_at_ppo():
    assert meta.initial(meta.settings())["theta"] == learned_rule.PPO_WEIGHTS


def test_theta_files_are_checked(tmp_path):
    p = tmp_path / "theta.json"
    common.write_json({"weights": [1, 2]}, str(p))
    with pytest.raises(ValueError):
        meta.load_theta(str(p))
    common.write_json({"weights": [0, 0, 1, 0, 0, 0.5]}, str(p))
    extra = phase3._extra(str(p))
    assert extra["learned_rule"]["extension_settings"]["rsi_learned_rule"]["weights"][-1] == 0.5


# --------------------------------------------------------------------------- mixed league


def test_the_method_matrix_averages_members_and_skips_self_play():
    pop = [
        {"name": "a1", "arm": "ppo"},
        {"name": "a2", "arm": "ppo"},
        {"name": "b1", "arm": "appo"},
    ]
    payoffs = {
        "names": ["league", "a1", "a2", "b1"],
        "matrix": [
            [0, 0, 0, 0],
            [0, 9, 0.01, 0.03],
            [0, 0.02, 9, 0.05],
            [0, -0.03, -0.05, 9],
        ],
    }
    m = league.method_matrix(payoffs, pop)
    assert m["arms"] == ["appo", "ppo"]
    assert np.allclose(m["matrix"], [[0.0, -0.04], [0.04, 0.015]])
    assert m["nash"]["ppo"] == pytest.approx(1.0)


def test_members_carry_their_method(tmp_path):
    ck = {"appo": {0: _ckpt(tmp_path / "a")}, "ppo": {1: _ckpt(tmp_path / "p", 1)}}
    ms = league.members(ck)
    assert [m["name"] for m in ms] == [
        "appo/seed0:policy_0",
        "appo/seed0:policy_1",
        "ppo/seed1:policy_0",
    ]
    assert ms[0]["algorithm"] == "appo" and ms[2]["algorithm"] == "ppo"


def test_checkpoints_come_from_the_scored_runs():
    rows = [
        {"arm": "ppo", "seed": 0, "budget": "env_steps", "checkpoint": "p0"},
        {"arm": "ppo", "seed": 0, "budget": "wall_s", "checkpoint": "p0w"},
    ]
    assert league.checkpoints_from(rows) == {"ppo": {0: "p0"}}
    assert league.checkpoints_from(rows, "wall_s") == {"ppo": {0: "p0w"}}


# --------------------------------------------------------------------------- report


def _row(arm, seed, score, kind="env_steps", status="ok", module="policy_0"):
    return {
        "arm": arm,
        "seed": seed,
        "budget": kind,
        "module": module,
        "score": score,
        "status": status,
        "env_steps": 2048.0,
        "wall_s": 10.0,
        "checkpoint": f"{arm}{seed}",
    }


def test_a_rejected_module_drops_its_run():
    rows = [
        _row("ppo", 0, 0.01),
        _row("ppo", 0, 0.03, module="policy_1"),
        _row("ppo", 1, 0.5, status="rejected"),
    ]
    assert phase3.by_seed(rows, "env_steps") == {"ppo": {0: pytest.approx(0.02)}}


def test_the_report_compares_each_arm_with_ppo_at_each_budget(tmp_path):
    rows = []
    for s in range(4):
        rows += [_row("ppo", s, 0.01 * s), _row("appo", s, 0.01 * s + 0.02)]
        rows += [_row("ppo", s, 0.01 * s, "wall_s"), _row("appo", s, 0.01 * s - 0.01, "wall_s")]
    common.write_json(rows, str(tmp_path / phase3.SCORES))
    rep = phase3.report(str(tmp_path))
    steps = rep["budgets"]["env_steps"]["tests"]["appo-ppo"]
    wall = rep["budgets"]["wall_s"]["tests"]["appo-ppo"]
    assert steps["diff"]["mean"] == pytest.approx(0.02) and steps["wins"] == 4
    assert wall["diff"]["mean"] == pytest.approx(-0.01) and wall["wins"] == 0
    assert rep["noise_floor"]["provisional"] is True
    assert "At equal env steps" in (tmp_path / phase3.REPORT_MD).read_text()
    assert rep["budgets"]["env_steps"]["untrained"] == []

    rows[0]["trained_steps"] = 0
    common.write_json(rows, str(tmp_path / phase3.SCORES))
    rep = phase3.report(str(tmp_path))
    assert rep["budgets"]["env_steps"]["untrained"] == [f"{rows[0]['arm']}/seed{rows[0]['seed']}"]
    assert "Untrained at this budget" in (tmp_path / phase3.REPORT_MD).read_text()


def test_the_report_takes_its_sigma_from_a_noise_floor_report(tmp_path):
    rows = []
    for s in range(4):
        rows += [_row("ppo", s, 0.01 * s), _row("appo", s, 0.01 * s + 0.02)]
    common.write_json(rows, str(tmp_path / phase3.SCORES))
    nf_path = tmp_path / "noise_floor.json"
    nf_path.write_text(
        json.dumps(
            {
                "sigma_seed": 0.0141,
                "seeds_needed": [{"delta_in_sigma": 1.0, "comparisons": 1, "seeds": 16}],
            }
        )
    )
    rep = phase3.report(str(tmp_path), floor=noise_floor.floor_from(str(nf_path)))
    assert rep["noise_floor"]["sigma"] == 0.0141 and rep["noise_floor"]["provisional"] is False
    text = (tmp_path / phase3.REPORT_MD).read_text()
    assert "sigma 1.4%" in text and "provisional" not in text


def test_the_menu_command_lists_every_arm(capsys):
    assert phase3.main(["menu"]) == 0
    out = capsys.readouterr().out
    assert all(a in out for a in menu.ARMS)


# --------------------------------------------------------------------------- end to end

TRAIN = os.environ.get("CDA_RSI_TRAIN") == "1"


@pytest.mark.skipif(not TRAIN, reason="set CDA_RSI_TRAIN=1 to train")
@pytest.mark.parametrize("arm", ["appo", "impala", "learned_rule"])
def test_a_budgeted_run_trains_and_checkpoints_every_iteration(arm, tmp_path):
    extra = {}
    if arm == "learned_rule":
        extra = {
            "extension_settings": {learned_rule.NAME: {"weights": [0.1, 0, 0.9, 0.1, 0.05, 0]}}
        }
    over = menu.merge(menu.materialize(arm, None, extra), B.CHECKPOINT_EVERY_ITERATION)
    config = noise_floor.write_config(over, str(tmp_path / "c.json"))
    tier = {"agents": 4, "max_step": 64, "iters": 1}
    rows = B.train_to_budget(
        str(tmp_path / "t"), 0, config, B.Budget(300), tier, 2, 2, str(tmp_path / "log")
    )
    assert rows[-1]["env_steps"] >= 300
    for r in rows:
        assert os.path.isdir(B.checkpoint_path(str(tmp_path / "t"), r["iteration"]))


def test_pbt_ranks_a_generation_that_trained_on_nothing_as_unfit():
    # APPO's learner lags its sampler: a short generation can be scored on initial weights.
    trained = {"generation": 0, "fitness": 0.5, "trained_steps": 128}
    untrained = {"generation": 0, "fitness": 0.9, "trained_steps": 0}
    older = {"generation": 0, "fitness": 0.2}  # a state written before trained steps
    assert pbt.generation_fitness(trained) == 0.5
    assert pbt.generation_fitness(untrained) is None
    assert pbt.generation_fitness(older) == 0.2


def test_the_default_arms_are_the_p7_cut_filtered_to_what_is_installed(monkeypatch):
    assert phase3.DEFAULT_ARMS == ("ppo", "ppo_cbp", "ppo_discorl", "sac")
    for retired in ("appo", "appo_replay", "appo_cbp", "impala", "disco103", "learned_rule"):
        assert retired in menu.ARMS and retired not in phase3.DEFAULT_ARMS
    monkeypatch.setattr(menu, "available", lambda a: a in ("ppo", "sac"))
    assert phase3.default_arms() == ["ppo", "sac"]
