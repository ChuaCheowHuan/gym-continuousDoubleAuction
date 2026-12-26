"""Which JAX-port test files each shard of the `jax-port` CI job runs.

The JAX port's suite is long (about half an hour on one CPU), so CI runs it in shards, one job each:

    python -m pytest $(python tools/jax_test_shards.py research) -q

`runners` is two of the research layer's slower files (`RUNNERS`; it held the research runners until they were removed),
`research` the rest of the research layer's tests (`test_research_*.py`), `train` the training stack's (`TRAIN`), `core` every
other file, by construction: a new test file is in `core` unless it is named in `TRAIN` or `RUNNERS` or starts with
`test_research_`, so none can be dropped from CI.

The split is by measured time (issue #526). On one CPU the suite took 77.7 minutes; with three shards `core` took 29.5 (the
runners sat in it by their names alone) and `research` 29.0, the wait of every PR. These four come to about 15.5, 19.1,
20.3 and 22.5 minutes (`core`, `train`, `research`, `runners`), before the runners were removed. `test_jax_shards.py` checks that the shards partition the files and that the workflow's matrix is
`SHARDS`.
"""

import sys
from pathlib import Path

TEST_DIR = Path(__file__).resolve().parents[1] / "gym_continuousDoubleAuction_jax" / "test"
SHARDS = ("core", "train", "research", "runners")
TRAIN = (
    "test_policy.py", "test_ppo.py", "test_rollout.py", "test_league.py", "test_checkpoint.py",
    "test_episode_record.py", "test_run_driver.py", "test_visualize.py", "test_probe.py",
)  # fmt: skip
#: The research layer's hidden value and settlement reward. The shard held the K1 and Stage 2 runners, the told-value market
#: and the instruments until they were removed (changelog 234); the research layer itself goes next, and the shards with it.
RUNNERS = ("test_research_value.py", "test_research_reward.py")


def files(shard: str):
    """The test files of `shard`, as repository-relative paths, sorted."""
    if shard not in SHARDS:
        raise ValueError(f"unknown shard {shard!r}; valid: {SHARDS}")
    every = sorted(p.name for p in TEST_DIR.glob("test_*.py"))
    runners = [n for n in every if n in RUNNERS]
    research = [n for n in every if n.startswith("test_research_") and n not in RUNNERS]
    train = [n for n in every if n in TRAIN]
    chosen = {"research": research, "train": train, "runners": runners}.get(shard)
    if chosen is None:
        taken = set(research) | set(train) | set(runners)
        chosen = [n for n in every if n not in taken]
    return [f"gym_continuousDoubleAuction_jax/test/{n}" for n in chosen]


if __name__ == "__main__":
    print(" ".join(files(sys.argv[1])))
