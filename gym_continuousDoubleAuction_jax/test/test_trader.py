"""The JAX trader's decisions equal gym-CDA's `Trader` on the same state.

Real gym-CDA traders act on a real book: random market, limit, modify and cancel orders, some
traders short of cash so that the cash check refuses. At checkpoints the book and the accounts are
copied into the JAX arrays, and for every trader and several candidate orders each term of the
cash check, the approval itself, the batch affordability rule, the choice of which resting order a
limit, modify or cancel is aimed at, self-match prevention and cancel-all must equal gym-CDA's.
"""

import copy
from decimal import Decimal

import numpy as np
import pytest

import jax
import jax.numpy as jnp

from gym_continuousDoubleAuction.envs.agent.trader import Trader
from gym_continuousDoubleAuction.envs.orderbook.orderbook import OrderBook
from gym_continuousDoubleAuction_jax.envs.account import account as ja
from gym_continuousDoubleAuction_jax.envs.account import money
from gym_continuousDoubleAuction_jax.envs.agent import trader as jt
from gym_continuousDoubleAuction_jax.envs.orderbook import orderbook as ob

CASH = [1_000_000, 4_000, 2_500, 1_500, 900, 600]
N = len(CASH)
CAP = 64
TYPES = {"limit": jt.LIMIT, "market": jt.MARKET, "modify": jt.MODIFY, "cancel": jt.CANCEL}
SIDE = {"bid": ob.BID, "ask": ob.ASK}
_jit = jax.jit

_approved = _jit(jt.order_approved, static_argnames=())
_pay = _jit(jt.can_pay_at_clearing)
_getid = _jit(jt.get_order_id)
_exposure = _jit(jt.resting_exposure)
_opening = _jit(jt.opening_size)
_sweep = _jit(jt.sweep_cost)
_cover = _jit(jt.loss_on_cover)
_rcover = _jit(jt.resting_cover_loss)
_fees = _jit(jt.resting_maker_fees)
_escrow = _jit(jt.closing_escrow)
_selfmatch = _jit(jt.prevent_self_match)
_cancel_all = _jit(jt.cancel_all_orders)
_own = _jit(jt.own_from_touch)


def _u(x):
    return money.to_units(x)


def book_from_gym(lob):
    book = ob.empty(CAP)
    arrays = {k: np.zeros((2, CAP), np.int32) for k in ("price", "qty", "time", "owner", "oid")}
    for s, tree in ((0, lob.bids), (1, lob.asks)):
        for i, (oid, o) in enumerate(tree.order_map.items()):
            arrays["price"][s, i], arrays["qty"][s, i] = int(o.price), int(o.quantity)
            arrays["time"][s, i], arrays["owner"][s, i] = int(o.timestamp), int(o.trade_id)
            arrays["oid"][s, i] = int(oid)
    return book._replace(
        **{k: jnp.asarray(v) for k, v in arrays.items()},
        clock=jnp.int32(lob.time),
        next_oid=jnp.int32(lob.next_order_id),
    )


def accs_from_gym(traders):
    accs = ja.reset(
        [_u(t.acc.init_nav) for t in traders],
        [money.rate_to_units(t.acc.maker_fee_bps) for t in traders],
        [money.rate_to_units(t.acc.taker_fee_bps) for t in traders],
    )
    vwap = [int((Decimal(t.acc.entry_vwap) * money.UNIT).to_integral_value()) for t in traders]
    return accs._replace(
        cash=jnp.array([_u(t.acc.cash) for t in traders], jnp.int64),
        cash_on_hold=jnp.array([_u(t.acc.cash_on_hold) for t in traders], jnp.int64),
        position_val=jnp.array([_u(t.acc.position_val) for t in traders], jnp.int64),
        cost_basis=jnp.array([_u(t.acc.cost_basis) for t in traders], jnp.int64),
        net_position=jnp.array([int(t.acc.net_position) for t in traders], jnp.int64),
        nav=jnp.array([_u(t.acc.nav) for t in traders], jnp.int64),
        entry_vwap=jnp.array(vwap, jnp.int64),
    )


