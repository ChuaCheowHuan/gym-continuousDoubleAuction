"""Generate the world tapes from gym-CDA, the reference (issue #548).

    python gym_continuousDoubleAuction_jax/test/golden/generate_world.py

`test_place_order.py` and `test_batch_flow.py` each list their scripted runs in `WORLD_CASES`:
a key, the world's settings and a script that places orders through a world. Here every script
runs through real gym-CDA traders and book, and each call's answer (`worldkit.observe`: the
fills, what rests, the resting book, the clock and every exact account field) is stored as a
digest, with the mark that ends the call and, every `worldkit.CHECKPOINT` calls and after the
last, the bounded fields (`entry_vwap`, `realised_pnl`). `worldkit.World` replays the same scripts in
JAX against the stored tape. Regenerate only on purpose, with the reason in the commit message.
"""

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

import worldkit as wk  # noqa: E402
from frozen import digest, render_cases  # noqa: E402

from gym_continuousDoubleAuction.envs.agent.trader import Trader  # noqa: E402
from gym_continuousDoubleAuction.envs.orderbook.orderbook import OrderBook  # noqa: E402

SCRIPTED = ("test_place_order.py", "test_batch_flow.py")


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
        )
        for t in trades
    ]


class GymWorld:
    """Real gym-CDA traders and book, with the same calls as `worldkit.World`, recording a tape."""

    def __init__(self, key, allow_multiple, rule, cash=wk.CASH):
        self.key, self.n = key, len(cash)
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
        self.tape, self.where = [], ""

    def counter(self, me, field):
        return int(getattr(self.traders[me].acc, field))

    def _accounts(self):
        return [
            [int(getattr(t.acc, f)) if f in wk.INTS else wk._u(getattr(t.acc, f)) for f in wk.EXACT]
            for t in self.traders
        ]

    def _approx(self):
        return [
            [wk._round_units(t.acc.entry_vwap), wk._round_units(t.acc.realised_pnl)]
            for t in self.traders
        ]

    def _record(self, answer, mark):
        entry = [digest(answer), None]  # [digest, mark, (bounded fields at a checkpoint)]
        if len(self.tape) % wk.CHECKPOINT == wk.CHECKPOINT - 1:
            entry.append(self._approx())
        self.tape.append(entry)
        if mark and self.lob.tape:  # the call ends: every account is marked at the last trade
            price = self.lob.tape[-1]["price"]
            for t in self.traders:
                t.acc.mark_to_mkt(t.ID, price)
            entry[1] = int(Decimal(price) * 2)

    def finish(self):
        """The tape: every call, and the bounded fields after the last one."""
        return {"calls": self.tape, "end": self._approx()}

    def step(self, me, otype, side, size, price, slot):
        for t in self.traders:
            t.acc.clear_step_counters()
        trades, in_book = self.traders[me].place_order(
            otype,
            side,
            size,
            -1.0 if otype == "market" else price,
            self.lob,
            self.traders,
            slot=slot,
        )
        rest = [0, 0] if not in_book else [int(in_book["order_id"]), int(in_book["quantity"])]
        answer = wk.observe(
            "step",
            fills=_fills(trades),
            rest=rest,
            book=_resting(self.lob),
            clock=[self.lob.time, self.lob.next_order_id],
            accs=self._accounts(),
        )
        self._record(answer, mark=True)
        return len(trades), bool(in_book)

    def begin_batch(self):
        self.lob.begin_batch()

    def queue(self, me, otype, side, size, price, slot):
        self.traders[me].acc.clear_step_counters()
        self.traders[me].place_order(
            otype,
            side,
            size,
            -1.0 if otype == "market" else price,
            self.lob,
            self.traders,
            slot=slot,
        )
        queued = [
            [
                wk.SIDE[q["side"]],
                wk.TYPES[q["type"]],
                int(q["quantity"]),
                int(q["trade_id"]),
                int(q["order_id"]),
                int(q["timestamp"]),
                int(q["price"]) if q["type"] == "limit" else None,
            ]
            for q in self.lob.pending
        ]
        answer = wk.observe(
            "queue",
            queue=queued,
            book=_resting(self.lob),
            clock=[self.lob.time, self.lob.next_order_id],
            accs=self._accounts(),
        )
        self._record(answer, mark=False)

    def clear(self, ref2):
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
        settled = [sum(len(t) for t, _ in results.values()), len(self.lob.batch_unaffordable)]
        answer = wk.observe(
            "clear",
            book=_resting(self.lob),
            clock=[self.lob.time, self.lob.next_order_id],
            accs=self._accounts(),
            settled=settled,
        )
        self._record(answer, mark=True)
        return tuple(settled)


def _module(name):
    spec = importlib.util.spec_from_file_location(name[:-3], TEST / name)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def world_tapes():
    """Every scripted run of the world tests, through gym-CDA: key -> tape."""
    out = {}
    for name in SCRIPTED:
        for key, (settings, play) in _module(name).WORLD_CASES.items():
            world = GymWorld(key, **settings)
            play(world)
            out[key] = world.finish()
    return out


FIXTURES = {"world_tapes.json": (world_tapes, render_cases)}  # worldkit.WORLDS


def main() -> None:
    for name, (build, render) in FIXTURES.items():
        (HERE / name).write_text(render(build()), encoding="utf-8", newline="\n")
        print("wrote", HERE / name)


if __name__ == "__main__":
    main()
