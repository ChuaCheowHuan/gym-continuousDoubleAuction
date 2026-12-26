"""The JAX action decoder equals gym-CDA's `Action_Helper`.

The five heads of an agent's action (category, size fraction, price level, price offset, order
slot) become a side, an order type, a size, a price and a slot. Random actions, with the reference
price varied (including so low that the price floor binds), go through the JAX `decode`, and must
decode as a real gym-CDA env's `_set_action_mkt_depth` decoded them; the action mask is compared
on books and accounts a real env reached after random steps; the execution order is checked to be
a permutation of the acting agents. gym-CDA's answers, and the states, are stored in
`golden/action_cases.json` (`golden/generate_env.py` (tag `rllib-final`)).
"""

import numpy as np
import pytest

import jax
import jax.numpy as jnp

from frozen import load
from gym_continuousDoubleAuction_jax.envs.account import money
from gym_continuousDoubleAuction_jax.envs.exchg import action_helper as ah
from worldkit import state_from_packed

CFG = ah.from_config()
CASES = "action_cases.json"
MASK_SEEDS, MASK_STEPS = (0, 1, 2), 25
_decode = jax.jit(lambda *a: ah.decode(CFG, *a))
_mask = jax.jit(
    lambda book, accs, me, ref, last2, allow: ah.action_mask(CFG, book, accs, me, ref, last2, allow)
)


def test_the_config_is_read_from_the_same_files_as_gym_cda():
    want = load(CASES)["config"]
    got = {
        "min_size": CFG.min_size,
        "mkt_max_size": CFG.mkt_max_size,
        "limit_size_multiple": CFG.limit_size_multiple,
        "category_n": CFG.category_n,
        "k_rows": CFG.k_rows,
        "mask_enabled": CFG.mask_enabled,
        "mkt_order_max": ah.mkt_order_max(CFG),
        "limit_order_max": ah.limit_order_max(CFG),
    }
    assert got == want


def decode_inputs():
    """The 600 seeded actions of the decode test: (reference price, action)."""
    rng = np.random.default_rng(0)
    out = []
    for _ in range(600):
        ref = int(rng.choice([1, 2, 3, 5, 9, 50, 100, 400]))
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
        out.append((ref, a))
    return out


def test_random_actions_decode_as_gym_cda_decodes_them():
    covered = {"floor": 0, "pass": 0, "market": 0, "limit": 0, "modify": 0, "cancel": 0}
    wants = load(CASES)["decode"]
    for (ref, a), want in zip(decode_inputs(), wants, strict=True):
        frac = float(a["size"][0])
        d = _decode(a["category"], frac, a["price"], a["price_offset"], a["order_slot"], ref)
        if want is None:
            assert not bool(d.acting), a
            covered["pass"] += 1
            continue
        side, otype, size, slot, price = want
        assert bool(d.acting), a
        assert ("bid", "ask")[int(d.side)] == side, a
        assert ("limit", "market", "modify", "cancel")[int(d.otype)] == otype, a
        assert int(d.size) == size, (a, int(d.size), size)
        assert int(d.slot) == slot, a
        if otype == "market":
            assert price == -1.0 and int(d.price) == -1, a
        else:
            assert int(d.price) == int(price), (a, ref, int(d.price), price)
            covered["floor"] += int(price) == 1
        covered[otype] += 1
    assert all(v > 20 for v in covered.values()), covered


def step_actions(agents):
    """One seeded action per agent, for the whole-step decode test."""
    rng = np.random.default_rng(1)
    return {
        a: {
            "category": int(rng.integers(0, 9)),
            "size": np.array([rng.random()], np.float32),
            "price": int(rng.integers(0, 10)),
            "price_offset": int(rng.integers(0, 3)),
            "order_slot": int(rng.integers(0, 5)),
        }
        for a in agents
    }


def test_every_agent_of_a_step_decodes_together_and_passes_are_dropped():
    stored = load(CASES)["set_actions"]
    agents = stored["agents"]
    outs = step_actions(agents)
    d = ah.decode(
        CFG,
        jnp.array([outs[a]["category"] for a in agents]),
        jnp.array([float(outs[a]["size"][0]) for a in agents]),
        jnp.array([outs[a]["price"] for a in agents]),
        jnp.array([outs[a]["price_offset"] for a in agents]),
        jnp.array([outs[a]["order_slot"] for a in agents]),
        56,
    )
    assert [int(i) for i in np.nonzero(np.asarray(d.acting))[0]] == stored["acting"]
    assert sorted(agents[i] for i in np.nonzero(~np.asarray(d.acting))[0]) == stored["passes"]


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


@pytest.mark.parametrize("seed", MASK_SEEDS)
def test_the_action_mask_equals_gym_cdas_on_a_real_env(seed):
    """Every other step of a random 5-agent run: the stored book and accounts, and gym-CDA's mask
    for each trader."""
    refused = 0
    for step, state in enumerate(load(CASES)[f"mask/{seed}"]):
        book, accs = state_from_packed(state)
        for me, (allow, want) in enumerate(zip(state["allow"], state["masks"])):
            got = np.asarray(_mask(book, accs, me, state["ref"], state["last2"], allow))
            assert got.tolist() == want, (seed, step, me, got, want)
            refused += want.count(0)
    assert refused > 20, "the mask never refused anything"


def test_the_action_mask_changes_at_exactly_the_cash_gym_cda_changes_it_at():
    """Random states rarely put cash between the price of the cheapest bid and the reference
    price, which is where a bid limit and an ask limit are refused differently. Sweep a trader's
    cash across that range on an empty book, where every category is only a question of cash."""
    stored = load(CASES)["cash_sweep"]
    book, accs0 = state_from_packed(stored["state"])
    flips = set()
    previous = None
    for cash, want in enumerate(stored["masks"]):
        units = money.to_units(cash)
        accs = accs0._replace(cash=accs0.cash.at[0].set(units), nav=accs0.nav.at[0].set(units))
        got = np.asarray(_mask(book, accs, 0, stored["ref"], 0, False))
        assert got.tolist() == want, (cash, got, want)
        if previous is not None and previous != want:
            flips.add(cash)
        previous = want
    assert len(flips) >= 3, flips
