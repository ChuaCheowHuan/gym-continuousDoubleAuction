"""The JAX trader's decisions equal gym-CDA's `Trader` on the same state.

Real gym-CDA traders acted on a real book: random market, limit, modify and cancel orders, some
traders short of cash so that the cash check refuses. At checkpoints the book and the accounts
were stored, with gym-CDA's answers to every query (`golden/trader_checks.json`, written by
`golden/generate_book.py` (tag `rllib-final`)). Here the stored book and accounts are loaded into the JAX arrays, and
for every trader and several candidate orders each term of the cash check, the approval itself,
the batch affordability rule, the choice of which resting order a limit, modify or cancel is
aimed at, self-match prevention and cancel-all must equal gym-CDA's. `trader_answers` asks the
queries; the generator asks the same function of gym-CDA, so the queries are written once.
"""

import numpy as np
import pytest

import jax
import jax.numpy as jnp

from frozen import digest, load
from worldkit import accs_from_snapshot, book_from_rows
from gym_continuousDoubleAuction_jax.envs.account import account as ja
from gym_continuousDoubleAuction_jax.envs.account import money
from gym_continuousDoubleAuction_jax.envs.agent import trader as jt
from gym_continuousDoubleAuction_jax.envs.orderbook import orderbook as ob

CASH = [1_000_000, 4_000, 2_500, 1_500, 900, 600]
N = len(CASH)
CAP = 64
TYPES = {"limit": jt.LIMIT, "market": jt.MARKET, "modify": jt.MODIFY, "cancel": jt.CANCEL}
SIDE = {"bid": ob.BID, "ask": ob.ASK}
CHECKS = "trader_checks.json"
#: the runs of the cash-check test: (seed, allow multiple orders per level)
CASH_CHECK_RUNS = [(seed, flag) for flag in (False, True) for seed in (0, 1, 2)]
BLOCKS, STEPS_PER_CHECK = 6, 12
SELF_MATCH_SEEDS = range(5)
SELF_MATCH_ORDERS = (
    ("limit", "bid", 110),
    ("limit", "ask", 90),
    ("limit", "bid", 100),
    ("limit", "ask", 100),
    ("market", "bid", -1),
    ("market", "ask", -1),
    ("modify", "bid", 105),
)
FEE_RESERVE_DELTAS = ("0", "-0.00000001", "0.00000001")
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


def trader_answers(q, me, candidates):
    """Every query the cash-check test asks of trader `me`, with its answer, in a fixed order.

    `q` answers them: `JaxQueries` here, gym-CDA's traders in `golden/generate_book.py` (tag `rllib-final`).
    Money is in integer units; an order id that is not found is -1."""
    out = []
    for side in ("bid", "ask"):
        out.append(["touch", side, q.touch(me, side)])
        out.append(["exposure", side, q.exposure(me, side)])
        for size in (1, 3, 7):
            out.append(["opening", side, size, q.opening(me, side, size)])
            out.append(["sweep", side, size, q.sweep(me, side, size)])
            for price, market in ((100, False), (-1, True)):
                out.append(["cover", side, size, market, q.cover(me, side, size, price, market)])
    out.append(["rcover", q.rcover(me)])
    out.append(["fees", q.fees(me)])
    out.append(["escrow", q.escrow(me)])
    for otype, side, size, price, slot in candidates:
        out.append(
            [
                "approved",
                otype,
                side,
                size,
                price,
                slot,
                q.approved(me, otype, side, size, price, slot),
            ]
        )
        out.append(["order_id", otype, side, price, slot, q.order_id(me, otype, side, price, slot)])
    for side in ("bid", "ask"):  # the batch affordability rule
        for size, p2 in ((2, 200), (5, 203)):
            out.append(["can_pay", side, size, p2, q.can_pay(me, side, size, p2)])
        for oid, qty, price in q.own_resting(me, side):
            out.append(["can_pay_resting", side, oid, q.can_pay_resting(me, side, qty, price, oid)])
    return out


