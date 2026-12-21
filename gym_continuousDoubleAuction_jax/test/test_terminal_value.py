"""The JAX terminal valuation equals gym-CDA's `terminal_value`.

Real gym-CDA traders and a real book, crowded by hand with orders from every trader, hold varied
positions (set directly: the valuation reads each account's `net_position`, `position_val`,
`cost_basis` and `nav` as they are). Every trader's NAV valued against the book is compared under
both sharing rules, several haircuts and fees, and the settlement NAV too. gym-CDA computes in
28-digit `Decimal`, the port in float64 and rounds once to money units, so they must agree to one
unit (10^-8 of a tick-contract).
"""

from decimal import Decimal

import numpy as np
import pytest

import jax

from gym_continuousDoubleAuction.envs.continuousDoubleAuction_env import continuousDoubleAuctionEnv
from gym_continuousDoubleAuction.envs.exchg import terminal_value as gym_tv
from gym_continuousDoubleAuction_jax.envs.account import money
from gym_continuousDoubleAuction_jax.envs.exchg import terminal_value as tv
from worldkit import _round_units, accs_from_gym, book_from_gym

_navs = jax.jit(tv.terminal_navs, static_argnames=("sharing",))
_settle = jax.jit(tv.settlement_nav)


def _world(seed, agents=5, depth=80, scale=1):
    env = continuousDoubleAuctionEnv({"num_of_agents": agents})
    env.reset(seed=seed)
    for _ in range(8):
        env.step({a: env.action_spaces[a].sample() for a in env.agents})
    rng = np.random.default_rng(seed)
    for _ in range(depth):
        side = "bid" if rng.random() < 0.5 else "ask"
        price = 100 - int(rng.integers(1, 15)) if side == "bid" else 100 + int(rng.integers(1, 15))
        env.LOB.process_order(
            {"type": "limit", "side": side, "price": price,
             "quantity": int(rng.integers(1, 5)) * scale,
             "trade_id": int(rng.integers(0, agents))}, False, False)  # fmt: skip
    for tr in env.agent_traders:
        q = int(rng.integers(-40, 41)) * (1 if rng.random() < 0.8 else 0)
        a = tr.acc
        a.net_position = q
        entry = int(rng.integers(80, 120))
        a.cost_basis = Decimal(abs(q) * entry)
        mark = int(rng.integers(80, 120))
        a.position_val = (
            Decimal(abs(q) * mark) if q >= 0 else Decimal(2 * abs(q) * entry - abs(q) * mark)
        )
        a.nav = Decimal(int(rng.integers(5000, 15000)))
    return env


@pytest.mark.parametrize("seed", range(6))
@pytest.mark.parametrize("sharing", tv.SHARINGS)
def test_every_traders_nav_against_the_book_equals_gym_cdas(seed, sharing):
    env = _world(seed)
    book, accs = book_from_gym(env.LOB, cap=256), accs_from_gym(env.traders)
    for haircut in (0.0, 0.5, 1.0):
        for fee in (0, 7):
            want = gym_tv.terminal_navs(env.LOB, env.agent_traders, haircut, fee, sharing)
            got = np.asarray(_navs(book, accs, haircut, fee, sharing=sharing))
            for tr in env.agent_traders:
                w = _round_units(want[tr.ID])
                assert abs(int(got[tr.ID]) - w) <= 1, (
                    seed,
                    sharing,
                    haircut,
                    fee,
                    tr.ID,
                    got[tr.ID],
                    w,
                )


def test_the_cases_the_walk_can_meet_are_all_reached():
    """A thin book (the haircut applies), a deep one, an empty side (the account's mark prices
    the rest), a holder whose own orders are skipped, and two holders sharing one side."""
    seen = dict(thin=0, deep=0, empty=0, own=0, shared=0)
    for seed in range(8):
        for scale, depth in ((1, 80), (1, 6), (1, 0), (20, 80)):
            env = _world(seed, depth=depth, scale=scale)
            if depth == 0:
                for tree in (env.LOB.bids, env.LOB.asks):
                    for oid in list(tree.order_map):
                        tree.remove_order_by_id(oid)
            book, accs = book_from_gym(env.LOB, cap=256), accs_from_gym(env.traders)
            for sharing in tv.SHARINGS:
                want = gym_tv.terminal_navs(env.LOB, env.agent_traders, 0.5, 3, sharing)
                got = np.asarray(_navs(book, accs, 0.5, 3, sharing=sharing))
                for tr in env.agent_traders:
                    assert abs(int(got[tr.ID]) - _round_units(want[tr.ID])) <= 1, (
                        seed,
                        scale,
                        depth,
                        sharing,
                        tr.ID,
                    )
            longs = [t for t in env.agent_traders if t.acc.net_position > 0]
            shorts = [t for t in env.agent_traders if t.acc.net_position < 0]
            seen["shared"] += len(longs) > 1 or len(shorts) > 1
            for t in longs + shorts:
                tree = env.LOB.bids if t.acc.net_position > 0 else env.LOB.asks
                others = sum(int(o.quantity) for o in tree.order_map.values() if o.trade_id != t.ID)
                mine = any(o.trade_id == t.ID for o in tree.order_map.values())
                seen["own"] += mine
                seen["empty"] += not tree.order_map
                seen["thin"] += others < abs(int(t.acc.net_position))
                seen["deep"] += others >= abs(int(t.acc.net_position))
    assert all(v > 5 for v in seen.values()), seen


def test_a_flat_trader_keeps_its_nav_and_the_sharing_rule_is_checked():
    env = _world(0)
    for tr in env.agent_traders:
        tr.acc.net_position = 0
    book, accs = book_from_gym(env.LOB, cap=256), accs_from_gym(env.traders)
    got = np.asarray(_navs(book, accs, 0.5, 7, sharing="pro_rata"))
    assert got.tolist() == [money.to_units(t.acc.nav) for t in env.traders]
    with pytest.raises(ValueError, match="liquidation_sharing"):
        tv.terminal_navs(book, accs, 0.5, 0, "nonsense")


@pytest.mark.parametrize("value", [37.5, 100.0, 123.456789, 0.01])
def test_the_settlement_nav_equals_gym_cdas(value):
    env = next(
        e
        for e in map(_world, range(10))
        if {t.acc.net_position > 0 for t in e.agent_traders if t.acc.net_position} == {True, False}
    )
    accs = accs_from_gym(env.traders)
    got = np.asarray(_settle(accs, value))
    for tr in env.agent_traders:
        assert abs(int(got[tr.ID]) - _round_units(gym_tv.settlement_nav(tr, value))) <= 1
    assert any(t.acc.net_position > 0 for t in env.agent_traders)
    assert any(t.acc.net_position < 0 for t in env.agent_traders)
