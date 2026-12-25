"""Shared by the generators: the reference on `sys.path`, and a gym-CDA book and its traders'
accounts written as `worldkit.book_from_rows` and `worldkit.accs_from_snapshot` load them.

Not a generator itself (it has no `FIXTURES`); named `generate_*` because only the generators,
and this, may import the reference (issue #548).

The reference, the RLlib package, was deleted with issue #553: these generators (`generate.py` and
`generate_{ledger,book,world,env,train}.py`) now run only from a checkout of the tag `rllib-final`,
where `deprecated/` still holds it. They are kept as the exact record of what each fixture holds
and how it was produced; the stored fixtures are the reference now.
"""

import importlib.util
import logging
import sys
from decimal import Decimal
from pathlib import Path

HERE = Path(__file__).resolve().parent
TEST = HERE.parent
ROOT = HERE.parents[2]
for path in (TEST, ROOT, ROOT / "deprecated"):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

from gym_continuousDoubleAuction_jax.envs.account import money  # noqa: E402
import numpy as np  # noqa: E402

from frozen import pack  # noqa: E402
from worldkit import PACKED_ACCS, SNAPSHOT  # noqa: E402

logging.getLogger("gym_continuousDoubleAuction").setLevel(logging.CRITICAL)  # its liquidation log

INTS = {
    "net_position",
    "num_trades",
    "num_rejected_step",
    "fill_qty_step",
    "order_step_placed",
    "num_trades_step",
    "num_passive_fills_step",
    "num_unmatched_step",
}
ROUNDED = {"realised_pnl", "entry_vwap"}


def module(name):
    """A test file, imported by path (its scripts and constants are what a generator plays)."""
    spec = importlib.util.spec_from_file_location(name[:-3], TEST / name)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def round_units(x):
    return int((Decimal(x) * money.UNIT).to_integral_value(rounding="ROUND_HALF_EVEN"))


def book_state(lob):
    """The resting orders in slot order, [side, oid, price, qty, time, owner], and the clocks."""
    rows = [
        [s, int(oid), int(o.price), int(o.quantity), int(o.timestamp), int(o.trade_id)]
        for s, tree in ((0, lob.bids), (1, lob.asks))
        for oid, o in tree.order_map.items()
    ]
    return {"rows": rows, "clock": int(lob.time), "next_oid": int(lob.next_order_id)}


def accs_snapshot(traders):
    """Every account field `worldkit.accs_from_snapshot` sets, as gym-CDA's traders hold it."""
    out = {
        "init": [money.to_units(t.acc.init_nav) for t in traders],
        "maker": [money.rate_to_units(t.acc.maker_fee_bps) for t in traders],
        "taker": [money.rate_to_units(t.acc.taker_fee_bps) for t in traders],
    }
    for f in SNAPSHOT:
        if f in INTS:
            out[f] = [int(getattr(t.acc, f)) for t in traders]
        elif f in ROUNDED:
            out[f] = [round_units(getattr(t.acc, f)) for t in traders]
        else:
            out[f] = [money.to_units(getattr(t.acc, f)) for t in traders]
    return out


def packed_state(lob, traders=None):
    """A book (an empty one if `lob` is None) and, unless `traders` is None, its traders'
    accounts, packed (`worldkit.state_from_packed` reads it)."""
    book = {"rows": [], "clock": 0, "next_oid": 0} if lob is None else book_state(lob)
    rows = np.asarray(book["rows"], np.int64).reshape(-1, 6)
    out = {"book": pack(rows), "clock": book["clock"], "next_oid": book["next_oid"]}
    if traders is not None:
        accs = accs_snapshot(traders)
        out["accs"] = pack(np.asarray([accs[f] for f in PACKED_ACCS], np.int64))
    return out


def quiet():
    """Silence the reference's log; importing its train package configures logging again."""
    logging.getLogger("gym_continuousDoubleAuction").setLevel(logging.CRITICAL)


def write(here, fixtures):
    quiet()
    for name, (build, render) in fixtures.items():
        (here / name).write_text(render(build()), encoding="utf-8", newline="\n")
        print("wrote", here / name)
