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


def test_the_end_to_end_runs_have_a_shard_of_their_own():
    """`test_run_driver.py`'s whole training runs took 13 of the suite's 34 minutes on one CPU (2026-12-26), so in
    `train` they made it the longest job by far, about 30 minutes in CI. Apart they run beside the rest."""
    shards = _shards()
    assert shards.SHARDS == ("core", "train", "runs")
    assert shards.RUNS == ("test_run_driver.py",)
    assert not set(shards.RUNS) & set(shards.TRAIN)
    assert not list(shards.TEST_DIR.glob("test_research_*.py"))


def test_the_jax_jobs_keep_the_compilation_cache():
    """Most of a test's time is JAX compiling (the slowest test: 279 s with an empty cache, 115 s with a filled one,
    2026-12-26), so each shard restores JAX's persistent compilation cache and saves it again. The key names the shard
    and the lock file, so a new jax starts afresh; every program is cached, however quick to compile."""
    workflow = (ROOT / ".github" / "workflows" / "tests.yml").read_text()
    job = workflow[workflow.index("  jax-port:") : workflow.index("\n  test:")]
    assert re.search(r"uses: actions/cache@[0-9a-f]{40}", job), "the cache step is pinned by SHA"
    # one folder for both, and not under `~`, which a workflow's `env:` does not expand
    assert "path: ${{ runner.temp }}/jax-compilation" in job
    assert "JAX_COMPILATION_CACHE_DIR: ${{ runner.temp }}/jax-compilation" in job
    assert "JAX_PERSISTENT_CACHE_MIN_COMPILE_TIME_SECS: 0" in job
    assert "${{ matrix.shard }}" in job[job.index("key:") :].splitlines()[0]
    assert "hashFiles('requirements-lock.txt')" in job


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
