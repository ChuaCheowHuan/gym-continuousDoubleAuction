"""The Phase 2 loop: its config reaching gym-CDA, the generation step, the regime step and the
report on known numbers. `CDA_RSI_TRAIN=1` turns on the end-to-end run (about a minute)."""

from __future__ import annotations

import json
import os

import numpy as np
import pytest

from cda_rsi import noise_floor, phase2
from cda_rsi.curriculum import regimes as R
from cda_rsi.curriculum import state as S


def test_settings_refuse_an_unknown_key():
    assert phase2.settings({"generations": 2})["generations"] == 2
    with pytest.raises(KeyError):
        phase2.settings({"generation": 2})


def test_the_training_config_is_accepted_by_gym_cda(tmp_path):
    from cda_rsi import noise_floor
    from gym_continuousDoubleAuction.train.config import TrainConfig

    state_file = tmp_path / "state.json"
    S.write(S.initial("fixed"), str(state_file))
    path = noise_floor.write_config(
        phase2.train_overrides(str(state_file), 2), str(tmp_path / "c.json")
    )
    cfg = TrainConfig.from_json(path)
    assert cfg.extensions_enabled == ["rsi_curriculum"]
    assert cfg.env_config["exogenous"]["enabled"] is True
    assert cfg.env_config["terminal_valuation"] == "settlement"


def test_generations_after_the_first_restore():
    tier = {"agents": 4, "max_step": 512, "iters": 30}
    cfg = phase2.settings({"iters_per_gen": 5})
    first = phase2.generation_command(0, "d", tier, cfg, "c.json", 0)
    later = phase2.generation_command(0, "d", tier, cfg, "c.json", 3)
    assert first[first.index("--iters") + 1] == "5"
    assert "--restore" not in first
    assert later[-2:] == ["--restore", "--iters-is-delta"]


def test_weights_keep_base_and_rank_the_rest():
    kept = [R.make({"fundamental.jump_prob": 0.04}), R.make({"fundamental.jump_prob": 0.02})]
    out = phase2.assign_weights(kept, 0.25)
    assert [r["name"] for r in out] == [R.BASE_NAME] + [r["name"] for r in kept]
    w = [r["weight"] for r in out]
    assert w[0] == 0.25 and sum(w) == pytest.approx(1.0) and w[1] == pytest.approx(2 * w[2])
    assert phase2.assign_weights([], 0.25) == [dict(R.base(), weight=1.0)]


def _fake_measure(table):
    def measure(candidates, agent, cfg, protocol, workers):
        return [
            dict(
                table.get(r["name"], {"agent": 0.0, "oracle": 0.0}),
                regime=r["name"],
                regret=table.get(r["name"], {"oracle": 0.0, "agent": 0.0})["oracle"]
                - table.get(r["name"], {"oracle": 0.0, "agent": 0.0})["agent"],
                invariant_hits=0,
            )
            for r in candidates
        ]

    return measure


def test_regime_step_keeps_only_admissible_markets_by_regret(monkeypatch):
    st = S.initial("curriculum")
    rng = np.random.default_rng(0)
    cfg = phase2.settings({"proposals": 6, "buffer_size": 2})
    # Pre-draw the proposals the step will make, to give them known scores.
    probe_rng = np.random.default_rng(0)
    names = []
    for _ in range(6):
        probe_rng.choice(1, p=[1.0])
        names.append(R.mutate(R.base(), probe_rng, 2, 0.25)["name"])
    table = {
        names[0]: {"agent": -0.01, "oracle": 0.02},  # regret 0.03
        names[1]: {"agent": 0.0, "oracle": 0.01},  # regret 0.01
        names[2]: {"agent": 0.0, "oracle": -0.01},  # impossible
        names[3]: {"agent": 0.02, "oracle": 0.01},  # solved
        names[4]: {"agent": -0.05, "oracle": 0.01},  # regret 0.06
    }
    monkeypatch.setattr(phase2, "measure_regimes", _fake_measure(table))
    rec = phase2.regime_step(st, {"kind": "idle"}, cfg, {}, rng, 1)
    assert rec["proposed"] == names[: len(rec["proposed"])]
    assert rec["kept"] == [names[4], names[0]]
    assert [r["name"] for r in st["regimes"]] == [R.BASE_NAME, names[4], names[0]]
    assert st["regimes"][0]["weight"] == cfg["base_weight"]


