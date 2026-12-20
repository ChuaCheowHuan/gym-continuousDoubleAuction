"""The JAX market's money matches gym-CDA's `envs/account` ledger on the same orders.

`test_jax_book.py` holds the JAX order book equal to gym-CDA's. This holds what happens
to the money when those fills land: the same order stream goes through

* the JAX market's own settlement (`market._apply`: cash, position, maker and taker
  fees, with per-seat fee tiers), and
* gym-CDA's `Trader.place_order` on a real `OrderBook` (`Account`: cash, cash on hold,
  cost basis, position value, fees).

The two ledgers are built differently on purpose (the JAX one has no escrow, no cost
basis and no liquidation), so they are compared on what must agree:

* each seat's net position;
* each seat's fees paid;
* each seat's profit when marked at one price: `NAV - init_nav` in gym-CDA, and
  `cash + position x price` in JAX;
* conservation in each ledger: gym-CDA's `sum(NAV) + fees == starting cash`, and JAX's
  `sum(cash) + sum(fees) == 0`.

The comparison runs after every round, not only at the end, at a mark that moves.
"""

from __future__ import annotations

from decimal import Decimal

import numpy as np
import pytest

jax = pytest.importorskip("jax")
pytest.importorskip("gym_continuousDoubleAuction")

import jax.numpy as jnp  # noqa: E402

from gym_continuousDoubleAuction.envs.agent.trader import Trader  # noqa: E402
from gym_continuousDoubleAuction.envs.orderbook.orderbook import OrderBook  # noqa: E402

from cda_selfplay import book as jb  # noqa: E402
from cda_selfplay import config as cfgmod  # noqa: E402
from cda_selfplay import market as mk  # noqa: E402

_apply = jax.jit(mk._apply)
_cancel_owner = jax.jit(jb.cancel_owner)

#: Far more than any seat can spend, so no order is refused for cash: a refusal on one
#: side only would be a divergence the test could not tell from a ledger bug.
_CASH = Decimal(10**12)


def _gym_rate(x) -> Decimal:
    """A JAX float32 fee rate as the Decimal an `Account` stores (float32 -> 7 digits)."""
    return Decimal(f"{float(x):.7g}")


def _run(seed: int, pro_rata: bool, maker_bps: float, taker_bps: float, rounds: int = 40):
    """Drive both ledgers with one order stream; compare after every round.

    Returns the largest per-seat profit gap seen, the notional traded, the total fees paid
    and the largest absolute position, so a test can say the comparison had something in it.
    """
    cfg = cfgmod.load(
        maker_fee_bps=maker_bps, taker_fee_bps=taker_bps, fee_tier_spread=0.5, tick_size=1
    )
    s = mk.reset(cfg, jax.random.PRNGKey(seed))
    ep = s.ep._replace(pro_rata=jnp.bool_(pro_rata))
    S = cfg.n_seats
    mult = np.asarray(ep.fee_mult)
    assert len(set(np.round(mult, 3))) > 1, "fee tiers must differ or the test proves little"

    lob = OrderBook(matching_rule="pro_rata" if pro_rata else "fifo")
    traders = [
        Trader(
            i,
            cash=_CASH,
            maker_fee_bps=_gym_rate(ep.maker_fee_bps * mult[i]),
            taker_fee_bps=_gym_rate(ep.taker_fee_bps * mult[i]),
        )
        for i in range(S)
    ]
    c = (s.book, s.cash, s.pos, s.fees_paid, s.last, s.tape, s.trades, s.rec)

    rng = np.random.default_rng(seed)
    ref = int(cfg.start_price)
    worst = 0.0
    for rnd in range(rounds):
        ref = int(np.clip(ref + rng.integers(-2, 3), cfg.start_price - 15, cfg.start_price + 15))
        for seat in rng.permutation(S):
            seat = int(seat)
            tr = traders[seat]
            # Each turn is the market's own: cancel quotes, a market order, then quotes.
            c = (_cancel_owner(c[0], seat),) + c[1:]
            for side in ("bid", "ask"):
                tr.place_order("cancel", side, 0, 0, lob, traders)
            delta = int(rng.integers(-6, 7))
            if delta:
                side = jb.BID if delta > 0 else jb.ASK
                c = _apply(ep, c, side, jb.MARKET, 0, abs(delta), seat, ref)
                tr.place_order(
                    "market", "bid" if delta > 0 else "ask", abs(delta), -1.0, lob, traders
                )
            for side, name, sign in ((jb.BID, "bid", -1), (jb.ASK, "ask", 1)):
                qty = int(rng.integers(0, 6))
                px = ref + sign * int(rng.integers(1, 4))
                if qty:
                    c = _apply(ep, c, side, jb.LIMIT, px, qty, seat, ref)
                    tr.place_order("limit", name, qty, px, lob, traders)

        # Compare, with every account marked at this round's price.
        assert all(t.acc.num_rejected_step == 0 for t in traders), "gym-CDA refused an order"
        assert int(c[0].overflow) == 0
        for t in traders:
            t.acc.mark_to_mkt(t.ID, Decimal(ref))
        cash, pos, fees = (np.asarray(x, dtype=np.float64) for x in (c[1], c[2], c[3]))
        traded = float(np.abs(np.asarray(c[7].flow_n)).sum() / 2)
        tol = 0.05 + 2e-7 * traded  # float32 money; measured gap is 0.02 on 350k traded
        for i, t in enumerate(traders):
            a = t.acc
            assert a.net_position == int(pos[i]), f"round {rnd} seat {i}: position"
            assert abs(float(a.fees_paid) - fees[i]) <= tol, f"round {rnd} seat {i}: fees"
            gym_pnl = float(a.nav - a.init_nav)
            jax_pnl = cash[i] + pos[i] * ref
            worst = max(worst, abs(gym_pnl - jax_pnl))
            assert abs(gym_pnl - jax_pnl) <= tol, (
                f"round {rnd} seat {i}: profit gym {gym_pnl:.4f} vs jax {jax_pnl:.4f}"
            )
        # Conservation, in each ledger on its own terms.
        assert sum(t.acc.nav for t in traders) + sum(t.acc.fees_paid for t in traders) == sum(
            t.acc.init_nav for t in traders
        )
        assert abs(cash.sum() + fees.sum()) <= tol
        assert pos.sum() == 0
    return worst, traded, float(fees.sum()), int(np.abs(pos).max())


@pytest.mark.parametrize("pro_rata", [False, True], ids=["fifo", "pro_rata"])
@pytest.mark.parametrize("seed", [0, 1])
def test_jax_money_matches_envs_account(seed, pro_rata):
    worst, traded, fees, max_pos = _run(seed, pro_rata, maker_bps=2.0, taker_bps=5.0)
    # The comparison had something in it: trades, positions, and fees to compare.
    assert traded > 1000 and fees > 0 and max_pos > 0


def test_zero_fees_match_too_and_charge_nothing():
    worst, traded, fees, _ = _run(3, False, maker_bps=0.0, taker_bps=0.0, rounds=15)
    assert traded > 0 and fees == 0.0
