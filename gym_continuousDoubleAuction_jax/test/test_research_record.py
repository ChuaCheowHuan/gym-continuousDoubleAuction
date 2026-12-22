"""The exchange's record of an episode and the instruments over it (7g-ii), against `cda_selfplay` on recorded episodes.

Each recorded episode (three learning seats, random seats, seats sitting out, ranges) is replayed in the exchange from the research market's reset key
with its actions, arrival orders and step keys. The final record, the accounts as the instruments read them, and every instrument's output
(accounting, attribution, census cells, stylized facts, trade floor) must be the research market's.
"""

import json
from pathlib import Path

import numpy as np
import pytest

import jax
import jax.numpy as jnp

from gym_continuousDoubleAuction_jax.envs.continuousDoubleAuction_env import (
    continuousDoubleAuctionEnv,
)
from gym_continuousDoubleAuction_jax.envs.exchg import exchg_helper as xh
from gym_continuousDoubleAuction_jax.envs.research import action as ra
from gym_continuousDoubleAuction_jax.envs.research import overlay as ro
from gym_continuousDoubleAuction_jax.train import instruments as ins

FIXTURE = json.loads(
    (Path(__file__).resolve().parent / "golden" / "research_record.json").read_text()
)["episodes"]
SEAT_KEYS = (
    "random_seats",
    "random_seats_min",
    "random_order_prob_max",
    "random_max_size",
    "random_max_offset",
)


def _hex(values):
    return np.asarray([float.fromhex(v) for v in values], np.float64)


def _num(values):
    return np.asarray(
        [np.nan if v == "nan" else np.inf if v == "inf" else v for v in values], np.float64
    )


def _env(case):
    seats = {
        ("learning_min" if k == "learning_seats_min" else k): v
        for k, v in case["config"].items()
        if k in SEAT_KEYS + ("learning_seats_min",)
    }
    config = {
        "num_of_agents": 3, "init_cash": 1_000_000, "max_step": 40, "max_step_min": 40, "max_step_max": 40,
        "initial_price_min": 1000, "initial_price_max": 1000, "maker_fee_bps": 40, "taker_fee_bps": 80,
        "research": {"action": {}, "need": {}, "seats": seats, "value": {}, "instruments": {}, "ranges": case["ranges"]},
    }  # fmt: skip
    return continuousDoubleAuctionEnv(config)


def _replay(case):
    env = _env(case)
    state, _ = xh.reset_from(
        env.cfg, None, 1000.0, 40, 0.0, res_key=jnp.asarray(case["reset_key"], jnp.uint32)
    )
    active = np.asarray(state.res.active)
    step = jax.jit(
        lambda s, a, o, rk, cfg=env.cfg: xh.step_core(cfg, s, a, o, None, None, res_key=rk)
    )
    for row in case["steps"]:
        acts = np.asarray(row["actions"])
        action = ra.Action(*(jnp.asarray(acts[:, j], jnp.int32) for j in range(3)))
        perm = np.asarray(row["order"])
        order = perm[np.argsort(~active[perm], kind="stable")]
        state, _ = step(
            state, action, jnp.asarray(order, jnp.int32), jnp.asarray(row["key"], jnp.uint32)
        )
    return env, state


@pytest.fixture(scope="module")
def replayed():
    return [(case, *_replay(case)) for case in FIXTURE]


