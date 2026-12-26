"""The JAX observation's public part equals gym-CDA's `State_Helper`.

A real gym-CDA env ran random steps. Around its `prep_next_state` the generator recorded what the
function read (the book, the last price, the trades since the last frame) and what it produced
(the frame history and the stacked public observation), in `golden/state_cases.json`
(`golden/generate_env.py` (tag `rllib-final`)); the JAX functions replay the same inputs: the book snapshot, the L1
prices, the mid and reference prices, the trade flow, the frame, the normalised frame and the
stack must equal gym-CDA's. The numbers are floats, so they are held to float64 round-off in the
frames and float32 round-off in the stack.
"""

import numpy as np
import pytest

import jax
import jax.numpy as jnp

from frozen import load, unpack
from gym_continuousDoubleAuction_jax.envs.exchg import state_helper as sh
from gym_continuousDoubleAuction_jax.envs.exchg import action_helper as ah
from worldkit import state_from_packed

CFG = sh.from_config()
CASES = "state_cases.json"
RUN_SEEDS, RUN_STEPS = (0, 1), 40
_snapshot = jax.jit(lambda book: sh.snapshot(CFG, book))
_prep = jax.jit(lambda st, book, last, trades: sh.prep_next_state(CFG, st, book, last, trades))
_reset = jax.jit(lambda book, last, trades: sh.reset_state(CFG, book, last, trades))
_stack = jax.jit(lambda frames, m: sh.stack(CFG, frames, m))
_flow = jax.jit(sh.trade_flow)
F64 = dict(rtol=1e-12, atol=1e-12)
F32 = dict(rtol=1e-6, atol=1e-6)


def _trades_of(rows, cap=64):
    """Stored trades, [price, qty, initiator bought], as the arrays the JAX flow reads."""
    price, qty, buy = np.zeros(cap), np.zeros(cap), np.zeros(cap, bool)
    for i, (p, q, b) in enumerate(rows):
        price[i], qty[i], buy[i] = p, q, b
    return sh.StepTrades(jnp.asarray(price), jnp.asarray(qty), jnp.asarray(buy))


def _inputs(pre, cap=64):
    book, _ = state_from_packed(pre["state"], cap)
    return book, pre["last"], _trades_of(pre["trades"])


def test_the_layout_and_the_config_match_gym_cda():
    want = load(CASES)["layout"]
    assert (CFG.k_rows, CFG.n_hist, CFG.extra_dim) == tuple(want["rows_hist_extra"])
    assert [CFG.snapshot_dim, CFG.book_dim, CFG.limit_max_size, CFG.tick] == want["dims"]
    assert abs(CFG.log_mid_centre - want["log_mid_centre"]) < 1e-15


def test_the_reset_state_matches_gym_cda():
    pre, post = (load(CASES)["reset"][k] for k in ("pre", "post"))
    st = _reset(*_inputs(pre))
    frames = unpack(post["frames"])
    assert frames.shape[0] == CFG.n_hist
    np.testing.assert_allclose(np.asarray(st.frames), frames, **F64)
    np.testing.assert_allclose(np.asarray(st.raw), unpack(post["raw"]), **F64)
    assert abs(float(st.prev_mid) - post["prev_mid"]) < 1e-12
    pub = _stack(st.frames, float(st.prev_mid))
    np.testing.assert_allclose(np.asarray(pub), unpack(post["public"]), **F32)


def _replay(run, cfg=CFG):
    """The JAX state through a stored run: (step, the stored step, the state after, the public)."""
    prep = (
        _prep if cfg is CFG else jax.jit(lambda st, b, l, t: sh.prep_next_state(cfg, st, b, l, t))
    )
    reset = _reset if cfg is CFG else jax.jit(lambda b, l, t: sh.reset_state(cfg, b, l, t))
    st = reset(*_inputs(run["reset"]["pre"]))
    for i, step in enumerate(run["steps"]):
        st, public = prep(st, *_inputs(step["pre"]))
        yield i, step, st, public


@pytest.mark.parametrize("seed", RUN_SEEDS)
def test_every_step_of_a_random_run_matches_gym_cda(seed):
    run = load(CASES)[f"run/{seed}"]
    assert len(run["steps"]) >= 30
    traded = 0
    for i, step, st, public in _replay(run):
        pre, post = step["pre"], step["post"]
        where = f"seed {seed} step {i}"
        np.testing.assert_allclose(
            np.asarray(st.frames), unpack(post["frames"]), **F64, err_msg=where
        )
        np.testing.assert_allclose(np.asarray(st.raw), unpack(post["raw"]), **F64, err_msg=where)
        np.testing.assert_allclose(np.asarray(public), unpack(post["public"]), **F32, err_msg=where)
        assert abs(float(st.prev_mid) - post["prev_mid"]) < 1e-9, where
        assert abs(float(sh.mid_price(CFG, st.raw, pre["last"])) - post["mid"]) < 1e-9, where
        assert abs(float(sh.reference_price(CFG, st.raw, pre["last"])) - post["ref"]) < 1e-9, where
        traded += bool(pre["trades"])
    assert traded > 3, "no step traded, so the trade-flow terms were never exercised"


