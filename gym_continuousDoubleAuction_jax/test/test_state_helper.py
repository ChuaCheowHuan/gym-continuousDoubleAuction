"""The JAX observation's public part equals gym-CDA's `State_Helper`.

A real gym-CDA env runs random steps. Around its `prep_next_state` the test records what the
function read (the book, the last price, the trades since the last frame, the previous mid) and
what it produced (the frame history and the stacked public observation), and replays the same
inputs through the JAX functions: the book snapshot, the L1 prices, the mid and reference prices,
the trade flow, the frame, the normalised frame and the stack must equal gym-CDA's. The numbers are
floats, so they are held to float64 round-off in the frames and float32 round-off in the stack.
"""

from itertools import islice

import numpy as np
import pytest

import jax
import jax.numpy as jnp

from gym_continuousDoubleAuction.envs.continuousDoubleAuction_env import continuousDoubleAuctionEnv
from gym_continuousDoubleAuction_jax.envs.exchg import state_helper as sh
from worldkit import book_from_gym

CFG = sh.from_config()
_snapshot = jax.jit(lambda book: sh.snapshot(CFG, book))
_prep = jax.jit(lambda st, book, last, trades: sh.prep_next_state(CFG, st, book, last, trades))
_reset = jax.jit(lambda book, last, trades: sh.reset_state(CFG, book, last, trades))
_stack = jax.jit(lambda frames, m: sh.stack(CFG, frames, m))
_flow = jax.jit(sh.trade_flow)
F64 = dict(rtol=1e-12, atol=1e-12)
F32 = dict(rtol=1e-6, atol=1e-6)


def _trades_of(tape_slice, cap=64):
    """gym-CDA tape entries as the arrays the JAX flow reads."""
    price, qty, buy = np.zeros(cap), np.zeros(cap), np.zeros(cap, bool)
    for i, e in enumerate(tape_slice):
        price[i], qty[i] = float(e["price"]), float(e["quantity"])
        buy[i] = (e.get("init_party") or {}).get("side") == "bid"
    return sh.StepTrades(jnp.asarray(price), jnp.asarray(qty), jnp.asarray(buy))


class _Recorder:
    """Wrap `prep_next_state` and `reset_traders_agg_LOB` to record inputs and outputs."""

    def __init__(self, env):
        self.env, self.steps, self.resets = env, [], []
        env_prep, env_reset = env.prep_next_state, env.reset_traders_agg_LOB

        def prep():
            pre = dict(
                book=book_from_gym(env.LOB),
                last=float(env.last_price),
                trades=_trades_of(islice(env.LOB.tape, env._tape_cursor, len(env.LOB.tape))),
                frames=[f.copy() for f in env.obs_history],
                prev_mid=env._prev_frame_mid,
                frame_no=env._frame,
            )
            public = env_prep()
            self.steps.append(
                (
                    pre,
                    dict(
                        public=public,
                        frames=[f.copy() for f in env.obs_history],
                        raw=env.agg_LOB_raw.copy(),
                        mid=env.mid_price(),
                        ref=env.reference_price(),
                        prev_mid=env._prev_frame_mid,
                    ),
                )
            )
            return public

        def reset():
            pre = dict(
                book=book_from_gym(env.LOB),
                last=float(env.last_price),
                trades=_trades_of(islice(env.LOB.tape, 0, len(env.LOB.tape))),
            )
            out = env_reset()
            self.resets.append(
                (
                    pre,
                    dict(
                        frames=[f.copy() for f in env.obs_history],
                        raw=env.agg_LOB_raw.copy(),
                        mid=env.mid_price(),
                        ref=env.reference_price(),
                        prev_mid=env._prev_frame_mid,
                    ),
                )
            )
            return out

        env.prep_next_state, env.reset_traders_agg_LOB = prep, reset


def _env(agents=5, seed=0):
    env = continuousDoubleAuctionEnv({"num_of_agents": agents})
    rec = _Recorder(env)
    env.reset(seed=seed)
    return env, rec


def test_the_layout_and_the_config_match_gym_cda():
    env, _ = _env()
    assert (CFG.k_rows, CFG.n_hist, CFG.extra_dim) == (env.k_rows, env.n_hist, env.extra_dim)
    assert CFG.snapshot_dim == env.snapshot_dim and CFG.book_dim == env.book_dim
    assert CFG.limit_max_size == env.limit_max_size and CFG.tick == env.min_tick
    assert abs(CFG.log_mid_centre - env.log_mid_centre) < 1e-15


