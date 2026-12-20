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


def test_g_only_teaches_active_targets_in_last_twenty_steps():
    from types import SimpleNamespace

    import jax.numpy as jnp
    import numpy as np

    from cda_selfplay import config, ppo

    cfg = stage2.phase_config(TINY["curriculum"]["phases"][0])
    assert config.load_ppo().target_aux_coef == 0.01
    with pytest.raises(ValueError):
        config.load_ppo(target_aux_coef=-1)
    s = SimpleNamespace(
        t=jnp.array([5]),
        deadline=jnp.array([[25, 6, 26, 5, 10, 10]]),
        has_target=jnp.array([[True, True, True, True, False, True]]),
    )
    live = ppo.live_targets(cfg, s)[0]
    np.testing.assert_array_equal(live, [True, True, False, False, False, True])
    mask = live & jnp.array([True] * 5 + [False])
    labels = jnp.array([0, 2, 1, 1, 1, 1])
    scores = jnp.zeros((6, 3))
    loss, grad = jax.value_and_grad(ppo.target_loss)(scores, labels, mask)
    assert float(loss) == pytest.approx(np.log(3))
    assert grad[0, 0] < 0 and grad[1, 2] < 0
    np.testing.assert_array_equal(grad[2:], 0)
    assert float(ppo.target_loss(scores, labels, mask & False)) == 0


def test_g_does_not_override_greedy_actions():
    import numpy as np

    from cda_selfplay import config, ppo

    cfg = stage2.phase_config(TINY["curriculum"]["phases"][0], target_prob=1.0)
    key = jax.random.PRNGKey(8)

    def evaluate(coef):
        init, _, act = ppo.make(cfg, config.load_ppo(n_envs=2, target_aux_coef=coef))
        r = init(key)
        return act(r.params, r.states, key, True)[0]

    np.testing.assert_array_equal(evaluate(0.0), evaluate(0.01))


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


@pytest.mark.parametrize("remaining", [21, 20, 1, 0])
def test_gap_quotes_only_limit_live_targets(remaining):
    import jax.numpy as jnp
    import numpy as np

    from cda_selfplay import diagnostic, market as mk

    cfg = stage2.phase_config(TINY["curriculum"]["phases"][0], random_order_prob_max=0.0)
    s = mk.reset(cfg, jax.random.PRNGKey(8))
    s = s._replace(
        t=jnp.int32(1),
        deadline=jnp.full_like(s.deadline, remaining + 1),
        has_target=jnp.arange(8) != 7,
        target=jnp.array([30, 30, 30, -30, -30, -30, 20, 30]),
    )
    rule = diagnostic.gap_quote_rule(s, 20)
    pos = jnp.array([28, 30, 33, -28, -30, -33, 0, 28])
    bid = rule(jnp.arange(8), pos, 5, 1)
    ask = rule(jnp.arange(8), pos, 5, -1)
    if 1 <= remaining <= 20:
        np.testing.assert_array_equal(bid, [2, 0, 0, 0, 0, 3, 5, 5])
        np.testing.assert_array_equal(ask, [0, 0, 3, 2, 0, 0, 0, 5])
    else:
        np.testing.assert_array_equal(bid, 5)
        np.testing.assert_array_equal(ask, 5)
    assert int(rule(0, 28, 0, 1)) == 0


@pytest.mark.parametrize("buy", [True, False])
def test_passive_trace_uses_fill_notional_and_preserves_market(buy):
    import jax.numpy as jnp
    import numpy as np

    from cda_selfplay import book, market as mk

    cfg = stage2.phase_config(TINY["curriculum"]["phases"][0], maker_fee_bps=40.0)
    s = mk.reset(cfg, jax.random.PRNGKey(9))
    side = book.BID if buy else book.ASK
    px = 1005 if buy else 995
    resting = book.submit(s.book, book.ASK if buy else book.BID, book.LIMIT, px, 3, 1)[0]

    def take(rec):
        carry = (resting, s.cash, s.pos, s.fees_paid, s.last, s.tape, s.trades, rec)
        return mk._apply(s.ep, carry, side, book.MARKET, 0, 8, 0, 1000)

    plain = take(s.rec)
    traced = take(s.rec._replace(passive=jnp.zeros((cfg.n_seats, 3))))
    sign = 1 if buy else -1
    np.testing.assert_allclose(
        traced[-1].passive[1], [-sign * 3, sign * 3 * px, 3 * px * 0.004], rtol=1e-6
    )
    np.testing.assert_array_equal(traced[-1].passive[0], 0)
    restored = traced[:-1] + (traced[-1]._replace(passive=None),)
    for a, b in zip(jax.tree.leaves(plain), jax.tree.leaves(restored), strict=True):
        np.testing.assert_array_equal(a, b)


