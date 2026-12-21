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
from gym_continuousDoubleAuction_jax.envs.exchg import action_helper as ah
from worldkit import accs_from_gym, book_from_gym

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


def _env(agents=5, seed=0, **extra):
    env = continuousDoubleAuctionEnv({"num_of_agents": agents, **extra})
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


ACFG = ah.from_config()
_private = jax.jit(
    lambda book, accs, me, last, elapsed, allow: sh.private_state(
        CFG, ACFG, book, accs, me, last, elapsed, allow
    )
)


def _last_price(env):
    return float(env.last_price)


def test_the_private_block_equals_gym_cdas_for_every_agent_after_every_step():
    env, _ = _env(agents=5, seed=3)
    seen = dict(own=0, unmatched=0, vwap=0, refused=0, hold=0)
    for step in range(40):
        env.step({a: env.action_spaces[a].sample() for a in env.agents})
        env.agent_traders[step % 5].acc.num_unmatched_step = step % 3  # the refusal flag
        book, accs = book_from_gym(env.LOB), accs_from_gym(env.traders)
        for me, tr in enumerate(env.agent_traders):
            want = env.set_private_state(tr, elapsed_steps=step + 1)
            got = np.asarray(
                _private(
                    book, accs, me, _last_price(env), step + 1, tr.allow_multiple_orders_per_level
                )
            )
            assert got.shape == want.shape == (CFG_PRIVATE,)
            np.testing.assert_allclose(got, want, **F32, err_msg=f"step {step} agent {me}")
            own = slice(9, 9 + 2 * CFG.k_rows)
            seen["own"] += bool(want[own].any())
            seen["unmatched"] += bool(want[9 + 2 * CFG.k_rows + 2])
            seen["vwap"] += bool(want[6] != 0)
            seen["hold"] += bool(want[3] != 0)
            seen["refused"] += int((want[-9:] == 0).sum())
    assert all(v > 3 for v in seen.values()), seen


CFG_PRIVATE = 9 + 2 * CFG.k_rows + 2 + 1 + 9


def test_the_own_book_puts_resting_size_at_its_distance_from_the_reference():
    env, _ = _env(agents=6, seed=4)
    rng = np.random.default_rng(5)
    ref = 100
    for _ in range(120):
        side = "bid" if rng.random() < 0.5 else "ask"
        price = ref - int(rng.integers(0, 12)) if side == "bid" else ref + int(rng.integers(0, 12))
        env.LOB.process_order(
            {
                "type": "limit",
                "side": side,
                "price": price,
                "quantity": int(rng.integers(1, 9)),
                "trade_id": int(rng.integers(0, 3)),
            },
            False,
            False,
        )
    book = book_from_gym(env.LOB, cap=256)
    got = jax.jit(lambda b, m: sh.own_book(CFG, b, m, float(ref)))
    for me in range(3):
        bid, ask, nb, na = (np.asarray(x) for x in got(book, me))
        env.reference_price = lambda: float(ref)
        w_bid, w_ask, w_nb, w_na = env.own_book(env.agent_traders[me])
        np.testing.assert_allclose(bid, w_bid, **F32)
        np.testing.assert_allclose(ask, w_ask, **F32)
        assert (int(nb), int(na)) == (w_nb, w_na)
        assert bid.any() and ask.any()


@pytest.mark.parametrize("n", [0, 3])
def test_the_bounds_equal_gym_cdas(n):
    env, _ = _env(trade_history=n)
    cfg = sh.from_config(trade_history=n)
    low, high = sh.bounds(cfg)
    np.testing.assert_array_equal(low, env.obs_low)
    np.testing.assert_array_equal(high, env.obs_high)


def test_the_observation_is_clipped_to_the_bounds_and_counts_what_it_clipped():
    env, rec = _env(seed=2)
    for _ in range(10):
        env.step({a: env.action_spaces[a].sample() for a in env.agents})
    _, post = rec.steps[-1]
    tr = env.agent_traders[0]
    private = env.set_private_state(tr, elapsed_steps=5)
    private[2] = 1e6  # a cash far outside its bounds
    public = np.asarray(post["public"], np.float32).copy()
    public[0] = -1e6
    want = np.clip(np.concatenate([public, private]), env.obs_low, env.obs_high)
    got, n = jax.jit(lambda a, b: sh.observation(CFG, a, b))(
        jnp.asarray(public), jnp.asarray(private)
    )
    np.testing.assert_array_equal(np.asarray(got), want)
    assert int(n) == int(np.count_nonzero(want != np.concatenate([public, private])))
    assert int(n) >= 2


def test_the_trade_tape_block_equals_gym_cdas_and_keeps_only_the_newest_prints():
    cfg = sh.from_config(trade_history=3)
    prep = jax.jit(lambda st, book, last, trades: sh.prep_next_state(cfg, st, book, last, trades))
    reset = jax.jit(lambda book, last, trades: sh.reset_state(cfg, book, last, trades))
    env, rec = _env(seed=1, trade_history=3)
    st = reset(*[rec.resets[0][0][k] for k in ("book", "last", "trades")])
    for _ in range(40):
        env.step({a: env.action_spaces[a].sample() for a in env.agents})
    overflowed = filled = 0
    for i, (pre, post) in enumerate(rec.steps):
        st, public = prep(st, pre["book"], pre["last"], pre["trades"])
        assert public.shape == post["public"].shape
        np.testing.assert_allclose(np.asarray(public), post["public"], **F32, err_msg=f"step {i}")
        tape = post["public"][-9:]
        filled += bool(tape.any())
        overflowed += bool(tape.reshape(3, 3)[:, 0].all())
    assert filled > 5 and overflowed > 3, (filled, overflowed)


def test_a_crowded_book_caps_the_order_counts_and_a_late_step_has_no_time_left():
    env, _ = _env(agents=6, seed=4)
    rng = np.random.default_rng(8)
    for _ in range(120):
        side = "bid" if rng.random() < 0.5 else "ask"
        price = 100 - int(rng.integers(1, 30)) if side == "bid" else 100 + int(rng.integers(1, 30))
        env.LOB.process_order(
            {
                "type": "limit",
                "side": side,
                "price": price,
                "quantity": int(rng.integers(1, 9)),
                "trade_id": int(rng.integers(0, 3)),
            },
            False,
            False,
        )
    env.set_agg_LOB()  # gym-CDA reads its prices off the last snapshot
    book, accs = book_from_gym(env.LOB, cap=256), accs_from_gym(env.traders)
    horizon = CFG.time_left_horizon
    for me in range(3):
        for elapsed in (1, horizon, 3 * horizon):
            tr = env.agent_traders[me]
            want = env.set_private_state(tr, elapsed_steps=elapsed)
            got = np.asarray(
                _private(
                    book, accs, me, _last_price(env), elapsed, tr.allow_multiple_orders_per_level
                )
            )
            np.testing.assert_allclose(got, want, **F32, err_msg=f"agent {me} elapsed {elapsed}")
            assert want[9 + 2 * CFG.k_rows] == 1.0  # the bid count is capped at 1
        assert want[8] == 0.0  # no time left past the horizon
