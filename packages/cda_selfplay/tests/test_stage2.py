"""The Stage 2 runner: a tiny plan trains, checkpoints, resumes and is judged."""

from __future__ import annotations

import json
import os

import pytest

jax = pytest.importorskip("jax")

from cda_selfplay import stage2  # noqa: E402

TINY = {
    "seeds": [0],
    "seeds_required": 1,
    "curriculum": {
        "phases": [
            {
                "name": "a",
                "overrides": {"episode_len": 16, "taker_fee_bps": 0.0, "maker_fee_bps": 0.0},
            },
            {"name": "c", "overrides": {"episode_len": 16}},
        ],
        "eval_every": 2,
        "eval_episodes": 2,
        "advance_after": 1,
        "completion_target": 0.0,
        "max_early_phase_iterations": 4,
        "final_phase_iterations": 4,
    },
    "ppo_overrides": {"hidden": 16, "n_envs": 2, "rollout_len": 8, "minibatches": 2, "epochs": 1},
    "final_eval_episodes": 2,
    "criteria": {
        "target_completion": 0.95,
        "cost_falling": True,
        "inventories_bounded": True,
        "trade_floor": 1.0,
        "stylized_facts": True,
        "census_presence": 0.8,
    },
}


def test_the_packaged_curriculum_loads_and_rejects_unknown_keys(tmp_path):
    cur = stage2.load_curriculum()
    assert [p["name"] for p in cur["phases"]] == ["a", "b", "c"]
    bad = tmp_path / "c.json"
    bad.write_text(json.dumps({**cur, "extra": 1}))
    with pytest.raises(KeyError):
        stage2.load_curriculum(str(bad))


def test_a_seed_trains_resumes_and_is_judged(tmp_path):
    out = str(tmp_path)
    rows = []
    res = stage2.train_seed(0, out, TINY, rows.append)
    assert not res["stalled"] and res["phase_reached"] == "c"
    assert set(res["final"]) >= {
        "completion",
        "presence",
        "facts_in_band",
        "trade_floor_median_rate",
    }
    assert os.path.exists(os.path.join(out, "seed_0", "ckpt.npz"))
    # A finished seed is read back, not trained again.
    n = len(rows)
    again_read = stage2.train_seed(0, out, TINY, rows.append)
    assert json.dumps(again_read, sort_keys=True) == json.dumps(res, sort_keys=True)
    assert len(rows) == n
    # With its result gone, the seed resumes from the checkpoint at the end of training.
    os.remove(os.path.join(out, "seed_0", "result.json"))
    again = stage2.train_seed(0, out, TINY, rows.append)
    assert rows[n]["resumed_at_iteration"] == res["iterations"]
    assert again["iterations"] == res["iterations"]
    verdict = stage2.judge([again], TINY)
    assert set(verdict["criteria"]) == set(stage2.CRITERIA)


def test_judge_needs_enough_seeds_per_criterion():
    good = {
        "stalled": False,
        "final": {
            "completion": 1.0,
            "max_abs_position_over_cap": 0.5,
            "trade_floor_median_rate": 5.0,
            "facts_in_band": {"kurtosis": True},
            "presence": {"maker": 1.0, "informed": 0.9, "executor": 0.9},
        },
        "cost_first_last": [10.0, 5.0],
    }
    bad = {"stalled": True}
    plan = {**TINY, "seeds_required": 2}
    assert stage2.judge([good, good, bad], plan)["passed"]
    assert not stage2.judge([good, bad, bad], plan)["passed"]
