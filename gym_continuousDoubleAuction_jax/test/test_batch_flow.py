"""A whole batch step in JAX equals gym-CDA's: place, clear, settle.

Traders each place one order into an open batch (market, limit, modify, cancel; the cash check
applies as usual); the batch clears at one price with the traders' own affordability rule; each
trader's result is settled, through `place_order_batched`, `clear_batch` (with `make_affordable`)
and `settle_batch`. After every queued order and after the clearing the queue, the book and every
account field must equal what real gym-CDA traders answered to the same orders, stored call by
call in `golden/world_tapes.json` (`golden/generate_world.py` (tag `rllib-final`) plays `WORLD_CASES` through gym-CDA).
Between batches an ordinary sequential step is played, so the book and the positions are not empty.
"""

import numpy as np
import pytest

from frozen import load
from worldkit import N, World

RANDOM = [
    (seed, rule, flag)
    for flag in (False, True)
    for rule in ("fifo", "pro_rata")
    for seed in (0, 1, 2)
]
COVERAGE_SEEDS = range(6)
#: traders with just enough for their order at its own limit, not at a higher clearing price
TIGHT = [1_000_000, 650, 620, 610, 605, 600]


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


def _play_random(w, seed):
    rng = np.random.default_rng(seed)
    settled = 0
    for rnd in range(14):
        w.where = f"{w.key} round {rnd}"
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
        n, _away = _batch_round(w, rng, int(rng.integers(3, N + 1)))
        settled += n
    return settled


def _play_coverage(w, seed):
    rng = np.random.default_rng(100 + seed)
    settled = away = 0
    for rnd in range(14):
        w.where = f"{w.key} round {rnd}"
        w.step(
            int(rng.integers(N)),
            "limit",
            ("bid", "ask")[int(rng.integers(2))],
            int(rng.integers(1, 7)),
            int(rng.integers(97, 104)),
            0,
        )
        n, a = _batch_round(w, rng, N)
        settled, away = settled + n, away + a
    return settled, away


#: key -> (world settings, script): what `golden/generate_world.py` (tag `rllib-final`) plays through gym-CDA
WORLD_CASES = {
    **{
        f"batch_flow/{rule}/{seed}/{flag}": (
            {"allow_multiple": flag, "rule": rule},
            lambda w, seed=seed: _play_random(w, seed),
        )
        for seed, rule, flag in RANDOM
    },
    **{
        f"batch_flow/coverage/{seed}": (
            {"allow_multiple": False, "rule": "fifo", "cash": TIGHT},
            lambda w, seed=seed: _play_coverage(w, seed),
        )
        for seed in COVERAGE_SEEDS
    },
}


@pytest.mark.parametrize("seed, rule, allow_multiple", RANDOM)
def test_batch_steps_match_gym_cda(seed, rule, allow_multiple):
    w = World(f"batch_flow/{rule}/{seed}/{allow_multiple}", allow_multiple, rule)
    settled = _play_random(w, seed)
    w.finish()
    assert settled > 10, "too few batch trades"


def test_batches_reach_sit_outs_and_trades_between_two_queued_orders():
    totals = dict(settled=0, away=0)
    for seed in COVERAGE_SEEDS:
        w = World(f"batch_flow/coverage/{seed}", False, "fifo", cash=TIGHT)
        n, away = _play_coverage(w, seed)
        w.finish()
        totals["settled"] += n
        totals["away"] += away
    assert totals["settled"] > 40 and totals["away"] > 3, totals


#: trade A (paired first, belongs to queued order 1): account 0 buys 3 at 100 from account 1;
#: trade B (paired second, belongs to queued order 0): account 2 buys 5 at 110 from account 0.
#: Each is (price, qty, (init owner, side, resting), (counter owner, side, resting)); the queue
#: order books B first. `golden/generate_ledger.py` (tag `rllib-final`) books them through gym-CDA's `Account`.
SETTLEMENT_TRADES = [
    (100, 3, (0, "bid", False), (1, "ask", True)),
    (110, 5, (2, "bid", False), (0, "ask", True)),
]
SETTLEMENT_FIELDS = ("cash", "cost_basis", "cash_on_hold", "position_val", "net_position")


def _trade(price, qty, init, counter):
    def party(owner, side, resting):
        return {"ID": owner, "side": side, "resting": resting}

    return {
        "price": price,
        "quantity": qty,
        "init_party": party(*init),
        "counter_party": party(*counter),
    }


def test_settlement_follows_queue_order_not_the_order_the_trades_were_paired_in():
    """Position changes do not commute: an account that is the resting party of one trade and the
    initiator of another ends differently if the two are booked the other way round. gym-CDA books
    each queued order's trades in queue order; so must the JAX settlement. Built by hand so that
    the pairing order and the queue order disagree. gym-CDA's books, both ways round, are stored
    in `ledger_cases.json`."""
    import jax.numpy as jnp

    from gym_continuousDoubleAuction_jax.envs.account import account as ja
    from gym_continuousDoubleAuction_jax.envs.account import money
    from gym_continuousDoubleAuction_jax.envs.orderbook import orderbook as ob
    from gym_continuousDoubleAuction_jax.envs.agent import trader as jt

    trade_a, trade_b = (_trade(*t) for t in SETTLEMENT_TRADES)
    stored = load("ledger_cases.json")["settlement_order"]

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
        got = [int(getattr(out, f)[i]) for f in SETTLEMENT_FIELDS]
        assert got == stored["queue_order"][i], i
    # and the other order really would have ended differently, so the test is not vacuous
    assert stored["paired_order"][0][:2] != stored["queue_order"][0][:2]