def _world(seed, allow_multiple, steps):
    rng = np.random.default_rng(seed)
    lob = OrderBook()
    traders = [
        Trader(
            i,
            cash=Decimal(CASH[i]),
            maker_fee_bps=Decimal("1"),
            taker_fee_bps=Decimal("5"),
            allow_multiple_orders_per_level=allow_multiple,
        )
        for i in range(N)
    ]
    for _ in range(steps):
        t = traders[int(rng.integers(N))]
        otype = ("market", "limit", "limit", "limit", "modify", "cancel")[int(rng.integers(6))]
        side = ("bid", "ask")[int(rng.integers(2))]
        size, price = int(rng.integers(1, 7)), int(rng.integers(97, 104))
        slot = int(rng.integers(0, 4))
        t.place_order(
            otype, side, size, -1.0 if otype == "market" else price, lob, traders, slot=slot
        )
        for tr in traders:  # a step ends: mark, as the exchange does
            if lob.tape:
                tr.acc.mark_to_mkt(tr.ID, lob.tape[-1]["price"])
    return rng, lob, traders


def _gym_oids(pairs):
    return [int(oid) for oid, _ in pairs]


def _candidates(rng, k=6):
    out = []
    for _ in range(k):
        otype = ("market", "limit", "limit", "modify", "cancel")[int(rng.integers(5))]
        side = ("bid", "ask")[int(rng.integers(2))]
        out.append(
            (
                otype,
                side,
                int(rng.integers(1, 9)),
                int(rng.integers(97, 104)),
                int(rng.integers(0, 4)),
            )
        )
    return out


def _check(rng, lob, traders, allow_multiple, where):
    book, accs = book_from_gym(lob), accs_from_gym(traders)
    last2 = int(lob.tape[-1]["price"]) * 2 if lob.tape else 0
    checked = approved_no = 0
    for me, tr in enumerate(traders):
        for side_name in ("bid", "ask"):
            s = SIDE[side_name]
            slots, valid = _own(book, s, me)
            got = [int(book.oid[s, i]) for i, v in zip(np.asarray(slots), np.asarray(valid)) if v]
            assert got == _gym_oids(tr._own_orders_from_touch(lob, side_name)), (where, me, "touch")
            assert int(_exposure(book, s, me, 0)) == tr._resting_exposure(lob, side_name), where
            for size in (1, 3, 7):
                op, cl = _opening(book, accs, me, s, size, 0)
                assert (int(op), int(cl)) == tr._opening_size(lob, side_name, size), (
                    where,
                    "opening",
                )
                cost, filled = _sweep(book, me, s, size, 1)
                gc, gf = tr._sweep_cost(lob, side_name, size, skip=1)
                assert (int(cost), int(filled)) == (_u(gc), gf), (where, me, "sweep")
                for price, market in ((100, False), (-1, True)):
                    cov = _cover(book, accs, me, s, size, price * 2, market)
                    g = tr._loss_on_cover(lob, side_name, size, -1.0 if market else price)
                    assert int(cov) == _u(g), (where, me, "loss_on_cover", market)
        assert int(_rcover(book, accs, me, 0)) == _u(tr._resting_cover_loss(lob)), (
            where,
            me,
            "rcover",
        )
        assert int(_fees(book, accs, me, 0)) == _u(tr._resting_maker_fees(lob)), (where, me, "fees")
        assert int(_escrow(book, accs, me, 0)) == _u(tr._closing_escrow(lob)), (where, me, "escrow")
        for otype, side_name, size, price, slot in _candidates(rng):
            s = SIDE[side_name]
            market = otype == "market"
            gp = -1.0 if market else price
            want = tr._order_approved(side_name, size, gp, lob, type=otype, slot=slot)
            got = bool(
                _approved(
                    book,
                    accs,
                    me,
                    TYPES[otype],
                    s,
                    size,
                    price * 2,
                    market,
                    slot,
                    allow_multiple,
                    last2,
                )
            )
            assert got == want, (where, me, otype, side_name, size, price, slot, "approved")
            checked += 1
            approved_no += not want
            quote = {"trade_id": me, "side": side_name, "price": price, "type": otype, "slot": slot}
            gid, gorder = tr._get_order_ID(lob, quote)
            idx, oid, found = _getid(book, me, s, TYPES[otype], price, slot, allow_multiple)
            assert (int(oid) if bool(found) else -1) == gid, (where, me, quote, "get_order_id")
        for side_name in ("bid", "ask"):  # the batch affordability rule
            s = SIDE[side_name]
            for size, p2 in ((2, 200), (5, 203)):
                want = tr.can_pay_at_clearing(lob, side_name, size, Decimal(p2) / 2)
                got = bool(_pay(book, accs, me, s, size, p2, 0, 0, False))
                assert got == want, (where, me, side_name, size, p2, "can_pay queued")
            for oid, o in list((lob.bids if side_name == "bid" else lob.asks).order_map.items()):
                if int(o.trade_id) != me:
                    continue
                want = tr.can_pay_at_clearing(
                    lob,
                    side_name,
                    int(o.quantity),
                    Decimal(205) / 2,
                    resting_limit=o.price,
                    resting_order_id=oid,
                )
                got = bool(
                    _pay(book, accs, me, s, int(o.quantity), 205, int(o.price) * 2, int(oid), True)
                )
                assert got == want, (where, me, side_name, oid, "can_pay resting")
    return checked, approved_no