def test_psro_step_adds_members_and_solves_the_mix(monkeypatch, tmp_path):
    st = S.initial("psro")

    def fake_payoffs(state, new, protocol, steps, episodes, workers, seed):
        names = state["payoffs"]["names"] + list(new)
        m = np.zeros((len(names), len(names)))
        m[1, :] = 0.01  # gen0:policy_0 beats everyone
        m[:, 1] = -0.01
        m[1, 1] = 0
        return {"names": names, "matrix": m.tolist(), "invariant_hits": 0}

    monkeypatch.setattr(phase2.meta, "extend_payoffs", fake_payoffs)
    rec = phase2.after_generation(
        st, "psro", str(tmp_path), 0, phase2.settings(), {}, 1, np.random.default_rng(0)
    )
    assert [m["name"] for m in st["population"]] == ["gen0:policy_0", "gen0:policy_1"]
    nash = {e["member"]: e["weight"] for e in rec["nash"]}
    assert nash["gen0:policy_0"] == pytest.approx(1.0, abs=1e-6)
    mixed = {e["member"]: e["weight"] for e in st["opponent_mix"]}
    assert mixed["gen0:policy_0"] == pytest.approx(0.9 + 0.1 / 3, abs=1e-6)
    assert st["regimes"] == [dict(R.base(), weight=1.0)]  # psro does not touch the market
    assert "regimes" not in rec


def test_fixed_arm_state_never_changes(tmp_path):
    st = S.initial("fixed")
    before = json.loads(json.dumps(st))
    phase2.after_generation(
        st, "fixed", str(tmp_path), 0, phase2.settings(), {}, 1, np.random.default_rng(0)
    )
    assert {k: st[k] for k in ("population", "opponent_mix", "regimes", "payoffs")} == {
        k: before[k] for k in ("population", "opponent_mix", "regimes", "payoffs")
    }


def _rows():
    rows = []
    rng = np.random.default_rng(1)
    for arm, shift in (("fixed", 0.0), ("psro", 0.001), ("curriculum", 0.05)):
        for seed in range(6):
            for gen in (0, 5):
                for module in ("policy_0", "policy_1"):
                    rows.append(
                        {
                            "arm": arm,
                            "seed": seed,
                            "generation": gen,
                            "module": module,
                            "status": "ok",
                            "score": shift * (gen / 5) + 0.01 * seed + rng.normal(0, 0.001),
                            "cells": [
                                {
                                    "regime": reg,
                                    "return_mean": shift * (gen / 5) * k,
                                    "return_sem": 0.0,
                                    "marked_return_mean": 0.0,
                                }
                                for reg, k in (("exo_settlement", 1.0), ("exo_replay_btc", 2.0))
                            ],
                        }
                    )
    return rows


def test_report_pairs_by_seed_and_marks_itself_provisional():
    rep = phase2.report(_rows())
    assert rep["noise_floor"]["provisional"] is True
    assert rep["noise_floor"]["seeds_per_arm"] == 6
    cur = rep["tests"]["curriculum-fixed"]
    assert cur["diff"]["mean"] == pytest.approx(0.05, abs=0.002)
    assert cur["wins"] == 6
    # The seed effect is shared, so pairing sees the gap Welch's unpaired test can miss.
    assert cur["t"] > 10
    assert rep["curve"]["curriculum"][0]["mean"] < rep["curve"]["curriculum"][5]["mean"]
    assert rep["by_regime"]["exo_replay_btc"]["curriculum"]["mean"] == pytest.approx(0.1)
    assert rep["by_regime"]["exo_settlement"]["fixed"]["mean"] == 0.0
    text = phase2.render(rep)
    assert "exo_replay_btc" in text
    assert "Provisional" in text and "curriculum-fixed" in text


def test_report_corrects_the_detectable_gap_for_the_comparisons():
    from cda_rsi.evaluator import stats

    rep = phase2.report(_rows(), comparisons=2)
    expected = stats.min_detectable(phase2.PLACEHOLDER_SIGMA, 6, comparisons=2)
    assert rep["noise_floor"]["min_detectable"] == pytest.approx(expected)
    assert rep["noise_floor"]["min_detectable"] > stats.min_detectable(phase2.PLACEHOLDER_SIGMA, 6)


