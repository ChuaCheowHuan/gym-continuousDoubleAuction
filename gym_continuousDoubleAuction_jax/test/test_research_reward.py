"""The research layer's settlement at the hidden value (7d).

A position settles at the hidden value, not at a market price: an agent's NAV is its cash plus its position times the value, a
step's profit is `reward_scale x` the change in that NAV, and cash moves only between agents and to fees, so profit plus fees
sums to zero. Each statement is checked against the exchange's ledger (the NAV from the accounts' own fields, independently of
`settlement_nav`) over random play, rather than against `cda_selfplay` (whose trades the exchange cannot be fed): the two markets match
on this arithmetic, and the zero-sum identity is the property that makes the reward the research market's.
"""

import json
from pathlib import Path

import numpy as np
import pytest

import jax
import jax.numpy as jnp

from gym_continuousDoubleAuction_jax import config_loader
from gym_continuousDoubleAuction_jax.envs.account import money
from gym_continuousDoubleAuction_jax.envs.continuousDoubleAuction_env import (
    continuousDoubleAuctionEnv,
)
from gym_continuousDoubleAuction_jax.envs.research import need as nd
from gym_continuousDoubleAuction_jax.envs.research import overlay as ro
from gym_continuousDoubleAuction_jax.envs.research import reward as rw

ROOT = Path(__file__).resolve().parents[2]
BASE = {
    "num_of_agents": 4, "init_cash": 1000000, "max_step": 14, "initial_price_min": 1000,
    "initial_price_max": 1000, "maker_fee_bps": 40, "taker_fee_bps": 80,
}  # fmt: skip
REWARD = {"reward": {}}
FLAT = {
    "value": {"value_step_sd": 0.0, "jump_prob": 0.0},
    "reward": {},
}  # a value that does not move


def _rollout(extra, steps=14, seed=1, base=None):
    env = continuousDoubleAuctionEnv(dict(base or BASE, **extra))
    state, _, _ = env.reset(jax.random.PRNGKey(seed))
    step = jax.jit(env.step)
    rows = []
    for t in range(steps):
        state, out = step(
            state, env.sample_action(jax.random.PRNGKey(10 + t)), jax.random.PRNGKey(500 + t)
        )
        rows.append((state, out))
    return env, rows


def test_the_reward_is_the_scaled_change_in_nav_at_the_value_and_traded():
    env, rows = _rollout({"research": REWARD})
    n, scale = 4, 0.001
    prev = np.full(n, 1000000 * money.UNIT, np.int64)
    traded = moved = False
    for state, out in rows:
        value = state.res.value.value
        # money is conserved at the value too: the agents' NAVs plus the fees they paid are what they started with, up to
        # the rounding of each position's payment to a unit
        total = int(np.asarray(state.res.nav).sum()) + int(
            np.asarray(state.accs.fees_paid[:n]).sum()
        )
        assert abs(total - n * 1000000 * money.UNIT) <= n, (value, total)
        want = scale * ((np.asarray(state.res.nav) - prev).astype(np.float64) / money.UNIT)
        np.testing.assert_allclose(
            np.asarray(out.reward), want, rtol=1e-12, atol=0
        )  # jit: `/ 1e8` may be `x 1e-8`
        prev = np.asarray(state.res.nav)
        traded |= bool(np.asarray(state.accs.net_position).any())
        moved |= bool(np.asarray(out.reward).any())
    assert traded and moved
    assert (
        rw.profit(
            rw.from_config(reward_scale=2.0),
            jnp.asarray([3 * money.UNIT]),
            jnp.asarray([money.UNIT]),
        )[0]
        == 4.0
    )


