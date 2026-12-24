"""Money as integers: int64 counts of 10^-DECIMALS of a tick-contract.

gym-CDA keeps money as exact `Decimal`. Not all of it is whole ticks: a fee is
`notional x bps / 10^4` with the rate a decimal in the config, and a mark at the book's midpoint
is a half tick. Integers hold all of that exactly, so equality with gym-CDA is exact, not within
a tolerance. The scale (`jax_money.decimals` in config/tunable_constants.json) is decision 2 of
packages/cda_selfplay/docs/parity_plan.md.

A fee rate in basis points is held as `rate_units = bps x 10^(DECIMALS - 4)`, an integer. For a
fill of `notional_ticks` (an integer: price and quantity are whole), the fee in money units is
`notional_ticks x rate_units`, with no division and no rounding.
"""

from decimal import Decimal
from typing import Union

from ...config_loader import constant

DECIMALS: int = int(constant("jax_money", "decimals"))
UNIT: int = 10**DECIMALS
#: A fee is notional x bps / 10^4, so a rate in basis points keeps DECIMALS - 4 decimals of its own.
RATE_DECIMALS: int = DECIMALS - 4
INT64_MAX: int = 2**63 - 1
#: The starting cash may use at most this much of the int64 range: the rest is room for a position
#: to be valued above it and for sums over seats.
CASH_LIMIT: int = 2**62

Number = Union[int, str, Decimal]


def _decimal(value: Number) -> Decimal:
    return value if isinstance(value, Decimal) else Decimal(str(value))


def _scaled(value: Number, decimals: int, what: str) -> int:
    scaled = _decimal(value).scaleb(decimals)
    if scaled != scaled.to_integral_value():
        raise ValueError(
            f"{what} {value!r} has more than {decimals} decimals, which the money scale cannot hold"
        )
    return int(scaled)


def to_units(value: Number) -> int:
    """`value` in money units, exactly; refused if it has too many decimals or overflows int64."""
    units = _scaled(value, DECIMALS, "money value")
    if abs(units) > INT64_MAX:
        raise ValueError(f"money value {value!r} does not fit in int64 at {DECIMALS} decimals")
    return units


def margin_to_units(initial_margin: Number) -> int:
    """`initial_margin` (issue #512), the share of a position's notional its holder posts, as the
    integer `borrowed` reads: `initial_margin x UNIT`, refused outside (0, 1] or finer than the
    scale can hold exactly (the unit count must be even, so that a posted amount is an exact integer
    on any notional, which is always a multiple of half a unit)."""
    m = _decimal(initial_margin)
    if not (0 < m <= 1):
        raise ValueError(f"initial_margin must be in (0, 1]; got {initial_margin!r}")
    units = _scaled(m, DECIMALS, "initial_margin")
    if units % 2:
        raise ValueError(
            f"initial_margin {initial_margin!r} needs at most {DECIMALS - 1} decimals "
            "(the money scale holds the margin on a half-unit notional exactly only then)"
        )
    return units


def borrowed(value, margin_units):
    """The part of a notional `value` (money units, a multiple of half a unit) that is not posted:
    `value x (1 - initial_margin)`, exact. 0 when the account is fully funded."""
    return (value // (UNIT // 2)) * ((UNIT - margin_units) // 2)


def from_units(units: int) -> Decimal:
    """Money units back to the `Decimal` gym-CDA holds."""
    return Decimal(int(units)).scaleb(-DECIMALS)


def rate_to_units(bps: Number) -> int:
    """A fee rate in basis points as the integer `fee_units` multiplies by."""
    return _scaled(bps, RATE_DECIMALS, "fee rate")


def fee_units(notional_ticks, rate_units):
    """The fee on a fill, in money units. Both arguments are integers (or int64 arrays)."""
    return notional_ticks * rate_units


#: The largest fee a rate may be, in basis points: a tenth of the notional (gym-CDA's MAX_FEE_BPS).
MAX_FEE_BPS: int = 1000


def validate_fee_rates(maker_fee_bps: Number, taker_fee_bps: Number) -> None:
    """Refuse a fee schedule that is not a number, is too large, or mints money.

    The rules of gym-CDA's `validate_fee_rates`: each rate finite and within +/-1000 basis points,
    the taker rate not negative, and the pair summing to at least 0 (a rebate larger than the
    taker fee would let two accounts trading with each other create money).
    """
    rates = {}
    for key, value in (("maker_fee_bps", maker_fee_bps), ("taker_fee_bps", taker_fee_bps)):
        if isinstance(value, bool):
            raise ValueError(f"{key} must be a finite number; got {value!r}.")
        try:
            d = _decimal(value)
        except Exception as error:
            raise ValueError(f"{key} must be a finite number; got {value!r}.") from error
        if not d.is_finite():
            raise ValueError(f"{key} must be a finite number; got {value!r}.")
        if abs(d) > MAX_FEE_BPS:
            raise ValueError(f"{key} must be within +/-{MAX_FEE_BPS}; got {value!r}.")
        rates[key] = d
    if rates["taker_fee_bps"] < 0:
        raise ValueError(f"taker_fee_bps must be >= 0; got {taker_fee_bps!r}.")
    if rates["maker_fee_bps"] + rates["taker_fee_bps"] < 0:
        raise ValueError(
            f"maker_fee_bps + taker_fee_bps must be >= 0; got {maker_fee_bps!r} and {taker_fee_bps!r}."
        )


def check_config(init_cash: Number, maker_fee_bps: Number, taker_fee_bps: Number) -> None:
    """Refuse a starting cash that could overflow and a fee rate the scale cannot hold."""
    if abs(_decimal(init_cash)) * UNIT >= CASH_LIMIT:
        raise ValueError(
            f"init_cash {init_cash!r} at {DECIMALS} decimals could overflow int64 "
            "(it must stay under 2^62 money units)"
        )
    to_units(init_cash)
    validate_fee_rates(maker_fee_bps, taker_fee_bps)
    rate_to_units(maker_fee_bps)
    rate_to_units(taker_fee_bps)
