"""Phase A's add-ons (l0/fundreward, takeonly, posscale, mirror, headlog) and stage 1's driver."""

from __future__ import annotations

import json
import os

import numpy as np
import pytest

torch = pytest.importorskip("torch")
pytest.importorskip("gym_continuousDoubleAuction")

from cda_rsi import stage1  # noqa: E402
from cda_rsi.l0 import fundreward, headlog, mirror, posscale, takeonly  # noqa: E402

WIDTH = 281
PRIVATE = 41


# --------------------------------------------------------------------------- the reward


def test_ramp_starts_at_start_and_reaches_full_at_the_target_edge():
    assert fundreward.ramp_level(0.0, 0.25, 3e-4) == pytest.approx(0.25)
    assert fundreward.ramp_level(-1.0, 0.25, 3e-4) == pytest.approx(0.25)
    assert fundreward.ramp_level(1.5e-4, 0.25, 3e-4) == pytest.approx(0.625)
    assert fundreward.ramp_level(1.0, 0.25, 3e-4) == pytest.approx(1.0)


@pytest.mark.parametrize("seat", ["oracle", "random"])
def test_the_reward_sums_to_the_settled_return_less_the_order_charge(seat):
    spec = dict(stage1.CHECK_SEATS[seat], name=seat)
    task = {
        "name": seat,
        "env": stage1.env_config(),
        "seats": [spec] + [{"kind": "idle", "name": "idle"}] * (stage1.AGENTS - 1),
        "seed": 7,
        "full_weight": 5e-6,
    }
    row = stage1._check_episode(task)
    # The env zeroes its step counters before it returns: the charge must still see the orders.
    assert row["orders"] > 0
    assert row["mismatch"] < stage1.CHECK_TOLERANCE


# --------------------------------------------------------------------------- the action


def test_take_only_closes_every_category_but_pass_and_the_two_market_orders():
    logits = torch.zeros(3, 9 + 5)
    out = takeonly.restrict(logits, slice(0, 9))
    open_ = out[:, :9] > -1e6
    assert open_[:, [0, 1, 5]].all()
    assert not open_[:, [2, 3, 4, 6, 7, 8]].any()
    assert torch.equal(out[:, 9:], logits[:, 9:])


# --------------------------------------------------------------------------- the inputs


def test_position_scale_reads_lots_and_time_left_from_the_private_block():
    obs = np.zeros((1, WIDTH), np.float32)
    start = WIDTH - PRIVATE
    obs[0, start + posscale.POSITION] = np.tanh(150 / 1500)
    obs[0, start + posscale.TIME_LEFT] = 0.4
    f = posscale.features(obs, 1500.0, 50.0, 4.0, PRIVATE)
    assert f[0, 0] == pytest.approx(3.0, rel=1e-4)
    assert f[0, 1] == pytest.approx(0.4)
    obs[0, start + posscale.POSITION] = np.tanh(-900 / 1500)
    assert posscale.features(obs, 1500.0, 50.0, 4.0, PRIVATE)[0, 0] == pytest.approx(-4.0)


# --------------------------------------------------------------------------- the mirror


def test_mirror_is_an_involution():
    obs = np.random.default_rng(0).normal(size=(5, WIDTH)).astype(np.float32)
    back = mirror.mirror(mirror.mirror(obs))
    np.testing.assert_allclose(back, obs, atol=1e-6)
    t = torch.as_tensor(obs)
    torch.testing.assert_close(mirror.mirror(mirror.mirror(t)), t)


def test_mirror_swaps_bids_with_asks_and_flips_signs():
    obs = np.zeros(WIDTH, np.float32)
    lay = mirror.layout(WIDTH, 16)
    k = lay["k"]
    # The best bid one tick under the mid in the newest frame, size 7.
    obs[k - 1] = 7.0
    out = mirror.mirror(obs[None])[0]
    ask_start = 21
    assert out[ask_start + k + 1] == pytest.approx(7.0)
    assert out[k - 1] == 0.0
    start = WIDTH - PRIVATE
    obs = np.zeros(WIDTH, np.float32)
    obs[start + 0] = 0.3  # position
    obs[start + 9] = 5.0  # own bid size at the first level
    out = mirror.mirror(obs[None])[0]
    assert out[start + 0] == pytest.approx(-0.3)
    assert out[start + 19] == pytest.approx(5.0)
    assert out[start + 9] == 0.0


