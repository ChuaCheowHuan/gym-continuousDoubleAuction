"""The golden fixtures: stored gym-CDA outputs the JAX tests check against.

Two directions, so neither side can drift alone: the JAX code is held to the stored file, and
the stored file is held to a fresh run of gym-CDA.
"""

import importlib.util
import json
from decimal import Decimal
from pathlib import Path

import pytest

from gym_continuousDoubleAuction_jax.envs.account import money

GOLDEN = Path(__file__).resolve().parent / "golden"


def _generate():
    spec = importlib.util.spec_from_file_location("golden_generate", GOLDEN / "generate.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _stored(name):
    return json.loads((GOLDEN / name).read_text(encoding="utf-8"))


def test_the_fee_fixture_is_what_gym_cda_produces_now():
    generate = _generate()
    assert (GOLDEN / "fees.json").read_text(encoding="utf-8") == generate.render(
        generate.fee_cases()
    ), "gym-CDA's fees changed, or the fixture was edited: regenerate it on purpose"


@pytest.mark.parametrize("case", _stored("fees.json"))
def test_the_integer_fee_equals_the_stored_gym_cda_fee(case):
    rate = money.rate_to_units(case["maker_bps"] if case["role"] == "maker" else case["taker_bps"])
    fee = money.fee_units(int(case["price"]) * int(case["qty"]), rate)
    assert money.from_units(fee) == Decimal(case["fee"])


def test_the_fixture_covers_both_roles_and_a_rebate():
    cases = _stored("fees.json")
    assert {c["role"] for c in cases} == {"maker", "taker"}
    assert any(Decimal(c["fee"]) < 0 for c in cases), "no rebate case"
    assert any(Decimal(c["fee"]) == 0 for c in cases) and any(Decimal(c["fee"]) > 0 for c in cases)