def test_the_record_and_the_instruments_match_the_research_market_on_recorded_episodes(replayed):
    cells = set()
    for case, env, state in replayed:
        ep = ins.snapshot(env.cfg, state)
        T = case["rec_shapes"]["mid_hist"][0]
        where = (case["config"], case["ranges"])
        for name, want in case["rec"].items():
            got = np.asarray(getattr(ep.rec, name))
            if name in ("mid_hist", "imb_hist", "trades_hist"):
                got = got[:T]
            want = _hex(want).reshape(case["rec_shapes"][name])
            np.testing.assert_allclose(got, want, rtol=2e-5, atol=2e-3, err_msg=f"{name} {where}")
        f = case["final"]
        assert (int(ep.t), int(ep.trades)) == (f["t"], f["trades"]), where
        assert (
            ep.pos.tolist() == f["pos"]
            and ep.cap.tolist() == f["cap"]
            and ep.active.tolist() == f["active"]
        ), where
        assert (
            ep.has_target.tolist() == f["has_target"][: len(ep.has_target)]
            and ep.target.tolist() == f["target"]
        ), where
        np.testing.assert_allclose(
            ep.cash, _hex(f["cash"]), rtol=2e-6, atol=0.05, err_msg=str(where)
        )
        np.testing.assert_allclose(
            ep.fees_paid, _hex(f["fees"]), rtol=2e-6, atol=0.02, err_msg=str(where)
        )
        want = case["instruments"]
        assert ins.accounting_residual(ep) < 0.1 and want["residual"] < 0.1
        ins.check_accounting(ep)
        ins.check_positions(ep)
        att = ins.attribution(ep)
        for name, values in want["attribution"].items():
            np.testing.assert_allclose(
                getattr(att, name).reshape(-1),
                _hex(values),
                rtol=2e-4,
                atol=0.2,
                err_msg=f"{name} {where}",
            )
        cen = ins.census(ep, 3)
        for name, values in want["census"].items():
            got = np.asarray(getattr(cen, name), float).reshape(-1)
            if name == "cell":
                assert got.tolist() == _num(values).tolist(), where
            else:
                np.testing.assert_allclose(
                    got,
                    _num(values),
                    rtol=2e-4,
                    atol=2e-4,
                    equal_nan=True,
                    err_msg=f"{name} {where}",
                )
        cells |= set(cen.cell.tolist())
        facts = ins.market_facts(ep)
        for name, v in want["facts"].items():
            np.testing.assert_allclose(
                facts[name],
                _num([v])[0],
                rtol=2e-3,
                atol=2e-3,
                equal_nan=True,
                err_msg=f"{name} {where}",
            )
        rate, ok = ins.trade_floor(ep, 3)
        np.testing.assert_allclose(rate, _num([want["trade_floor"][0]])[0], rtol=1e-6)
        assert bool(ok) == want["trade_floor"][1]
        assert [bool(b) for b in (ins.rule_pnl_alarm(att, i) for i in range(len(ep.pos)))] == want[
            "rule_alarm"
        ], where
    assert cells >= {
        ins.MAKER,
        ins.INFORMED,
        ins.OTHER,
        ins.SAT_OUT,
    }  # the recorded episodes have a seat in each of these cells


def test_the_record_needs_the_action_overlay_and_takes_no_settings():
    with pytest.raises(ValueError, match="needs the action overlay"):
        ro.from_config({"instruments": {}})
    with pytest.raises(ValueError, match="takes no settings"):
        ro.from_config({"action": {}, "instruments": {"x": 1}})
    assert (
        ro.from_config({"action": {}, "instruments": {}}).instruments
        and not ro.from_config({"action": {}}).instruments
    )


def test_a_snapshot_needs_the_record_and_a_batch_of_states_snapshots_together():
    env = continuousDoubleAuctionEnv({"num_of_agents": 3, "research": {"action": {}}})
    state, _, _ = env.reset(jax.random.PRNGKey(0))
    with pytest.raises(ValueError, match="research.instruments"):
        ins.snapshot(env.cfg, state)
    env = continuousDoubleAuctionEnv(
        {
            "num_of_agents": 3,
            "init_cash": 1_000_000,
            "research": {"action": {}, "instruments": {}, "seats": {}},
        }
    )
    states = jax.vmap(lambda k: env.reset(k)[0])(jax.random.split(jax.random.PRNGKey(1), 3))
    step = jax.jit(jax.vmap(env.step))
    for t in range(8):
        keys = jax.random.split(jax.random.PRNGKey(t), 3)
        states, _ = step(
            states,
            jax.vmap(env.sample_action)(keys),
            jax.random.split(jax.random.PRNGKey(50 + t), 3),
        )
    ep = ins.snapshot(env.cfg, states)
    assert ep.pos.shape == (3, 5) and ep.rec.flow_q.shape[0] == 3 and ep.t.tolist() == [8, 8, 8]
    ins.check_accounting(ep)
    assert ins.census(ep, 3).cell.shape == (3, 5) and (ins.accounting_residual(ep) < 0.1).all()


def test_the_alarms_raise_on_broken_books():
    from types import SimpleNamespace as NS

    def book(**over):
        base = dict(
            pos=np.zeros((2, 3)),
            cash=np.zeros((2, 3)),
            fees_paid=np.zeros((2, 3)),
            rec=NS(flow_n=np.zeros((2, 3, 3))),
            cap=np.full((2, 3), 5),
        )
        return NS(**{**base, **over})

    ins.check_accounting(book())
    ins.check_positions(book())
    with pytest.raises(ins.AccountingAlarm, match="1 market"):
        ins.check_accounting(
            book(pos=np.array([[1, 0, 0], [0, 0, 0]]))
        )  # positions do not sum to zero
    with pytest.raises(ins.AccountingAlarm, match="1 market"):
        ins.check_accounting(book(cash=np.array([[5.0, 0, 0], [0, 0, 0]])))  # money appeared
    ins.check_accounting(book(cash=np.array([[0.5, 0, 0], [0, 0, 0]])))  # within the tolerance
    traded = book(cash=np.array([[5.0, 0, 0], [0, 0, 0]]), rec=NS(flow_n=np.full((2, 3, 3), 1e7)))
    ins.check_accounting(traded)  # a large notional widens the tolerance
    with pytest.raises(ins.PositionAlarm, match="2 seat"):
        ins.check_positions(book(pos=np.array([[6, -6, 0], [5, -5, 0]])))
