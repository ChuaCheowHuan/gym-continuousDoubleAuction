"""The JAX exchange steps as gym-CDA's env does.

A real gym-CDA env and the JAX exchange start from the same opening price and horizon and take the
same actions. Each step gets the order gym-CDA shuffled its orders into and, with the background
traders on, the numbers its generator drew (recorded and handed over, as in `test_exogenous`), so
the two differ only in what they compute. After the reset and after every step, the observations
(every live agent), the rewards, the terminated and truncated flags, the info fields, the book,
every account and the done set must be equal. Configurations: sequential and batch clearing,
background traders, gradual liquidation with fees, pro rata matching, and the terminal and step
valuations.
"""

from decimal import Decimal

import numpy as np
import pytest

import jax
import jax.numpy as jnp

from gym_continuousDoubleAuction.envs.continuousDoubleAuction_env import continuousDoubleAuctionEnv
from gym_continuousDoubleAuction_jax.envs.account import money
from gym_continuousDoubleAuction_jax.envs.exchg import exchg_helper as xh
from gym_continuousDoubleAuction_jax.envs.exchg import exogenous as ex
from test_exogenous import HOLDERS, Rec, _csv, _draws, _exo
from worldkit import _round_units

F32 = dict(rtol=1e-5, atol=1e-5)
LEDGER = ("cash", "cash_on_hold", "position_val", "cost_basis", "nav", "prev_nav", "max_nav")
COUNTS = ("net_position", "num_trades", "num_trades_step", "num_passive_fills_step",
          "fill_qty_step", "order_step_placed", "num_rejected_step", "num_unmatched_step")  # fmt: skip
_JITTED = {}


def _orders(book):
    return sorted(
        (s, int(book.price[s, j]), int(book.qty[s, j]), int(book.owner[s, j]))
        for s in (0, 1)
        for j in range(book.qty.shape[1])
        if int(book.qty[s, j]) > 0
    )


def _gym_orders(lob):
    return sorted(
        (s, int(o.price), int(o.quantity), int(o.trade_id))
        for s, tree in ((0, lob.bids), (1, lob.asks))
        for o in tree.order_map.values()
    )


def _compare_world(env, state, where):
    assert _orders(state.book) == _gym_orders(env.LOB), where
    assert int(state.book.clock) == int(env.LOB.time), where
    for f in LEDGER:
        want = [_round_units(getattr(t.acc, f)) for t in env.traders]
        assert np.asarray(getattr(state.accs, f)).tolist() == want, (where, f)
    for f in COUNTS:
        want = [int(getattr(t.acc, f)) for t in env.traders]
        assert np.asarray(getattr(state.accs, f)).tolist() == want, (where, f)
    assert {f"agent_{i}" for i in np.flatnonzero(np.asarray(state.done))} == env.done_set, where
    assert abs(float(state.last_price) - float(env.last_price)) < 1e-9, where
    assert int(state.t_step) == env.t_step, where


