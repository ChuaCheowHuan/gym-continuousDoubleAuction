"""A whole batch step in JAX equals gym-CDA's: place, clear, settle.

Real gym-CDA traders each place one order into an open batch (market, limit, modify, cancel; the
cash check applies as usual); the batch clears at one price with the traders' own affordability
rule; each trader's result is settled. The same flow runs through `place_order_batched`,
`clear_batch` (with `make_affordable`) and `settle_batch` on mirrored arrays. After every queued
order and after the clearing the queue, the book and every account field must be equal. Between
batches an ordinary sequential step is played, so the book and the positions are not empty.
"""

import numpy as np
import pytest

from worldkit import N, _World


def _batch_round(w, rng, per_round):
    w.begin_batch()
    for me in rng.permutation(N)[:per_round]:
        otype = ("market", "limit", "limit", "limit", "modify", "cancel")[int(rng.integers(6))]
        side = ("bid", "ask")[int(rng.integers(2))]
        w.queue(
            int(me),
            otype,
            side,
            int(rng.integers(1, 7)),
            int(rng.integers(97, 104)),
            int(rng.integers(0, 4)),
        )
    ref2 = int(rng.integers(194, 210)) if rng.random() < 0.8 else None
    return w.clear(ref2)


@pytest.mark.parametrize("allow_multiple", [False, True])
@pytest.mark.parametrize("rule", ["fifo", "pro_rata"])
@pytest.mark.parametrize("seed", [0, 1, 2])
def test_batch_steps_match_gym_cda(seed, rule, allow_multiple):
    rng = np.random.default_rng(seed)
    w = _World(allow_multiple, rule)
    settled = turned_away = 0
    for rnd in range(14):
        w.where = f"{rule} seed {seed} flag {allow_multiple} round {rnd}"
        for _ in range(2):  # an ordinary step in between, so there is a book and positions
            me = int(rng.integers(N))
            side = ("bid", "ask")[int(rng.integers(2))]
            w.step(
                me,
                ("limit", "market")[int(rng.integers(2))],
                side,
                int(rng.integers(1, 7)),
                int(rng.integers(97, 104)),
                0,
            )
        n, away = _batch_round(w, rng, int(rng.integers(3, N + 1)))
        settled += n
        turned_away += away
    assert settled > 10, "too few batch trades"


def test_batches_reach_sit_outs_and_trades_between_two_queued_orders():
    totals = dict(settled=0, away=0)
    for seed in range(6):
        rng = np.random.default_rng(100 + seed)
        # traders with just enough for their order at its own limit, not at a higher clearing price
        w = _World(False, "fifo", cash=[1_000_000, 650, 620, 610, 605, 600])
        for rnd in range(14):
            w.where = f"coverage seed {seed} round {rnd}"
            w.step(
                int(rng.integers(N)),
                "limit",
                ("bid", "ask")[int(rng.integers(2))],
                int(rng.integers(1, 7)),
                int(rng.integers(97, 104)),
                0,
            )
            n, away = _batch_round(w, rng, N)
            totals["settled"] += n
            totals["away"] += away
    assert totals["settled"] > 40 and totals["away"] > 3, totals


