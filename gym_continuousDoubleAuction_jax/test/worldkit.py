"""Shared by the end-to-end tests: the same traders and book in gym-CDA and in JAX, stepped
together and compared field by field."""

from decimal import Decimal

import numpy as np

import jax

from gym_continuousDoubleAuction.envs.agent.trader import Trader
from gym_continuousDoubleAuction.envs.orderbook.orderbook import OrderBook
from gym_continuousDoubleAuction_jax.envs.account import account as ja
from gym_continuousDoubleAuction_jax.envs.account import money
from gym_continuousDoubleAuction_jax.envs.agent import trader as jt
from gym_continuousDoubleAuction_jax.envs.orderbook import orderbook as ob

CASH = [1_000_000, 6_000, 3_000, 1_500, 900, 600]
N = len(CASH)
TYPES = {"limit": jt.LIMIT, "market": jt.MARKET, "modify": jt.MODIFY, "cancel": jt.CANCEL}
SIDE = {"bid": ob.BID, "ask": ob.ASK}
_place = jax.jit(jt.place_order, static_argnames=())
_place_b = jax.jit(jt.place_order_batched)


@jax.jit
def _clear_settle(book, accs, batch, ref2, has_ref, rule):
    book2, cleared = ob.clear_batch(
        book, batch, ref2, has_ref, rule, jt.make_affordable(book, accs)
    )
    return book2, jt.settle_batch(accs, batch, cleared), cleared


_mark = jax.jit(ja.mark_to_mkt)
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
    "num_trades",
    "num_trades_step",
    "num_passive_fills_step",
    "fill_qty_step",
    "fill_value_step",
    "order_step_placed",
    "num_rejected_step",
    "num_unmatched_step",
)
INTS = (
    "net_position",
    "num_trades",
    "num_trades_step",
    "num_passive_fills_step",
    "fill_qty_step",
    "order_step_placed",
    "num_rejected_step",
    "num_unmatched_step",
)


def _u(x):
    return money.to_units(x)


def _round_units(x):
    return int((Decimal(x) * money.UNIT).to_integral_value(rounding="ROUND_HALF_EVEN"))


def _resting_gym(lob):
    return {
        (name, int(oid), int(o.price), int(o.quantity), int(o.timestamp), int(o.trade_id))
        for name, tree in (("bid", lob.bids), ("ask", lob.asks))
        for oid, o in tree.order_map.items()
    }


def _resting_jax(book):
    out, qty = set(), np.asarray(book.qty)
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


def _compare_accounts(traders, accs, where):
    for i, t in enumerate(traders):
        for field in EXACT:
            got = int(getattr(accs, field)[i])
            want = int(getattr(t.acc, field)) if field in INTS else _u(getattr(t.acc, field))
            assert got == want, (where, i, field, got, want)
        assert abs(int(accs.entry_vwap[i]) - _round_units(t.acc.entry_vwap)) <= 200, (where, i)
        assert abs(int(accs.realised_pnl[i]) - _round_units(t.acc.realised_pnl)) <= 20_000, (
            where,
            i,
        )


def _fills_jax(fills, me, side):
    q = np.asarray(fills.qty)
    idx = [i for i in np.argsort(np.asarray(fills.rank)) if q[i] > 0]
    return [
        (
            int(fills.price[i]),
            int(q[i]),
            int(fills.owner[i]),
            int(fills.oid[i]),
            int(fills.new_qty[i]),
            me,
        )
        for i in idx
    ]


def _fills_gym(trades):
    return [
        (
            int(t["price"]),
            int(t["quantity"]),
            int(t["counter_party"]["ID"]),
            int(t["counter_party"]["order_id"]),
            int(t["counter_party"]["new_book_quantity"] or 0),
            int(t["init_party"]["ID"]),
        )
        for t in trades
    ]


