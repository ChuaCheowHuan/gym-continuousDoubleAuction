"""The JAX account ledger equals gym-CDA's `Account` on the same fills.

A real gym-CDA book produced the fills. Each fill, each escrow for a resting order, each release
for a cancel and each mark to market was booked to a gym-CDA `Account` per owner, and the events
and the accounts after each are stored in `golden/account_runs.json` (`golden/generate_ledger.py` (tag `rllib-final`)).
Here the same events are booked to the JAX `Accounts` arrays, and after every step the money
fields must equal the stored ones to the unit: cash, cash on hold, position value, cost basis, net
position, fees paid and NAV. `entry_vwap` and `realised_pnl` come from a quotient gym-CDA keeps to
28 digits, so they are held to a bound, at the checkpoints the fixture keeps them for.
"""

from decimal import Decimal

import numpy as np
import pytest

import jax

from frozen import digest, load
from gym_continuousDoubleAuction_jax.envs.account import account as ja
from gym_continuousDoubleAuction_jax.envs.account import money

START = 1_000_000
OWNERS = 6
STEPS = 160
CHECKPOINT = 20
_trade = jax.jit(ja.book_trade)
_escrow = jax.jit(ja.escrow)
_release = jax.jit(ja.release)
_mark = jax.jit(ja.mark_to_mkt)
_peak = jax.jit(ja.update_peak)
_clear = jax.jit(ja.clear_step_counters)
EXACT = (
    "cash",
    "cash_on_hold",
    "position_val",
    "cost_basis",
    "net_position",
    "fees_paid",
    "nav",
    "prev_nav",
    "total_profit",
    "max_nav",
    "num_trades",
    "num_trades_step",
    "num_passive_fills_step",
    "fill_qty_step",
    "fill_value_step",
)
INTS = ("net_position", "num_trades", "num_trades_step", "num_passive_fills_step", "fill_qty_step")
#: key -> (seed, maker bps, taker bps, matching rule): what `golden/generate_ledger.py` (tag `rllib-final`) runs
RUNS = {
    **{
        f"free/{rule}/{seed}": (seed, "0", "0", rule)
        for rule in ("fifo", "pro_rata")
        for seed in (0, 1, 2)
    },
    **{f"fees/{seed}": (seed, "-0.5", "5.25", "fifo") for seed in (0, 1, 2)},
    **{f"conserve/{seed}": (seed, "2", "5", "fifo") for seed in (0, 1)},
}
HALF_TICK_PRICES = (201, 203, 207)
HALF_TICK_RATES = ("0.0001", "5.25", "12.3457")


def _units(x):
    return money.to_units(x)


def _exact(accs):
    return [[int(getattr(accs, f)[i]) for f in EXACT] for i in range(OWNERS)]


def _bounded(accs, stored, where, tol_vwap=200, tol_realised=20_000):
    for i, (vwap, realised) in enumerate(stored):
        assert abs(int(accs.entry_vwap[i]) - vwap) <= tol_vwap, (where, i, "vwap")
        assert abs(int(accs.realised_pnl[i]) - realised) <= tol_realised, (where, i, "realised")


def _run(key):
    seed, maker, taker, _rule = RUNS[key]
    run = load("account_runs.json")[key]
    rates_m = np.full(OWNERS, money.rate_to_units(maker), np.int64)
    rates_t = np.full(OWNERS, money.rate_to_units(taker), np.int64)
    accs = ja.reset(np.full(OWNERS, _units(START), np.int64), rates_m, rates_t)
    traded = 0
    assert len(run["steps"]) == STEPS
    for step, entry in enumerate(run["steps"]):
        where = f"{key} step {step}"
        event = entry["e"]
        if event[0] == "cancel":  # a cancel: the escrow goes back to cash
            _, owner, price, qty = event
            accs = _release(accs, owner, price, qty)
        elif event[0] == "mark":  # everyone is marked at one price
            _, price2, restart = event
            accs = _peak(_mark(accs, price2))
            if restart:  # the step ends: the per-step counters restart
                accs = _clear(accs)
        else:
            _, fills, rest = event
            for owner, side, qty, price2, is_counter in fills:
                traded += not is_counter
                accs = _trade(
                    accs, owner, side, qty, price2, is_counter, ja.MAKER if is_counter else ja.TAKER
                )
            if rest is not None:  # what rests is escrowed
                accs = _escrow(accs, *rest)
        assert digest(_exact(accs)) == entry["d"], (where, _exact(accs))
        if "a" in entry:
            _bounded(accs, entry["a"], where)
    assert _exact(accs) == run["end"]["exact"]
    _bounded(accs, run["end"]["bounded"], f"{key} end")
    return accs, traded


