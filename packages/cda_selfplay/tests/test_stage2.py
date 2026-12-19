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


def test_response_changes_only_the_requested_observation():
    import numpy as np

    from cda_selfplay import market as mk
    from cda_selfplay import response

    cfg = stage2.phase_config(TINY["curriculum"]["phases"][0], target_prob=1.0)
    s = mk.reset(cfg, jax.random.PRNGKey(7))
    obs = mk.observe(cfg, s)
    old = stage2.phase_config(TINY["curriculum"]["phases"][0], target_prob=1.0, urgency_window=0)
    np.testing.assert_allclose(response.with_urgency(cfg, mk.observe(old, s)), obs)
    for field, value, state in [
        ("target", -20, s._replace(target=s.target.at[:].set(-20))),
        ("remaining", 5, s._replace(deadline=s.deadline.at[:].set(5))),
        ("risk", 0.25, s._replace(risk=s.risk.at[:].set(cfg.risk_max / 4))),
    ]:
        changed = response.change(cfg, obs, field, value)
        np.testing.assert_allclose(changed, mk.observe(cfg, state))


def test_backstop_only_fills_residual_and_preserves_order_cap():
    import jax.numpy as jnp

    from cda_selfplay import diagnostic

    pos = jnp.array([5, -5, 5])
    cash = jnp.zeros(3)
    for i, request, fill, enabled, expected in [
        (0, 20, 5, True, 15),
        (1, -20, -5, True, -15),
        (2, 20, 5, False, 0),
        (2, 5, 5, True, 0),
    ]:
        new_cash, new_pos = diagnostic.backstop(cash, pos, i, request, fill, enabled, 1000)
        assert int(new_pos[i] - pos[i]) == expected
        assert float(new_cash[i]) == -1000 * expected


def test_earlier_urgency_preserves_deadline_and_market_settings():
    import dataclasses

    from cda_selfplay import diagnostic

    cfg = stage2.phase_config(TINY["curriculum"]["phases"][0], urgency_window=4)
    early = diagnostic.earlier_config(cfg, 8)
    assert early.urgency_window == 8
    assert dataclasses.replace(early, urgency_window=4) == cfg
    for window in (0, 4):
        with pytest.raises(ValueError):
            diagnostic.earlier_config(cfg, window)
    with pytest.raises(ValueError):
        diagnostic.earlier_config(dataclasses.replace(cfg, urgency_window=0), 8)


def test_diagnostic_control_matches_market_and_intervention_is_deadline_scoped():
    import jax.numpy as jnp
    import numpy as np

    from cda_selfplay import diagnostic, ppo

    cfg = stage2.phase_config(
        TINY["curriculum"]["phases"][0],
        target_prob=1.0,
        deadline_min_frac=1.0,
        random_order_prob_max=0.0,
    )

    def flat(params, states, key, greedy):
        actions = jnp.zeros((2, cfg.learning_seats, 3), jnp.int32)
        return (actions.at[:, :, 0].set(cfg.target_bins // 2), None, None, None)

    key = jax.random.PRNGKey(3)
    replay = diagnostic.make_replay(cfg, flat, 2, 1)
    control, _ = replay(None, key, False, False, False)
    expected = ppo.evaluate(cfg, flat, None, key, 2, greedy=True)
    for x, y in zip(jax.tree.leaves(control), jax.tree.leaves(expected)):
        np.testing.assert_allclose(x, y, rtol=1e-5)
    forced, trace = replay(None, key, True, True, False)
    np.testing.assert_array_equal(trace[:-1], 0)
    cap = cfg.max_market_order
    np.testing.assert_array_equal(forced.rec.deadline_pos, np.clip(forced.target, -cap, cap))
    decisions = diagnostic.make_replay(cfg, flat, 2, 1, detailed=True)
    _, detailed = decisions(None, key, True, True, False)
    np.testing.assert_array_equal(detailed[..., :3], trace)
    np.testing.assert_array_equal(detailed[-1, ..., 3], 0)
    np.testing.assert_array_equal(detailed[-1, ..., 4], forced.target)
    np.testing.assert_array_equal(detailed[-1, ..., 5], forced.rec.deadline_pos)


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
