"""Shared by the end-to-end tests: traders and a book in JAX, stepped and checked against a tape
of gym-CDA's answers to the same orders (issue #548).

`golden/generate_world.py` plays each scripted run through real gym-CDA traders and stores, per
call, a digest of what the reference answered: the fills, what rests, the resting book, the clock
and every exact account field (`observe`). `World` plays the same script through the JAX code,
builds the same answer from its arrays and must match each digest. `entry_vwap` and
`realised_pnl` come from a quotient gym-CDA keeps to 28 digits, so they are held to a bound at
the checkpoints the tape keeps them for. The script is written once, in the test file, and both
worlds run it.
"""

from decimal import Decimal

import numpy as np

import jax

from frozen import canon, digest, load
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
#: the tape keeps the bounded fields every this many calls, and after the last
CHECKPOINT = 25
TOL_VWAP, TOL_REALISED = 200, 20_000
WORLDS = "world_tapes.json"


def _u(x):
    return money.to_units(x)


def _round_units(x):
    return int((Decimal(x) * money.UNIT).to_integral_value(rounding="ROUND_HALF_EVEN"))


def observe(kind, **parts):
    """The canonical answer to one call: what both worlds build, and the tape digests."""
    return canon({"kind": kind, **parts})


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


def _accounts_jax(accs, n):
    return [[int(getattr(accs, f)[i]) for f in EXACT] for i in range(n)]


def _approx_jax(accs, n):
    return [[int(accs.entry_vwap[i]), int(accs.realised_pnl[i])] for i in range(n)]


def _fills_jax(fills, me):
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


class World:
    """JAX traders and a book, checked call by call against a stored gym-CDA tape."""

    def __init__(self, key, allow_multiple, rule, cash=CASH):
        self.key, self.n = key, len(cash)
        self.allow_multiple = allow_multiple
        self.jrule = ob.FIFO if rule == "fifo" else ob.PRO_RATA
        stored = load(WORLDS)[key]
        self.tape, self.end = stored["calls"], stored["end"]
        self.calls, self.last2 = 0, 0
        self.book = ob.empty(64)
        self.accs = ja.reset(
            [_u(c) for c in cash],
            [money.rate_to_units("1")] * self.n,
            [money.rate_to_units("5")] * self.n,
        )
        self.where = ""

    def counter(self, me, field):
        return int(getattr(self.accs, field)[me])

    def _check(self, answer, where):
        assert self.calls < len(self.tape), (self.key, where, "the script ran past the tape")
        stored, mark, *bounded = self.tape[self.calls]
        assert digest(answer) == stored, (self.key, self.calls, where, answer)
        if bounded:  # a checkpoint: the bounded fields too
            self._bounded(bounded[0], where)
        self.calls += 1
        if mark is not None:  # the call ends: every account is marked at the last trade
            self.last2 = mark
            self.accs = _mark(self.accs, mark)

    def _bounded(self, stored, where):
        for i, ((vw, rp), (gvw, grp)) in enumerate(zip(_approx_jax(self.accs, self.n), stored)):
            assert abs(vw - gvw) <= TOL_VWAP, (self.key, where, i, "vwap", vw, gvw)
            assert abs(rp - grp) <= TOL_REALISED, (self.key, where, i, "realised", rp, grp)

    def finish(self):
        """The script must have made every call the tape holds, and end where gym-CDA ended."""
        assert self.calls == len(self.tape), (self.key, self.calls, len(self.tape))
        self._bounded(self.end, "end")

    def step(self, me, otype, side, size, price, slot):
        where = f"{self.where} step ({otype} {side} {size}@{price} slot {slot} by {me})"
        self.accs = _clear(self.accs)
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
            self.last2,
            self.jrule,
        )
        found = _fills_jax(fills, me)
        answer = observe(
            "step",
            fills=found,
            rest=[int(resting.oid), int(resting.qty)],
            book=_resting_jax(self.book),
            clock=[int(self.book.clock), int(self.book.next_oid)],
            accs=_accounts_jax(self.accs, self.n),
        )
        self._check(answer, where)
        return len(found), bool(int(resting.oid))

    # --- a batch: queue every order, then clear and settle at one price -----------------------
    def begin_batch(self):
        self.batch = ob.empty_batch(16)

    def queue(self, me, otype, side, size, price, slot):
        where = f"{self.where} queue ({otype} {side} {size}@{price} slot {slot} by {me})"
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
            self.last2,
        )
        b = self.batch
        queued = [
            [
                int(b.side[i]),
                int(b.kind[i]),
                int(b.qty[i]),
                int(b.owner[i]),
                int(b.oid[i]),
                int(b.time[i]),
                int(b.price[i]) if int(b.kind[i]) == jt.LIMIT else None,
            ]
            for i in range(int(b.n))
        ]
        answer = observe(
            "queue",
            queue=queued,
            book=_resting_jax(self.book),
            clock=[int(self.book.clock), int(self.book.next_oid)],
            accs=_accounts_jax(self.accs, self.n),
        )
        self._check(answer, where)

    def clear(self, ref2):
        where = f"{self.where} clear (ref2 {ref2})"
        self.book, self.accs, cleared = _clear_settle(
            self.book, self.accs, self.batch, ref2 or 0, ref2 is not None, self.jrule
        )
        t = cleared.trades
        n = sum(1 for i in range(t.qty.shape[0]) if int(t.qty[i]) > 0 and int(t.recv[i]) >= 0)
        away = int(np.asarray(cleared.unaffordable).sum())
        answer = observe(
            "clear",
            book=_resting_jax(self.book),
            clock=[int(self.book.clock), int(self.book.next_oid)],
            accs=_accounts_jax(self.accs, self.n),
            settled=[n, away],
        )
        self._check(answer, where)
        return n, away


def book_from_rows(rows, clock, next_oid, cap=64):
    """A JAX book holding stored resting orders: rows of [side, oid, price, qty, time, owner],
    in the slot order the reference listed them."""
    import jax.numpy as jnp

    book = ob.empty(cap)
    arrays = {k: np.zeros((2, cap), np.int32) for k in ("price", "qty", "time", "owner", "oid")}
    used = [0, 0]
    for s, oid, price, qty, time, owner in rows:
        i = used[s]
        used[s] += 1
        arrays["price"][s, i], arrays["qty"][s, i] = price, qty
        arrays["time"][s, i], arrays["owner"][s, i], arrays["oid"][s, i] = time, owner, oid
    return book._replace(
        **{k: jnp.asarray(v) for k, v in arrays.items()},
        clock=jnp.int32(clock),
        next_oid=jnp.int32(next_oid),
    )


#: the account fields a stored snapshot holds, in integer units (or counts)
SNAPSHOT = (
    "cash",
    "cash_on_hold",
    "position_val",
    "cost_basis",
    "net_position",
    "nav",
    "max_nav",
    "prev_nav",
    "num_trades",
    "num_rejected_step",
    "realised_pnl",
    "fill_qty_step",
    "fill_value_step",
    "order_step_placed",
    "num_trades_step",
    "num_passive_fills_step",
    "total_profit",
    "num_unmatched_step",
    "entry_vwap",
)


def accs_from_snapshot(snap):
    """JAX accounts holding a stored snapshot: {"init", "maker", "taker", field: [per trader]}."""
    import jax.numpy as jnp

    accs = ja.reset(snap["init"], snap["maker"], snap["taker"])
    return accs._replace(**{f: jnp.array(snap[f], jnp.int64) for f in SNAPSHOT if f in snap})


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