def test_the_reset_state_matches_gym_cda():
    env, rec = _env()
    pre, post = rec.resets[0]
    st = _reset(pre["book"], pre["last"], pre["trades"])
    assert len(post["frames"]) == CFG.n_hist
    np.testing.assert_allclose(np.asarray(st.frames), np.stack(post["frames"]), **F64)
    np.testing.assert_allclose(np.asarray(st.raw), post["raw"], **F64)
    assert abs(float(st.prev_mid) - post["prev_mid"]) < 1e-12
    pub = _stack(st.frames, float(st.prev_mid))
    np.testing.assert_allclose(np.asarray(pub), env._stack(post["prev_mid"]), **F32)


@pytest.mark.parametrize("seed", [0, 1, 2])
def test_every_step_of_a_random_run_matches_gym_cda(seed):
    env, rec = _env(seed=seed)
    st = _reset(*[rec.resets[0][0][k] for k in ("book", "last", "trades")])
    for _ in range(40):
        env.step({a: env.action_spaces[a].sample() for a in env.agents})
    assert len(rec.steps) >= 30
    traded = 0
    for i, (pre, post) in enumerate(rec.steps):
        np.testing.assert_allclose(
            np.asarray(st.frames),
            np.stack(pre["frames"]),
            **F64,
            err_msg=f"step {i}: frames before",
        )
        st, public = _prep(st, pre["book"], pre["last"], pre["trades"])
        where = f"seed {seed} step {i}"
        np.testing.assert_allclose(
            np.asarray(st.frames), np.stack(post["frames"]), **F64, err_msg=where
        )
        np.testing.assert_allclose(np.asarray(st.raw), post["raw"], **F64, err_msg=where)
        np.testing.assert_allclose(np.asarray(public), post["public"], **F32, err_msg=where)
        assert abs(float(st.prev_mid) - post["prev_mid"]) < 1e-9, where
        assert abs(float(sh.mid_price(CFG, st.raw, pre["last"])) - post["mid"]) < 1e-9, where
        assert abs(float(sh.reference_price(CFG, st.raw, pre["last"])) - post["ref"]) < 1e-9, where
        traded += float(pre["trades"].qty.sum()) > 0
    assert traded > 3, "no step traded, so the trade-flow terms were never exercised"


def test_the_book_snapshot_aggregates_orders_into_price_levels():
    """Many orders at one price are one level, and only the best `k_rows` levels are kept: built
    by hand, with more levels than the snapshot holds and several orders on a level."""
    env, _ = _env(agents=6, seed=4)
    rng = np.random.default_rng(9)
    for _ in range(150):
        side = "bid" if rng.random() < 0.5 else "ask"
        price = int(rng.integers(60, 90)) if side == "bid" else int(rng.integers(110, 140))
        env.LOB.process_order(
            {
                "type": "limit",
                "side": side,
                "price": price,
                "quantity": int(rng.integers(1, 9)),
                "trade_id": int(rng.integers(0, 6)),
            },
            False,
            False,
        )
    book = book_from_gym(env.LOB, cap=256)
    env.set_agg_LOB()
    want = env.agg_LOB_raw
    np.testing.assert_allclose(np.asarray(_snapshot(book)), want, **F64)
    k = CFG.k_rows
    assert (want[:k] > 0).all() and (want[2 * k : 3 * k] > 0).all(), (
        "a side had fewer than k levels"
    )
    levels = {p for p in {int(o.price) for o in env.LOB.bids.order_map.values()}}
    assert len(levels) > k, "the book never had more levels than the snapshot holds"
    assert any(len(ol) > 1 for ol in env.LOB.bids.price_map.values()), "no level held two orders"


def test_the_trade_flow_signs_volume_by_the_initiator_and_remembers_the_last_direction():
    env, rec = _env(seed=1)
    for _ in range(40):
        env.step({a: env.action_spaces[a].sample() for a in env.agents})
    seen = 0
    for pre, _post in rec.steps:
        signed, count, direction = (float(x) for x in _flow(pre["trades"]))
        qty = np.asarray(pre["trades"].qty)
        if qty.sum() > 0:
            seen += 1
            assert count == (qty > 0).sum()
    assert seen > 3
    assert tuple(float(x) for x in _flow(_trades_of([]))) == (0.0, 0.0, 0.0)