def test_g_cross_rotations_balance_policy_and_seat():
    import numpy as np

    from cda_selfplay.g_cross import assignments

    for count in (1, 2, 5):
        rows = np.array([assignments(5, 8, r, count) for r in range(5)])
        assert all(len(set(x)) == count for x in rows)
        np.testing.assert_array_equal(np.sort(rows, axis=0), np.tile(np.arange(5)[:, None], (1, 8)))


def test_g_quote_synchrony_compares_sides_not_offsets():
    import numpy as np

    from cda_selfplay.g_choices import quote_stats

    actions = np.array([[[[1, 2, 0], [0, 1, 0]], [[0, 0, 2], [1, 0, 3]]]])
    stats = quote_stats(actions)
    assert stats["one"] == stats["unanimous"] == stats["within"] == 1
    assert stats["market_both"] == stats["across"] == 0


def test_g_quote_sampling_control_and_wide_remap():
    import jax.numpy as jnp
    import numpy as np

    from cda_selfplay.g_panel import quote_choices

    scores = jnp.zeros((32, 8, 5)).at[:, :, 4].set(0.1)
    heads = (None, scores, scores)
    key = jax.random.PRNGKey(1)
    shared = quote_choices(heads, key, -2, 7)
    assert (shared == shared[:, :1]).all()
    assert (quote_choices(heads, key, -1, 7) != shared).any()
    np.testing.assert_array_equal(quote_choices(heads, key, 0, 7), 4)
    np.testing.assert_array_equal(quote_choices(heads, key, -3, 7), 7)


def test_training_step_uses_frozen_gap_quote_rule_and_can_restore_e():
    import dataclasses

    import jax.numpy as jnp
    import numpy as np

    from cda_selfplay import diagnostic, market as mk

    cfg = stage2.phase_config(TINY["curriculum"]["phases"][0], random_order_prob_max=0.0)
    s = mk.reset(cfg, jax.random.PRNGKey(8))
    s = s._replace(
        has_target=jnp.arange(8) != 7,
        target=jnp.array([10, -10, 10, -10, 10, 10, -10, 10]),
        deadline=jnp.array([20, 1, 21, 0, 5, 1, 1, 1]),
        pos=s.pos.at[:8].set(jnp.array([8, -8, 8, -8, 10, 13, -13, 8])),
    )
    # Only seat 0 posts. Its desired position is 10 but the empty book gives no fill.
    s = s._replace(active=s.active.at[1:].set(False))
    actions = jnp.zeros((cfg.learning_seats, 3), jnp.int32).at[0].set(jnp.array([6, 1, 1]))
    trained = mk.step(cfg, s, actions)
    assert int(trained[0].book.qty.sum()) == 2
    assert cfg.gap_quote_window == cfg.relative_window == cfg.urgency_window == 20
    assert cfg.target_penalty == 0.05 and cfg.progress_coefficient == 0
    e = dataclasses.replace(cfg, gap_quote_window=0)
    assert int(mk.step(e, s, actions)[0].book.qty.sum()) == 2 * cfg.quote_size
    expected = mk._step(e, s, actions, None, diagnostic.gap_quote_rule(s, 20))[0]
    for x, y in zip(jax.tree.leaves(trained), jax.tree.leaves(expected)):
        np.testing.assert_allclose(x, y, atol=1e-6)