class JaxQueries:
    """The JAX answers to `trader_answers`' queries, on a stored book and accounts."""

    def __init__(self, state, allow_multiple):
        self.book = book_from_rows(state["book"], state["clock"], state["next_oid"], CAP)
        self.accs = accs_from_snapshot(state["accs"])
        self.rows, self.last2, self.allow_multiple = state["book"], state["last2"], allow_multiple

    def touch(self, me, side):
        slots, valid = _own(self.book, SIDE[side], me)
        return [
            int(self.book.oid[SIDE[side], i])
            for i, v in zip(np.asarray(slots), np.asarray(valid))
            if v
        ]

    def exposure(self, me, side):
        return int(_exposure(self.book, SIDE[side], me, 0))

    def opening(self, me, side, size):
        op, cl = _opening(self.book, self.accs, me, SIDE[side], size, 0)
        return [int(op), int(cl)]

    def sweep(self, me, side, size):
        cost, filled = _sweep(self.book, me, SIDE[side], size, 1)
        return [int(cost), int(filled)]

    def cover(self, me, side, size, price, market):
        return int(_cover(self.book, self.accs, me, SIDE[side], size, price * 2, market))

    def rcover(self, me):
        return int(_rcover(self.book, self.accs, me, 0))

    def fees(self, me):
        return int(_fees(self.book, self.accs, me, 0))

    def escrow(self, me):
        return int(_escrow(self.book, self.accs, me, 0))

    def approved(self, me, otype, side, size, price, slot):
        return bool(
            _approved(
                self.book,
                self.accs,
                me,
                TYPES[otype],
                SIDE[side],
                size,
                price * 2,
                otype == "market",
                slot,
                self.allow_multiple,
                self.last2,
            )
        )

    def order_id(self, me, otype, side, price, slot):
        _idx, oid, found = _getid(
            self.book, me, SIDE[side], TYPES[otype], price, slot, self.allow_multiple
        )
        return int(oid) if bool(found) else -1

    def can_pay(self, me, side, size, p2):
        return bool(_pay(self.book, self.accs, me, SIDE[side], size, p2, 0, 0, False))

    def own_resting(self, me, side):
        return [
            (oid, qty, price)
            for s, oid, price, qty, _t, owner in self.rows
            if s == SIDE[side] and owner == me
        ]

    def can_pay_resting(self, me, side, qty, price, oid):
        return bool(_pay(self.book, self.accs, me, SIDE[side], qty, 205, price * 2, oid, True))


def _check(state, allow_multiple, where):
    """Every trader's answers on one stored checkpoint; the count of approvals asked and refused."""
    q = JaxQueries(state, allow_multiple)
    checked = refused = 0
    for me, (candidates, stored) in enumerate(zip(state["candidates"], state["answers"])):
        got = trader_answers(q, me, candidates)
        assert digest(got) == stored, (where, me, got)
        approvals = [a[-1] for a in got if a[0] == "approved"]
        checked, refused = checked + len(approvals), refused + approvals.count(False)
    return checked, refused


@pytest.mark.parametrize("seed, allow_multiple", CASH_CHECK_RUNS)
def test_the_cash_check_and_its_terms_match_gym_cda(seed, allow_multiple):
    states = load(CHECKS)[f"cash_check/{seed}/{allow_multiple}"]
    assert len(states) == BLOCKS
    checked = refused = 0
    for block, state in enumerate(states):
        c, r = _check(state, allow_multiple, f"seed {seed} block {block}")
        checked += c
        refused += r
    assert checked > 100 and refused > 10, "the check never refused, so it proved little"


def self_match_answers(book, accs, me):
    """Self-match prevention for each of `SELF_MATCH_ORDERS`, then cancel-all, for trader `me`:
    what each cancels, the book left, the trader's cash and escrow and the clock."""
    out = []
    for otype, side, price in SELF_MATCH_ORDERS:
        b2, a2, count = _selfmatch(
            book, accs, me, TYPES[otype], SIDE[side], price * 2, otype == "market"
        )
        out.append(
            [int(count), _resting(b2), int(a2.cash[me]), int(a2.cash_on_hold[me]), int(b2.clock)]
        )
    b3, a3, count = _cancel_all(book, accs, me)
    out.append(
        [int(count), _resting(b3), int(a3.cash[me]), int(a3.cash_on_hold[me]), int(b3.clock)]
    )
    return out


def test_self_match_prevention_and_cancel_all_match_gym_cda():
    cancelled = emptied = 0
    for seed in SELF_MATCH_SEEDS:
        state = load(CHECKS)[f"self_match/{seed}"]
        book = book_from_rows(state["book"], state["clock"], state["next_oid"], CAP)
        accs = accs_from_snapshot(state["accs"])
        for me, stored in enumerate(state["answers"]):
            got = self_match_answers(book, accs, me)
            assert digest(got) == stored, (seed, me, got)
            cancelled += sum(a[0] for a in got[:-1])
            emptied += got[-1][0]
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


def test_a_cover_loss_and_a_resting_cover_loss_are_checked_against_gym_cda():
    """Trader 1 sells 5 at 40, then the market is at 110 and 120: covering it costs more than
    twice its basis, so the cover realises a loss that cash must absorb, and a resting bid at 110
    that would cover it carries the same loss (`golden/generate_book.py` (tag `rllib-final`) builds it in gym-CDA)."""
    states = load(CHECKS)["short_with_a_loss"]
    q = JaxQueries(states[0], False)
    assert int(q.accs.net_position[1]) == -5, "the scenario did not build a short"
    assert q.cover(1, "bid", 7, 100, False) > 0, "no cover loss in the scenario"
    assert q.rcover(1) > 0, "no resting cover loss in the scenario"
    for block, state in enumerate(states):
        _check(state, False, f"short scenario {block}")


