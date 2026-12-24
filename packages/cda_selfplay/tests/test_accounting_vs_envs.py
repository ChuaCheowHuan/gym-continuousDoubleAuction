"""The JAX market's money matches gym-CDA's RLlib `envs/account` ledger on the same orders.

`test_jax_book.py` holds the JAX order book equal to gym-CDA's. This holds what happens
to the money when those fills land: the same order stream went through

* the JAX market's own settlement (`market._apply`: cash, position, maker and taker
  fees, with per-seat fee tiers), run here, and
* gym-CDA's RLlib `Trader.place_order` on a real `OrderBook` (`Account`: cash, cash on
  hold, cost basis, position value, fees), whose results after every round are frozen in
  `fixtures/accounting_reference.json` (how they were made: `fixtures/README.md`).

The RLlib package is being removed (#547), so the reference is a fixture, not an import.
It stays an independent implementation: the fixture holds the RLlib ledger's numbers,
and nothing in this package computed them.

The two ledgers are built differently on purpose (the JAX one has no escrow, no cost
basis and no liquidation), so they are compared on what must agree:

* each seat's net position;
* each seat's fees paid;
* each seat's profit when marked at one price: `NAV - init_nav` in gym-CDA, and
  `cash + position x price` in JAX;
* conservation in the JAX ledger, `sum(cash) + sum(fees) == 0`. gym-CDA's own,
  `sum(NAV) + fees == starting cash`, was asserted when the fixture was made, as was
  that it refused no order.

The comparison runs after every round, not only at the end, at a mark that moves.
"""

from __future__ import annotations

import json
import os
from decimal import Decimal

import numpy as np
import pytest

jax = pytest.importorskip("jax")

import jax.numpy as jnp  # noqa: E402

from cda_selfplay import book as jb  # noqa: E402
from cda_selfplay import config as cfgmod  # noqa: E402
from cda_selfplay import market as mk  # noqa: E402

_apply = jax.jit(mk._apply)
_cancel_owner = jax.jit(jb.cancel_owner)

_FIXTURE = os.path.join(os.path.dirname(__file__), "fixtures", "accounting_reference.json")

#: The cases frozen in the fixture: (seed, pro_rata, maker_bps, taker_bps, rounds).
CASES = (
    (0, False, 2.0, 5.0, 40),
    (0, True, 2.0, 5.0, 40),
    (1, False, 2.0, 5.0, 40),
    (1, True, 2.0, 5.0, 40),
    (3, False, 0.0, 0.0, 15),
)


def case_key(seed, pro_rata, maker_bps, taker_bps, rounds) -> str:
    rule = "pro_rata" if pro_rata else "fifo"
    return f"seed{seed}_{rule}_maker{maker_bps:g}_taker{taker_bps:g}_rounds{rounds}"


def gym_rate(x) -> str:
    """A JAX float32 fee rate as the Decimal an `Account` stores (float32 -> 7 digits)."""
    return str(Decimal(f"{float(x):.7g}"))


def market(seed, pro_rata, maker_bps, taker_bps):
    """The JAX market, its episode draw, and each seat's (maker, taker) rate as gym-CDA's."""
    cfg = cfgmod.load(
        maker_fee_bps=maker_bps, taker_fee_bps=taker_bps, fee_tier_spread=0.5, tick_size=1
    )
    s = mk.reset(cfg, jax.random.PRNGKey(seed))
    ep = s.ep._replace(pro_rata=jnp.bool_(pro_rata))
    mult = np.asarray(ep.fee_mult)
    rates = [
        [gym_rate(ep.maker_fee_bps * mult[i]), gym_rate(ep.taker_fee_bps * mult[i])]
        for i in range(cfg.n_seats)
    ]
    return cfg, s, ep, rates


def stream(seed: int, n_seats: int, start_price: int, rounds: int):
    """The seeded order stream both ledgers saw, one entry per round.

    A round is `(ref, turns)`, and a turn `(seat, delta, quotes)`: cancel the seat's
    quotes, a market order of `delta` (buy if positive), then `quotes`, a list of
    `("bid" | "ask", qty, price)` limit orders with qty 0 meaning none.
    """
    rng = np.random.default_rng(seed)
    ref = int(start_price)
    out = []
    for _ in range(rounds):
        ref = int(np.clip(ref + rng.integers(-2, 3), start_price - 15, start_price + 15))
        turns = []
        for seat in rng.permutation(n_seats):
            delta = int(rng.integers(-6, 7))
            quotes = []
            for name, sign in (("bid", -1), ("ask", 1)):
                qty = int(rng.integers(0, 6))
                px = ref + sign * int(rng.integers(1, 4))
                quotes.append((name, qty, px))
            turns.append((int(seat), delta, quotes))
        out.append((ref, turns))
    return out


