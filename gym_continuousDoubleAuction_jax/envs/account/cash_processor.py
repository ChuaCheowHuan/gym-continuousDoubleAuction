"""Cash and cash on hold: the transfers a fill and a resting order make.

The counterpart of gym-CDA's `envs/account/cash_processor.py`. When an order rests, its notional
moves from cash to cash on hold (an escrow); when it fills, the resting party's hold is spent and
the initiator pays from cash. Each function takes and returns scalars of `cash` and `hold` in money
units, and is the same transfer gym-CDA's `Cash_Processor` makes.
"""


def escrow(cash, hold, value):
    """A resting order reserves `value`: cash to hold (`order_in_book_passive_party`)."""
    return cash - value, hold + value


def release(cash, hold, value):
    """A cancelled order returns its reserve to cash (`cancel_cash_transfer`)."""
    return cash + value, hold - value


def size_increase(cash, hold, is_counter, value):
    """A fill that opens or adds to a position: the initiator pays cash, the resting party's hold
    is spent."""
    return (
        cash - value * (1 - is_counter),
        hold - value * is_counter,
    )


def size_decrease(cash, hold, is_counter, value):
    """A fill that closes part or all of a position: the initiator is paid; the resting party's
    hold is released and it is paid twice (its reserve back, and the proceeds)."""
    return (
        cash + value * (1 + is_counter),
        hold - value * is_counter,
    )


def init_is_counter(cash, hold, value):
    """A trader's order filled against its own resting order: the reserve returns to cash and
    nothing else moves (`init_is_counter_cash_transfer`)."""
    return cash + value, hold - value


def size_zero(cash, position_val, value):
    """A fill that closes the whole position: what the position was worth beyond the fill."""
    return cash + position_val - value
