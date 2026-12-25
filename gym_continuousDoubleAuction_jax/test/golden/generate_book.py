"""Generate the order-book and trader fixtures from gym-CDA, the reference (issue #548).

    python gym_continuousDoubleAuction_jax/test/golden/generate_book.py

`book_cases.json`: `test_orderbook.play_stream` played through gym-CDA's `OrderBook` (a digest of
each operation's answer and the resting orders at the end), and the small cases of that file by
name: what rests after a modify, a cancel's clock, the own-order ranking.

`trader_checks.json`: real gym-CDA traders acting on a real book; at each checkpoint the book,
the accounts and the last trade price, each trader's candidate orders and a digest of gym-CDA's
answers to `test_trader.trader_answers` (and to `test_trader.self_match_answers`), so the JAX test
loads the state and asks the same queries. Regenerate only on purpose, with the reason in the
commit message.
"""

import copy
import importlib.util
import sys
from decimal import Decimal
from pathlib import Path

HERE = Path(__file__).resolve().parent
TEST = HERE.parent
ROOT = HERE.parents[2]
for path in (TEST, ROOT, ROOT / "deprecated"):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

import numpy as np  # noqa: E402

from frozen import digest, render_cases  # noqa: E402
from gym_continuousDoubleAuction_jax.envs.account import money  # noqa: E402

from gym_continuousDoubleAuction.envs.agent.trader import Trader  # noqa: E402
from gym_continuousDoubleAuction.envs.orderbook.orderbook import OrderBook  # noqa: E402

_u = money.to_units


def _module(name):
    spec = importlib.util.spec_from_file_location(name[:-3], TEST / name)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _resting(lob):
    return {
        (name, int(oid), int(o.price), int(o.quantity), int(o.timestamp), int(o.trade_id))
        for name, tree in (("bid", lob.bids), ("ask", lob.asks))
        for oid, o in tree.order_map.items()
    }


def _fills(trades):
    return [
        (
            int(t["price"]),
            int(t["quantity"]),
            int(t["counter_party"]["ID"]),
            int(t["counter_party"]["order_id"]),
            int(t["counter_party"]["new_book_quantity"] or 0),
            int(t["init_party"]["ID"]),
            t["init_party"]["side"],
            int(t["timestamp"]),
        )
        for t in trades
    ]


def _rest(in_book):
    return [0, 0] if in_book is None else [int(in_book["order_id"]), int(in_book["quantity"])]


class GymBook:
    """gym-CDA's book behind `test_orderbook.play_stream`'s calls."""

    def __init__(self, rule):
        self.lob = OrderBook(matching_rule=rule)

    def resting(self):
        return _resting(self.lob)

    def cancel(self, side, oid):
        self.lob.cancel_order(side, oid)

    def modify(self, side, oid, price, qty, owner):
        trades, in_book = self.lob.modify_order(
            oid, {"side": side, "price": price, "quantity": qty}
        )
        return ([] if owner is None else _fills(trades)), _rest(in_book)

    def process(self, kind, side, price, qty, owner):
        quote = {"type": kind, "side": side, "quantity": qty, "trade_id": owner}
        if kind == "limit":
            quote["price"] = price
        trades, in_book = self.lob.process_order(quote, False, False)
        return _fills(trades), _rest(in_book)

    def clock(self):
        return [self.lob.time, self.lob.next_order_id]


def _limit(lob, side, price, qty, owner):
    quote = {"type": "limit", "side": side, "price": price, "quantity": qty, "trade_id": owner}
    return lob.process_order(quote, False, False)


def book_cases():
    t = _module("test_orderbook.py")
    out = {}
    for seed, rule in t.STREAMS:
        answers, resting = t.play_stream(GymBook(rule), seed, rule)
        out[f"stream/{rule}/{seed}"] = {"answers": answers, "resting": resting}

    for name, qty in (("modify_lowers", 3), ("modify_raises", 8)):
        lob = OrderBook()
        for owner in (1, 2):
            _limit(lob, "bid", 100, 5, owner)
        lob.modify_order(1, {"side": "bid", "price": 100, "quantity": qty})
        out[name] = {"resting": _resting(lob)}

    lob = OrderBook()
    _limit(lob, "ask", 102, 4, 7)
    _limit(lob, "bid", 100, 6, 1)
    trades, in_book = lob.modify_order(2, {"side": "bid", "price": 102, "quantity": 6})
    out["modify_across"] = {
        "fills": _fills(trades),
        "rest": _rest(in_book),
        "resting": _resting(lob),
    }

    lob = OrderBook()
    lob.cancel_order("bid", 99)
    out["cancel_missing"] = [lob.time, lob.next_order_id]

    lob = OrderBook()
    trades, in_book = lob.modify_order(5, {"side": "ask", "price": 100, "quantity": 2})
    out["modify_missing"] = {
        "trades": len(trades),
        "rested": in_book is not None,
        "clock": lob.time,
    }

    try:
        _limit(OrderBook(), "bid", 100, 0, 1)
        out["zero_quantity_raises"] = False
    except ValueError:
        out["zero_quantity_raises"] = True

    for seed in t.RANKING_SEEDS:
        lob = OrderBook()
        for order in t.ranking_orders(seed):
            _limit(lob, *order)
        ranking = {}
        for side, tree in (("bid", lob.bids), ("ask", lob.asks)):
            prices = sorted(tree.price_map, reverse=side == "bid")  # best price first
            levels = [tree.price_map[p] for p in prices]
            for owner in range(3):
                ranking[f"{side}/{owner}"] = [
                    int(o.order_id) for ol in levels for o in ol if o.trade_id == owner
                ]
        out[f"ranking/{seed}"] = ranking
    return out


