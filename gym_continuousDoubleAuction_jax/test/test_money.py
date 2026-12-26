"""Money is integers: int64 counts of 10^-8 of a tick-contract (docs/34_port_build_record.md, decision 2).

gym-CDA keeps money as exact `Decimal`. The JAX version keeps it as integers, so that equality
with gym-CDA is exact and not within a tolerance. These tests hold that: conversions are exact or
refused, and a fee schedule is refused exactly when gym-CDA refuses it (`ledger_cases.json`). That
a fee computed in integers equals the `Decimal` fee `Account._charge_fee` books is checked over
400 stored cases in `test_golden_fixtures.py` (`fees.json`).
"""

from decimal import Decimal

import pytest

from frozen import load
from gym_continuousDoubleAuction_jax import config_loader
from gym_continuousDoubleAuction_jax.envs.account import money


def test_the_scale_is_read_from_config_not_written_in_code():
    assert money.DECIMALS == config_loader.constant("jax_money", "decimals") == 8
    assert money.UNIT == 10**8


@pytest.mark.parametrize("value", ["0", "1", "-3", "12.5", "0.00000001", "1000000", "-0.5"])
def test_a_representable_value_round_trips_exactly(value):
    assert money.from_units(money.to_units(value)) == Decimal(value)


@pytest.mark.parametrize("value", ["0.000000001", "1.123456789", "3.14159265358979"])
def test_a_value_with_too_many_decimals_is_refused_not_rounded(value):
    with pytest.raises(ValueError, match="decimals"):
        money.to_units(value)


def test_a_value_that_overflows_int64_is_refused():
    with pytest.raises(ValueError, match="int64"):
        money.to_units(Decimal(2) ** 63 // money.UNIT + 1)


def test_a_fee_rate_with_more_decimals_than_the_scale_holds_is_refused():
    assert money.rate_to_units("12.3456") == 12_3456 * 10**0  # 8 - 4 = 4 decimals of bps
    with pytest.raises(ValueError, match="decimals"):
        money.rate_to_units("0.00001")


def test_the_default_config_passes_the_money_check():
    config_loader.check_money_config()


def test_a_starting_cash_that_could_overflow_is_refused():
    with pytest.raises(ValueError, match="overflow"):
        money.check_config(init_cash=Decimal(10) ** 12, maker_fee_bps=0, taker_fee_bps=0)


def test_the_money_check_refuses_a_fee_rate_the_scale_cannot_hold():
    with pytest.raises(ValueError, match="decimals"):
        money.check_config(init_cash=1_000_000, maker_fee_bps="0.00001", taker_fee_bps=0)


def test_money_arrays_are_int64():
    import jax.numpy as jnp

    x = jnp.asarray([money.to_units("1.5")], dtype=jnp.int64)
    assert x.dtype == jnp.int64 and int(x[0]) == 150_000_000


FEE_PAIRS = [
    ("0", "0"),
    ("2.5", "5"),
    ("-0.5", "5.25"),
    ("-5", "5"),
    ("-6", "5"),
    ("0", "-1"),
    ("1000", "0"),
    ("1000.5", "0"),
    ("0", "1001"),
    ("-1000", "1000"),
    ("nan", "1"),
    ("inf", "1"),
    ("1", "-inf"),
    (True, "1"),
    ("abc", "1"),
    (None, "1"),
]


@pytest.mark.parametrize("maker, taker", FEE_PAIRS)
def test_a_fee_schedule_is_refused_exactly_when_gym_cda_refuses_it(maker, taker):
    try:
        money.validate_fee_rates(maker, taker)
        refused = False
    except (ValueError, TypeError):
        refused = True
    assert refused == load("ledger_cases.json")["fee_refusals"][repr((maker, taker))]