@pytest.mark.parametrize("delta", FEE_RESERVE_DELTAS)
def test_the_fee_reserve_is_exact_at_the_boundary(delta):
    """A buy of 20 at 100 needs 2000 plus the larger fee, 5 basis points: 2001. The check must
    agree with gym-CDA (`trader_checks.json`) on cash of exactly that, and one unit either side."""
    from decimal import Decimal

    cash = Decimal("2001") + Decimal(delta)
    book = ob.empty(CAP)
    accs = ja.reset([_u(cash)], [0], [money.rate_to_units("5")])
    got = bool(_approved(book, accs, 0, jt.LIMIT, ob.BID, 20, 200, False, 0, False, 0))
    assert got == load(CHECKS)["fee_reserve"][delta] == (Decimal(delta) >= 0)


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


@pytest.mark.parametrize(
    "net, side, size, ok",
    [
        (0, ob.BID, 10, True), (0, ob.BID, 11, False), (0, ob.ASK, 11, False),
        (4, ob.BID, 6, True), (4, ob.BID, 7, False), (4, ob.ASK, 14, True), (4, ob.ASK, 15, False),
        (-10, ob.ASK, 1, False), (-10, ob.BID, 20, True),
    ],
)  # fmt: skip
def test_an_order_that_could_pass_the_position_limit_is_refused(net, side, size, ok):
    """Issue #592: a limit of 10 contracts either way, counted from the position the order would leave."""
    accs = ja.reset([_u(10**6)] * 2, [0] * 2, [0] * 2, position_limit=[10, 0])
    accs = accs._replace(net_position=jnp.asarray([net, net], jnp.int64))
    book = ob.empty(CAP)
    ask = lambda me, kind: bool(  # noqa: E731
        _approved(book, accs, me, kind, side, size, 200, kind == jt.MARKET, 0, False, 200)
    )
    assert ask(0, jt.LIMIT) is ok and ask(0, jt.MARKET) is ok
    assert ask(1, jt.LIMIT) and ask(1, jt.MARKET)  # 0 is no limit
    assert ask(0, jt.CANCEL)


def test_the_position_limit_counts_what_already_rests_but_not_the_order_replaced():
    accs = ja.reset([_u(10**6)], [0], [0], position_limit=[10])
    book, accs, _, _ = jt.place_order(ob.empty(CAP), accs, 0, jt.LIMIT, ob.BID, 6, 100, 0, False, 0)
    ok = lambda side, size, price: bool(  # noqa: E731
        _approved(book, accs, 0, jt.LIMIT, side, size, price * 2, False, 0, False, 0)
    )
    assert ok(ob.BID, 4, 99) and not ok(ob.BID, 5, 99)
    assert ok(ob.BID, 10, 100)  # replaces the 6 resting at 100
    assert ok(ob.ASK, 10, 110)  # the other side has its own room


def test_a_new_limit_order_past_max_resting_orders_is_refused_and_nothing_else_is():
    """Trained agents filled a side of the book and the run stopped (2026-12-28). With a limit of 2 a
    third resting order is refused; an order that adds none, and a trader with no limit, is not."""
    accs = ja.reset([_u(10**6)] * 2, [0] * 2, [0] * 2, max_resting_orders=[2, 0])
    book = ob.empty(CAP)
    for price in (100, 99, 98):
        for me in (0, 1):
            book, accs, _, _ = jt.place_order(
                book, accs, me, jt.LIMIT, ob.BID, 1, price, 0, False, 0
            )
    resting = [int(((book.qty[ob.BID] > 0) & (book.owner[ob.BID] == me)).sum()) for me in (0, 1)]
    assert resting == [2, 3]
    assert accs.num_rejected_step.tolist() == [1, 0]
    ok = lambda kind, side, price, slot=0, multiple=False: bool(  # noqa: E731
        _approved(
            book, accs, 0, kind, side, 1, price * 2, kind == jt.MARKET, slot, multiple, 0
        )
    )  # fmt: skip
    assert not ok(jt.LIMIT, ob.BID, 97)
    assert ok(jt.LIMIT, ob.BID, 100)  # replaces the order it has there
    assert not ok(jt.LIMIT, ob.BID, 100, multiple=True)  # rests beside it instead
    assert ok(jt.MODIFY, ob.BID, 97, slot=1)
    assert ok(jt.CANCEL, ob.BID, 97)
    assert ok(jt.MARKET, ob.BID, 97)
    assert ok(jt.LIMIT, ob.ASK, 110)  # the other side has its own room