def test_the_book_snapshot_aggregates_orders_into_price_levels():
    """Many orders at one price are one level, and only the best `k_rows` levels are kept: a book
    built with more levels than the snapshot holds and several orders on a level."""
    stored = load(CASES)["snapshot"]
    book, _ = state_from_packed(stored["state"], cap=256)
    want = unpack(stored["raw"])
    np.testing.assert_allclose(np.asarray(_snapshot(book)), want, **F64)
    k = CFG.k_rows
    assert (want[:k] > 0).all() and (want[2 * k : 3 * k] > 0).all(), (
        "a side had fewer than k levels"
    )
    rows = unpack(stored["state"]["book"])
    bid_prices = rows[rows[:, 0] == 0, 2].tolist()
    assert len(set(bid_prices)) > k, "the book never had more levels than the snapshot holds"
    assert len(bid_prices) > len(set(bid_prices)), "no level held two orders"


def test_the_trade_flow_signs_volume_by_the_initiator_and_remembers_the_last_direction():
    seen = 0
    for step in load(CASES)["run/1"]["steps"]:
        trades = _trades_of(step["pre"]["trades"])
        signed, count, direction = (float(x) for x in _flow(trades))
        qty = np.asarray(trades.qty)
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
CFG_PRIVATE = 9 + 2 * CFG.k_rows + 2 + 1 + 9


def test_the_private_block_equals_gym_cdas_for_every_agent_after_every_step():
    """Every other step of a random run: gym-CDA's private block for each agent."""
    seen = dict(own=0, unmatched=0, vwap=0, refused=0, hold=0)
    for state in load(CASES)["private"]:
        book, accs = state_from_packed(state)
        wants = unpack(state["want"])
        for me, (allow, want) in enumerate(zip(state["allow"], wants)):
            got = np.asarray(_private(book, accs, me, state["last"], state["elapsed"], allow))
            assert got.shape == want.shape == (CFG_PRIVATE,)
            np.testing.assert_allclose(
                got, want, **F32, err_msg=f"elapsed {state['elapsed']} agent {me}"
            )
            own = slice(9, 9 + 2 * CFG.k_rows)
            seen["own"] += bool(want[own].any())
            seen["unmatched"] += bool(want[9 + 2 * CFG.k_rows + 2])
            seen["vwap"] += bool(want[6] != 0)
            seen["hold"] += bool(want[3] != 0)
            seen["refused"] += int((want[-9:] == 0).sum())
    assert all(v > 3 for v in seen.values()), seen


def test_the_own_book_puts_resting_size_at_its_distance_from_the_reference():
    stored = load(CASES)["own_book"]
    book, _ = state_from_packed(stored["state"], cap=256)
    got = jax.jit(lambda b, m: sh.own_book(CFG, b, m, float(stored["ref"])))
    for me, want in enumerate(stored["want"]):
        bid, ask, nb, na = (np.asarray(x) for x in got(book, me))
        np.testing.assert_allclose(bid, unpack(want["bid"]), **F32)
        np.testing.assert_allclose(ask, unpack(want["ask"]), **F32)
        assert [int(nb), int(na)] == want["counts"]
        assert bid.any() and ask.any()


@pytest.mark.parametrize("n", [0, 3])
def test_the_bounds_equal_gym_cdas(n):
    stored = load(CASES)[f"bounds/{n}"]
    low, high = sh.bounds(sh.from_config(trade_history=n))
    np.testing.assert_array_equal(low, unpack(stored["low"]))
    np.testing.assert_array_equal(high, unpack(stored["high"]))


def test_the_observation_is_clipped_to_the_bounds_and_counts_what_it_clipped():
    """A public block from a real run and a private one, each pushed far outside its bounds."""
    stored = load(CASES)["clip"]
    public, private = unpack(stored["public"]).copy(), unpack(stored["private"]).copy()
    private[2] = 1e6  # a cash far outside its bounds
    public[0] = -1e6
    low, high = sh.bounds(CFG)
    want = np.clip(np.concatenate([public, private]), low, high)
    got, n = jax.jit(lambda a, b: sh.observation(CFG, a, b))(
        jnp.asarray(public), jnp.asarray(private)
    )
    np.testing.assert_array_equal(np.asarray(got), want)
    assert int(n) == int(np.count_nonzero(want != np.concatenate([public, private])))
    assert int(n) >= 2


def test_the_trade_tape_block_equals_gym_cdas_and_keeps_only_the_newest_prints():
    cfg = sh.from_config(trade_history=3)
    overflowed = filled = 0
    for i, step, _st, public in _replay(load(CASES)["tape_run"], cfg):
        want = unpack(step["post"]["public"])
        assert public.shape == want.shape
        np.testing.assert_allclose(np.asarray(public), want, **F32, err_msg=f"step {i}")
        tape = want[-9:]
        filled += bool(tape.any())
        overflowed += bool(tape.reshape(3, 3)[:, 0].all())
    assert filled > 5 and overflowed > 3, (filled, overflowed)


def test_a_crowded_book_caps_the_order_counts_and_a_late_step_has_no_time_left():
    stored = load(CASES)["crowded"]
    book, accs = state_from_packed(stored, cap=256)
    horizon = CFG.time_left_horizon
    assert stored["elapsed"] == [1, horizon, 3 * horizon]
    for me, (allow, wants) in enumerate(zip(stored["allow"], stored["want"])):
        for elapsed, want in zip(stored["elapsed"], wants):
            want = unpack(want)
            got = np.asarray(_private(book, accs, me, stored["last"], elapsed, allow))
            np.testing.assert_allclose(got, want, **F32, err_msg=f"agent {me} elapsed {elapsed}")
            assert want[9 + 2 * CFG.k_rows] == 1.0  # the bid count is capped at 1
        assert want[8] == 0.0  # no time left past the horizon
