"""The JAX action decoder equals gym-CDA's `Action_Helper`.

The five heads of an agent's action (category, size fraction, price level, price offset, order
slot) become a side, an order type, a size, a price and a slot. Random actions, with the reference
price varied (including so low that the price floor binds), go through a real gym-CDA env's
`_set_action_mkt_depth` and the JAX `decode`; the action mask is compared on a real env after
random steps; the execution order is checked to be a permutation of the acting agents.
"""

import numpy as np
import pytest

import jax
import jax.numpy as jnp

from gym_continuousDoubleAuction.envs.continuousDoubleAuction_env import continuousDoubleAuctionEnv
from gym_continuousDoubleAuction_jax.envs.exchg import action_helper as ah
from gym_continuousDoubleAuction_jax.envs.orderbook import orderbook as ob
from worldkit import accs_from_gym, book_from_gym

CFG = ah.from_config()
_decode = jax.jit(lambda *a: ah.decode(CFG, *a))
_mask = jax.jit(
    lambda book, accs, me, ref, last2, allow: ah.action_mask(CFG, book, accs, me, ref, last2, allow)
)


def _env(agents=4):
    env = continuousDoubleAuctionEnv({"num_of_agents": agents})
    env.reset(seed=3)
    return env


def test_the_config_is_read_from_the_same_files_as_gym_cda():
    env = _env()
    assert CFG.min_size == env.min_size and CFG.mkt_max_size == env.mkt_max_size
    assert CFG.limit_size_multiple == env.limit_size_multiple
    assert CFG.category_n == env._act["category_n"] and CFG.k_rows == env.k_rows
    assert CFG.mask_enabled == env.action_mask_enabled
    assert (ah.mkt_order_max(CFG), ah.limit_order_max(CFG)) == (
        env.mkt_order_max,
        env.limit_order_max,
    )


def test_random_actions_decode_as_gym_cda_decodes_them():
    env = _env()
    rng = np.random.default_rng(0)
    covered = {"floor": 0, "pass": 0, "market": 0, "limit": 0, "modify": 0, "cancel": 0}
    for _ in range(600):
        ref = int(rng.choice([1, 2, 3, 5, 9, 50, 100, 400]))
        env.reference_price = lambda ref=ref: float(ref)
        if rng.random() < 0.3:  # halves of a size step: where round half to even matters
            frac = np.float32(int(rng.integers(0, 100)) / 99.0)
        else:
            frac = np.float32(rng.random())
        a = {
            "category": int(rng.integers(0, 9)),
            "size": np.array([frac], np.float32),
            "price": int(rng.integers(0, CFG.k_rows)),
            "price_offset": int(rng.integers(0, CFG.price_offset_n)),
            "order_slot": int(rng.integers(0, CFG.max_own_orders + 1)),
        }
        want = env._set_action_mkt_depth("agent_0", a)
        d = _decode(a["category"], float(frac), a["price"], a["price_offset"], a["order_slot"], ref)
        if want["side"] is None:
            assert not bool(d.acting), a
            covered["pass"] += 1
            continue
        assert bool(d.acting), a
        assert ("bid", "ask")[int(d.side)] == want["side"], a
        assert ("limit", "market", "modify", "cancel")[int(d.otype)] == want["type"], a
        assert int(d.size) == want["size"], (a, int(d.size), want["size"])
        assert int(d.slot) == want["slot"], a
        if want["type"] == "market":
            assert float(want["price"]) == -1.0 and int(d.price) == -1, a
        else:
            assert int(d.price) == int(want["price"]), (a, ref, int(d.price), want["price"])
            covered["floor"] += int(want["price"]) == 1
        covered[want["type"]] += 1
    assert all(v > 20 for v in covered.values()), covered


