"""The JAX terminal valuation equals gym-CDA's `terminal_value`.

Real gym-CDA traders and a real book, crowded by hand with orders from every trader, hold varied
positions (set directly: the valuation reads each account's `net_position`, `position_val`,
`cost_basis` and `nav` as they are). Every trader's NAV valued against the book was computed by
gym-CDA under both sharing rules, several haircuts and fees, and the settlement NAV too, and is
stored with the book and accounts in `golden/terminal_cases.json` (`golden/generate_env.py` (tag `rllib-final`)).
gym-CDA computes in 28-digit `Decimal`, the port in float64 and rounds once to money units, so
they must agree to one unit (10^-8 of a tick-contract).
"""

import numpy as np
import pytest

import jax

from frozen import load, unpack
from gym_continuousDoubleAuction_jax.envs.exchg import terminal_value as tv
from worldkit import state_from_packed

CASES = "terminal_cases.json"
NAV_SEEDS = range(6)
HAIRCUTS, FEES = (0.0, 0.5, 1.0), (0, 7)
#: (scale, depth) of the books of the coverage test, the empty one with its orders removed
WALKS = ((1, 80), (1, 6), (1, 0), (20, 80))
WALK_SEEDS = range(8)
SETTLEMENT_VALUES = (37.5, 100.0, 123.456789, 0.01)
_navs = jax.jit(tv.terminal_navs, static_argnames=("sharing",))
_settle = jax.jit(tv.settlement_nav)


def _close(got, want, where):
    for i, w in enumerate(want):
        assert abs(int(got[i]) - w) <= 1, (where, i, int(got[i]), w)


@pytest.mark.parametrize("seed", NAV_SEEDS)
@pytest.mark.parametrize("sharing", tv.SHARINGS)
def test_every_traders_nav_against_the_book_equals_gym_cdas(seed, sharing):
    stored = load(CASES)[f"navs/{seed}"]
    book, accs = state_from_packed(stored["state"], cap=256)
    for haircut in HAIRCUTS:
        for fee in FEES:
            got = np.asarray(_navs(book, accs, haircut, fee, sharing=sharing))
            _close(got, stored[f"{sharing}/{haircut}/{fee}"], (seed, sharing, haircut, fee))


def test_the_cases_the_walk_can_meet_are_all_reached():
    """A thin book (the haircut applies), a deep one, an empty side (the account's mark prices
    the rest), a holder whose own orders are skipped, and two holders sharing one side."""
    seen = dict(thin=0, deep=0, empty=0, own=0, shared=0)
    for seed in WALK_SEEDS:
        for scale, depth in WALKS:
            stored = load(CASES)[f"walk/{seed}/{scale}/{depth}"]
            book, accs = state_from_packed(stored["state"], cap=256)
            for sharing in tv.SHARINGS:
                got = np.asarray(_navs(book, accs, 0.5, 3, sharing=sharing))
                _close(got, stored[sharing], (seed, scale, depth, sharing))
            rows = unpack(stored["state"]["book"]).reshape(-1, 6)
            pos = np.asarray(accs.net_position)[: stored["agents"]]
            longs = [i for i in range(len(pos)) if pos[i] > 0]
            shorts = [i for i in range(len(pos)) if pos[i] < 0]
            seen["shared"] += len(longs) > 1 or len(shorts) > 1
            for i in longs + shorts:
                side = rows[rows[:, 0] == (0 if pos[i] > 0 else 1)]
                others = int(side[side[:, 5] != i, 3].sum())
                seen["own"] += bool((side[:, 5] == i).any())
                seen["empty"] += len(side) == 0
                seen["thin"] += others < abs(int(pos[i]))
                seen["deep"] += others >= abs(int(pos[i]))
    assert all(v > 5 for v in seen.values()), seen


def test_a_flat_trader_keeps_its_nav_and_the_sharing_rule_is_checked():
    """A JAX invariant on a book and accounts gym-CDA reached: no position, no change."""
    book, accs = state_from_packed(load(CASES)["navs/0"]["state"], cap=256)
    accs = accs._replace(net_position=accs.net_position * 0)
    got = np.asarray(_navs(book, accs, 0.5, 7, sharing="pro_rata"))
    assert got.tolist() == np.asarray(accs.nav).tolist()
    with pytest.raises(ValueError, match="liquidation_sharing"):
        tv.terminal_navs(book, accs, 0.5, 0, "nonsense")


@pytest.mark.parametrize("value", SETTLEMENT_VALUES)
def test_the_settlement_nav_equals_gym_cdas(value):
    stored = load(CASES)["settlement"]
    _, accs = state_from_packed(stored["state"])
    got = np.asarray(_settle(accs, value))
    _close(got, stored[str(value)], value)
    pos = np.asarray(accs.net_position)[: stored["agents"]]
    assert (pos > 0).any() and (pos < 0).any()
