"""Generate the golden fixtures from gym-CDA, the oracle (docs/parity_plan.md, section 4).

    python gym_continuousDoubleAuction_jax/test/golden/generate.py

Each fixture is the output of gym-CDA's own code on seeded inputs, stored as JSON with every
number a string, so nothing is rounded on the way. The JAX tests check against the stored file,
which needs neither Ray nor the oracle at run time; `test_golden_fixtures.py` also regenerates
each fixture here and compares, so a fixture cannot drift from gym-CDA unnoticed.
Fixtures are only ever regenerated on purpose, with the reason in the commit message.
"""

import json
import random
import sys
from decimal import Decimal
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

RATES = ["0", "0.5", "1", "2.5", "10", "12.3456", "0.0001", "999.9999"]
CASES = 400


def fee_cases():
    """The fee `Account._charge_fee` books for a fill, over seeded fills, rates and roles."""
    from gym_continuousDoubleAuction.envs.account.account import Account

    rng = random.Random(20261221)
    out = []
    for _ in range(CASES):
        price, qty = rng.randint(1, 5000), rng.randint(1, 500)
        taker = rng.choice(RATES)
        maker = rng.choice(["-0.5", "-2.5", *RATES])  # a negative maker rate is a rebate
        if Decimal(maker) + Decimal(taker) < 0:
            maker = "0"
        role = rng.choice(["maker", "taker"])
        account = Account(
            0, cash=Decimal(10**12), maker_fee_bps=Decimal(maker), taker_fee_bps=Decimal(taker)
        )
        account._charge_fee(Decimal(price * qty), role)
        out.append(
            {
                "price": str(price),
                "qty": str(qty),
                "role": role,
                "maker_bps": maker,
                "taker_bps": taker,
                "fee": str(account.fees_paid),
            }
        )
    return out


FIXTURES = {"fees.json": fee_cases}


def render(cases) -> str:
    return json.dumps(cases, indent=1) + "\n"


def main() -> None:
    for name, build in FIXTURES.items():
        (HERE / name).write_text(render(build()), encoding="utf-8", newline="\n")
        print("wrote", HERE / name)


if __name__ == "__main__":
    main()
