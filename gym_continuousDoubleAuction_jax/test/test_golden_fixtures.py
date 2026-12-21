"""The golden fixtures: stored gym-CDA outputs the JAX tests check against.

Two directions, so neither side can drift alone: the JAX code is held to the stored file, and
the stored file is held to a fresh run of gym-CDA.
"""

import importlib.util
import json
from decimal import Decimal
from pathlib import Path

import pytest

from gym_continuousDoubleAuction_jax.envs.account import money

GOLDEN = Path(__file__).resolve().parent / "golden"


def _generate():
    spec = importlib.util.spec_from_file_location("golden_generate", GOLDEN / "generate.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _stored(name):
    return json.loads((GOLDEN / name).read_text(encoding="utf-8"))


@pytest.mark.parametrize("name", ["fees.json", "orderbook_streams.json"])
def test_a_fixture_is_what_gym_cda_produces_now(name):
    build, render = _generate().FIXTURES[name]
    assert (GOLDEN / name).read_text(encoding="utf-8") == render(build()), (
        f"gym-CDA's output for {name} changed, or the fixture was edited: regenerate it on purpose"
    )


@pytest.mark.parametrize("case", _stored("fees.json"))
def test_the_integer_fee_equals_the_stored_gym_cda_fee(case):
    rate = money.rate_to_units(case["maker_bps"] if case["role"] == "maker" else case["taker_bps"])
    fee = money.fee_units(int(case["price"]) * int(case["qty"]), rate)
    assert money.from_units(fee) == Decimal(case["fee"])


def test_the_fixture_covers_both_roles_and_a_rebate():
    cases = _stored("fees.json")
    assert {c["role"] for c in cases} == {"maker", "taker"}
    assert any(Decimal(c["fee"]) < 0 for c in cases), "no rebate case"
    assert any(Decimal(c["fee"]) == 0 for c in cases) and any(Decimal(c["fee"]) > 0 for c in cases)


def _replay(stream):
    """Run one stored stream through the JAX book; yield (op, got) for each operation."""
    import numpy as np

    from gym_continuousDoubleAuction_jax.envs.orderbook import orderbook as ob

    side_of = {"bid": ob.BID, "ask": ob.ASK}
    rule = ob.FIFO if stream["rule"] == "fifo" else ob.PRO_RATA
    book = ob.empty(256)
    for op in stream["ops"]:
        s = side_of[op["side"]]
        if op["op"] == "cancel":
            book = ob.cancel_order(book, s, op["oid"])
            fills, rest = None, ob.Resting(0, 0)
        elif op["op"] == "modify":
            book, fills, rest = ob.modify_order(book, s, op["oid"], op["price"], op["qty"], rule)
        else:
            kind = ob.MARKET if op["op"] == "market" else ob.LIMIT
            book, fills, rest = ob.process_order(
                book, s, kind, op["price"], op["qty"], op["owner"], rule
            )
        got = []
        if fills is not None:
            q = np.asarray(fills.qty)
            idx = [i for i in np.argsort(np.asarray(fills.rank)) if q[i] > 0]
            got = [
                [
                    int(fills.price[i]),
                    int(q[i]),
                    int(fills.owner[i]),
                    int(fills.oid[i]),
                    int(fills.new_qty[i]),
                ]
                for i in idx
            ]
        yield op, book, got, [int(rest.oid), int(rest.qty)]


@pytest.mark.parametrize(
    "stream", _stored("orderbook_streams.json"), ids=lambda s: f"{s['rule']}-{s['seed']}"
)
def test_the_jax_book_replays_a_stored_gym_cda_stream_exactly(stream):
    import numpy as np

    last = None
    for op, book, got, rest in _replay(stream):
        want = [f[:5] for f in op["fills"]]
        assert (got if stream["rule"] == "fifo" else sorted(got)) == (
            want if stream["rule"] == "fifo" else sorted(want)
        ), op
        assert rest == op["rest"], op
        assert (int(book.clock), int(book.next_oid)) == (op["clock"], op["next_oid"]), op
        last = book
    final = sorted(
        [
            name,
            int(last.oid[s, i]),
            int(last.price[s, i]),
            int(last.qty[s, i]),
            int(last.time[s, i]),
            int(last.owner[s, i]),
        ]
        for s, name in ((0, "bid"), (1, "ask"))
        for i in np.nonzero(np.asarray(last.qty[s]) > 0)[0]
    )
    assert final == stream["resting"]


def test_the_stored_streams_reach_every_branch():
    ops = [o for s in _stored("orderbook_streams.json") for o in s["ops"]]
    kinds = {o["op"] for o in ops}
    assert kinds == {"limit", "market", "cancel", "modify"}
    assert sum(1 for o in ops if o["fills"]) > 40, "too few operations traded"
    assert any(o["op"] == "modify" and o["fills"] for o in ops), "no modify traded"
    assert any(o["op"] == "modify" and not o["fills"] and o["rest"][0] for o in ops), (
        "no resting modify"
    )
    assert any(o["op"] == "cancel" and o["oid"] > 0 for o in ops)