# --- the trader ----------------------------------------------------------------------------------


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


def _random_step(rng, lob, traders):
    """One random order by a random trader, then a mark at the last trade, as the exchange does."""
    t = traders[int(rng.integers(len(traders)))]
    otype = ("market", "limit", "limit", "limit", "modify", "cancel")[int(rng.integers(6))]
    side = ("bid", "ask")[int(rng.integers(2))]
    size, price = int(rng.integers(1, 7)), int(rng.integers(97, 104))
    slot = int(rng.integers(0, 4))
    t.place_order(otype, side, size, -1.0 if otype == "market" else price, lob, traders, slot=slot)
    for tr in traders:
        if lob.tape:
            tr.acc.mark_to_mkt(tr.ID, lob.tape[-1]["price"])


def _state(lob, traders):
    """The book (in slot order) and the accounts, as `worldkit.book_from_rows` and
    `worldkit.accs_from_snapshot` load them."""
    rows = [
        [s, int(oid), int(o.price), int(o.quantity), int(o.timestamp), int(o.trade_id)]
        for s, tree in ((0, lob.bids), (1, lob.asks))
        for oid, o in tree.order_map.items()
    ]
    accs = {
        "init": [_u(t.acc.init_nav) for t in traders],
        "maker": [money.rate_to_units(t.acc.maker_fee_bps) for t in traders],
        "taker": [money.rate_to_units(t.acc.taker_fee_bps) for t in traders],
        "entry_vwap": [
            int((Decimal(t.acc.entry_vwap) * money.UNIT).to_integral_value()) for t in traders
        ],
    }
    for field in ("cash", "cash_on_hold", "position_val", "cost_basis", "nav"):
        accs[field] = [_u(getattr(t.acc, field)) for t in traders]
    accs["net_position"] = [int(t.acc.net_position) for t in traders]
    return {
        "book": rows,
        "clock": lob.time,
        "next_oid": lob.next_order_id,
        "last2": int(lob.tape[-1]["price"]) * 2 if lob.tape else 0,
        "accs": accs,
    }


class GymQueries:
    """gym-CDA's answers to `test_trader.trader_answers`' queries."""

    def __init__(self, lob, traders):
        self.lob, self.traders = lob, traders

    def touch(self, me, side):
        return [int(oid) for oid, _ in self.traders[me]._own_orders_from_touch(self.lob, side)]

    def exposure(self, me, side):
        return int(self.traders[me]._resting_exposure(self.lob, side))

    def opening(self, me, side, size):
        return [int(x) for x in self.traders[me]._opening_size(self.lob, side, size)]

    def sweep(self, me, side, size):
        cost, filled = self.traders[me]._sweep_cost(self.lob, side, size, skip=1)
        return [_u(cost), int(filled)]

    def cover(self, me, side, size, price, market):
        return _u(self.traders[me]._loss_on_cover(self.lob, side, size, -1.0 if market else price))

    def rcover(self, me):
        return _u(self.traders[me]._resting_cover_loss(self.lob))

    def fees(self, me):
        return _u(self.traders[me]._resting_maker_fees(self.lob))

    def escrow(self, me):
        return _u(self.traders[me]._closing_escrow(self.lob))

    def approved(self, me, otype, side, size, price, slot):
        gp = -1.0 if otype == "market" else price
        return bool(
            self.traders[me]._order_approved(side, size, gp, self.lob, type=otype, slot=slot)
        )

    def order_id(self, me, otype, side, price, slot):
        quote = {"trade_id": me, "side": side, "price": price, "type": otype, "slot": slot}
        return int(self.traders[me]._get_order_ID(self.lob, quote)[0])

    def can_pay(self, me, side, size, p2):
        return bool(self.traders[me].can_pay_at_clearing(self.lob, side, size, Decimal(p2) / 2))

    def own_resting(self, me, side):
        tree = self.lob.bids if side == "bid" else self.lob.asks
        return [
            (int(oid), int(o.quantity), int(o.price))
            for oid, o in tree.order_map.items()
            if int(o.trade_id) == me
        ]

    def can_pay_resting(self, me, side, qty, price, oid):
        return bool(
            self.traders[me].can_pay_at_clearing(
                self.lob, side, qty, Decimal(205) / 2, resting_limit=price, resting_order_id=oid
            )
        )