def _run(seed, pro_rata, maker_bps, taker_bps, rounds):
    """Drive the JAX ledger with the frozen case's stream; compare after every round.

    Returns the largest per-seat profit gap seen, the notional traded, the total fees paid
    and the largest absolute position, so a test can say the comparison had something in it.
    """
    with open(_FIXTURE) as fh:
        ref_case = json.load(fh)["cases"][case_key(seed, pro_rata, maker_bps, taker_bps, rounds)]
    cfg, s, ep, rates = market(seed, pro_rata, maker_bps, taker_bps)
    mult = np.asarray(ep.fee_mult)
    assert len(set(np.round(mult, 3))) > 1, "fee tiers must differ or the test proves little"
    # The fixture was made with these rates; a change to the episode draw makes it stale.
    assert rates == ref_case["fee_rates"], "the JAX fee draw changed: remake the fixture"
    assert len(ref_case["rounds"]) == rounds

    c = (s.book, s.cash, s.pos, s.fees_paid, s.last, s.tape, s.trades, s.rec)
    worst = 0.0
    side_of = {"bid": jb.BID, "ask": jb.ASK}
    for rnd, ((ref, turns), want) in enumerate(
        zip(stream(seed, cfg.n_seats, cfg.start_price, rounds), ref_case["rounds"])
    ):
        assert want["ref"] == ref, f"round {rnd}: the stream changed: remake the fixture"
        for seat, delta, quotes in turns:
            c = (_cancel_owner(c[0], seat),) + c[1:]
            if delta:
                side = jb.BID if delta > 0 else jb.ASK
                c = _apply(ep, c, side, jb.MARKET, 0, abs(delta), seat, ref)
            for name, qty, px in quotes:
                if qty:
                    c = _apply(ep, c, side_of[name], jb.LIMIT, px, qty, seat, ref)

        assert int(c[0].overflow) == 0
        cash, pos, fees = (np.asarray(x, dtype=np.float64) for x in (c[1], c[2], c[3]))
        traded = float(np.abs(np.asarray(c[7].flow_n)).sum() / 2)
        tol = 0.05 + 2e-7 * traded  # float32 money; measured gap is 0.02 on 350k traded
        for i in range(cfg.n_seats):
            assert want["pos"][i] == int(pos[i]), f"round {rnd} seat {i}: position"
            assert abs(float(want["fees"][i]) - fees[i]) <= tol, f"round {rnd} seat {i}: fees"
            gym_pnl = float(want["pnl"][i])
            jax_pnl = cash[i] + pos[i] * ref
            worst = max(worst, abs(gym_pnl - jax_pnl))
            assert abs(gym_pnl - jax_pnl) <= tol, (
                f"round {rnd} seat {i}: profit gym {gym_pnl:.4f} vs jax {jax_pnl:.4f}"
            )
        assert abs(cash.sum() + fees.sum()) <= tol
        assert pos.sum() == 0
    return worst, traded, float(fees.sum()), int(np.abs(pos).max())


@pytest.mark.parametrize("pro_rata", [False, True], ids=["fifo", "pro_rata"])
@pytest.mark.parametrize("seed", [0, 1])
def test_jax_money_matches_envs_account(seed, pro_rata):
    worst, traded, fees, max_pos = _run(seed, pro_rata, maker_bps=2.0, taker_bps=5.0, rounds=40)
    # The comparison had something in it: trades, positions, and fees to compare.
    assert traded > 1000 and fees > 0 and max_pos > 0


def test_zero_fees_match_too_and_charge_nothing():
    worst, traded, fees, _ = _run(3, False, maker_bps=0.0, taker_bps=0.0, rounds=15)
    assert traded > 0 and fees == 0.0


def test_fixture_holds_every_case_and_nothing_else():
    with open(_FIXTURE) as fh:
        cases = json.load(fh)["cases"]
    assert sorted(cases) == sorted(case_key(*c) for c in CASES)
