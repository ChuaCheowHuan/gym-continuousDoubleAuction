"""The JAX liquidation engine equals gym-CDA's `LiquidationEngine`.

Real gym-CDA envs ran random steps; then some traders' cash was cut so that their equity fell to
the maintenance margin (or below zero), the books were crowded with orders from every trader, and
gym-CDA's `liquidate()` ran. The state going in and what came out are stored in
`golden/liquidation_cases.json` (`golden/generate_env.py` (tag `rllib-final`)); the JAX engine runs from the same
state. The book (every order, and its clock), every account field the ledger moves, the per-step
liquidation counters, the steps a gradual liquidation has left and the last print must be equal
afterwards. The mark, the bankruptcy price, the trigger and the pro rata split are also compared
on their own.

gym-CDA's `_pro_rata` used to be patched here to break exact ties by ID (`exact_pro_rata`, register
entry 39); the generator applies the same patch.
"""

from fractions import Fraction

import numpy as np
import pytest

import jax
import jax.numpy as jnp

from frozen import digest, load
from gym_continuousDoubleAuction_jax.envs.account import money
from gym_continuousDoubleAuction_jax.envs.exchg import liquidation_helper as lh
from worldkit import state_from_packed

UNIT = money.UNIT
CASES = "liquidation_cases.json"


