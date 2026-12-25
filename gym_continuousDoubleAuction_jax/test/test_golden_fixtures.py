"""The golden fixtures: stored gym-CDA outputs the JAX tests check against.

The JAX code is held to the stored file. Until the RLlib reference was deleted (issue #553) the
stored file was held to a fresh run of it too; that check now skips, and the stored fixtures are
the reference. No test file but a generator imports the reference (issue #548), so the JAX suite
runs without it.
"""

import ast
import importlib.util
import json
import re
from decimal import Decimal
from pathlib import Path

import pytest

from gym_continuousDoubleAuction_jax.envs.account import money

TEST = Path(__file__).resolve().parent
GOLDEN = TEST / "golden"
REFERENCE = "gym_continuousDoubleAuction"
#: the generators of the fixtures that gym-CDA, the RLlib reference, produced; each has `FIXTURES`,
#: file -> (build, render). The reference was deleted (issue #553), so the regeneration check below
#: skips; the generators run only from a checkout of the tag `rllib-final`.
GENERATORS = (
    "generate.py",
    "generate_ledger.py",
    "generate_book.py",
    "generate_world.py",
    "generate_env.py",
    "generate_train.py",
)
#: what a generator needs beyond the reference itself
NEEDS = {"generate_train.py": ("torch", "ray")}


def _load(name):
    spec = importlib.util.spec_from_file_location(f"golden_{name[:-3]}", GOLDEN / name)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _generate():
    return _load("generate.py")


def _stored(name):
    return json.loads((GOLDEN / name).read_text(encoding="utf-8"))


def _fixture_names():
    """(generator, fixture) for every fixture a generator writes, read without running it."""
    out = []
    for gen in GENERATORS:
        tree = ast.parse((GOLDEN / gen).read_text(encoding="utf-8"))
        for node in tree.body:
            if isinstance(node, ast.Assign) and any(
                isinstance(t, ast.Name) and t.id == "FIXTURES" for t in node.targets
            ):
                for key in node.value.keys:
                    out.append((gen, key.value))
    return out


@pytest.mark.parametrize("gen, name", _fixture_names(), ids=lambda x: x)
def test_a_fixture_is_what_gym_cda_produces_now(gen, name):
    pytest.importorskip(
        REFERENCE, reason="the reference is gone: the stored fixtures are the reference"
    )
    for stack in NEEDS.get(gen, ()):  # the RLlib side of the reference
        pytest.importorskip(stack, reason=f"{gen} runs gym-CDA's RLlib code, which needs {stack}")
    build, render = _load(gen).FIXTURES[name]
    stored, fresh = (GOLDEN / name).read_text(encoding="utf-8"), render(build())
    if stored != fresh:  # floats from libm, BLAS or torch may differ in their last bits by platform
        differences = _differences(json.loads(stored), json.loads(fresh), name)
        assert not differences, (
            f"gym-CDA's output for {name} changed, or the fixture was edited: regenerate it on "
            f"purpose. First differences: {differences[:5]}"
        )


#: a fixture regenerated on another platform must agree to these, number by number: float64 to
#: round-off, float32 (torch's work) to the loosest tolerance a test holds JAX to (`test_ppo`)
FLOAT_TOL = {"float32": dict(rtol=2e-3, atol=2e-5), "float64": dict(rtol=1e-9, atol=1e-9)}
_PACKED = re.compile(r"^[<>|=][a-z]\d+:[\dx]*:")


def _differences(stored, fresh, where):
    """Where a regenerated fixture differs from the stored one beyond float round-off: every other
    value (integers, strings, digests, the arrays' dtypes and shapes) must be equal."""
    import math

    import numpy as np

    from frozen import sketch_tolerance, unpack

    if (
        isinstance(stored, dict)
        and isinstance(fresh, dict)
        and "sketch" in stored
        and "sketch" in fresh
    ):
        a, b = np.asarray(stored["sketch"]), np.asarray(fresh["sketch"])
        tol = sketch_tolerance(
            FLOAT_TOL["float32"]["rtol"], FLOAT_TOL["float32"]["atol"], stored["size"], a[0]
        )
        ok = stored["size"] == fresh["size"] and len(a) == len(b) and np.abs(a - b).max() <= tol
        return [] if ok else [(where, "sketch")]
    if isinstance(stored, dict) and isinstance(fresh, dict):
        if stored.keys() != fresh.keys():
            return [(where, "keys", sorted(set(stored) ^ set(fresh)))]
        return [d for k in stored for d in _differences(stored[k], fresh[k], f"{where}/{k}")]
    if isinstance(stored, list) and isinstance(fresh, list):
        if len(stored) != len(fresh):
            return [(where, "length", len(stored), len(fresh))]
        return [
            d
            for i, (a, b) in enumerate(zip(stored, fresh))
            for d in _differences(a, b, f"{where}[{i}]")
        ]
    if (
        isinstance(stored, str)
        and isinstance(fresh, str)
        and _PACKED.match(stored)
        and _PACKED.match(fresh)
    ):
        a, b = unpack(stored), unpack(fresh)
        if a.dtype != b.dtype or a.shape != b.shape:
            return [(where, "array", a.dtype, a.shape, b.dtype, b.shape)]
        if a.dtype.kind == "f":
            tol = FLOAT_TOL["float32" if a.dtype.itemsize <= 4 else "float64"]
            ok = np.allclose(a, b, equal_nan=True, **tol)
        else:
            ok = np.array_equal(a, b)
        return [] if ok else [(where, "array values")]
    if (
        isinstance(stored, float)
        and isinstance(fresh, (int, float))
        and not isinstance(fresh, bool)
    ):
        tol = FLOAT_TOL["float32"]  # a JSON float may come from float32 work (torch)
        if math.isnan(stored) and math.isnan(fresh):
            return []
        return (
            []
            if math.isclose(stored, fresh, rel_tol=tol["rtol"], abs_tol=tol["atol"])
            else [(where, stored, fresh)]
        )
    return [] if stored == fresh else [(where, stored, fresh)]