class _World:
    """The same traders and book in gym-CDA and in JAX, stepped together and compared."""

    def __init__(self, allow_multiple, rule, cash=CASH):
        self.n = len(cash)
        self.allow_multiple, self.jrule = (
            allow_multiple,
            (ob.FIFO if rule == "fifo" else ob.PRO_RATA),
        )
        self.lob = OrderBook(matching_rule=rule)
        self.traders = [
            Trader(
                i,
                cash=Decimal(c),
                maker_fee_bps=Decimal("1"),
                taker_fee_bps=Decimal("5"),
                allow_multiple_orders_per_level=allow_multiple,
            )
            for i, c in enumerate(cash)
        ]
        self.book = ob.empty(64)
        self.accs = ja.reset(
            [_u(c) for c in cash],
            [money.rate_to_units("1")] * self.n,
            [money.rate_to_units("5")] * self.n,
        )
        self.where = ""

    def step(self, me, otype, side, size, price, slot):
        where = f"{self.where} step ({otype} {side} {size}@{price} slot {slot} by {me})"
        for t in self.traders:
            t.acc.clear_step_counters()
        self.accs = _clear(self.accs)
        last2 = int(Decimal(self.lob.tape[-1]["price"]) * 2) if self.lob.tape else 0
        trades, in_book = self.traders[me].place_order(
            otype,
            side,
            size,
            -1.0 if otype == "market" else price,
            self.lob,
            self.traders,
            slot=slot,
        )
        self.book, self.accs, fills, resting = _place(
            self.book,
            self.accs,
            me,
            TYPES[otype],
            SIDE[side],
            size,
            price,
            slot,
            self.allow_multiple,
            last2,
            self.jrule,
        )
        assert _fills_jax(fills, me, side) == _fills_gym(trades), (where, "trades")
        want = (0, 0) if not in_book else (int(in_book["order_id"]), int(in_book["quantity"]))
        assert (int(resting.oid), int(resting.qty)) == want, (where, "rest")
        assert _resting_jax(self.book) == _resting_gym(self.lob), (where, "book")
        assert (int(self.book.clock), int(self.book.next_oid)) == (
            self.lob.time,
            self.lob.next_order_id,
        ), where
        _compare_accounts(self.traders, self.accs, where)
        if self.lob.tape:  # the step ends: every account is marked at the last trade
            mark = self.lob.tape[-1]["price"]
            for t in self.traders:
                t.acc.mark_to_mkt(t.ID, mark)
            self.accs = _mark(self.accs, int(Decimal(mark) * 2))
        return trades, in_book

    # --- a batch: queue every order, then clear and settle at one price -----------------------
    def begin_batch(self):
        self.lob.begin_batch()
        self.batch = ob.empty_batch(16)

    def queue(self, me, otype, side, size, price, slot):
        where = f"{self.where} queue ({otype} {side} {size}@{price} slot {slot} by {me})"
        self.traders[me].acc.clear_step_counters()
        last2 = int(Decimal(self.lob.tape[-1]["price"]) * 2) if self.lob.tape else 0
        self.lob_pending_before = len(self.lob.pending)
        self.traders[me].place_order(
            otype,
            side,
            size,
            -1.0 if otype == "market" else price,
            self.lob,
            self.traders,
            slot=slot,
        )
        self.accs = self.accs._replace(
            **{
                f: getattr(self.accs, f).at[me].set(0)
                for f in (
                    "num_trades_step",
                    "num_passive_fills_step",
                    "fill_qty_step",
                    "fill_value_step",
                    "order_step_placed",
                    "num_rejected_step",
                    "num_unmatched_step",
                )
            }
        )
        self.book, self.accs, self.batch = _place_b(
            self.book,
            self.accs,
            self.batch,
            me,
            TYPES[otype],
            SIDE[side],
            size,
            price,
            slot,
            self.allow_multiple,
            last2,
        )
        assert _resting_jax(self.book) == _resting_gym(self.lob), (where, "book")
        assert (int(self.book.clock), int(self.book.next_oid)) == (
            self.lob.time,
            self.lob.next_order_id,
        ), (where, "clock")
        _compare_accounts(self.traders, self.accs, where)
        pending = self.lob.pending
        assert int(self.batch.n) == len(pending), (where, "queue length")
        for i, q in enumerate(pending):
            got = (
                int(self.batch.side[i]),
                int(self.batch.kind[i]),
                int(self.batch.qty[i]),
                int(self.batch.owner[i]),
                int(self.batch.oid[i]),
                int(self.batch.time[i]),
            )
            want = (
                SIDE[q["side"]],
                TYPES[q["type"]],
                int(q["quantity"]),
                int(q["trade_id"]),
                int(q["order_id"]),
                int(q["timestamp"]),
            )
            assert got == want, (where, "queue", i, got, want)
            if q["type"] == "limit":
                assert int(self.batch.price[i]) == int(q["price"]), (where, "queue price", i)

    def clear(self, ref2):
        where = f"{self.where} clear (ref2 {ref2})"
        ref = None if ref2 is None else Decimal(ref2) / 2

        def affordable(tid, side, quantity, price, resting_limit, order_id):
            return self.traders[tid].can_pay_at_clearing(
                self.lob,
                side,
                int(quantity),
                price,
                resting_limit=resting_limit,
                resting_order_id=order_id,
            )

        cleared = self.lob.clear_batch(reference_price=ref, affordable=affordable)
        for q in self.lob.batch_unaffordable:
            self.traders[q["trade_id"]].acc.num_rejected_step += 1
        results = {tid: (trades, oib) for tid, trades, oib in cleared}
        for tid, (trades, oib) in results.items():
            self.traders[tid].settle_batch(trades, oib, self.traders)
        self.book, self.accs, jcleared = _clear_settle(
            self.book, self.accs, self.batch, ref2 or 0, ref2 is not None, self.jrule
        )
        assert _resting_jax(self.book) == _resting_gym(self.lob), (where, "book")
        assert (int(self.book.clock), int(self.book.next_oid)) == (
            self.lob.time,
            self.lob.next_order_id,
        ), (where, "clock")
        _compare_accounts(self.traders, self.accs, where)
        if self.lob.tape:
            mark = self.lob.tape[-1]["price"]
            for t in self.traders:
                t.acc.mark_to_mkt(t.ID, mark)
            self.accs = _mark(self.accs, int(Decimal(mark) * 2))
        return sum(len(t) for t, _ in results.values()), len(self.lob.batch_unaffordable)


