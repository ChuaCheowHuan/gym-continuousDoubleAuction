"""Which JAX-port test files each shard of the `jax-port` CI job runs.

The JAX port's suite is long (about half an hour on one CPU), so CI runs it in shards, one job each:

    python -m pytest $(python tools/jax_test_shards.py research) -q

`research` is the research layer's tests (`test_research_*.py`), `train` the training stack's (the lists below), `core`
every other file, by construction: a new test file is in `core` unless it is named in `TRAIN` or starts with `test_research_`,
so none can be dropped from CI. `test_jax_shards.py` checks that the shards partition the files and that the workflow's matrix is
`SHARDS`.
"""

import sys
from pathlib import Path

TEST_DIR = Path(__file__).resolve().parents[1] / "gym_continuousDoubleAuction_jax" / "test"
SHARDS = ("core", "train", "research")
TRAIN = (
    "test_policy.py", "test_ppo.py", "test_rollout.py", "test_league.py", "test_checkpoint.py",
    "test_episode_record.py", "test_run_driver.py", "test_visualize.py", "test_probe.py",
)  # fmt: skip


def files(shard: str):
    """The test files of `shard`, as repository-relative paths, sorted."""
    if shard not in SHARDS:
        raise ValueError(f"unknown shard {shard!r}; valid: {SHARDS}")
    every = sorted(p.name for p in TEST_DIR.glob("test_*.py"))
    research = [n for n in every if n.startswith("test_research_")]
    train = [n for n in every if n in TRAIN]
    chosen = {"research": research, "train": train}.get(shard)
    if chosen is None:
        taken = set(research) | set(train)
        chosen = [n for n in every if n not in taken]
    return [f"gym_continuousDoubleAuction_jax/test/{n}" for n in chosen]


if __name__ == "__main__":
    print(" ".join(files(sys.argv[1])))