def _run(env_cfg, seed, steps, frames=None, exo=None, shocks=None):
    env = continuousDoubleAuctionEnv(env_cfg)
    cfg = xh.from_config(env_cfg)
    if cfg not in _JITTED:
        _JITTED[cfg] = (
            jax.jit(lambda lp, h, u: xh.reset_from(cfg, frames, lp, h, u)),
            jax.jit(lambda s, a, order, draws: xh.step_core(cfg, s, a, order, draws, frames)),
        )
    jit_reset, jit_step = _JITTED[cfg]
    m = env.exogenous
    log, size_log, shuffled = [], [], []
    if m is not None:
        reset_orig = m.reset

        def reset(env_):
            reset_orig(env_)
            m.rng, m.size_rng = Rec(m.rng, log), Rec(m.size_rng, size_log)

        m.reset = reset
    orig_shuffle = env.rand_exec_seq

    def shuffle(actions, seed_=None):
        out = orig_shuffle(actions, seed_)
        shuffled[:] = [a["ID"] for a in out]
        return out

    env.rand_exec_seq = shuffle
    obs, _ = env.reset(seed=seed)
    for i, space in enumerate(env.action_spaces.values()):
        space.seed(seed * 100 + i)
    last = 0 if m is None else None
    u_row = 0.0
    if m is not None and m.frames is not None and exo["replay"]["start"] == "random":
        last = max(0, len(m.frames) - int(env.episode_horizon) - 1)
        u_row = (m.row0 + 0.5) / (last + 1)
    # the reset's own exogenous draws happened before the recorder; the opening price is the
    # anchor the reset used, which the test gets back from the env
    state, first = jit_reset(
        m.anchor if (m is not None and m.frames is None) else float(env.last_price)
        if m is None else float(env.last_price), env.episode_horizon, u_row,
    )  # fmt: skip
    _compare_world(env, state, "reset")
    for i in range(cfg.n_agents):
        np.testing.assert_allclose(
            np.asarray(first[i]), obs[f"agent_{i}"], **F32, err_msg="reset obs"
        )
    n_a = cfg.n_agents
    seen = dict(steps=0, term=0, liq=0, reported=0, fills=0, passes=0, clipped=0)
    for s in range(steps):
        if env.t_step >= env.episode_horizon or not env.agents:
            break
        for agent, amount in (shocks or {}).get(s, ()):  # cash lost outside the market
            env.traders[agent].acc.cash -= Decimal(amount)
            state = state._replace(
                accs=state.accs._replace(
                    cash=state.accs.cash.at[agent].add(-money.to_units(amount))
                )
            )
        acts = {a: env.action_spaces[a].sample() for a in env.agents}
        cat = np.zeros(n_a, np.int32)
        size = np.zeros(n_a, np.float32)
        px = np.zeros(n_a, np.int32)
        off = np.zeros(n_a, np.int32)
        slot = np.zeros(n_a, np.int32)
        for a, v in acts.items():
            i = int(a.split("_")[1])
            cat[i], size[i] = int(v["category"]), float(np.asarray(v["size"]).reshape(-1)[0])
            px[i], off[i], slot[i] = int(v["price"]), int(v["price_offset"]), int(v["order_slot"])
        log.clear(), size_log.clear()
        n_tape = sum(int(t.acc.num_trades) for t in env.traders)
        obs, rew, term, trunc, info = env.step(acts)
        draws = None
        if m is not None:
            draws = _draws(cfg.exogenous, log, size_log)
        n_slots = cfg.n_slots
        slots = []
        for aid in shuffled:
            t = int(aid.split("_")[1])
            slots.append(t if t < n_a else t - cfg.exogenous.n_makers)
        order = np.array(slots + [i for i in range(n_slots) if i not in slots], np.int32)
        action = xh.Action(
            jnp.array(cat), jnp.array(size), jnp.array(px), jnp.array(off), jnp.array(slot)
        )
        state_before = state
        state, out = jit_step(state, action, jnp.asarray(order), draws)
        where = (env_cfg.get("step_clearing", "sequential"), seed, s)
        _compare_world(env, state, where)
        live = [i for i in range(n_a) if f"agent_{i}" in obs]
        assert np.asarray(out.reported).nonzero()[0].tolist() == [
            i for i in range(n_a) if not bool(state_before.done[i])
        ], where
        for i in live:
            np.testing.assert_allclose(
                np.asarray(out.obs[i]), obs[f"agent_{i}"], **F32, err_msg=str(where)
            )
            assert abs(float(out.reward[i]) - rew[f"agent_{i}"]) < 1e-9, (
                where,
                i,
                float(out.reward[i]),
                rew,
            )
            assert bool(out.terminated[i]) == term[f"agent_{i}"], (where, i)
            inf = info[f"agent_{i}"]
            assert abs(float(out.info.nav[i]) - float(inf["NAV"])) < 1e-6 * max(
                1, abs(float(inf["NAV"]))
            ), where
            assert abs(float(out.info.cash[i]) - inf["cash"]) < 1e-6 * max(1, abs(inf["cash"])), (
                where
            )
            assert int(out.info.net_position[i]) == inf["net_position"], where
            assert bool(out.info.is_pass_action[i]) == inf["is_pass_action"], where
            for f in ("num_trades_step", "order_step_placed", "num_rejected_step", "num_unmatched_step",
                      "num_liquidations_step", "liquidated_book_qty_step", "liquidated_adl_qty_step",
                      "adl_qty_step", "liquidation_steps_left", "num_obs_clipped_step", "fill_qty_step"):  # fmt: skip
                assert int(getattr(out.info, f)[i]) == inf[f], (where, i, f)
            for k, name in enumerate(("nav_term", "order_penalty", "trade_penalty", "drawdown_penalty",
                                      "passive_bonus", "dead_action_penalty")):  # fmt: skip
                assert abs(float(out.info.reward_terms[i, k]) - inf["reward_terms"][name]) < 1e-9, (
                    where,
                    name,
                )
            seen["liq"] += inf["num_liquidations_step"]
            seen["passes"] += bool(inf["is_pass_action"])
            seen["clipped"] += inf["num_obs_clipped_step"]
        assert bool(out.all_terminated) == term["__all__"], where
        assert bool(out.all_truncated) == trunc["__all__"], where
        assert [f"agent_{i}" for i in np.flatnonzero(np.asarray(out.agents))] == env.agents, where
        seen["steps"] += 1
        seen["term"] += sum(bool(v) for k, v in term.items() if k != "__all__")
        seen["reported"] += len(live)
        seen["fills"] += sum(int(t.acc.num_trades) for t in env.traders) - n_tape
        if m is not None:
            assert abs(float(out.fundamental) - env.exogenous.value) < 1e-9, where
    return seen