@pytest.mark.parametrize("allow_multiple", [False, True])
@pytest.mark.parametrize("seed", [0, 1, 2, 3])
def test_the_cash_check_and_its_terms_match_gym_cda(seed, allow_multiple):
    rng, lob, traders = _world(seed, allow_multiple, 0)
    checked = refused = 0
    steps_per_check = 12
    for block in range(6):
        for _ in range(steps_per_check):
            t = traders[int(rng.integers(N))]
            otype = ("market", "limit", "limit", "limit", "modify", "cancel")[int(rng.integers(6))]
            side = ("bid", "ask")[int(rng.integers(2))]
            size, price = int(rng.integers(1, 7)), int(rng.integers(97, 104))
            t.place_order(
                otype,
                side,
                size,
                -1.0 if otype == "market" else price,
                lob,
                traders,
                slot=int(rng.integers(0, 4)),
            )
            for tr in traders:
                if lob.tape:
                    tr.acc.mark_to_mkt(tr.ID, lob.tape[-1]["price"])
        c, r = _check(rng, lob, traders, allow_multiple, f"seed {seed} block {block}")
        checked += c
        refused += r
    assert checked > 100 and refused > 10, "the check never refused, so it proved little"


def test_self_match_prevention_and_cancel_all_match_gym_cda():
    cancelled = emptied = 0
    for seed in range(5):
        _rng, lob, traders = _world(seed, False, 150)
        book, accs = book_from_gym(lob), accs_from_gym(traders)
        for me, tr in enumerate(traders):
            for otype, side_name, price in (
                ("limit", "bid", 110),
                ("limit", "ask", 90),
                ("limit", "bid", 100),
                ("limit", "ask", 100),
                ("market", "bid", -1),
                ("market", "ask", -1),
                ("modify", "bid", 105),
            ):
                lob2, tr2 = copy.deepcopy(lob), copy.deepcopy(tr)
                n = tr2._prevent_self_match(lob2, otype, side_name, float(price))
                b2, a2, count = _selfmatch(
                    book, accs, me, TYPES[otype], SIDE[side_name], price * 2, otype == "market"
                )
                where = (seed, me, otype, side_name, price)
                assert int(count) == n, where
                assert _resting(b2) == _resting_gym(lob2), (where, "book")
                assert int(a2.cash[me]) == _u(tr2.acc.cash), (where, "cash")
                assert int(a2.cash_on_hold[me]) == _u(tr2.acc.cash_on_hold), (where, "hold")
                assert int(b2.clock) == lob2.time, (where, "clock")
                cancelled += n
            lob3, tr3 = copy.deepcopy(lob), copy.deepcopy(tr)
            n = tr3.cancel_all_orders(lob3)
            b3, a3, count = _cancel_all(book, accs, me)
            assert int(count) == n and _resting(b3) == _resting_gym(lob3), (seed, me, "cancel_all")
            assert int(a3.cash[me]) == _u(tr3.acc.cash) and int(b3.clock) == lob3.time
            emptied += n
    assert cancelled > 10 and emptied > 10, "too few orders were ever cancelled to prove anything"


def _resting(book):
    out = set()
    qty = np.asarray(book.qty)
    for s, name in ((0, "bid"), (1, "ask")):
        for i in np.nonzero(qty[s] > 0)[0]:
            out.add(
                (
                    name,
                    int(book.oid[s, i]),
                    int(book.price[s, i]),
                    int(qty[s, i]),
                    int(book.time[s, i]),
                    int(book.owner[s, i]),
                )
            )
    return out


