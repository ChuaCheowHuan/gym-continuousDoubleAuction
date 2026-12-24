"""The JAX batch auction: what the stored gym-CDA auctions do not already pin down.

The comparison with gym-CDA's `OrderBook.clear_batch` is `test_golden_fixtures.py`'s: 40 seeded
auctions (a random resting book, a batch of new orders and modifies, a reference price and an
affordability rule that turns some owners away) are stored in `golden/batch_scenarios.json` with
every trade, what rests and lapses, who sat out, the clock, the last order id and the tick-rule
state, and the JAX batch must replay each exactly. Prices inside the auction are half-ticks in the
JAX version, because the reference price is a midpoint.

This file used to run 240 more auctions against gym-CDA itself, half of them with no
affordability rule at all (issue #548). That half is kept as a JAX-only invariant: clearing with
no rule must equal clearing with a rule that never refuses, on the same stored auctions.
"""

import pytest

import jax
import jax.numpy as jnp

from frozen import load
from gym_continuousDoubleAuction_jax.envs.orderbook import orderbook as ob

CAP, QCAP = 32, 16
SIDE = {"bid": ob.BID, "ask": ob.ASK}


@jax.jit
def _clear_free(book, batch, ref2, has_ref, rule):
    return ob.clear_batch(book, batch, ref2, has_ref, rule, None)


@jax.jit
def _clear_always(book, batch, ref2, has_ref, rule):
    def affordable(owner, side, qty, p2, lim2, oid, resting):
        return qty >= 0

    return ob.clear_batch(book, batch, ref2, has_ref, rule, affordable)


def _queued(scenario):
    rule = ob.FIFO if scenario["rule"] == "fifo" else ob.PRO_RATA
    book = ob.empty(CAP)
    for side, price, qty, owner in scenario["book_ops"]:
        book = ob.process_order(book, SIDE[side], ob.LIMIT, price, qty, owner, rule)[0]
    batch = ob.empty_batch(QCAP)
    for op in scenario["queue_ops"]:
        if op[0] == "modify":
            _, side, oid, price, qty = op
            book, batch = ob.queue_modify(book, batch, SIDE[side], oid, price, qty)
        else:
            kind, side, price, qty, owner = op
            k = ob.MARKET if kind == "market" else ob.LIMIT
            book, batch = ob.queue_order(book, batch, SIDE[side], k, price, qty, owner)
    return book, batch, rule


@pytest.mark.parametrize("rule", ["fifo", "pro_rata"])
def test_no_affordability_rule_clears_as_a_rule_that_never_refuses(rule):
    scenarios = [s for s in load("batch_scenarios.json") if s["rule"] == rule]
    traded = 0
    for scenario in scenarios:
        book, batch, jrule = _queued(scenario)
        ref2 = scenario["ref2"]
        args = (book, batch, ref2 or 0, ref2 is not None, jrule)
        free_book, free = _clear_free(*args)
        always_book, always = _clear_always(*args)
        for a, b in zip(
            jax.tree_util.tree_leaves((free_book, free)),
            jax.tree_util.tree_leaves((always_book, always)),
        ):
            assert bool(jnp.array_equal(a, b)), scenario["seed"]
        assert not bool(free.unaffordable.any())
        traded += int((free.trades.qty > 0).sum())
    assert traded > 40, "too few batches traded for the comparison to mean anything"