def _imports_reference(path):
    """Whether a file imports the reference: an import statement, code in a string that does (a
    subprocess script), or `import_module` / `__import__` of it. `pytest.importorskip` is not
    counted: a test that skips without the reference does not stop the suite from running."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    code = re.compile(rf"\b(?:from|import)\s+{REFERENCE}\b")

    def is_reference(name):
        return isinstance(name, str) and name.split(".")[0] == REFERENCE

    for node in ast.walk(tree):
        if isinstance(node, ast.Import) and any(is_reference(a.name) for a in node.names):
            return True
        if isinstance(node, ast.ImportFrom) and is_reference(node.module or ""):
            return True
        if (
            isinstance(node, ast.Constant)
            and isinstance(node.value, str)
            and code.search(node.value)
        ):
            return True
        if isinstance(node, ast.Call) and node.args and isinstance(node.args[0], ast.Constant):
            func = (
                node.func.attr
                if isinstance(node.func, ast.Attribute)
                else getattr(node.func, "id", "")
            )
            if func in ("import_module", "__import__") and is_reference(node.args[0].value):
                return True
    return False


def test_no_test_file_but_a_generator_imports_the_reference():
    """Issue #548: the JAX suite must run once `deprecated/gym_continuousDoubleAuction` is gone.
    Only the fixture generators, `golden/generate*.py`, may import it."""
    found = {
        p.relative_to(TEST).as_posix()
        for p in TEST.rglob("*.py")
        if not (p.parent == GOLDEN and p.name.startswith("generate")) and _imports_reference(p)
    }
    assert found == set(), "these test files import the reference: read a fixture instead"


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


def _replay(stream):
    """Run one stored stream through the JAX book; yield (op, got) for each operation."""
    import numpy as np

    from gym_continuousDoubleAuction_jax.envs.orderbook import orderbook as ob

    side_of = {"bid": ob.BID, "ask": ob.ASK}
    rule = ob.FIFO if stream["rule"] == "fifo" else ob.PRO_RATA
    book = ob.empty(256)
    for op in stream["ops"]:
        s = side_of[op["side"]]
        if op["op"] == "cancel":
            book = ob.cancel_order(book, s, op["oid"])
            fills, rest = None, ob.Resting(0, 0)
        elif op["op"] == "modify":
            book, fills, rest = ob.modify_order(book, s, op["oid"], op["price"], op["qty"], rule)
        else:
            kind = ob.MARKET if op["op"] == "market" else ob.LIMIT
            book, fills, rest = ob.process_order(
                book, s, kind, op["price"], op["qty"], op["owner"], rule
            )
        got = []
        if fills is not None:
            q = np.asarray(fills.qty)
            idx = [i for i in np.argsort(np.asarray(fills.rank)) if q[i] > 0]
            got = [
                [
                    int(fills.price[i]),
                    int(q[i]),
                    int(fills.owner[i]),
                    int(fills.oid[i]),
                    int(fills.new_qty[i]),
                ]
                for i in idx
            ]
        yield op, book, got, [int(rest.oid), int(rest.qty)]


@pytest.mark.parametrize(
    "stream", _stored("orderbook_streams.json"), ids=lambda s: f"{s['rule']}-{s['seed']}"
)
def test_the_jax_book_replays_a_stored_gym_cda_stream_exactly(stream):
    import numpy as np

    last = None
    for op, book, got, rest in _replay(stream):
        want = [f[:5] for f in op["fills"]]
        assert (got if stream["rule"] == "fifo" else sorted(got)) == (
            want if stream["rule"] == "fifo" else sorted(want)
        ), op
        assert rest == op["rest"], op
        assert (int(book.clock), int(book.next_oid)) == (op["clock"], op["next_oid"]), op
        last = book
    final = sorted(
        [
            name,
            int(last.oid[s, i]),
            int(last.price[s, i]),
            int(last.qty[s, i]),
            int(last.time[s, i]),
            int(last.owner[s, i]),
        ]
        for s, name in ((0, "bid"), (1, "ask"))
        for i in np.nonzero(np.asarray(last.qty[s]) > 0)[0]
    )
    assert final == stream["resting"]


def test_the_stored_streams_reach_every_branch():
    ops = [o for s in _stored("orderbook_streams.json") for o in s["ops"]]
    kinds = {o["op"] for o in ops}
    assert kinds == {"limit", "market", "cancel", "modify"}
    assert sum(1 for o in ops if o["fills"]) > 40, "too few operations traded"
    assert any(o["op"] == "modify" and o["fills"] for o in ops), "no modify traded"
    assert any(o["op"] == "modify" and not o["fills"] and o["rest"][0] for o in ops), (
        "no resting modify"
    )
    assert any(o["op"] == "cancel" and o["oid"] > 0 for o in ops)


def _batch_jax(scenario):
    """Run one stored batch scenario through the JAX book; return the pieces to compare."""
    import jax.numpy as jnp
    import numpy as np

    from gym_continuousDoubleAuction_jax.envs.orderbook import orderbook as ob

    side_of = {"bid": ob.BID, "ask": ob.ASK}
    rule = ob.FIFO if scenario["rule"] == "fifo" else ob.PRO_RATA
    book = ob.empty(32)
    for side, price, qty, owner in scenario["book_ops"]:
        book = ob.process_order(book, side_of[side], ob.LIMIT, price, qty, owner, rule)[0]
    batch = ob.empty_batch(16)
    for op in scenario["queue_ops"]:
        if op[0] == "modify":
            _, side, oid, price, qty = op
            book, batch = ob.queue_modify(book, batch, side_of[side], oid, price, qty)
        else:
            kind, side, price, qty, owner = op
            k = ob.MARKET if kind == "market" else ob.LIMIT
            book, batch = ob.queue_order(book, batch, side_of[side], k, price, qty, owner)
    budget2 = jnp.array([2 * b for b in scenario["budget"]], jnp.int32)

    def affordable(owner, side, qty, p2, lim2, oid, resting):
        return qty * p2 <= budget2[owner]

    ref2 = scenario["ref2"]
    book, cleared = ob.clear_batch(book, batch, ref2 or 0, ref2 is not None, rule, affordable)
    return np, book, batch, cleared


def _party(t, i, buy):
    pre = "buy" if buy else "sell"
    limit = int(getattr(t, pre + "_limit2")[i])
    return [
        int(getattr(t, pre + "_owner")[i]),
        "bid" if buy else "ask",
        int(getattr(t, pre + "_oid")[i]),
        int(getattr(t, pre + "_new_qty")[i]),
        bool(getattr(t, pre + "_resting")[i]),
        limit,
    ]


@pytest.mark.parametrize(
    "scenario", _stored("batch_scenarios.json"), ids=lambda s: f"{s['rule']}-{s['seed']}"
)
def test_the_jax_batch_replays_a_stored_gym_cda_auction_exactly(scenario):
    np, book, batch, cleared = _batch_jax(scenario)
    t = cleared.trades
    for q, answer in enumerate(scenario["answers"]):
        got = []
        for i in range(t.qty.shape[0]):
            if int(t.qty[i]) > 0 and int(t.recv[i]) == q:
                buy, sell = _party(t, i, True), _party(t, i, False)
                init, counter = (buy, sell) if bool(t.init_is_buy[i]) else (sell, buy)
                got.append([int(t.price2[i]), int(t.qty[i]), init, counter, int(t.time)])
        want = answer["trades"]
        assert (got if scenario["rule"] == "fifo" else sorted(got)) == (
            want if scenario["rule"] == "fifo" else sorted(want)
        ), q
        assert [int(cleared.rest_oid[q]), int(cleared.rest_qty[q])] == answer["rest"], q
    unaffordable = sorted(
        int(batch.oid[i]) for i in range(int(batch.n)) if bool(cleared.unaffordable[i])
    )
    assert unaffordable == scenario["unaffordable_oids"]
    assert (int(book.clock), int(book.next_oid), int(book.batch_sign)) == (
        scenario["clock"],
        scenario["next_oid"],
        scenario["sign"],
    )
    final = sorted(
        [
            name,
            int(book.oid[s, i]),
            int(book.price[s, i]),
            int(book.qty[s, i]),
            int(book.time[s, i]),
            int(book.owner[s, i]),
        ]
        for s, name in ((0, "bid"), (1, "ask"))
        for i in np.nonzero(np.asarray(book.qty[s]) > 0)[0]
    )
    assert final == scenario["resting"]


def test_the_stored_auctions_reach_the_branches_that_matter():
    scenarios = _stored("batch_scenarios.json")
    trades = [tr for s in scenarios for a in s["answers"] for tr in a["trades"]]
    assert len(trades) > 70, "too few trades"
    assert any(s["unaffordable_oids"] for s in scenarios), "nobody sat out"
    assert any(tr[0] % 2 == 1 for tr in trades), "no half-tick clearing price"
    assert any(not tr[2][4] and not tr[3][4] for tr in trades), "no trade between two batch orders"
    assert {s["sign"] for s in scenarios} >= {-1, 1}, "the tick rule never went both ways"