def test_settlement_follows_queue_order_not_the_order_the_trades_were_paired_in():
    """Position changes do not commute: an account that is the resting party of one trade and the
    initiator of another ends differently if the two are booked the other way round. gym-CDA books
    each queued order's trades in queue order; so must the JAX settlement. Built by hand so that
    the pairing order and the queue order disagree."""
    from decimal import Decimal

    import jax.numpy as jnp

    from gym_continuousDoubleAuction.envs.account.account import Account
    from gym_continuousDoubleAuction_jax.envs.account import account as ja
    from gym_continuousDoubleAuction_jax.envs.account import money
    from gym_continuousDoubleAuction_jax.envs.orderbook import orderbook as ob
    from gym_continuousDoubleAuction_jax.envs.agent import trader as jt

    def party(owner, side, resting):
        return {
            "ID": owner,
            "side": side,
            "order_id": None,
            "new_book_quantity": None,
            "resting": resting,
            "limit_price": None,
        }

    # trade A (paired first, belongs to queued order 1): account 0 buys 3 at 100 from account 1
    # trade B (paired second, belongs to queued order 0): account 2 buys 5 at 110 from account 0
    trade_a = {
        "price": Decimal(100),
        "quantity": 3,
        "init_party": party(0, "bid", False),
        "counter_party": party(1, "ask", True),
    }
    trade_b = {
        "price": Decimal(110),
        "quantity": 5,
        "init_party": party(2, "bid", False),
        "counter_party": party(0, "ask", True),
    }
    g = [
        Account(i, cash=Decimal(10_000), maker_fee_bps=Decimal(0), taker_fee_bps=Decimal(0))
        for i in range(3)
    ]
    for trade in (trade_b, trade_a):  # queue order: order 0's trade first
        g[trade["init_party"]["ID"]].process_acc(trade, "init_party")
        g[trade["counter_party"]["ID"]].process_acc(trade, "counter_party")

    def row(trade, recv):
        buy_init = trade["init_party"]["side"] == "bid"
        b = trade["init_party"] if buy_init else trade["counter_party"]
        s = trade["counter_party"] if buy_init else trade["init_party"]
        return dict(
            price2=int(trade["price"]) * 2,
            qty=trade["quantity"],
            buy_owner=b["ID"],
            buy_resting=b["resting"],
            sell_owner=s["ID"],
            sell_resting=s["resting"],
            init_is_buy=buy_init,
            recv=recv,
        )

    rows = [row(trade_a, 1), row(trade_b, 0)]
    z = lambda: jnp.zeros(4, jnp.int32)  # noqa: E731
    cols = {
        k: z()
        for k in (
            "price2",
            "qty",
            "buy_owner",
            "buy_oid",
            "buy_new_qty",
            "buy_limit2",
            "sell_owner",
            "sell_oid",
            "sell_new_qty",
            "sell_limit2",
        )
    }
    flags = {k: jnp.zeros(4, bool) for k in ("buy_resting", "sell_resting", "init_is_buy")}
    recv = jnp.full(4, -1, jnp.int32)
    for i, r in enumerate(rows):
        for k in ("price2", "qty", "buy_owner", "sell_owner"):
            cols[k] = cols[k].at[i].set(r[k])
        for k in ("buy_resting", "sell_resting", "init_is_buy"):
            flags[k] = flags[k].at[i].set(r[k])
        recv = recv.at[i].set(r["recv"])
    trades = ob.Trades(**cols, **flags, recv=recv, time=jnp.int32(1))
    batch = ob.empty_batch(2)._replace(
        owner=jnp.array([2, 0], jnp.int32), live=jnp.array([True, True]), n=jnp.int32(2)
    )
    cleared = ob.Cleared(
        trades=trades,
        price2=jnp.int32(0),
        volume=jnp.int32(8),
        rest_oid=jnp.zeros(2, jnp.int32),
        rest_qty=jnp.zeros(2, jnp.int32),
        unaffordable=jnp.zeros(2, bool),
        filled=jnp.zeros(2, jnp.int32),
    )
    accs = ja.reset([money.to_units(10_000)] * 3, [0] * 3, [0] * 3)
    out = jt.settle_batch(accs, batch, cleared)
    for i in range(3):
        for field in ("cash", "cash_on_hold", "position_val", "cost_basis"):
            assert int(getattr(out, field)[i]) == money.to_units(getattr(g[i], field)), (i, field)
        assert int(out.net_position[i]) == g[i].net_position, i
    # and the other order really would have ended differently, so the test is not vacuous
    h = [
        Account(i, cash=Decimal(10_000), maker_fee_bps=Decimal(0), taker_fee_bps=Decimal(0))
        for i in range(3)
    ]
    for trade in (trade_a, trade_b):
        h[trade["init_party"]["ID"]].process_acc(trade, "init_party")
        h[trade["counter_party"]["ID"]].process_acc(trade, "counter_party")
    assert (h[0].cash, h[0].cost_basis) != (g[0].cash, g[0].cost_basis)