@pytest.mark.parametrize("key", [k for k in RUNS if k.startswith("free/")])
def test_random_fills_escrows_cancels_and_marks_match_gym_cda_without_fees(key):
    _, traded = _run(key)
    assert traded > 20


@pytest.mark.parametrize("key", [k for k in RUNS if k.startswith("fees/")])
def test_random_fills_match_gym_cda_with_fees(key):
    accs, traded = _run(key)
    assert traded > 20 and int(accs.fees_paid.sum()) != 0


@pytest.mark.parametrize("key", [k for k in RUNS if k.startswith("conserve/")])
def test_money_is_conserved_when_every_account_is_marked_at_one_price(key):
    accs, _ = _run(key)
    mark = jax.jit(ja.mark_to_mkt)(accs, 202)
    total = int(mark.nav.sum()) + int(mark.fees_paid.sum())
    assert total == int(mark.init_nav.sum()) == OWNERS * _units(START)
    assert int(mark.net_position.sum()) == 0


@pytest.mark.parametrize("price2", HALF_TICK_PRICES)
@pytest.mark.parametrize("rate", HALF_TICK_RATES)
def test_a_fee_on_a_half_tick_fill_rounds_half_to_even_and_is_exact_when_it_can_be(price2, rate):
    """A batch can clear at a half tick, and then a fee can be a half unit: the one place the
    integer ledger rounds (register entry 18). It rounds half to even, and is exact otherwise.
    gym-CDA's exact fee is stored in `ledger_cases.json`."""
    fee = Decimal(load("ledger_cases.json")["half_tick_fees"][f"{price2}/{rate}"])
    accs = ja.reset([_units(START)], [0], [money.rate_to_units(rate)])
    accs = ja.book_trade(accs, 0, ja.BID, 3, price2, False, ja.TAKER)
    exact = fee * money.UNIT
    assert int(accs.fees_paid[0]) == int(exact.to_integral_value(rounding="ROUND_HALF_EVEN"))
    assert abs(int(accs.fees_paid[0]) - exact) <= Decimal("0.5")


def test_the_peak_only_rises():
    accs = ja.reset([_units(START)], [0], [0])
    up = ja.update_peak(accs._replace(nav=accs.nav + 5))
    down = ja.update_peak(up._replace(nav=up.nav - 9))
    assert int(up.max_nav[0]) == _units(START) + 5 == int(down.max_nav[0])


# --- initial margin (issue #512, JAX only) ---------------------------------------------------------


def _margined(m="0.1", cash=1000):
    return ja.reset([_units(cash)], [0], [0], margin_units=[money.margin_to_units(m)])


def _nav_at(accs, price):
    return int(ja.mark_to_mkt(accs, 2 * price).nav[0])


def test_a_margined_long_posts_a_tenth_and_takes_the_whole_move():
    accs = ja.book_trade(
        _margined(), 0, ja.BID, 10, 200, False, ja.NONE
    )  # buy 10 @ 100 on 10% margin
    assert int(accs.cash[0]) == _units(900) and int(accs.cost_basis[0]) == _units(1000)
    assert _nav_at(accs, 100) == _units(1000) and int(
        ja.mark_to_mkt(accs, 200).position_val[0]
    ) == _units(100)
    assert _nav_at(accs, 90) == _units(900)  # a 10% fall on ten times the equity takes 100
    closed = ja.book_trade(accs, 0, ja.ASK, 10, 180, False, ja.NONE)
    assert int(closed.cash[0]) == _units(900) and int(closed.cost_basis[0]) == 0
    assert _nav_at(closed, 90) == _units(900)