def _floor_file(tmp_path, sigma=0.0141, seeds=16):
    path = tmp_path / "noise_floor.json"
    path.write_text(
        json.dumps(
            {
                "runs": 16,
                "sigma_seed": sigma,
                "regimes": ["exo_settlement", "exo_replay_btc"],
                "seeds_needed": [
                    {"delta": 0.01, "delta_in_sigma": 0.71, "comparisons": 1, "seeds": 32},
                    {"delta": sigma, "delta_in_sigma": 1.0, "comparisons": 1, "seeds": seeds},
                    {"delta": sigma, "delta_in_sigma": 1.0, "comparisons": 10, "seeds": 27},
                ],
            }
        )
    )
    return str(path)


def test_report_quotes_the_sigma_of_a_given_noise_floor_report(tmp_path):
    """#32: the detectable gap comes from a measured noise floor, not Phase 0's constant."""
    from cda_rsi.evaluator import stats

    floor = noise_floor.floor_from(_floor_file(tmp_path))
    rep = phase2.report(_rows(), comparisons=2, floor=floor)
    nf = rep["noise_floor"]
    assert nf["sigma"] == 0.0141 and nf["seeds_recommended"] == 16
    assert nf["provisional"] is False and "noise_floor.json" in nf["source"]
    assert nf["min_detectable"] == pytest.approx(stats.min_detectable(0.0141, 6, comparisons=2))
    text = phase2.render(rep)
    assert "Provisional" not in text and "σ = 1.41%" in text


def test_without_a_noise_floor_report_the_placeholder_is_labelled():
    nf = phase2.report(_rows())["noise_floor"]
    assert nf["sigma"] == phase2.PLACEHOLDER_SIGMA and nf["provisional"] is True
    assert "placeholder" in nf["source"]


def test_rejected_scores_are_left_out():
    rows = _rows()
    for r in rows:
        if r["arm"] == "psro" and r["seed"] == 0:
            r["status"] = "rejected"
    assert 0 not in phase2.run_scores(rows)["psro"]


@pytest.mark.slow
@pytest.mark.skipif(not os.environ.get("CDA_RSI_TRAIN"), reason="set CDA_RSI_TRAIN=1 to train")
def test_two_generations_end_to_end(tmp_path):
    out = str(tmp_path)
    cfg = phase2.settings(
        {
            "generations": 2,
            "iters_per_gen": 1,
            "meta_steps": 32,
            "meta_episodes": 2,
            "learn_steps": 32,
            "learn_episodes": 1,
            "proposals": 2,
        }
    )
    phase2.run(["curriculum"], [0], out, "screen", cfg, parallel=1, workers=1)
    st = S.read(os.path.join(out, "curriculum", "seed0", phase2.STATE_FILE))
    assert st["generation"] == 2
    assert len(st["population"]) == 4
    assert st["payoffs"]["invariant_hits"] == 0
    assert len(st["history"]) == 2
    assert os.path.isdir(os.path.join(out, "curriculum", "seed0", "population", "gen1"))


def test_a_resumed_run_does_not_train_a_generation_twice(tmp_path, monkeypatch):
    run_dir = tmp_path / "fixed" / "seed0"
    (run_dir / "population" / "gen0").mkdir(parents=True)
    st = S.initial("fixed")
    st["trained_gen"], st["trained_s"] = 0, 12.0
    S.write(st, str(run_dir / phase2.STATE_FILE))

    def no_training(*a, **k):
        raise AssertionError("trained again")

    seen = []

    def fake_after(state, arm, snapshot, gen, cfg, protocol, workers, rng):
        seen.append((gen, snapshot, rng.integers(10**9)))
        return {"overhead_s": 0.0}

    monkeypatch.setattr(phase2.subprocess, "run", no_training)
    monkeypatch.setattr(phase2, "after_generation", fake_after)
    monkeypatch.setattr(phase2, "_protocol", lambda: {})
    final = phase2.run_one(
        "fixed", 0, str(tmp_path), "screen", phase2.settings({"generations": 1}), 1
    )
    assert final["generation"] == 1 and final["history"][0]["train_s"] == 12.0
    assert seen[0][:2] == (0, str(run_dir / "population" / "gen0"))
    # The generation's generator does not depend on how the run got there.
    rng = np.random.default_rng([phase2.DEFAULTS["base_seed"], 0, phase2.zlib_key("fixed"), 0])
    assert seen[0][2] == rng.integers(10**9)