def _resting_gym(lob):
    return {
        (name, int(oid), int(o.price), int(o.quantity), int(o.timestamp), int(o.trade_id))
        for name, tree in (("bid", lob.bids), ("ask", lob.asks))
        for oid, o in tree.order_map.items()
    }


def _traders(cash, maker="1", taker="5", allow_multiple=False):
    return [
        Trader(
            i,
            cash=Decimal(c),
            maker_fee_bps=Decimal(maker),
            taker_fee_bps=Decimal(taker),
            allow_multiple_orders_per_level=allow_multiple,
        )
        for i, c in enumerate(cash)
    ]


def _short_with_a_loss_to_cover():
    """Trader 1 sells 5 at 40, then the market is at 110 and 120: covering it costs more than
    twice its basis, so the cover realises a loss that cash must absorb, and a resting bid at 110
    that would cover it carries the same loss."""
    lob, traders = OrderBook(), _traders([1_000_000, 800, 1_000_000])
    traders[0].place_order("limit", "bid", 5, 40, lob, traders)
    traders[1].place_order("market", "ask", 5, -1.0, lob, traders)
    traders[2].place_order("limit", "ask", 8, 120, lob, traders)
    traders[2].place_order("limit", "ask", 8, 110, lob, traders)
    traders[1].place_order("limit", "bid", 5, 105, lob, traders)
    for tr in traders:
        tr.acc.mark_to_mkt(tr.ID, Decimal(110))
    return lob, traders


def test_a_cover_loss_and_a_resting_cover_loss_are_checked_against_gym_cda():
    lob, traders = _short_with_a_loss_to_cover()
    assert traders[1].acc.net_position == -5, "the scenario did not build a short"
    assert traders[1]._loss_on_cover(lob, "bid", 7, 100) > 0, "no cover loss in the scenario"
    assert traders[1]._resting_cover_loss(lob) > 0, "no resting cover loss in the scenario"
    rng = np.random.default_rng(0)
    for block in range(3):
        _check(rng, lob, traders, False, f"short scenario {block}")


@pytest.mark.parametrize("delta", ["0", "-0.00000001", "0.00000001"])
def test_the_fee_reserve_is_exact_at_the_boundary(delta):
    """A buy of 20 at 100 needs 2000 plus the larger fee, 5 basis points: 2001. The check must
    agree with gym-CDA on cash of exactly that, and one unit either side."""
    lob, traders = OrderBook(), _traders([Decimal("2001") + Decimal(delta)], maker="0", taker="5")
    book, accs = book_from_gym(lob), accs_from_gym(traders)
    want = traders[0]._order_approved("bid", 20, 100, lob, type="limit")
    got = bool(_approved(book, accs, 0, jt.LIMIT, ob.BID, 20, 200, False, 0, False, 0))
    assert got == want == (Decimal(delta) >= 0)


def test_the_fee_reserve_never_under_reserves_and_is_less_than_a_unit_over():
    """The reserve is the exact fee rounded up to a unit, so the check can only refuse a trader
    whose cash is within one unit of the need (register entry 21), never approve one short of it."""
    from fractions import Fraction

    rng = np.random.default_rng(5)
    for _ in range(500):
        x, rate = int(rng.integers(0, 10**13)), int(rng.integers(0, 10**7))
        got = int(jt._plus_fee(jnp.asarray(x, jnp.int64), jnp.asarray(rate, jnp.int64)))
        exact = Fraction(x) + Fraction(x * rate, money.UNIT)
        assert exact <= got < exact + 1, (x, rate)


@pytest.mark.parametrize("m, nine, eleven", [("1", False, False), ("0.1", True, False)])
def test_the_cash_check_approves_against_the_margin_not_the_notional(m, nine, eleven):
    """Issue #512: with 1,000 of cash and nothing resting, a limit bid at 100 for 9 or 11 times the
    cash: fully funded both are refused (and 9 contracts pass), on 10% margin the first passes."""
    book = ob.empty(CAP)
    accs = ja.reset([_u(1000)], [0], [0], margin_units=[money.margin_to_units(m)])

    def ok(size):
        return bool(_approved(book, accs, 0, jt.LIMIT, ob.BID, size, 200, False, 0, False, 200))

    assert ok(90) is nine and ok(110) is eleven
    assert ok(9)