def test_every_agent_of_a_step_decodes_together_and_passes_are_dropped():
    env = _env()
    env.reference_price = lambda: 56.0
    rng = np.random.default_rng(1)
    outs = {
        a: {
            "category": int(rng.integers(0, 9)),
            "size": np.array([rng.random()], np.float32),
            "price": int(rng.integers(0, 10)),
            "price_offset": int(rng.integers(0, 3)),
            "order_slot": int(rng.integers(0, 5)),
        }
        for a in env.agents
    }
    acts = env.set_actions(outs)
    cats = jnp.array([outs[a]["category"] for a in env.agents])
    d = ah.decode(
        CFG,
        cats,
        jnp.array([float(outs[a]["size"][0]) for a in env.agents]),
        jnp.array([outs[a]["price"] for a in env.agents]),
        jnp.array([outs[a]["price_offset"] for a in env.agents]),
        jnp.array([outs[a]["order_slot"] for a in env.agents]),
        56,
    )
    assert [int(i) for i in np.nonzero(np.asarray(d.acting))[0]] == [
        int(a["ID"].split("_")[1]) for a in acts
    ]
    assert {env.agents[i] for i in np.nonzero(~np.asarray(d.acting))[0]} == env.pass_agents


def test_the_execution_order_is_a_permutation_of_the_acting_agents_passes_last():
    acting = jnp.array([True, False, True, True, False, True])
    seen = set()
    for seed in range(40):
        order, n = ah.exec_sequence(jax.random.PRNGKey(seed), acting)
        order = [int(i) for i in order]
        assert int(n) == 4 and sorted(order[:4]) == [0, 2, 3, 5] and sorted(order[4:]) == [1, 4]
        seen.add(tuple(order[:4]))
    assert len(seen) > 10, "the order never varied"
    again, _ = ah.exec_sequence(jax.random.PRNGKey(7), acting)
    same, _ = ah.exec_sequence(jax.random.PRNGKey(7), acting)
    assert [int(i) for i in again] == [int(i) for i in same]


@pytest.mark.parametrize("seed", [0, 1, 2])
def test_the_action_mask_equals_gym_cdas_on_a_real_env(seed):
    env = _env(agents=5)
    refused = 0
    for step in range(25):
        env.step({a: env.action_spaces[a].sample() for a in env.agents})
        book, accs = book_from_gym(env.LOB), accs_from_gym(env.traders)
        ref = int(env.reference_price())
        last2 = int(float(env.LOB.tape[-1]["price"]) * 2) if env.LOB.tape else 0
        for me, tr in enumerate(env.traders[:5]):
            n_bid = int(jnp.sum(_own(book, ob.BID, me)))
            n_ask = int(jnp.sum(_own(book, ob.ASK, me)))
            want = env.action_mask_for(tr, n_bid, n_ask)
            got = np.asarray(_mask(book, accs, me, ref, last2, tr.allow_multiple_orders_per_level))
            assert got.tolist() == want.tolist(), (seed, step, me, got, want)
            refused += int((want == 0).sum())
    assert refused > 20, "the mask never refused anything"


def _own(book, side, me):
    return (book.owner[side] == me) & (book.qty[side] > 0)


def test_levels_mode_is_refused_until_the_observation_exists():
    with pytest.raises(NotImplementedError, match="levels"):
        ah.from_config(book_mode="levels")


def test_the_action_mask_changes_at_exactly_the_cash_gym_cda_changes_it_at():
    """Random states rarely put cash between the price of the cheapest bid and the reference
    price, which is where a bid limit and an ask limit are refused differently. Sweep a trader's
    cash across that range on an empty book, where every category is only a question of cash."""
    from decimal import Decimal

    env = _env(agents=3)
    tr = env.traders[0]
    ref = int(env.reference_price())
    book, accs0 = book_from_gym(env.LOB), accs_from_gym(env.traders)
    flips = set()
    previous = None
    for cash in range(0, ref + 15):
        tr.acc.cash = Decimal(cash)
        tr.acc.nav = Decimal(cash)
        accs = accs_from_gym(env.traders)
        want = env.action_mask_for(tr, 0, 0)
        got = np.asarray(_mask(book, accs, 0, ref, 0, False))
        assert got.tolist() == want.tolist(), (cash, got, want)
        if previous is not None and previous != want.tolist():
            flips.add(cash)
        previous = want.tolist()
    assert accs0 is not None and len(flips) >= 3, flips