def exact_pro_rata(positions, quantity, available):
    """gym-CDA's `_pro_rata` with exact fractions, on (ID, |position|) pairs. Its 28-digit
    `Decimal` quotients round differently for shares of different size, so two traders whose
    remainders are exactly equal (1/34 and 18 x 18/34 - 9) are ordered by rounding noise, not by
    ID; exact fractions order them by ID, as the docstring says (register entry 39)."""
    raw = [(i, Fraction(held * quantity, available)) for i, held in positions]
    shares = {i: int(r // 1) for i, r in raw}
    residue = quantity - sum(shares.values())
    by_remainder = sorted(raw, key=lambda item: (-(item[1] - shares[item[0]]), item[0]))
    for i, _ in by_remainder[:residue]:
        shares[i] += 1
    return shares


def _orders(book):
    return sorted(
        [s, int(book.price[s, j]), int(book.qty[s, j]), int(book.owner[s, j])]
        for s in (0, 1)
        for j in range(book.qty.shape[1])
        if int(book.qty[s, j]) > 0
    )


LEDGER = (
    "cash", "cash_on_hold", "position_val", "cost_basis", "net_position", "nav", "prev_nav",
    "num_trades", "num_trades_step", "fill_qty_step",
)  # fmt: skip
LIQ_FIELDS = (
    ("steps_left", "liquidation_steps_left"),
    ("num_liquidations_step", "num_liquidations_step"),
    ("liquidated_book_qty_step", "liquidated_book_qty_step"),
    ("liquidated_adl_qty_step", "liquidated_adl_qty_step"),
    ("adl_qty_step", "adl_qty_step"),
)


def liq_answer(orders, clock, ledger, last2, liq):
    """What `liquidate()` leaves: the orders, the clock, the ledger in integer units, the last
    print (twice the price) and the liquidation counters; both sides build it, the fixture
    digests it. `entry_vwap` is held to a unit apart."""
    return [sorted(list(o) for o in orders), int(clock), ledger, int(last2), liq]


def _answer(got):
    return liq_answer(
        _orders(got.book),
        got.book.clock,
        {f: np.asarray(getattr(got.accs, f)).tolist() for f in LEDGER},
        got.last_price2,
        {name: np.asarray(getattr(got.liq, name)).tolist() for name, _ in LIQ_FIELDS},
    )


def _assert_equal(got, want, where):
    assert digest(_answer(got)) == want["answer"], (where, _answer(got))
    vwap = np.asarray(got.accs.entry_vwap).tolist()
    assert all(abs(a - b) <= 1 for a, b in zip(vwap, want["vwap"], strict=True)), where


def _inputs(case):
    book, accs = state_from_packed(case["state"], cap=256)
    n = accs.cash.shape[0]
    liq = lh.reset(n)._replace(steps_left=jnp.array(case["steps_left"], jnp.int64))
    return book, accs, liq, ~jnp.array(case["done"]), case["last2"]


ENGINE_CASES = [
    ("market_adl", 0.3, 1, 0),
    ("market_adl", 0.9, 1, 0),
    ("market_adl", 0.6, 1, 25),
    ("gradual_adl", 0.6, 3, 0),
    ("gradual_adl", 0.9, 2, 25),
    ("off", 0.3, 1, 0),
]
ENGINE_SEEDS = (*range(6), 133)  # 133: an ADL whose remainders tie exactly (see exact_pro_rata)


@pytest.mark.parametrize("mode,margin,horizon,fee", ENGINE_CASES)
def test_the_engine_equals_gym_cdas_on_real_worlds(mode, margin, horizon, fee):
    cfg = lh.from_config(
        liquidation=mode,
        maintenance_margin=margin,
        liquidation_horizon=horizon,
        mark_price_source="mid",
    )
    run = jax.jit(lambda b, a, l, live, last: lh.liquidate(cfg, b, a, l, live, last))
    seen = dict(started=0, book=0, adl=0, rounds=0, bankrupt=0, gradual_open=0)
    for seed in ENGINE_SEEDS:
        case = load(CASES)[f"engine/{mode}/{margin}/{horizon}/{fee}/{seed}"]
        book, accs, liq, live, last2 = _inputs(case)
        for rnd, want in enumerate(case["rounds"]):
            got = run(book, accs, liq, live, last2)
            _assert_equal(got, want, (mode, margin, fee, seed, rnd))
            book, accs, liq, last2 = got.book, got.accs, got.liq, int(got.last_price2)
            seen["started"] += int(np.asarray(got.liq.num_liquidations_step).sum() > 0)
            seen["book"] += int(np.asarray(got.liq.liquidated_book_qty_step).sum() > 0)
            seen["adl"] += int(np.asarray(got.liq.adl_qty_step).sum() > 0)
            seen["bankrupt"] += int((np.asarray(got.accs.nav) <= 0).any())
            seen["gradual_open"] += int(np.asarray(got.liq.steps_left).sum() > 0)
            seen["rounds"] += 1
    if mode == "off":
        assert seen["started"] == 0
    else:
        assert seen["started"] > 2 and seen["book"] > 2, seen
    if mode == "market_adl" and margin == 0.9:
        assert seen["adl"] > 0, seen
    if mode == "gradual_adl":
        assert seen["gradual_open"] > 0, seen


MARK_STATES = ("empty", "bid only", "ask only", "two sided", "tape, one side", "tape, two sides")


@pytest.mark.parametrize("source", ["mid", "last"])
def test_the_mark_price_follows_gym_cdas_chain_in_every_state_of_the_book(source):
    cfg = lh.from_config(mark_price_source=source)
    mark = jax.jit(lambda book, last: lh.mark_price2(cfg, book, last))
    seen = set()
    for state in MARK_STATES:
        case = load(CASES)[f"mark/{source}/{state}"]
        book, _ = state_from_packed(case["state"])
        got = int(mark(book, case["last2"]))
        assert got == case["want2"], (source, state, got, case["want2"])
        seen.add(got)
    assert len(seen) >= (3 if source == "mid" else 2)


def test_the_trigger_and_the_bankruptcy_price_equal_gym_cdas_for_any_equity():
    stored = load(CASES)["trigger"]
    for trial, case in enumerate(stored["trials"]):
        cfg = lh.from_config(maintenance_margin=case["margin"])
        book, accs = state_from_packed(case["state"])
        breach = np.asarray(lh.in_breach(cfg, accs, jnp.int32(case["mark2"])))
        for i, (want_breach, want_price) in enumerate(zip(case["breach"], case["price"])):
            assert bool(breach[i]) == want_breach, (trial, i)
            if want_price is None:
                continue
            got = int(lh.bankruptcy_price(accs, book, i, jnp.int32(case["mark2"])))
            assert got == want_price, (trial, i, got, want_price)
    assert all(v > 5 for v in stored["checked"].values()), stored["checked"]


def pro_rata_cases():
    """The 401 seeded splits of the pro rata test: (positions, quantity); the first is a found
    case, 1/34 and 18 x 18/34 tying exactly. None where nobody holds the opposite side."""
    rng = np.random.default_rng(5)
    out = []
    for k in range(401):
        positions = (
            [15, 1, 18, 0, 0]
            if k == 0
            else [int(rng.integers(-1, 12)) * int(rng.choice([1, 1, 3])) for _ in range(5)]
        )
        available = sum(q for q in positions if q > 0)
        if not available:
            out.append(None)
            continue
        out.append((positions, 18 if k == 0 else int(rng.integers(1, available + 1))))
    return out


def test_the_pro_rata_split_equals_gym_cdas_and_breaks_exact_ties_by_id():
    split = jax.jit(lh._pro_rata)
    decimals = load(CASES)["pro_rata"]  # gym-CDA's own Decimal split of each case
    artefacts = ties = 0
    for case, decimal_ in zip(pro_rata_cases(), decimals, strict=True):
        if case is None:
            assert decimal_ is None
            continue
        positions, quantity = case
        opposite = [(i, q) for i, q in enumerate(positions) if q > 0]
        available = sum(q for _, q in opposite)
        exact = exact_pro_rata(opposite, quantity, available)
        held = jnp.array([abs(q) for q in positions], jnp.int64)
        mask = jnp.array([q > 0 for q in positions])
        got = np.asarray(split(held, mask, quantity, available))
        assert got.sum() == quantity
        assert all(got[i] == exact.get(i, 0) for i in range(len(positions))), (positions, quantity)
        remainders = [q * quantity % available for _, q in opposite]
        tied = len(set(remainders)) < len(remainders)
        ties += tied
        decimal_ = {int(k): v for k, v in decimal_.items()}
        if decimal_ != exact:  # gym-CDA's Decimal rounding decided an exact tie
            assert tied, (positions, quantity)
            artefacts += 1
        else:
            assert all(got[i] == decimal_.get(i, 0) for i in range(len(positions)))
    assert ties > 20, ties
    assert artefacts > 0, "the Decimal tie-break artefact was never reached"


_JITTED = {}


def _run_stored(case, cfg, where):
    """One stored `liquidate()`: the JAX engine from gym-CDA's state, checked against what gym-CDA
    left; None where gym-CDA refused (positions that no longer sum to zero)."""
    run = _JITTED.setdefault(
        cfg, jax.jit(lambda b, a, l, v, last: lh.liquidate(cfg, b, a, l, v, last))
    )
    got = run(*_inputs(case))
    if case["result"] is None:
        return None
    _assert_equal(got, case["result"], where)
    return got


def test_the_trigger_fires_at_exactly_the_maintenance_margin_and_not_a_unit_above():
    cfg = lh.from_config(maintenance_margin=0.3)
    _, accs = state_from_packed(load(CASES)["fresh"])
    limit = 300 * UNIT  # 0.3 x 10 contracts x a mark of 100
    for nav, expect in ((limit - 1, True), (limit, True), (limit + 1, False)):
        a = accs._replace(net_position=accs.net_position.at[0].set(10), nav=accs.nav.at[0].set(nav))
        assert bool(lh.in_breach(cfg, a, jnp.int32(200))[0]) is expect, nav


def _bids_of(book, who):
    return any(o[0] == 0 and o[3] == who for o in _orders(book))


def test_a_trader_with_exactly_zero_equity_has_its_orders_pulled_and_one_above_keeps_them():
    cfg = lh.from_config(liquidation="off")
    pulled = kept = 0
    for case in load(CASES)["zero_equity"]:
        got = _run_stored(case, cfg, ("zero", case["seed"]))
        assert got is not None
        pulled += not _bids_of(got.book, case["zero"])
        kept += _bids_of(got.book, case["above"])
    assert pulled > 2 and kept > 2, (pulled, kept)


@pytest.mark.parametrize("edit", ["broke", "flat"])
def test_a_gradual_liquidation_whose_equity_runs_out_or_that_is_flattened_ends_at_once(edit):
    cfg = lh.from_config(liquidation="gradual_adl", maintenance_margin=0.9, liquidation_horizon=4)
    exercised = 0
    for case in load(CASES)[f"gradual/{edit}"]:
        assert _run_stored(case["round0"], cfg, ("round 0", case["seed"])) is not None
        if case["edited"] is not None:
            exercised += _run_stored(case["edited"], cfg, (edit, case["seed"])) is not None
    assert exercised > 2, exercised


def test_a_trader_already_out_is_not_deleveraged_against():
    cfg = lh.from_config(liquidation="market_adl", maintenance_margin=0.9)
    spared = 0
    for case in load(CASES)["dead_holder"]:
        got = _run_stored(case, cfg, ("dead holder", case["seed"]))
        if got is not None:
            spared += int(np.asarray(got.liq.adl_qty_step)[case["out"]] == 0) and int(
                np.asarray(got.liq.liquidated_adl_qty_step).sum() > 0
            )
    assert spared > 0, spared


def _random_play(cfg, n_envs=32, steps=200):
    from gym_continuousDoubleAuction_jax.envs.continuousDoubleAuction_env import (
        continuousDoubleAuctionEnv,
        nav_residual,
    )

    env = continuousDoubleAuctionEnv(cfg)
    states, _, _ = jax.vmap(env.reset)(jax.random.split(jax.random.PRNGKey(0), n_envs))

    def one(s, k):
        ka, ks = jax.random.split(k)
        s2, out = env.step(s, env.sample_action(ka), ks)
        return s2, (jnp.sum(out.info.num_liquidations_step), nav_residual(s2.accs))

    run = jax.jit(jax.vmap(lambda s, k: jax.lax.scan(one, s, jax.random.split(k, steps))))
    _, (liq, residual) = run(states, jax.random.split(jax.random.PRNGKey(1), n_envs))
    return int(np.asarray(liq).sum()), np.asarray(residual)


def test_on_ten_percent_margin_positions_are_liquidated_and_money_is_conserved_exactly():
    """Issue #512: fully funded, random play liquidates nobody (the margin engine never fires); on 10%
    initial margin, with a 5% maintenance margin, it does, and NAV plus fees is the starting cash to
    the unit on every step of every environment, through every close-out and ADL."""
    base = {"num_of_agents": 4, "init_cash": 20_000, "max_step": 200, "maintenance_margin": 0.05,
            "initial_price_min": 100, "initial_price_max": 100}  # fmt: skip
    funded, r_funded = _random_play(base)
    levered, r_levered = _random_play(dict(base, initial_margin=0.1))
    assert funded == 0 and levered > 0
    assert not r_funded.any() and not r_levered.any()


def test_an_initial_margin_the_exchange_cannot_hold_is_refused():
    from gym_continuousDoubleAuction_jax.envs.continuousDoubleAuction_env import (
        continuousDoubleAuctionEnv,
    )

    with pytest.raises(ValueError, match="initial_margin"):
        continuousDoubleAuctionEnv({"num_of_agents": 2, "initial_margin": 1.5})