def _candidates(rng, k=6):
    out = []
    for _ in range(k):
        otype = ("market", "limit", "limit", "modify", "cancel")[int(rng.integers(5))]
        side = ("bid", "ask")[int(rng.integers(2))]
        out.append(
            [
                otype,
                side,
                int(rng.integers(1, 9)),
                int(rng.integers(97, 104)),
                int(rng.integers(0, 4)),
            ]
        )
    return out


def _checkpoint(t, rng, lob, traders):
    """The state and, per trader, its candidate orders and the digest of gym-CDA's answers."""
    state = _state(lob, traders)
    q = GymQueries(lob, traders)
    state["candidates"], state["answers"] = [], []
    for me in range(len(traders)):
        candidates = _candidates(rng)
        state["candidates"].append(candidates)
        state["answers"].append(digest(t.trader_answers(q, me, candidates)))
    return state


def _self_match(t, lob, traders):
    state = _state(lob, traders)
    state["answers"] = []
    for tr in traders:
        out = []
        for otype, side, price in t.SELF_MATCH_ORDERS:
            lob2, tr2 = copy.deepcopy(lob), copy.deepcopy(tr)
            n = tr2._prevent_self_match(lob2, otype, side, float(price))
            out.append([n, _resting(lob2), _u(tr2.acc.cash), _u(tr2.acc.cash_on_hold), lob2.time])
        lob3, tr3 = copy.deepcopy(lob), copy.deepcopy(tr)
        n = tr3.cancel_all_orders(lob3)
        out.append([n, _resting(lob3), _u(tr3.acc.cash), _u(tr3.acc.cash_on_hold), lob3.time])
        state["answers"].append(digest(out))
    return state


def trader_checks():
    t = _module("test_trader.py")
    out = {}
    for seed, flag in t.CASH_CHECK_RUNS:
        rng = np.random.default_rng(seed)
        lob, traders = OrderBook(), _traders(t.CASH, allow_multiple=flag)
        states = []
        for _ in range(t.BLOCKS):
            for _ in range(t.STEPS_PER_CHECK):
                _random_step(rng, lob, traders)
            states.append(_checkpoint(t, rng, lob, traders))
        out[f"cash_check/{seed}/{flag}"] = states

    for seed in t.SELF_MATCH_SEEDS:
        rng = np.random.default_rng(seed)
        lob, traders = OrderBook(), _traders(t.CASH)
        for _ in range(150):
            _random_step(rng, lob, traders)
        out[f"self_match/{seed}"] = _self_match(t, lob, traders)

    # trader 1 sells 5 at 40; the market is then at 110 and 120, with its bid at 105 resting
    lob, traders = OrderBook(), _traders([1_000_000, 800, 1_000_000])
    traders[0].place_order("limit", "bid", 5, 40, lob, traders)
    traders[1].place_order("market", "ask", 5, -1.0, lob, traders)
    traders[2].place_order("limit", "ask", 8, 120, lob, traders)
    traders[2].place_order("limit", "ask", 8, 110, lob, traders)
    traders[1].place_order("limit", "bid", 5, 105, lob, traders)
    for tr in traders:
        tr.acc.mark_to_mkt(tr.ID, Decimal(110))
    rng = np.random.default_rng(0)
    out["short_with_a_loss"] = [_checkpoint(t, rng, lob, traders) for _ in range(3)]

    out["fee_reserve"] = {}
    for delta in t.FEE_RESERVE_DELTAS:
        lob, traders = OrderBook(), _traders([Decimal("2001") + Decimal(delta)], maker="0")
        out["fee_reserve"][delta] = bool(
            traders[0]._order_approved("bid", 20, 100, lob, type="limit")
        )
    return out


FIXTURES = {
    "book_cases.json": (book_cases, render_cases),
    "trader_checks.json": (trader_checks, render_cases),
}


def main() -> None:
    for name, (build, render) in FIXTURES.items():
        (HERE / name).write_text(render(build()), encoding="utf-8", newline="\n")
        print("wrote", HERE / name)


if __name__ == "__main__":
    main()
