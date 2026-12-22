"""The research layer's three-head action (7e): against `cda_selfplay`, and through the policy.

The exchange runs an agent's turn (cancel its quotes, a market order toward its target, a bid, an ask) as one arrival, in a
random order of the agents. `cda_selfplay` records, for scripted episodes of three agents (golden fixture, see
`test_research_value.py`): the actions, the arrival order its step drew, and after each step the positions, cash and fees, the last
trade price and both sides of its book. The exchange is fed the same actions and the same arrival order and must reach the same
positions, the same book (price, size and owner of every resting order in priority order) and the same last price, with cash and fees
equal to the research market's `float32` accounting.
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
from gym_continuousDoubleAuction_jax.envs.exchg import exchg_helper as xh
from gym_continuousDoubleAuction_jax.envs.research import action as ra
from gym_continuousDoubleAuction_jax.envs.research import overlay as ro

GOLDEN = Path(__file__).resolve().parent / "golden"
FIXTURE = json.loads((GOLDEN / "research_value.json").read_text())["action"]
ROOT = GOLDEN.parents[2]
INIT_CASH = 1_000_000


def _env(settings):
    fees = {k: v for k, v in settings.items() if k.endswith("_fee_bps")}
    action = {k: v for k, v in settings.items() if not k.endswith("_fee_bps") and k != "target_max"}
    config = {
        "num_of_agents": 3, "init_cash": INIT_CASH, "max_step": 40, "initial_price_min": 1000,
        "initial_price_max": 1000, "maker_fee_bps": 40, "taker_fee_bps": 80, **fees,
        "research": {"action": action, "value": {"value_step_sd": 0.0, "jump_prob": 0.0}, "reward": {}},
    }  # fmt: skip
    return continuousDoubleAuctionEnv(config)


def _book_rows(book, side):
    price, qty = np.asarray(book.price[side]), np.asarray(book.qty[side])
    owner, time = np.asarray(book.owner[side]), np.asarray(book.time[side])
    sign = -1 if side == 0 else 1
    live = sorted(np.flatnonzero(qty > 0), key=lambda i: (sign * int(price[i]), int(time[i])))
    return [[int(price[i]), int(qty[i]), int(owner[i])] for i in live]


def test_the_exchange_reaches_the_research_markets_positions_book_and_prices_on_recorded_episodes():
    market_orders = quotes = both_sides = 0
    for case in FIXTURE:
        env = _env(case["settings"])
        state, _, _ = env.reset(jax.random.PRNGKey(0))
        step = jax.jit(
            lambda s, a, order, rk, cfg=env.cfg: xh.step_core(
                cfg, s, a, order, None, None, res_key=rk
            )
        )
        for t, row in enumerate(case["steps"]):
            acts = np.asarray(row["actions"])
            action = ra.Action(*(jnp.asarray(acts[:, j], jnp.int32) for j in range(3)))
            state, out = step(
                state, action, jnp.asarray(row["order"], jnp.int32), jax.random.PRNGKey(t)
            )
            where = (case["settings"], t)
            assert np.asarray(state.accs.net_position[:3]).tolist() == row["pos"], where
            assert _book_rows(state.book, 0) == row["bid"], where
            assert _book_rows(state.book, 1) == row["ask"], where
            assert int(state.res.last) == row["last"], (
                where
            )  # the research market's last price (an order's VWAP)
            # money: the research market's cash is relative to the start and net of fees; the exchange's NAV at the value is
            # the start plus that cash plus position x value
            value = float(state.res.value.value)
            cash = (
                np.asarray(state.res.nav, np.float64) - INIT_CASH * money.UNIT
            ) / money.UNIT - np.asarray(row["pos"]) * value
            want = np.asarray([float.fromhex(h) for h in row["cash"]], np.float64)
            np.testing.assert_allclose(cash, want, rtol=2e-6, atol=0.05, err_msg=str(where))
            fees = np.asarray(state.accs.fees_paid[:3], np.float64) / money.UNIT
            np.testing.assert_allclose(
                fees,
                [float.fromhex(h) for h in row["fees"]],
                rtol=2e-6,
                atol=0.02,
                err_msg=str(where),
            )
            market_orders += int((np.asarray(row["pos"]) != 0).any())
            quotes += len(row["bid"]) + len(row["ask"])
            both_sides += int(bool(row["bid"]) and bool(row["ask"]))
    assert (
        market_orders > 20 and quotes > 100 and both_sides > 10
    )  # fills, resting quotes and two-sided books were exercised
    assert any(any(r["pos"]) for c in FIXTURE for r in c["steps"])


def test_the_defaults_and_ranges_are_cda_selfplays_and_a_bad_setting_is_refused():
    core = json.loads(
        (ROOT / "packages/cda_selfplay/cda_selfplay/config/core_market.json").read_text()
    )
    ours = ra.from_config()
    assert (
        ours.quote_offsets == tuple(core["quote_offsets"]) and ours.quote_size == core["quote_size"]
    )
    assert (ours.max_market_order, ours.position_cap, ours.target_bins) == (
        core["max_market_order"],
        core["position_cap"],
        core["target_bins"],
    )
    assert set(config_loader.constants("jax_research")) >= {
        "quote_offsets",
        "quote_size",
        "max_market_order",
    }
    for name, bad in (
        ("position_cap", 0),
        ("quote_size", 0),
        ("max_market_order", 0),
        ("position_cap", 1.5),
        ("quote_size", True),
    ):
        with pytest.raises(ValueError, match=name):
            ra.from_config(**{name: bad})
    for bad in ([0], [1, 2], [0, 2, 1], [0, 1, 1], [0, 0.5], "x", [0, True]):
        with pytest.raises(ValueError, match="quote_offsets"):
            ra.from_config(quote_offsets=bad)
    with pytest.raises(ValueError, match="target_bins"):
        ra.from_config(target_bins=1)
    with pytest.raises(ValueError, match="quote_size"):
        ra.from_config(quote_size=60, position_cap=50)
    with pytest.raises(ValueError, match="twice"):
        ra.from_config(max_market_order=101, position_cap=50)
    with pytest.raises(ValueError, match="unknown research action settings"):
        ra.from_config(leverage=2)
    with pytest.raises(ValueError, match="research.action"):
        ro.from_config({"action": 1})
    with pytest.raises(ValueError, match="must be equal"):
        ro.from_config(
            {"action": {"position_cap": 40, "quote_size": 5}, "need": {"position_cap": 50}}
        )
    with pytest.raises(ValueError, match="must be equal"):
        ro.from_config({"action": {"target_bins": 9}, "need": {}})
    assert (
        ro.from_config(
            {
                "action": {"position_cap": 40, "quote_size": 5},
                "need": {"position_cap": 40, "target_max": 30},
            }
        ).action.position_cap
        == 40
    )


def test_the_turn_arithmetic_target_market_order_and_quote_sizes():
    cfg = ra.from_config()
    grid = np.asarray(ra.target_grid(cfg.position_cap, cfg.target_bins))
    assert grid.tolist() == [-50, -40, -30, -20, -10, 0, 10, 20, 30, 40, 50]
    position = jnp.asarray([0, 45, -45, 0, 10])
    action = ra.Action(
        jnp.asarray([10, 4, 0, 5, 5]), jnp.asarray([0, 1, 4, 2, 0]), jnp.asarray([0, 4, 0, 0, 3])
    )
    dec = ra.decode(cfg, action, position)
    side, size = ra.market_order(cfg, dec.target, position)
    # a target 50 from flat is limited to the market order cap; a target below the position sells; a target at the position does nothing
    assert np.asarray(dec.target).tolist() == [50, -10, -50, 0, 0]
    assert np.asarray(size).tolist() == [20, 20, 5, 0, 10]
    assert np.asarray(side).tolist() == [0, 1, 1, 1, 1]
    assert np.asarray(dec.bid_ticks).tolist() == [0, 1, 5, 2, 0]
    assert np.asarray(dec.ask_ticks).tolist() == [0, 5, 0, 0, 3]
    assert np.asarray(dec.acts).tolist() == [True, True, True, True, True]
    # the same target is a different order from another position: the turn reads the position it has when its turn comes
    assert [int(ra.market_order(cfg, jnp.asarray(30), jnp.asarray(p))[1]) for p in (35, 30, 0)] == [
        5,
        0,
        20,
    ]
    assert [int(ra.market_order(cfg, jnp.asarray(30), jnp.asarray(p))[0]) for p in (35, 20)] == [
        1,
        0,
    ]
    assert not bool(
        ra.decode(cfg, ra.flat(cfg, 2), jnp.zeros(2, jnp.int32)).acts.any()
    )  # flat and quoting nothing: no turn
    # a quote is `quote_size`, fewer by the room under the cap, and none for no quote or no room
    assert [
        int(ra.quote_size(cfg, jnp.asarray(t), jnp.asarray(p), 0))
        for t, p in ((1, 0), (1, 48), (1, 50), (1, 55), (0, 0))
    ] == [5, 2, 0, 0, 0]
    assert [
        int(ra.quote_size(cfg, jnp.asarray(t), jnp.asarray(p), 1))
        for t, p in ((2, 0), (2, -48), (2, -50), (2, -55), (0, 0))
    ] == [5, 2, 0, 0, 0]
    assert ra.head_sizes(cfg) == {"target": 11, "bid_offset": 5, "ask_offset": 5}


def test_positions_stay_near_the_cap_under_random_play():
    """An agent's own orders never take it past the cap (its quotes are sized to the room, its market orders go to a target inside the
    cap), but a quote that rests can be filled later by another agent, so a position can pass the cap by at most one quote."""
    cap, quote = 12, 12
    env = _env({"position_cap": cap, "quote_size": quote, "max_market_order": 24, "target_bins": 5})
    state, _, _ = env.reset(jax.random.PRNGKey(0))
    step = jax.jit(env.step)
    peak = 0
    for t in range(60):
        state, out = step(
            state, env.sample_action(jax.random.PRNGKey(t)), jax.random.PRNGKey(900 + t)
        )
        peak = max(peak, int(np.abs(np.asarray(state.accs.net_position[:3])).max()))
    assert cap // 2 < peak <= cap + quote


def test_the_overlay_has_its_own_action_space_stamp_and_policy_heads():
    from gym_continuousDoubleAuction_jax.envs import layout_version
    from gym_continuousDoubleAuction_jax.train.model import action_dist as ad
    from gym_continuousDoubleAuction_jax.train.model import model_handler as mh

    env = _env({})
    assert env.action_kind == "research" and env.action_heads == {
        "target": 11,
        "bid_offset": 5,
        "ask_offset": 5,
    }
    stamp = layout_version.layout_stamp(research=env.cfg.research)
    assert stamp["action_keys"] == list(ra.HEADS) and stamp["action_sizes"] == env.action_heads
    assert stamp["overlays"]["action"] == list(ra.HEADS)
    plain = {layout_version.LAYOUT_KEY: layout_version.layout_stamp()}
    mine = {layout_version.LAYOUT_KEY: stamp}
    layout_version.check_layout_stamp(mine, "p", research=env.cfg.research)
    layout_version.check_layout_stamp(plain, "p", research=ro.OFF)
    with pytest.raises(ValueError, match="action_sizes"):
        layout_version.check_layout_stamp(plain, "p", research=env.cfg.research)
    with pytest.raises(ValueError, match="action_sizes"):
        layout_version.check_layout_stamp(mine, "p", research=ro.OFF)
    with pytest.raises(ValueError, match="needs its config"):
        layout_version.layout_stamp(overlays=("action",))
    mcfg = mh.model_config(
        env.obs_dim, fcnet_hiddens=[16], sizes=env.action_heads, kind=env.action_kind
    )
    assert (
        isinstance(mcfg.heads, ad.ResearchHeads)
        and mcfg.heads.n_logits == 21
        and not mcfg.heads.masked
    )
    with pytest.raises(ValueError, match="no default head sizes"):
        mh.model_config(env.obs_dim, kind="research")
    params = mh.init(mcfg, jax.random.PRNGKey(0))
    obs = (
        jnp.zeros((6, env.obs_dim)).at[:, -9:].set(0.0)
    )  # a mask of all zeros would refuse everything under gym-CDA's heads
    action, logp, value = mh.act(mcfg, params, obs, jax.random.PRNGKey(1))
    assert (
        set(action) == set(ra.HEADS) and np.isfinite(np.asarray(logp)).all()
    )  # the mask does not apply
    logits, _ = mh.forward(mcfg, params, obs)
    np.testing.assert_array_equal(
        np.asarray(mh.logits(mcfg, params, obs)), np.asarray(logits)
    )  # no mask on either path
    parts = ad.split(logits, mcfg.heads)
    assert {k: v.shape[-1] for k, v in parts.items()} == env.action_heads
    probs = np.exp(np.asarray(jax.nn.log_softmax(parts["target"], axis=-1)))
    assert (probs > 0).all()
    entropy = np.asarray(ad.entropy(logits, mcfg.heads))
    np.testing.assert_allclose(
        entropy, np.log(11) + 2 * np.log(5), atol=0.3
    )  # a fresh network is close to uniform
    assert np.allclose(np.asarray(ad.kl(logits, logits, mcfg.heads)), 0.0)
    mode = ad.mode(logits, mcfg.heads)
    assert set(mode) == set(ra.HEADS)


def test_a_run_trains_with_the_three_head_action_and_a_restore_without_it_is_refused(tmp_path):
    from gym_continuousDoubleAuction_jax.train import train as tr

    def cfg(**kw):
        env = {
            "init_cash": INIT_CASH, "initial_price_min": 1000, "initial_price_max": 1000,
            "research": {"action": {}, "signals": {}, "need": {}, "reward": {}},
        }  # fmt: skip
        base = dict(
            num_agents=4, num_trained_agents=2, max_step=12, num_episodes_per_iter=4, num_iters=2, chkpt_freq=2,
            chkpt_keep=1, log_base_dir=str(tmp_path), run_id="r", num_envs=8, seed=0, env_overrides=env,
            ppo_overrides={"minibatch_size": 32, "num_epochs": 1},
        )  # fmt: skip
        return tr.RunConfig(**dict(base, **kw))

    _, _, _, result = tr.train(cfg())
    assert result["training_iteration"] == 2 and result["nav_conservation_error"] == 0
    assert all(np.isfinite(v["return"]) for v in result["module_stats"].values())
    other = {
        "init_cash": INIT_CASH,
        "initial_price_min": 1000,
        "initial_price_max": 1000,
        "research": {"signals": {}, "need": {}, "reward": {}},
    }
    with pytest.raises(ValueError, match="action"):
        tr.train(cfg(num_iters=3, is_restore=True, env_overrides=other))


def test_an_agent_that_is_out_of_the_episode_does_not_act():
    env = _env({})
    state, _, _ = env.reset(jax.random.PRNGKey(0))
    out_agent = state._replace(done=state.done.at[1].set(True))
    action = ra.Action(
        jnp.asarray([10, 10, 10]), jnp.asarray([2, 2, 2]), jnp.asarray([3, 3, 3])
    )  # buy to the cap and quote both sides
    state2, _ = jax.jit(env.step)(out_agent, action, jax.random.PRNGKey(1))
    book = state2.book
    owners = {int(o) for side in (0, 1) for o, q in zip(book.owner[side], book.qty[side]) if q > 0}
    assert 1 not in owners and int(state2.accs.net_position[1]) == 0 and {0, 2} <= owners | {0, 2}
    assert 0 in owners or 2 in owners  # the others did act


def test_batch_clearing_is_refused():
    with pytest.raises(NotImplementedError, match="batch clearing"):
        continuousDoubleAuctionEnv(
            {"num_of_agents": 3, "step_clearing": "batch", "research": {"action": {}}}
        )