def book_from_gym(lob, cap=64):
    """A JAX book holding what a gym-CDA book holds."""
    import jax.numpy as jnp

    book = ob.empty(cap)
    arrays = {k: np.zeros((2, cap), np.int32) for k in ("price", "qty", "time", "owner", "oid")}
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
    """JAX accounts holding what gym-CDA's traders hold."""
    import jax.numpy as jnp

    accs = ja.reset(
        [_u(t.acc.init_nav) for t in traders],
        [money.rate_to_units(t.acc.maker_fee_bps) for t in traders],
        [money.rate_to_units(t.acc.taker_fee_bps) for t in traders],
    )
    vwap = [_round_units(t.acc.entry_vwap) for t in traders]

    def arr(field, conv):
        return jnp.array([conv(getattr(t.acc, field)) for t in traders], jnp.int64)

    return accs._replace(
        cash=arr("cash", _u),
        cash_on_hold=arr("cash_on_hold", _u),
        position_val=arr("position_val", _u),
        cost_basis=arr("cost_basis", _u),
        net_position=arr("net_position", int),
        nav=arr("nav", _u),
        max_nav=arr("max_nav", _u),
        prev_nav=arr("prev_nav", _u),
        num_trades=arr("num_trades", int),
        num_rejected_step=arr("num_rejected_step", int),
        realised_pnl=arr("realised_pnl", _round_units),
        fill_qty_step=arr("fill_qty_step", int),
        fill_value_step=arr("fill_value_step", _u),
        order_step_placed=arr("order_step_placed", int),
        num_trades_step=arr("num_trades_step", int),
        num_passive_fills_step=arr("num_passive_fills_step", int),
        total_profit=arr("total_profit", _u),
        num_unmatched_step=arr("num_unmatched_step", int),
        entry_vwap=jnp.array(vwap, jnp.int64),
    )
