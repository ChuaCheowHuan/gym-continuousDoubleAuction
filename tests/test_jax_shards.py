"""The `jax-port` CI job runs the JAX suite in shards (tools/jax_test_shards.py): no test file may be left out, and the workflow's matrix is the shards."""

import importlib.util
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _shards():
    spec = importlib.util.spec_from_file_location(
        "jax_test_shards", ROOT / "tools" / "jax_test_shards.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_every_jax_test_file_is_in_exactly_one_shard():
    shards = _shards()
    every = sorted(
        f"gym_continuousDoubleAuction_jax/test/{p.name}" for p in shards.TEST_DIR.glob("test_*.py")
    )
    seen = [f for s in shards.SHARDS for f in shards.files(s)]
    assert sorted(seen) == every and len(seen) == len(set(seen))
    assert all(shards.files(s) for s in shards.SHARDS)  # none is empty
    name = lambda f: f.rsplit("/", 1)[1]  # noqa: E731
    # a name in TRAIN or RUNS that no file has would be a typo
    assert set(shards.TRAIN) == {name(f) for f in shards.files("train")}
    assert set(shards.RUNS) == {name(f) for f in shards.files("runs")}


def test_the_workflow_runs_the_shards_and_only_the_shards():
    shards = _shards()
    workflow = (ROOT / ".github" / "workflows" / "tests.yml").read_text()
    job = workflow[workflow.index("  jax-port:") : workflow.index("\n  test:")]
    matrix = re.search(r"shard:\s*\[([^\]]*)\]", job)
    assert matrix and tuple(s.strip() for s in matrix.group(1).split(",")) == shards.SHARDS
    assert "tools/jax_test_shards.py ${{ matrix.shard }}" in job
    assert (
        "gym_continuousDoubleAuction_jax/test -q" not in job
    )  # the whole directory is no longer run in one job