SHOCKS = {5: [(1, 19000)], 9: [(2, 26000)], 14: [(3, 18500)]}  # cash lost outside the market
BASE = {"num_of_agents": 6, "init_cash": 20000, "max_step": 30, "maintenance_margin": 0.9}


@pytest.mark.parametrize("seed", [0, 1])
def test_sequential_steps_equal_gym_cdas_through_liquidations_and_bankruptcy(seed):
    seen = _run({**BASE, "taker_fee_bps": 5, "maker_fee_bps": 1}, seed, 30, shocks=SHOCKS)
    assert seen["steps"] >= 20 and seen["fills"] > 5, seen
    assert seen["term"] >= 1 and seen["liq"] >= 1, seen


def test_batch_clearing_steps_equal_gym_cdas():
    seen = _run({**BASE, "step_clearing": "batch"}, 0, 30, shocks=SHOCKS)
    assert seen["steps"] >= 20 and seen["fills"] > 3 and seen["liq"] >= 1, seen


def test_pro_rata_matching_and_gradual_liquidation_equal_gym_cdas():
    cfg = {**BASE, "matching_rule": "pro_rata", "liquidation": "gradual_adl",
           "maintenance_margin": 0.8, "liquidation_horizon": 3}  # fmt: skip
    frozen = 0
    for seed in range(2, 8):
        seen = _run(cfg, seed, 30, shocks=SHOCKS)
        assert seen["steps"] >= 20, seen
        frozen += seen["liq"]
    assert frozen >= 3, frozen


def test_the_terminal_and_step_valuations_equal_gym_cdas():
    for terminal, step in (
        ("liquidation", "mark"),
        ("mark", "liquidation"),
        ("liquidation", "liquidation"),
    ):
        cfg = {**BASE, "max_step": 10, "terminal_valuation": terminal, "step_valuation": step,
               "taker_fee_bps": 3}  # fmt: skip
        seen = _run(cfg, 1, 12, shocks=SHOCKS)
        assert seen["steps"] == 10, (terminal, step, seen)


def test_the_background_traders_and_settlement_equal_gym_cdas():
    exo = _exo(**HOLDERS)
    exo["noise_traders"] = {**exo["noise_traders"], "count": 2}
    cfg = {**BASE, "init_cash": 20000, "max_step": 10, "exogenous": exo,
           "terminal_valuation": "settlement"}  # fmt: skip
    seen = _run(cfg, 0, 12, exo=exo, shocks={4: [(1, 19500)]})
    assert seen["steps"] == 10, seen


def test_a_replayed_book_steps_as_gym_cdas(tmp_path):
    exo = _exo(**HOLDERS)
    exo["replay"] = {"path": _csv(tmp_path / "book.csv"), "levels": 3, "price_scale": 1.0,
                     "size_scale": 1.3, "start": "first", "cash": 10**9}  # fmt: skip
    frames = ex.load_frames(exo["replay"]["path"], 3)
    cfg = {**BASE, "init_cash": 20000, "max_step": 8, "exogenous": exo}
    seen = _run(cfg, 1, 8, frames=frames, exo=exo)
    assert seen["steps"] == 8, seen
