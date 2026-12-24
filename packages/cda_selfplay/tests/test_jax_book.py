"""The JAX book fills exactly as gym-CDA's RLlib OrderBook did, on the same orders.

Random sequences of limit orders, market orders and cancels went through gym-CDA's RLlib
`OrderBook`; the orders, the fills each one made and the resting orders at the end are
frozen in `fixtures/book_reference.json` (how they were made: `fixtures/README.md`). The
RLlib package is being removed (#547), so the reference is a fixture, not an import.

Here the same orders go through the JAX book. After every order the fills must match
one for one, in priority order: price, quantity, the resting order's owner and its
order id. At the end both books must hold the same resting orders.
"""

from __future__ import annotations

import json
import os

import numpy as np
import pytest

jax = pytest.importorskip("jax")

import jax.numpy as jnp  # noqa: E402

from cda_selfplay import book as jb  # noqa: E402

_submit = jax.jit(jb.submit)
_cancel = jax.jit(jb.cancel)

_FIXTURE = os.path.join(os.path.dirname(__file__), "fixtures", "book_reference.json")
_SIDE = {"bid": jb.BID, "ask": jb.ASK}
_KIND = {"market": jb.MARKET, "limit": jb.LIMIT}


def _jax_resting(book):
    out = set()
    qty = np.asarray(book.qty)
    for s, name in ((jb.BID, "bid"), (jb.ASK, "ask")):
        for i in np.nonzero(qty[s] > 0)[0]:
            out.add(
                (
                    name,
                    int(book.oid[s, i]),
                    int(book.price[s, i]),
                    int(qty[s, i]),
                    int(book.owner[s, i]),
                )
            )
    return out


def _jax_fills(fills):
    """(price, qty, resting owner, resting order id), in the order the fills were made."""
    q = np.asarray(fills.qty)
    idx = np.nonzero(q > 0)[0]
    idx = idx[np.argsort(np.asarray(fills.rank)[idx])]
    return [(int(fills.price[i]), int(q[i]), int(fills.owner[i]), int(fills.oid[i])) for i in idx]


def _case(rule, seed):
    with open(_FIXTURE) as fh:
        return json.load(fh)["cases"][f"{rule}_seed{seed}"]


@pytest.mark.parametrize("rule", ["fifo", "pro_rata"])
@pytest.mark.parametrize("seed", [0, 1, 2])
def test_fills_and_book_match_gym_cda(seed, rule):
    case = _case(rule, seed)
    jrule = jb.FIFO if rule == "fifo" else jb.PRO_RATA
    book = jb.empty(256)
    assert len(case["orders"]) == 600
    for step, (order, want) in enumerate(zip(case["orders"], case["fills"], strict=True)):
        if order[0] == "cancel":
            book = _cancel(book, order[2])
            assert want == [], f"{rule} seed {seed}, order {step}: a cancel filled"
            continue
        kind, side, price, qty, owner = order
        book, fills, _, _ = _submit(book, _SIDE[side], _KIND[kind], price, qty, owner, jrule)
        got = _jax_fills(fills)
        want = [tuple(f) for f in want]
        assert sorted(got) == sorted(want), f"{rule} seed {seed}, order {step}"
        if rule == "fifo":
            assert got == want, f"seed {seed}, order {step}"
    assert int(book.overflow) == 0
    assert _jax_resting(book) == {tuple(r) for r in case["resting"]}


def test_fixture_holds_every_case_and_every_kind_of_order():
    with open(_FIXTURE) as fh:
        cases = json.load(fh)["cases"]
    assert sorted(cases) == sorted(f"{r}_seed{s}" for r in ("fifo", "pro_rata") for s in (0, 1, 2))
    for case in cases.values():
        kinds = {o[0] for o in case["orders"]}
        assert kinds == {"cancel", "market", "limit"}
        assert sum(len(f) for f in case["fills"]) > 100


def test_market_remainder_lapses_and_limit_rests():
    book = jb.empty(8)
    book, _, _, oid = _submit(book, jb.ASK, jb.LIMIT, 101, 3, 1)
    assert int(oid) == 1
    book, fills, rem, rested = _submit(book, jb.BID, jb.MARKET, 0, 5, 2)
    assert int(fills.qty.sum()) == 3 and int(rem) == 2 and int(rested) == 0
    assert int(jnp.sum(book.qty)) == 0
    book, fills, rem, rested = _submit(book, jb.BID, jb.LIMIT, 100, 4, 2)
    assert int(fills.qty.sum()) == 0 and int(rested) == 3
    assert int(jnp.sum(book.qty[jb.BID])) == 4