def test_mirror_carries_the_action_mask_across_with_the_categories():
    start = WIDTH - PRIVATE + 32
    obs = np.zeros(WIDTH, np.float32)
    obs[start : start + 9] = np.arange(9)
    out = mirror.mirror(obs[None])[0]
    np.testing.assert_allclose(out[start : start + 9], np.array(mirror.SWAP, np.float32))


def test_symmetric_kl_is_zero_for_equal_logits_and_ignores_closed_categories():
    a = torch.tensor([[0.1, 0.2, -1e9, 0.3, 0.0, 0.5, 0.1, 0.2, 0.1]])
    assert float(mirror.symmetric_kl(a, a).sum()) == pytest.approx(0.0, abs=1e-6)
    b = a.clone()
    b[0, 1] = 2.0
    assert float(mirror.symmetric_kl(a, b).sum()) > 0.0


# --------------------------------------------------------------------------- the head log


def test_head_log_columns_look_ahead_by_the_horizon():
    infos = [{fundreward.INFO: [float(m), 1.0, 0.0, 0.25]} for m in (10, 11, 13, 12, 15)]
    move, valid, gap, pos = headlog.columns(infos, 2)
    np.testing.assert_allclose(move, [3, 1, 2, 0, 0])
    np.testing.assert_allclose(valid, [1, 1, 1, 0, 0])
    np.testing.assert_allclose(gap, 1.0)


def test_head_stats_leans_toward_the_move_when_buying_before_rises():
    n = 64
    rng = np.random.default_rng(1)
    move = torch.as_tensor(rng.normal(size=n).astype(np.float32))
    logits = torch.zeros(n, 9)
    logits[:, 1] = 3.0 * move  # buy more before a rise
    logits[:, 5] = -3.0 * move  # sell more before a fall
    stats = headlog.head_stats(logits, torch.ones(n), move, torch.ones(n))
    assert stats["rsi_headlog_lean_move"] > 0.5
    assert 0.0 < stats["rsi_headlog_entropy"] < np.log(9)


# --------------------------------------------------------------------------- stage 1's arms


def _names(over):
    return set(over["extensions_enabled"])


def test_s1_turns_phase_a_on_and_gym_cda_charges_off(tmp_path):
    over = stage1.overrides("S1", str(tmp_path / "s1"))
    assert {
        "rsi_curriculum",
        "rsi_fundreward",
        "rsi_headlog",
        "rsi_takeonly",
        "rsi_posscale",
        "rsi_mirror",
    } <= _names(over)
    assert over["order_penalty"] == 0.0 and over["drawdown_penalty"] == 0.0
    assert over["extension_settings"]["rsi_fundreward"]["replace_reward"] is True
    assert over["exogenous"]["informed_traders"]["lag_steps"] == stage1.LAG
    state = json.load(open(tmp_path / "s1" / stage1.STATE_FILE))
    assert [m["member"] for m in state["opponent_mix"]] == ["idle"]
    assert [r["name"] for r in state["regimes"]] == [stage1.REGIME]


def test_the_control_keeps_the_d_arms_reward_and_only_logs(tmp_path):
    over = stage1.overrides("S1c", str(tmp_path / "c"))
    assert _names(over) == {"rsi_curriculum", "rsi_fundreward", "rsi_headlog"}
    assert "order_penalty" not in over
    assert over["extension_settings"]["rsi_fundreward"]["replace_reward"] is False
    with pytest.raises(ValueError):
        stage1.overrides("S2", str(tmp_path / "x"))


# --------------------------------------------------------------------------- the rules


def _learner(entropy, lean=0.0, n=5):
    mods = {"policy_0": {"rsi_headlog_entropy": entropy, "rsi_headlog_lean_move": lean}}
    return [{"iteration": i, "env_steps": 0.0, "modules": mods} for i in range(n)]


def test_the_stop_rule_waits_for_300k_steps_then_stops_a_collapsed_seed():
    quiet = [{"trades": 1}] * 60
    busy = [{"trades": 30}] * 60
    assert stage1.stop_rule(200_000, quiet, _learner(0.01)) is None
    assert stage1.stop_rule(300_000, quiet, _learner(0.01)) == "collapsed"
    assert stage1.stop_rule(300_000, busy, _learner(0.01)) is None
    assert stage1.stop_rule(300_000, quiet, _learner(0.5)) is None
    assert stage1.stop_rule(300_000, [], _learner(0.01)) is None