def test_profit_plus_fees_sums_to_zero_over_the_agents_when_the_value_stands_still():
    env, rows = _rollout({"research": FLAT})
    fees_before = 0
    for state, out in rows:
        fees = int(np.asarray(state.accs.fees_paid[:4]).sum())
        profit_units = float(np.asarray(out.reward).sum()) / 0.001 * money.UNIT
        total = int(np.asarray(state.res.nav).sum()) + fees
        assert total == 4 * 1000000 * money.UNIT  # exact while the value stands still
        # cash moves between agents and to fees: the NAVs lose exactly the fees paid this step
        assert abs(profit_units + (fees - fees_before)) < 1e-3 * money.UNIT, (
            profit_units,
            fees - fees_before,
        )
        fees_before = fees
    assert fees_before > 0  # fees were paid, so the identity was not vacuous
    env0, rows0 = _rollout({"research": FLAT}, base=dict(BASE, maker_fee_bps=0, taker_fee_bps=0))
    assert all(
        abs(float(np.asarray(out.reward).sum())) < 1e-12 for _, out in rows0
    )  # without fees: zero-sum (the float sum may not be exactly 0)
    assert any(np.asarray(out.reward).any() for _, out in rows0)


def test_a_moving_value_pays_the_position_and_still_sums_to_zero_with_no_fees():
    env, rows = _rollout(
        {"research": {"value": {"value_step_sd": 5.0, "jump_prob": 0.0}, "reward": {}}},
        base=dict(BASE, maker_fee_bps=0, taker_fee_bps=0),
    )
    values = [float(s.res.value.value) for s, _ in rows]
    assert np.ptp(values) > 5
    for _state, out in rows:
        assert (
            abs(float(np.asarray(out.reward).sum())) < 1e-9
        )  # positions sum to zero, so the value's move nets out
    # an agent long into a rising value is paid for it: reward moves with position x change in value
    prev_value, prev_pos = 1000.0, np.zeros(4)
    for state, out in rows:
        value = float(state.res.value.value)
        if np.abs(prev_pos).any() and value != prev_value:
            assert np.corrcoef(np.asarray(out.reward), prev_pos * (value - prev_value))[0, 1] > 0.3
            break
        prev_pos, prev_value = np.asarray(state.accs.net_position[:4], np.float64), value


def test_with_need_the_penalties_come_off_the_profit_in_order_and_the_info_row_carries_the_reward():
    need = {
        "risk_max": 1e-3,
        "target_prob": 1.0,
        "target_penalty": 0.5,
        "deadline_min_frac": 0.2,
        "target_max": 30,
    }
    env, both = _rollout({"research": {"reward": {}, "need": need}})
    _, profit = _rollout({"research": REWARD})
    for (state, out), (_, plain) in zip(both, profit):
        pos = state.accs.net_position[:4]
        step = int(state.t_step)
        risk, deadline = (
            nd.risk_term(state.res.traits, pos),
            nd.deadline_term(env.cfg.research.need, state.res.traits, pos, step),
        )
        np.testing.assert_allclose(  # the sum may be fused into one rounding under jit
            np.asarray(out.reward),
            (np.asarray(plain.reward) - np.asarray(risk)) - np.asarray(deadline),
            rtol=1e-12,
            atol=1e-15,
        )
        np.testing.assert_array_equal(
            np.asarray(out.info.reward[:4]), np.asarray(out.reward)
        )  # the info row is the penalised reward
    assert any(
        float(np.asarray(nd.risk_term(s.res.traits, s.accs.net_position[:4])).sum()) > 0
        for s, _ in both
    )


def test_the_reward_overlay_changes_only_the_reward():
    env0, off = _rollout({})
    env1, on = _rollout({"research": REWARD})
    assert env1.obs_dim == env0.obs_dim
    for (_, a), (_, b) in zip(off, on):
        np.testing.assert_array_equal(np.asarray(a.obs), np.asarray(b.obs))
        assert bool(a.all_terminated) == bool(b.all_terminated) and bool(a.all_truncated) == bool(
            b.all_truncated
        )
        np.testing.assert_array_equal(np.asarray(a.terminated), np.asarray(b.terminated))
    assert any(
        not np.array_equal(np.asarray(a.reward), np.asarray(b.reward))
        for (_, a), (_, b) in zip(off, on)
    )
    assert (
        env1.cfg.research.overlays == ()
    )  # it adds no observation field, so it is not in the stamp