def test_gap_quote_uses_position_after_partial_market_fill():
    import jax.numpy as jnp

    from cda_selfplay import book, diagnostic, market as mk

    cfg = stage2.phase_config(TINY["curriculum"]["phases"][0], target_prob=1.0)
    s = mk.reset(cfg, jax.random.PRNGKey(9))
    s = s._replace(pos=s.pos.at[0].set(25), target=s.target.at[0].set(30))
    resting = book.submit(s.book, book.ASK, book.LIMIT, 1001, 3, 1)[0]
    carry = (resting, s.cash, s.pos, s.fees_paid, s.last, s.tape, s.trades, s.rec)
    action = jnp.array([8, 1, 1])
    result, _ = mk._learner_turn(
        cfg, s.ep, carry, 0, action, 1000, None, diagnostic.gap_quote_rule(s, 20)
    )
    assert int(result[2][0]) == 28
    assert int(result[0].qty[book.BID].sum()) == 2
    assert int(result[0].qty[book.ASK].sum()) == 0
    plain, _ = mk._learner_turn(cfg, s.ep, carry, 0, action, 1000, None)
    assert int(plain[0].qty.sum()) == 2 * cfg.quote_size


def test_matched_execution_separates_shortfall_overshoot_and_reversals():
    import numpy as np

    from cda_selfplay.matched_execution import seat_metrics

    # Two steps. Buy 8 then sell 3, sell 12 then hold, or buy 10 in one fill.
    trace = np.zeros((2, 3, 6), dtype=int)
    trace[:, :, 2] = [[8, -12, 10], [-3, 0, 0]]
    trace[:, :, 1] = trace[:, :, 2]
    trace[1, :, 0] = trace[1, :, 3] = [8, -12, 10]
    trace[:, :, 4] = [10, -10, 10]
    out = seat_metrics(trace, np.array([10, -10, 10]), np.array([5, -12, 10]))
    np.testing.assert_array_equal(out["completion"], [0.5, 1, 1])
    np.testing.assert_array_equal(out["shortfall"], [5, 0, 0])
    np.testing.assert_array_equal(out["excess"], [0, 2, 0])
    np.testing.assert_array_equal(out["reverse_lots"], [3, 0, 0])


def test_preference_probe_only_changes_live_inventory_and_can_be_overridden(monkeypatch):
    from types import SimpleNamespace

    import jax.numpy as jnp
    import numpy as np

    from cda_selfplay import matched_execution as replay

    s = SimpleNamespace(
        t=jnp.array([5]),
        deadline=jnp.array([[25, 26, 5, 6, 7]]),
        has_target=jnp.array([[True, True, True, False, True]]),
    )
    cfg = SimpleNamespace(relative_window=20, target_bins=3)
    monkeypatch.setattr(replay.ppo, "action_anchor", lambda cfg, s: jnp.ones_like(s.deadline))
    actions = jnp.tile(jnp.array([0, 2, 3]), (1, 5, 1))
    scores = jnp.tile(jnp.array([0.6, 0.0, 0.0]), (1, 5, 1)).at[0, 4, 0].set(2.0)

    def act(*args):
        return actions, None, (scores,), None

    result = replay.prefer_target(cfg, act)(None, s, None, True)[0]
    np.testing.assert_array_equal(result, actions.at[0, 0, 0].set(1))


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


@pytest.mark.parametrize("paired_offset", [0, 16])
def test_a_seed_trains_resumes_and_is_judged(tmp_path, paired_offset):
    import copy

    plan = copy.deepcopy(TINY)
    for phase in plan["curriculum"]["phases"]:
        phase["overrides"]["paired_offset"] = paired_offset
    out = str(tmp_path)
    rows = []
    res = stage2.train_seed(0, out, plan, rows.append)
    if paired_offset:
        assert (tmp_path / "seed_0" / "exit_0.npz").exists()
        assert (tmp_path / "seed_0" / "exit_1.npz").exists()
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
    again_read = stage2.train_seed(0, out, plan, rows.append)
    assert json.dumps(again_read, sort_keys=True) == json.dumps(res, sort_keys=True)
    assert len(rows) == n
    # With its result gone, the seed resumes from the checkpoint at the end of training.
    os.remove(os.path.join(out, "seed_0", "result.json"))
    again = stage2.train_seed(0, out, plan, rows.append)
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