def test_a_seed_passes_only_with_all_four_checks():
    rng = np.random.default_rng(2)
    evals = [{"settled_return": float(r), "trades": 20} for r in 1e-3 + 1e-4 * rng.normal(size=64)]
    episodes = [{"corr_pos_gap": 0.5}] * 100
    good = stage1.judge_seed(_learner(1.0, 0.3), episodes, evals)
    assert good["pass"]
    assert not stage1.judge_seed(_learner(1.0, 0.1), episodes, evals)["pass"]
    assert not stage1.judge_seed(_learner(1.0, 0.3), [{"corr_pos_gap": 0.1}] * 100, evals)["pass"]
    few = [dict(e, trades=3) for e in evals]
    assert not stage1.judge_seed(_learner(1.0, 0.3), episodes, few)["pass"]
    losing = [dict(e, settled_return=-e["settled_return"]) for e in evals]
    assert not stage1.judge_seed(_learner(1.0, 0.3), episodes, losing)["pass"]
    idle = [dict(e, settled_return=0.0) for e in evals]
    assert not stage1.judge_seed(_learner(1.0, 0.3), episodes, idle)["pass"]


# --------------------------------------------------------------------------- the plan


def test_the_plan_is_hashed_and_refuses_an_edit(tmp_path):
    out = str(tmp_path)
    plan = stage1.write_plan(out)
    assert plan["evaluator_digest"] and plan["plan_sha256"]
    assert stage1.check_plan(out)["plan_sha256"] == plan["plan_sha256"]
    path = os.path.join(out, stage1.PLAN_FILE)
    edited = dict(plan, budget={"env_steps": 1})
    json.dump(edited, open(path, "w"))
    with pytest.raises(SystemExit):
        stage1.check_plan(out)


# --------------------------------------------------------------------------- the driver


class _FakeTrainer:
    """Writes progress rows and episodes as gym-CDA and fundreward would."""

    def __init__(self, trades):
        self.trades = trades
        self.calls = []

    def __call__(self, train_dir, seed, config, budget, tier, trained, iters, log_path):
        self.calls.append(budget.env_steps)
        run = os.path.join(train_dir, f"seed{seed}")
        os.makedirs(run, exist_ok=True)
        rows = []
        path = os.path.join(run, "progress.jsonl")
        if os.path.exists(path):
            rows = [json.loads(x) for x in open(path)]
        steps = rows[-1]["num_env_steps_sampled_lifetime"] if rows else 0
        it = len(rows)
        with open(path, "a") as fh:
            while steps < budget.env_steps:
                steps += 50_000
                it += 1
                fh.write(
                    json.dumps(
                        {
                            "training_iteration": it,
                            "num_env_steps_sampled_lifetime": steps,
                            "time_this_iter_s": 1.0,
                            "learners": {"policy_0": {"rsi_headlog_entropy": 0.01}},
                        }
                    )
                    + "\n"
                )
        ep_dir = os.path.join(train_dir, stage1.EPISODES_DIR)
        os.makedirs(ep_dir, exist_ok=True)
        with open(os.path.join(ep_dir, "episodes-1.jsonl"), "a") as fh:
            for _ in range(60):
                fh.write(json.dumps({"t": steps, "trades": self.trades, "seat": 0}) + "\n")


def test_the_driver_stops_a_collapsed_seed_at_300k_and_resumes_to_its_status(tmp_path):
    fake = _FakeTrainer(trades=0)
    status = stage1.train_seed(str(tmp_path), "S1", 0, trainer=fake)
    assert status["status"] == "collapsed"
    assert status["env_steps"] == 300_000
    assert fake.calls == [100_000, 200_000, 300_000]
    again = _FakeTrainer(trades=0)
    assert stage1.train_seed(str(tmp_path), "S1", 0, trainer=again) == status
    assert again.calls == []


def test_the_driver_runs_a_busy_seed_to_its_budget(tmp_path):
    fake = _FakeTrainer(trades=40)
    status = stage1.train_seed(str(tmp_path), "S1", 1, steps=300_000, trainer=fake)
    assert status["status"] == "completed"
    assert status["env_steps"] == 300_000


def test_the_reward_ranking_is_paired_by_episode_and_needs_significance():
    def rows(seat, values):
        return [{"seat": seat, "seed": i, "reward": v} for i, v in enumerate(values)]

    rng = np.random.default_rng(3)
    oracle = 1e-3 + 1e-4 * rng.normal(size=32)
    rand = -1e-3 + 1e-4 * rng.normal(size=32)
    good = stage1.ranking(rows("oracle", oracle) + rows("idle", [0.0] * 32) + rows("random", rand))
    assert [s["pass"] for s in good] == [True, True]
    flat = stage1.ranking(
        rows("oracle", [0.0] * 32) + rows("idle", [0.0] * 32) + rows("random", rand)
    )
    assert [s["pass"] for s in flat] == [False, True]
