"""The JAX account ledger equals gym-CDA's `Account` on the same fills.

A real gym-CDA book produces the fills. Each fill, each escrow for a resting order, each release
for a cancel and each mark to market is applied to a gym-CDA `Account` per owner and to the JAX
`Accounts` arrays, and after every step the money fields must be equal to the unit: cash, cash on
hold, position value, cost basis, net position, fees paid and NAV. `entry_vwap` and
`realised_pnl` come from a quotient gym-CDA keeps to 28 digits, so they are held to a bound.
"""

from decimal import Decimal

import numpy as np
import pytest

import jax

from gym_continuousDoubleAuction.envs.account.account import Account
from gym_continuousDoubleAuction.envs.orderbook.orderbook import OrderBook
from gym_continuousDoubleAuction_jax.envs.account import account as ja
from gym_continuousDoubleAuction_jax.envs.account import money

START = 1_000_000
OWNERS = 6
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


def _units(x):
    return money.to_units(x)


def _round_units(x):
    """A quotient gym-CDA keeps to 28 digits, rounded half-even to a money unit."""
    return int((Decimal(x) * money.UNIT).to_integral_value(rounding="ROUND_HALF_EVEN"))


def _compare(gym_accs, accs, where, tol_vwap=200, tol_realised=20_000):
    for i, g in enumerate(gym_accs):
        for field in EXACT:
            got = int(getattr(accs, field)[i])
            want = int(getattr(g, field)) if field in INTS else _units(getattr(g, field))
            assert got == want, (where, i, field, got, want)
        assert abs(int(accs.entry_vwap[i]) - _round_units(g.entry_vwap)) <= tol_vwap, (
            where,
            i,
            "vwap",
        )
        assert abs(int(accs.realised_pnl[i]) - _round_units(g.realised_pnl)) <= tol_realised, (
            where,
            i,
            "realised",
        )


def _run(seed, maker, taker, rule="fifo", steps=160):
    rng = np.random.default_rng(seed)
    book = OrderBook(matching_rule=rule)
    gym_accs = [
        Account(
            i,
            cash=Decimal(START),
            maker_fee_bps=Decimal(maker),
            taker_fee_bps=Decimal(taker),
        )
        for i in range(OWNERS)
    ]
    rates_m = np.full(OWNERS, money.rate_to_units(maker), np.int64)
    rates_t = np.full(OWNERS, money.rate_to_units(taker), np.int64)
    accs = ja.reset(np.full(OWNERS, _units(START), np.int64), rates_m, rates_t)
    traded = 0
    for step in range(steps):
        where = f"seed {seed} step {step}"
        r = rng.random()
        resting = [
            (side, oid, o)
            for side, tree in (("bid", book.bids), ("ask", book.asks))
            for oid, o in tree.order_map.items()
        ]
        if r < 0.15 and resting:  # a cancel: the escrow goes back to cash
            side, oid, order = resting[int(rng.integers(len(resting)))]
            owner = int(order.trade_id)
            gym_accs[owner].cancel_cash_transfer(order)
            accs = _release(accs, owner, int(order.price), int(order.quantity))
            book.cancel_order(side, oid)
        elif r < 0.25:  # everyone is marked at one price
            price2 = int(rng.integers(196, 206))
            mark = Decimal(price2) / 2
            for g in gym_accs:
                g.mark_to_mkt(g.ID, mark)
                g.update_peak()
            accs = _peak(_mark(accs, price2))
            if rng.random() < 0.5:  # the step ends: the per-step counters restart
                for g in gym_accs:
                    g.clear_step_counters()
                accs = _clear(accs)
        else:
            kind = "market" if r < 0.45 else "limit"
            side = "bid" if rng.random() < 0.5 else "ask"
            owner = int(rng.integers(0, OWNERS))
            qty, price = int(rng.integers(1, 9)), int(rng.integers(97, 104))
            quote = {"type": kind, "side": side, "quantity": qty, "trade_id": owner}
            if kind == "limit":
                quote["price"] = price
            trades, in_book = book.process_order(quote, False, False)
            for t in trades:  # the initiator first, then the resting party, as Trader does
                traded += 1
                for party, is_counter in (("init_party", False), ("counter_party", True)):
                    gym_accs[t[party]["ID"]].process_acc(t, party)
                    accs = _trade(
                        accs,
                        int(t[party]["ID"]),
                        ja.BID if t[party]["side"] == "bid" else ja.ASK,
                        int(t["quantity"]),
                        int(t["price"]) * 2,
                        is_counter,
                        ja.MAKER if is_counter else ja.TAKER,
                    )
            if in_book:  # what rests is escrowed
                gym_accs[owner].order_in_book_passive_party(in_book)
                accs = _escrow(accs, owner, int(in_book["price"]), int(in_book["quantity"]))
        _compare(gym_accs, accs, where)
    return gym_accs, accs, traded


@pytest.mark.parametrize("rule", ["fifo", "pro_rata"])
@pytest.mark.parametrize("seed", [0, 1, 2, 3])
def test_random_fills_escrows_cancels_and_marks_match_gym_cda_without_fees(seed, rule):
    _, _, traded = _run(seed, "0", "0", rule)
    assert traded > 20


@pytest.mark.parametrize("seed", [0, 1, 2, 3])
def test_random_fills_match_gym_cda_with_fees(seed):
    _, accs, traded = _run(seed, "-0.5", "5.25")
    assert traded > 20 and int(accs.fees_paid.sum()) != 0


@pytest.mark.parametrize("seed", [0, 1, 2])
def test_money_is_conserved_when_every_account_is_marked_at_one_price(seed):
    gym_accs, accs, _ = _run(seed, "2", "5")
    mark = jax.jit(ja.mark_to_mkt)(accs, 202)
    total = int(mark.nav.sum()) + int(mark.fees_paid.sum())
    assert total == int(mark.init_nav.sum()) == OWNERS * _units(START)
    assert int(mark.net_position.sum()) == 0


@pytest.mark.parametrize("price2", [201, 203, 207])
@pytest.mark.parametrize("rate", ["0.0001", "5.25", "12.3457"])
def test_a_fee_on_a_half_tick_fill_rounds_half_to_even_and_is_exact_when_it_can_be(price2, rate):
    """A batch can clear at a half tick, and then a fee can be a half unit: the one place the
    integer ledger rounds (register entry 18). It rounds half to even, and is exact otherwise."""
    g = Account(0, cash=Decimal(START), maker_fee_bps=Decimal("0"), taker_fee_bps=Decimal(rate))
    g.process_acc(
        {"quantity": 3, "price": Decimal(price2) / 2, "init_party": {"side": "bid"}}, "init_party"
    )
    accs = ja.reset([_units(START)], [0], [money.rate_to_units(rate)])
    accs = ja.book_trade(accs, 0, ja.BID, 3, price2, False, ja.TAKER)
    exact = g.fees_paid * money.UNIT
    assert int(accs.fees_paid[0]) == int(exact.to_integral_value(rounding="ROUND_HALF_EVEN"))
    assert abs(int(accs.fees_paid[0]) - exact) <= Decimal("0.5")


def test_the_peak_only_rises():
    accs = ja.reset([_units(START)], [0], [0])
    up = ja.update_peak(accs._replace(nav=accs.nav + 5))
    down = ja.update_peak(up._replace(nav=up.nav - 9))
    assert int(up.max_nav[0]) == _units(START) + 5 == int(down.max_nav[0])