def test_the_scale_default_is_cda_selfplays_and_a_bad_setting_is_refused():
    core = json.loads(
        (ROOT / "packages/cda_selfplay/cda_selfplay/config/core_market.json").read_text()
    )
    assert (
        rw.from_config().reward_scale
        == core["reward_scale"]
        == config_loader.constants("jax_research")["reward_scale"]
    )
    for bad in (0, -1.0, "x", True):
        with pytest.raises(ValueError, match="reward_scale"):
            rw.from_config(reward_scale=bad)
    with pytest.raises(ValueError, match="unknown research reward settings"):
        rw.from_config(discount=1.0)
    with pytest.raises(ValueError, match="research.reward"):
        ro.from_config({"reward": 1})
    assert ro.from_config({"reward": {"reward_scale": 0.5}}).reward.reward_scale == 0.5


def test_a_run_trains_under_every_overlay_at_once(tmp_path):
    from gym_continuousDoubleAuction_jax.train import train as tr

    cfg = tr.RunConfig(
        num_agents=4, num_trained_agents=2, max_step=12, num_episodes_per_iter=4, num_iters=2, chkpt_freq=2,
        chkpt_keep=1, log_base_dir=str(tmp_path), run_id="r", num_envs=8, seed=0,
        env_overrides={
            "init_cash": 1000000, "initial_price_min": 1000, "initial_price_max": 1000,
            "research": {"signals": {}, "need": {}, "reward": {}},
        },
        ppo_overrides={"minibatch_size": 32, "num_epochs": 1},
    )  # fmt: skip
    _, _, _, result = tr.train(cfg)
    assert result["training_iteration"] == 2 and result["nav_conservation_error"] == 0
    assert all(np.isfinite(v["return"]) for v in result["module_stats"].values())


def test_the_value_is_in_price_units_so_a_coarser_tick_conserves_money_too():
    base = dict(BASE, tick_size=2, initial_price_min=1000, initial_price_max=1000)
    env, rows = _rollout({"research": FLAT}, base=base)
    assert env.cfg.tick == 2.0
    for state, _ in rows:
        total = int(np.asarray(state.res.nav).sum()) + int(
            np.asarray(state.accs.fees_paid[:4]).sum()
        )
        assert total == 4 * 1000000 * money.UNIT
    assert any(np.asarray(s.accs.net_position[:4]).any() for s, _ in rows)


@pytest.mark.parametrize("tick", [1, 2])
def test_an_agent_that_does_not_trade_is_paid_its_position_times_the_values_move_in_ticks(tick):
    env, rows = _rollout(
        {"research": {"value": {"value_step_sd": 6.0, "jump_prob": 0.0}, "reward": {}}},
        steps=24,
        base=dict(BASE, tick_size=tick, maker_fee_bps=0, taker_fee_bps=0),
    )
    checked = 0
    prev_state = None
    for state, _ in rows:
        if prev_state is not None:
            q = np.asarray(state.accs.net_position[:4])
            still = (q == np.asarray(prev_state.accs.net_position[:4])) & (
                np.asarray(state.accs.cash[:4]) == np.asarray(prev_state.accs.cash[:4])
            )
            moved = float(state.res.value.value) - float(prev_state.res.value.value)
            for i in np.flatnonzero(still & (q != 0)):
                want = q[i] * moved / tick * money.UNIT
                got = int(state.res.nav[i]) - int(prev_state.res.nav[i])
                assert abs(got - want) <= 5e-6 * abs(want) + 2, (tick, i, got, want)
                checked += 1
        prev_state = state
    assert checked >= 3  # the check was exercised
