"""Which JAX-port test files each shard of the `jax-port` CI job runs.

The JAX port's suite is long, so CI runs it in shards, one job each:

    python -m pytest $(python tools/jax_test_shards.py train) -q

`train` is the training stack's tests (`TRAIN`) and `core` every other file, by construction: a new test file is in `core`
unless it is named in `TRAIN`, so none can be dropped from CI.

The split is by measured time (issue #526): on one CPU `core` took about 15.5 minutes and `train` about 19.1. Two more
shards held the research layer's tests until the research layer was removed (changelog 235). `test_jax_shards.py` checks
that the shards partition the files and that the workflow's matrix is `SHARDS`.
"""

import sys
from pathlib import Path

TEST_DIR = Path(__file__).resolve().parents[1] / "gym_continuousDoubleAuction_jax" / "test"
SHARDS = ("core", "train")
TRAIN = (
    "test_policy.py", "test_ppo.py", "test_rollout.py", "test_league.py", "test_checkpoint.py",
    "test_episode_record.py", "test_run_driver.py", "test_visualize.py", "test_probe.py",
)  # fmt: skip


def files(shard: str):
    """The test files of `shard`, as repository-relative paths, sorted."""
    if shard not in SHARDS:
        raise ValueError(f"unknown shard {shard!r}; valid: {SHARDS}")
    every = sorted(p.name for p in TEST_DIR.glob("test_*.py"))
    train = [n for n in every if n in TRAIN]
    chosen = train if shard == "train" else [n for n in every if n not in train]
    return [f"gym_continuousDoubleAuction_jax/test/{n}" for n in chosen]


if __name__ == "__main__":
    print(" ".join(files(sys.argv[1])))
