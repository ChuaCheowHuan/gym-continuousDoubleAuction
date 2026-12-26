"""Which JAX-port test files each shard of the `jax-port` CI job runs.

The JAX port's suite is long, so CI runs it in shards, one job each:

    python -m pytest $(python tools/jax_test_shards.py train) -q

`runs` is the whole training runs of `test_run_driver.py` (`RUNS`), `train` the rest of the training stack's tests
(`TRAIN`), and `core` every other file, by construction: a new test file is in `core` unless it is named in `TRAIN` or
`RUNS`, so none can be dropped from CI.

The split is by measured time. On one CPU (2026-12-26) the suite took 34 minutes: `test_run_driver.py` alone 13, the
rest of `train` 8 and `core` 13; in CI `train`, with the runs in it, took 30 minutes and `core` 19. Every job also keeps
JAX's compilation cache between runs (the workflow's `actions/cache` step), which roughly halves a test that is mostly
compiling. `test_jax_shards.py` checks that the shards partition the files and that the workflow's matrix is `SHARDS`.
"""

import sys
from pathlib import Path

TEST_DIR = Path(__file__).resolve().parents[1] / "gym_continuousDoubleAuction_jax" / "test"
SHARDS = ("core", "train", "runs")
TRAIN = (
    "test_policy.py", "test_ppo.py", "test_rollout.py", "test_league.py", "test_checkpoint.py",
    "test_episode_record.py", "test_visualize.py", "test_probe.py",
)  # fmt: skip
#: the whole training runs: a run, a restore, the league's gate, the market presets, each compiled afresh
RUNS = ("test_run_driver.py",)


def files(shard: str):
    """The test files of `shard`, as repository-relative paths, sorted."""
    if shard not in SHARDS:
        raise ValueError(f"unknown shard {shard!r}; valid: {SHARDS}")
    every = sorted(p.name for p in TEST_DIR.glob("test_*.py"))
    named = {"train": TRAIN, "runs": RUNS}
    if shard in named:
        chosen = [n for n in every if n in named[shard]]
    else:
        chosen = [n for n in every if n not in TRAIN + RUNS]
    return [f"gym_continuousDoubleAuction_jax/test/{n}" for n in chosen]


if __name__ == "__main__":
    print(" ".join(files(sys.argv[1])))