def test_a_margined_short_posts_a_tenth_and_takes_the_whole_move():
    accs = ja.book_trade(_margined(), 0, ja.ASK, 10, 200, False, ja.NONE)  # sell 10 @ 100
    assert int(accs.cash[0]) == _units(900)
    assert _nav_at(accs, 100) == _units(1000) and _nav_at(accs, 110) == _units(900)
    covered = ja.book_trade(accs, 0, ja.BID, 10, 220, False, ja.NONE)
    assert int(covered.cash[0]) == _units(900) and _nav_at(covered, 110) == _units(900)


def test_a_partial_close_a_flip_and_a_resting_fill_keep_nav_at_the_fill_price():
    accs = ja.book_trade(_margined(), 0, ja.BID, 10, 200, False, ja.NONE)
    partial = ja.book_trade(accs, 0, ja.ASK, 4, 200, False, ja.NONE)
    assert _nav_at(partial, 100) == _units(1000) and int(partial.cash[0]) == _units(940)
    flipped = ja.book_trade(partial, 0, ja.ASK, 10, 200, False, ja.NONE)  # 6 closed, 4 short opened
    assert int(flipped.net_position[0]) == -4 and _nav_at(flipped, 100) == _units(1000)
    assert int(flipped.cash[0]) == _units(960)  # 10% of the 400 the short is worth is posted
    # a resting margined bid: its escrow is a tenth of its notional, and the fill spends it exactly
    rest = ja.escrow(_margined(), 0, 100, 10)
    assert int(rest.cash[0]) == _units(900) and int(rest.cash_on_hold[0]) == _units(100)
    filled = ja.book_trade(rest, 0, ja.BID, 10, 200, True, ja.MAKER)
    assert int(filled.cash_on_hold[0]) == 0 and _nav_at(filled, 100) == _units(1000)
    back = ja.release(rest, 0, 100, 10)
    assert int(back.cash[0]) == _units(1000) and int(back.cash_on_hold[0]) == 0


@pytest.mark.parametrize("seed", [0, 1, 2])
def test_full_margin_is_the_ledger_it_always_was(seed):
    rng = np.random.default_rng(seed)
    plain = ja.reset([_units(10_000)] * 2, [0, 0], [money.rate_to_units("5")] * 2)
    full = ja.reset(
        [_units(10_000)] * 2, [0, 0], [money.rate_to_units("5")] * 2, margin_units=[money.UNIT] * 2
    )
    for _ in range(40):
        i, side, q, p2 = (
            int(rng.integers(2)),
            int(rng.integers(2)),
            int(rng.integers(1, 6)),
            int(rng.integers(150, 250)),
        )
        c = bool(rng.integers(2))
        plain = ja.book_trade(plain, i, side, q, p2, c, ja.TAKER)
        full = ja.book_trade(full, i, side, q, p2, c, ja.TAKER)
        mark = int(rng.integers(150, 250))
        plain, full = ja.mark_to_mkt(plain, mark), ja.mark_to_mkt(full, mark)
    for f in plain._fields:
        assert np.array_equal(np.asarray(getattr(plain, f)), np.asarray(getattr(full, f))), f


@pytest.mark.parametrize("bad", ["0", "-0.1", "1.5", "0.123456789"])
def test_a_margin_outside_zero_to_one_or_finer_than_the_scale_is_refused(bad):
    with pytest.raises(ValueError, match="initial_margin"):
        money.margin_to_units(bad)
    assert (
        money.margin_to_units("1") == money.UNIT
        and money.margin_to_units("0.1") == money.UNIT // 10
    )
