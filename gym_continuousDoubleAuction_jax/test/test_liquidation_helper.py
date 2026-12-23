"""The JAX liquidation engine equals gym-CDA's `LiquidationEngine`.

Real gym-CDA envs run random steps; then some traders' cash is cut so that their equity falls to
the maintenance margin (or below zero), the books are crowded with orders from every trader, and
`liquidate()` runs in gym-CDA and in the JAX engine from the same state. The book (every order, and
its clock), every account field the ledger moves, the per-step liquidation counters, the steps a
gradual liquidation has left and the last print must be equal afterwards. The mark, the
bankruptcy price, the trigger and the pro rata split are also compared on their own.
"""

from decimal import Decimal
from fractions import Fraction

import numpy as np
import pytest

import jax
import jax.numpy as jnp

from gym_continuousDoubleAuction.envs.continuousDoubleAuction_env import continuousDoubleAuctionEnv
from gym_continuousDoubleAuction.envs.exchg.liquidation_helper import LiquidationEngine
from gym_continuousDoubleAuction_jax.envs.account import money
from gym_continuousDoubleAuction_jax.envs.exchg import liquidation_helper as lh
from worldkit import _round_units, accs_from_gym, book_from_gym

UNIT = money.UNIT


def _exact_pro_rata(traders, quantity, available):
    """gym-CDA's `_pro_rata` with exact fractions. Its 28-digit `Decimal` quotients round
    differently for shares of different size, so two traders whose remainders are exactly equal
    (1/34 and 18 x 18/34 - 9) are ordered by rounding noise, not by ID; exact fractions order
    them by ID, as the docstring says (register entry 39)."""
    raw = [(t, Fraction(abs(t.acc.net_position) * quantity, available)) for t in traders]
    shares = {t.ID: int(r // 1) for t, r in raw}
    residue = quantity - sum(shares.values())
    by_remainder = sorted(raw, key=lambda item: (-(item[1] - shares[item[0].ID]), item[0].ID))
    for t, _ in by_remainder[:residue]:
        shares[t.ID] += 1
    return [(t, shares[t.ID]) for t in traders]


@pytest.fixture(autouse=True)
def _exact_ties(monkeypatch):
    monkeypatch.setattr(LiquidationEngine, "_pro_rata", staticmethod(_exact_pro_rata))


def _make(seed, mode, margin=0.3, horizon=3, fee=0, cash=3000, agents=6, steps=25, cut=True):
    env = continuousDoubleAuctionEnv(
        {
            "num_of_agents": agents,
            "liquidation": mode,
            "maintenance_margin": margin,
            "liquidation_horizon": horizon,
            "taker_fee_bps": fee,
            "maker_fee_bps": 0,
            "init_cash": cash,
        }
    )
    env.reset(seed=seed)
    rng = np.random.default_rng(seed)
    for space in env.action_spaces.values():
        space.seed(seed)
    for _ in range(steps):
        env.step({a: env.action_spaces[a].sample() for a in env.agents})
    for _ in range(60):  # depth from every trader, with the escrow its order would hold
        side = "bid" if rng.random() < 0.5 else "ask"
        price = 100 - int(rng.integers(0, 15)) if side == "bid" else 100 + int(rng.integers(0, 15))
        who = int(rng.integers(0, agents))
        qty = int(rng.integers(1, 6))
        order = {"type": "limit", "side": side, "price": price, "quantity": qty, "trade_id": who}
        trades, rest = env.LOB.process_order(order, False, False)
        if trades:  # it crossed: the book changed more than this test wants to model
            continue
        acc = env.traders[who].acc
        acc.cash -= Decimal(price * qty)
        acc.cash_on_hold += Decimal(price * qty)
    if cut:
        for tr in env.agent_traders:
            if rng.random() < 0.7:
                tr.acc.cash -= Decimal(int(rng.integers(0, 4000)))
    env.mark_to_mkt()
    return env


def _last2(env):
    return int(float(env.LOB.tape[-1]["price"]) * 2) if env.LOB.tape else 0


def _state(env):
    book, accs = book_from_gym(env.LOB, cap=256), accs_from_gym(env.traders)
    n = len(env.traders)
    done = jnp.array([f"agent_{t.ID}" in env.done_set for t in env.traders])
    liq = lh.reset(n)._replace(
        steps_left=jnp.array([t.acc.liquidation_steps_left for t in env.traders], jnp.int64)
    )
    return book, accs, liq, ~done


def _orders(book):
    return sorted(
        (s, int(book.price[s, j]), int(book.qty[s, j]), int(book.owner[s, j]))
        for s in (0, 1)
        for j in range(book.qty.shape[1])
        if int(book.qty[s, j]) > 0
    )


LEDGER = (
    "cash", "cash_on_hold", "position_val", "cost_basis", "net_position", "nav", "prev_nav",
    "num_trades", "num_trades_step", "fill_qty_step",
)  # fmt: skip


def _assert_equal(env, got, where):
    book_w = book_from_gym(env.LOB, cap=256)
    assert _orders(got.book) == _orders(book_w), where
    assert int(got.book.clock) == int(env.LOB.time), where
    for field in LEDGER:
        want = [
            _round_units(getattr(t.acc, field))
            if field not in ("num_trades", "num_trades_step", "fill_qty_step", "net_position")
            else int(getattr(t.acc, field))
            for t in env.traders
        ]
        have = np.asarray(getattr(got.accs, field)).tolist()
        assert have == want, (where, field, have, want)
    vwap = [_round_units(t.acc.entry_vwap) for t in env.traders]
    assert all(abs(a - b) <= 1 for a, b in zip(np.asarray(got.accs.entry_vwap).tolist(), vwap)), (
        where
    )
    assert int(got.last_price2) == _last2(env), where
    for name, field in (
        ("steps_left", "liquidation_steps_left"),
        ("num_liquidations_step", "num_liquidations_step"),
        ("liquidated_book_qty_step", "liquidated_book_qty_step"),
        ("liquidated_adl_qty_step", "liquidated_adl_qty_step"),
        ("adl_qty_step", "adl_qty_step"),
    ):
        assert np.asarray(getattr(got.liq, name)).tolist() == [
            int(getattr(t.acc, field)) for t in env.traders
        ], (where, name)


CASES = [
    ("market_adl", 0.3, 1, 0),
    ("market_adl", 0.9, 1, 0),
    ("market_adl", 0.6, 1, 25),
    ("gradual_adl", 0.6, 3, 0),
    ("gradual_adl", 0.9, 2, 25),
    ("off", 0.3, 1, 0),
]


@pytest.mark.parametrize("mode,margin,horizon,fee", CASES)
def test_the_engine_equals_gym_cdas_on_real_worlds(mode, margin, horizon, fee):
    cfg = lh.from_config(
        liquidation=mode,
        maintenance_margin=margin,
        liquidation_horizon=horizon,
        mark_price_source="mid",
    )
    run = jax.jit(lambda b, a, l, live, last: lh.liquidate(cfg, b, a, l, live, last))
    seen = dict(started=0, book=0, adl=0, rounds=0, bankrupt=0, gradual_open=0)
    for seed in [*range(10), 133]:  # 133: an ADL whose remainders tie exactly (see _exact_pro_rata)
        env = _make(seed, mode, margin, horizon, fee)
        book, accs, liq, live = _state(env)
        last2 = _last2(env)
        for rnd in range(horizon + 2 if mode == "gradual_adl" else 1):
            got = run(book, accs, liq, live, last2)
            env.liquidate()
            _assert_equal(env, got, (mode, margin, fee, seed, rnd))
            book, accs, liq, last2 = got.book, got.accs, got.liq, int(got.last_price2)
            seen["started"] += int(np.asarray(got.liq.num_liquidations_step).sum() > 0)
            seen["book"] += int(np.asarray(got.liq.liquidated_book_qty_step).sum() > 0)
            seen["adl"] += int(np.asarray(got.liq.adl_qty_step).sum() > 0)
            seen["bankrupt"] += int(any(t.acc.nav <= 0 for t in env.traders))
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


def _fresh(source="mid", **extra):
    env = continuousDoubleAuctionEnv(
        {"num_of_agents": 5, "mark_price_source": source, "init_cash": 3000, **extra}
    )
    env.reset(seed=1)
    return env


def _post(env, side, price, who=0, qty=3):
    env.LOB.process_order(
        {"type": "limit", "side": side, "price": price, "quantity": qty, "trade_id": who},
        False,
        False,
    )


@pytest.mark.parametrize("source", ["mid", "last"])
def test_the_mark_price_follows_gym_cdas_chain_in_every_state_of_the_book(source):
    cfg = lh.from_config(mark_price_source=source)
    mark = jax.jit(lambda book, last: lh.mark_price2(cfg, book, last))
    seen = set()
    for state in (
        "empty",
        "bid only",
        "ask only",
        "two sided",
        "tape, one side",
        "tape, two sides",
    ):
        env = _fresh(source)
        if state in ("bid only", "two sided"):
            _post(env, "bid", 97)
        if state in ("ask only", "two sided"):
            _post(env, "ask", 104)
        if state.startswith("tape"):
            _post(env, "bid", 99, 1)
            _post(env, "ask", 101, 2)
            env.LOB.process_order(
                {"type": "market", "side": "bid", "quantity": 1, "trade_id": 3}, False, False
            )  # prints at 101
            if state == "tape, one side":
                for oid in list(env.LOB.asks.order_map):
                    env.LOB.cancel_order("ask", oid)
        want = env.mark_price()
        want2 = 0 if want is None else int(want * 2)
        got = int(mark(book_from_gym(env.LOB), _last2(env)))
        assert got == want2, (source, state, got, want)
        seen.add(want2)
    assert len(seen) >= (3 if source == "mid" else 2)


def test_the_trigger_and_the_bankruptcy_price_equal_gym_cdas_for_any_equity():
    rng = np.random.default_rng(11)
    checked = dict(breach=0, no_breach=0, touch=0, no_touch=0, short=0, long=0)
    for trial in range(100):
        fee = int(rng.choice([0, 7, 25]))
        margin = float(rng.choice([0.1, 0.3, 0.9]))
        env = _fresh(liquidation="market_adl", maintenance_margin=margin, taker_fee_bps=fee)
        for side, price in (
            ("bid", 90 + int(rng.integers(0, 8))),
            ("ask", 102 + int(rng.integers(0, 8))),
        ):
            if rng.random() < 0.6:  # sometimes a side is empty: no touch
                _post(env, side, price)
        cfg = lh.from_config(maintenance_margin=margin)
        engine = env.liquidation_engine
        mark = env.mark_price()
        if mark is None:
            continue
        for tr in env.agent_traders:
            q = int(rng.integers(-30, 31))
            tr.acc.net_position = q
            tr.acc.nav = Decimal(int(rng.integers(-500, 6000)))
        accs, book = accs_from_gym(env.traders), book_from_gym(env.LOB)
        mark2 = int(mark * 2)
        breach = np.asarray(lh.in_breach(cfg, accs, jnp.int32(mark2)))
        for i, tr in enumerate(env.agent_traders):
            assert bool(breach[i]) == engine.in_breach(tr, mark), (trial, i)
            checked["breach" if breach[i] else "no_breach"] += 1
            if tr.acc.net_position == 0:
                continue
            want = engine._bankruptcy_price(tr, mark)
            got = int(lh.bankruptcy_price(accs, book, i, jnp.int32(mark2)))
            assert got == int(want), (trial, i, got, want, tr.acc.nav, tr.acc.net_position)
            checked["short" if tr.acc.net_position < 0 else "long"] += 1
            if tr.acc.nav <= 0:
                has = (
                    env.LOB.get_best_ask() if tr.acc.net_position < 0 else env.LOB.get_best_bid()
                ) is not None
                checked["touch" if has else "no_touch"] += 1
    assert all(v > 5 for v in checked.values()), checked


def test_the_pro_rata_split_equals_gym_cdas_and_breaks_exact_ties_by_id():
    rng = np.random.default_rng(5)
    env = _fresh()
    split = jax.jit(lh._pro_rata)
    original = LiquidationEngine.__dict__["_pro_rata"]  # the patched exact one
    artefacts = ties = 0
    for k in range(401):  # the first is a found case: 1/34 and 18 x 18/34 tie exactly
        positions = (
            [15, 1, 18, 0, 0]
            if k == 0
            else [int(rng.integers(-1, 12)) * int(rng.choice([1, 1, 3])) for _ in range(5)]
        )
        for tr, q in zip(env.agent_traders, positions):
            tr.acc.net_position = q
        opposite = [t for t in env.agent_traders if t.acc.net_position > 0]
        available = sum(abs(t.acc.net_position) for t in opposite)
        if not opposite:
            continue
        quantity = 18 if k == 0 else int(rng.integers(1, available + 1))
        exact = dict(original.__func__(opposite, quantity, available))
        decimal_ = dict(_decimal_pro_rata(opposite, quantity, available))
        held = jnp.array([abs(t.acc.net_position) for t in env.agent_traders], jnp.int64)
        mask = jnp.array([t.acc.net_position > 0 for t in env.agent_traders])
        got = np.asarray(split(held, mask, quantity, available))
        assert got.sum() == quantity
        assert all(got[t.ID] == exact.get(t, 0) for t in env.agent_traders), (positions, quantity)
        remainders = [abs(t.acc.net_position) * quantity % available for t in opposite]
        tied = len(set(remainders)) < len(remainders)
        ties += tied
        if decimal_ != exact:  # gym-CDA's Decimal rounding decided an exact tie
            assert tied, (positions, quantity)
            artefacts += 1
        else:
            assert all(got[t.ID] == decimal_.get(t, 0) for t in env.agent_traders)
    assert ties > 20, ties
    assert artefacts > 0, "the Decimal tie-break artefact was never reached"


def _decimal_pro_rata(traders, quantity, available):
    """gym-CDA's own `_pro_rata`, as it was before the test patched it."""
    return _ORIGINAL_PRO_RATA(traders, quantity, available)


_ORIGINAL_PRO_RATA = LiquidationEngine._pro_rata


def _zero_counters(env):
    for t in env.traders:
        for f in (
            "num_liquidations_step",
            "liquidated_book_qty_step",
            "liquidated_adl_qty_step",
            "adl_qty_step",
        ):
            setattr(t.acc, f, 0)


_JITTED = {}


def _run_both(env, cfg, where):
    """One `liquidate()` in gym-CDA and in JAX from gym-CDA's current state; None if gym-CDA
    refuses (positions that no longer sum to zero)."""
    book, accs, liq, live = _state(env)
    run = _JITTED.setdefault(
        cfg, jax.jit(lambda b, a, l, v, last: lh.liquidate(cfg, b, a, l, v, last))
    )
    got = run(book, accs, liq, live, _last2(env))
    try:
        env.liquidate()
    except RuntimeError:
        return None
    _assert_equal(env, got, where)
    return got


def test_the_trigger_fires_at_exactly_the_maintenance_margin_and_not_a_unit_above():
    cfg = lh.from_config(maintenance_margin=0.3)
    accs = accs_from_gym(_fresh().traders)
    limit = 300 * UNIT  # 0.3 x 10 contracts x a mark of 100
    for nav, expect in ((limit - 1, True), (limit, True), (limit + 1, False)):
        a = accs._replace(net_position=accs.net_position.at[0].set(10), nav=accs.nav.at[0].set(nav))
        assert bool(lh.in_breach(cfg, a, jnp.int32(200))[0]) is expect, nav


def test_a_trader_with_exactly_zero_equity_has_its_orders_pulled_and_one_above_keeps_them():
    cfg = lh.from_config(liquidation="off")
    pulled = kept = 0
    for seed in range(6):
        env = _make(seed, "off", cut=False)
        targets = [
            t
            for t in env.agent_traders
            if any(o.trade_id == t.ID for o in env.LOB.bids.order_map.values())
        ]
        if len(targets) < 2:
            continue
        zero, above = targets[:2]
        zero.acc.cash -= Decimal(zero.acc.nav)  # NAV exactly 0
        above.acc.cash -= Decimal(above.acc.nav) - Decimal(1)  # NAV exactly 1
        env.mark_to_mkt()
        assert zero.acc.nav == 0 and above.acc.nav == 1
        assert _run_both(env, cfg, ("zero", seed)) is not None
        pulled += not any(o.trade_id == zero.ID for o in env.LOB.bids.order_map.values())
        kept += any(o.trade_id == above.ID for o in env.LOB.bids.order_map.values())
    assert pulled > 2 and kept > 2, (pulled, kept)


@pytest.mark.parametrize("edit", ["broke", "flat"])
def test_a_gradual_liquidation_whose_equity_runs_out_or_that_is_flattened_ends_at_once(edit):
    cfg = lh.from_config(liquidation="gradual_adl", maintenance_margin=0.9, liquidation_horizon=4)
    exercised = 0
    for seed in range(14):
        env = _make(seed, "gradual_adl", 0.9, 4)
        if _run_both(env, cfg, ("round 0", seed)) is None:
            continue
        under = [t for t in env.agent_traders if t.acc.liquidation_steps_left > 0]
        if not under:
            continue
        victim = under[0]
        if edit == "broke":
            victim.acc.cash -= Decimal(victim.acc.nav) + 5
        else:
            victim.acc.net_position = 0
            victim.acc.position_val = victim.acc.cost_basis = victim.acc.entry_vwap = Decimal(0)
        env.mark_to_mkt()
        _zero_counters(env)
        got = _run_both(env, cfg, (edit, seed))
        exercised += got is not None
    assert exercised > 2, exercised


def test_a_trader_already_out_is_not_deleveraged_against():
    cfg = lh.from_config(liquidation="market_adl", maintenance_margin=0.9)
    spared = 0
    for seed in range(40):
        env = _make(seed, "market_adl", 0.9)
        mark = env.mark_price()
        breached = [t for t in env.agent_traders if env.liquidation_engine.in_breach(t, mark)]
        if not breached:
            continue
        sign = 1 if breached[0].acc.net_position < 0 else -1  # the holders its ADL would use
        holders = [t for t in env.agent_traders if t.acc.net_position * sign > 0]
        if len(holders) < 2:
            continue
        out = max(holders, key=lambda t: abs(t.acc.net_position))
        env.done_set.add(f"agent_{out.ID}")
        got = _run_both(env, cfg, ("dead holder", seed))
        if got is not None:
            spared += int(np.asarray(got.liq.adl_qty_step)[out.ID] == 0) and int(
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
