"""`liquidation_sharing`: holders on one side share the final book pro rata (#392, #394, #395).

Under `terminal_valuation: "liquidation"` each holder used to be valued against the whole final
book on its own, so two longs were both credited the same bids and the book was counted once per
holder. Huan chose (#394) to share it pro rata by position size, the way one closing auction or
liquidation engine sells every holder's position into the same book: each resting order is split
between the holders on that side, in proportion to what each still has to close, leaving out the
order's owner. `"independent"` keeps the old valuation.
"""

from decimal import Decimal
from types import SimpleNamespace

import numpy as np
import pytest

from gym_continuousDoubleAuction.envs.continuousDoubleAuction_env import (
    continuousDoubleAuctionEnv,
)
from gym_continuousDoubleAuction.envs.exchg import terminal_value
from gym_continuousDoubleAuction.envs.exchg.terminal_value import terminal_nav, terminal_navs
from gym_continuousDoubleAuction.envs.orderbook.orderbook import OrderBook

NAV = Decimal(100_000)
PASS = {
    "category": np.int64(0),
    "order_slot": np.int64(0),
    "price": np.int64(0),
    "price_offset": np.int64(1),
    "size": np.array([0.0], dtype=np.float32),
}


def _trader(tid, q, mark=100):
    """A trader holding `q` contracts marked at `mark`, with the account fields `terminal_nav` reads."""
    size = abs(q)
    acc = SimpleNamespace(
        net_position=q,
        nav=NAV,
        position_val=Decimal(size * mark),
        cost_basis=Decimal(size * mark),
    )
    return SimpleNamespace(ID=tid, acc=acc)


def _book(*orders):
    book = OrderBook(10)
    for side, qty, price, tid in orders:
        book.process_order(
            {"type": "limit", "side": side, "quantity": qty, "price": price, "trade_id": tid},
            False,
            False,
        )
    return book


def _navs(book, traders, sharing="pro_rata", haircut=0.5, fee=0):
    return terminal_navs(book, traders, haircut, fee, sharing)


def test_two_longs_share_one_bid():
    """#392's case: two longs of 10 and one 10-lot bid at 99. Each closes 5 there and 5 at
    99 x 0.5, instead of both selling all 10 into the same bid."""
    book = _book(("bid", 10, 99, 2))
    traders = [_trader(0, 10), _trader(1, 10), _trader(2, 0)]
    navs = _navs(book, traders)
    expected = NAV - 1000 + 5 * 99 + 5 * Decimal("49.5")
    assert navs == {0: expected, 1: expected, 2: NAV}


def test_independent_keeps_the_old_valuation():
    book = _book(("bid", 10, 99, 2))
    traders = [_trader(0, 10), _trader(1, 10), _trader(2, 0)]
    navs = _navs(book, traders, sharing="independent")
    assert navs[0] == navs[1] == NAV - 1000 + 10 * 99
    assert navs[0] == terminal_nav(book, traders[0], 0.5, 0)


def test_the_book_is_shared_by_position_size():
    book = _book(("bid", 20, 99, 2))
    navs = _navs(book, [_trader(0, 30), _trader(1, 10)])
    assert navs[0] == NAV - 3000 + 15 * 99 + 15 * Decimal("49.5")
    assert navs[1] == NAV - 1000 + 5 * 99 + 5 * Decimal("49.5")


def test_a_holder_never_takes_its_own_order():
    """Trader 0's own bid at 99 goes wholly to trader 1; trader 2's bid at 98 then goes wholly
    to trader 0, the only holder left with anything to close."""
    book = _book(("bid", 10, 99, 0), ("bid", 10, 98, 2))
    navs = _navs(book, [_trader(0, 10), _trader(1, 10)])
    assert navs == {0: NAV - 1000 + 10 * 98, 1: NAV - 1000 + 10 * 99}


def test_shorts_share_the_asks_and_longs_the_bids_separately():
    book = _book(("bid", 10, 99, 4), ("ask", 10, 101, 4))
    traders = [_trader(0, 10), _trader(1, 10), _trader(2, -10), _trader(3, -10)]
    navs = _navs(book, traders)
    assert navs[0] == navs[1] == NAV - 1000 + 5 * 99 + 5 * Decimal("49.5")
    # A short's marked value is 2 x cost_basis - position_val = 1000; it buys 5 at 101 and the
    # other 5 at 101 x 1.5.
    assert navs[2] == navs[3] == NAV + 1000 - 5 * 101 - 5 * Decimal("151.5")


def test_one_holder_is_valued_as_before():
    book = _book(("bid", 4, 99, 2), ("bid", 4, 97, 2))
    trader = _trader(0, 10)
    for fee in (0, 25):
        assert _navs(book, [trader, _trader(2, 0)], fee=fee)[0] == terminal_nav(
            book, trader, 0.5, fee
        )


def test_the_taker_fee_is_paid_on_each_share():
    book = _book(("bid", 10, 100, 2))
    navs = _navs(book, [_trader(0, 10), _trader(1, 10)], fee=100)
    proceeds = 5 * 100 + 5 * 50
    assert navs[0] == NAV - 1000 + proceeds - Decimal(proceeds) / 100


def test_an_empty_side_values_every_holder_at_its_mark_moved_by_the_haircut():
    navs = _navs(_book(), [_trader(0, 10, mark=100), _trader(1, 10, mark=100)])
    assert navs[0] == navs[1] == NAV - 1000 + 10 * 50


def test_bad_sharing_is_refused():
    with pytest.raises(ValueError, match="liquidation_sharing"):
        terminal_value.validate_sharing("seat_order")
    with pytest.raises(ValueError, match="liquidation_sharing"):
        continuousDoubleAuctionEnv({"num_of_agents": 2, "liquidation_sharing": "seat_order"})


@pytest.mark.parametrize("sharing", ["pro_rata", "independent"])
def test_the_env_values_with_the_configured_sharing(monkeypatch, sharing):
    seen = []
    real = terminal_value.terminal_navs

    def spy(LOB, traders, haircut, fee, how):
        seen.append(how)
        return real(LOB, traders, haircut, fee, how)

    monkeypatch.setattr(terminal_value, "terminal_navs", spy)
    env = continuousDoubleAuctionEnv(
        {
            "num_of_agents": 2,
            "max_step": 2,
            "terminal_valuation": "liquidation",
            "liquidation_sharing": sharing,
        }
    )
    assert env.liquidation_sharing == sharing
    env.reset(seed=0)
    for _ in range(2):
        env.step({a: PASS for a in env.agents})
    assert seen == [sharing]


def test_pro_rata_is_the_default():
    assert continuousDoubleAuctionEnv({"num_of_agents": 2}).liquidation_sharing == "pro_rata"
