"""Placing an order end to end, in JAX, equals gym-CDA's `Trader.place_order`.

Random market, limit, modify and cancel orders (the slot and the multiple-orders-per-level flag
both varied, some traders short of cash so that the cash check refuses) go through the JAX
`place_order`. After every order the book (its resting orders, clock and last order id), the
trades and what rests, and every account field must equal what real gym-CDA traders on a real
book answered to the same orders, stored call by call in `golden/world_tapes.json`
(`golden/generate_world.py` (tag `rllib-final`) runs each script in `WORLD_CASES` through gym-CDA). Each step ends with
a mark at the last trade, as the exchange does.
"""

import numpy as np
import pytest

from frozen import load
from worldkit import N, World

from gym_continuousDoubleAuction_jax.envs.account import account as ja
from gym_continuousDoubleAuction_jax.envs.account import money

_u = money.to_units
RANDOM = [
    (seed, flag, rule)
    for rule in ("fifo", "pro_rata")
    for flag in (False, True)
    for seed in (0, 1, 2)
]
COVERAGE_SEEDS = (0, 1, 2, 3)


def _key(seed, allow_multiple, rule):
    return f"place_order/{rule}/{seed}/{allow_multiple}"


def _play_random(w, seed, steps=200):
    rng = np.random.default_rng(seed)
    stats = dict(trades=0, refused=0, unmatched=0, cancels=0, modifies=0, rested=0)
    for step in range(steps):
        me = int(rng.integers(N))
        otype = ("market", "limit", "limit", "limit", "modify", "cancel")[int(rng.integers(6))]
        side = ("bid", "ask")[int(rng.integers(2))]
        size, price = int(rng.integers(1, 7)), int(rng.integers(97, 104))
        w.where = f"{w.key} #{step}"
        trades, rested = w.step(me, otype, side, size, price, int(rng.integers(0, 4)))
        stats["trades"] += trades
        stats["refused"] += w.counter(me, "num_rejected_step")
        stats["unmatched"] += w.counter(me, "num_unmatched_step")
        stats["cancels"] += otype == "cancel"
        stats["modifies"] += otype == "modify" and rested
        stats["rested"] += rested
    return stats


def _run(seed, allow_multiple, rule):
    w = World(_key(seed, allow_multiple, rule), allow_multiple, rule)
    stats = _play_random(w, seed)
    w.finish()
    return stats


@pytest.mark.parametrize("seed, allow_multiple, rule", RANDOM)
def test_random_orders_through_place_order_match_gym_cda(seed, allow_multiple, rule):
    stats = _run(seed, allow_multiple, rule)
    assert stats["trades"] > 15 and stats["rested"] > 20


def test_the_streams_reach_refusals_missed_modifies_cancels_and_modifies_that_rest():
    total = {}
    for seed in COVERAGE_SEEDS:
        for k, v in _run(seed, False, "fifo").items():
            total[k] = total.get(k, 0) + v
    assert total["refused"] > 10, total
    assert total["unmatched"] > 5, total
    assert total["cancels"] > 10 and total["modifies"] > 5, total


SCRIPTS = {
    "cancel slot 0 takes every order on the side": [
        (1, "limit", "bid", 3, 98, 0),
        (1, "limit", "bid", 3, 99, 0),
        (1, "limit", "bid", 3, 100, 0),
        (1, "cancel", "bid", 1, 100, 0),
        (1, "cancel", "bid", 1, 100, 0),
    ],
    "cancel and modify by slot": [
        (1, "limit", "ask", 2, 102, 0),
        (1, "limit", "ask", 2, 103, 0),
        (1, "limit", "ask", 2, 101, 0),
        (1, "cancel", "ask", 1, 101, 2),
        (1, "modify", "ask", 5, 104, 1),
        (1, "modify", "ask", 1, 103, 9),
        (1, "cancel", "ask", 1, 101, 7),
        (1, "cancel", "ask", 1, 101, 7),
    ],
    "a modify keeps or loses its place": [
        (1, "limit", "bid", 5, 99, 0),
        (2, "limit", "bid", 5, 99, 0),
        (1, "modify", "bid", 4, 99, 0),
        (3, "market", "ask", 6, 0, 0),
        (1, "modify", "bid", 8, 99, 0),
        (2, "modify", "bid", 2, 101, 0),
        (4, "market", "ask", 20, 0, 0),
    ],
    "a limit at an occupied price replaces it": [
        (1, "limit", "bid", 3, 98, 0),
        (1, "limit", "bid", 5, 98, 0),
        (1, "limit", "bid", 2, 98, 0),
        (2, "limit", "ask", 4, 98, 0),
        (2, "limit", "ask", 4, 97, 0),
    ],
    "a short is covered, flipped and refused": [
        (0, "limit", "bid", 5, 40, 0),
        (1, "market", "ask", 5, 0, 0),
        (2, "limit", "ask", 8, 110, 0),
        (1, "market", "bid", 9, 0, 0),
        (1, "limit", "bid", 5, 105, 0),
        (1, "market", "bid", 5, 0, 0),
    ],
}


def _play_script(name):
    def play(w):
        w.where = w.key
        for step in SCRIPTS[name]:
            w.step(*step)

    return play


@pytest.mark.parametrize("allow_multiple", [False, True])
@pytest.mark.parametrize("name", sorted(SCRIPTS))
def test_scripted_sequences_match_gym_cda(name, allow_multiple):
    w = World(f"place_order/script/{name}/{allow_multiple}", allow_multiple, "fifo")
    _play_script(name)(w)
    w.finish()


#: key -> (world settings, script): what `golden/generate_world.py` (tag `rllib-final`) plays through gym-CDA
WORLD_CASES = {
    **{
        _key(seed, flag, rule): (
            {"allow_multiple": flag, "rule": rule},
            lambda w, seed=seed: _play_random(w, seed),
        )
        for seed, flag, rule in RANDOM + [(s, False, "fifo") for s in COVERAGE_SEEDS]
    },
    **{
        f"place_order/script/{name}/{flag}": (
            {"allow_multiple": flag, "rule": "fifo"},
            _play_script(name),
        )
        for name in SCRIPTS
        for flag in (False, True)
    },
}


def test_a_fill_against_ones_own_order_only_returns_its_reserve():
    """Self-match prevention stops this from happening through `place_order`; the branch is
    gym-CDA's `init_is_counter_cash_transfer` and is checked on its own: 1,000 of cash, 300 of it
    escrowed for an order the trader then fills itself (`ledger_cases.json`)."""
    want = load("ledger_cases.json")["self_trade"]
    accs = ja.reset([_u(1000)], [0], [0])
    accs = ja.escrow(accs, 0, 100, 3)
    accs = ja.self_trade(accs, 0, 300 * money.UNIT)
    assert [int(accs.cash[0]), int(accs.cash_on_hold[0])] == want
