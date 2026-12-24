"""Ground truth for the docs sync, computed from the code. Read-only over the repo."""

import json
import logging
import os
import re
import subprocess
import sys
from pathlib import Path

logging.disable(logging.CRITICAL)
ROOT = sys.argv[1]
OUT = sys.argv[2]
os.chdir(ROOT)
# The RLlib package sits in deprecated/ and keeps its import name (deprecated/MOVED.md).
DEPRECATED = os.path.join(ROOT, "deprecated")
sys.path.insert(0, ROOT)
sys.path.insert(0, DEPRECATED)
os.environ["PYTHONPATH"] = os.pathsep.join(
    p for p in (DEPRECATED, ROOT, os.environ.get("PYTHONPATH")) if p
)
facts = {}


def collect(*paths, ignore=None):
    cmd = [sys.executable, "-m", "pytest", *paths, "--collect-only", "-q", "-p", "no:cacheprovider"]
    if ignore:
        cmd += [f"--ignore={ignore}"]
    out = subprocess.run(cmd, capture_output=True, text=True).stdout
    per_file = {}
    for line in out.splitlines():
        m = re.match(r"((?:deprecated/gym_continuousDoubleAuction/)?tests?/\S+?\.py)::", line)
        if m:
            per_file[m.group(1)] = per_file.get(m.group(1), 0) + 1
    total = int(re.search(r"(\d+) tests? collected", out).group(1))
    return total, per_file


# The unit suite is what `pytest` runs by default: the repository checks in tests/ and the
# deprecated package's own tests (pyproject.toml testpaths).
unit, unit_files = collect(
    "tests",
    "deprecated/gym_continuousDoubleAuction/test",
    ignore="deprecated/gym_continuousDoubleAuction/test/integration",
)
integ, integ_files = collect("deprecated/gym_continuousDoubleAuction/test/integration")
facts["tests"] = {
    "unit": unit,
    "integration": integ,
    "total": unit + integ,
    "per_file": {**unit_files, **integ_files},
    "unit_files": len(unit_files),
    "integration_files": len(integ_files),
}

from gym_continuousDoubleAuction.train.train import TrainConfig  # noqa: E402
from gym_continuousDoubleAuction.envs.continuousDoubleAuction_env import continuousDoubleAuctionEnv  # noqa: E402
from gym_continuousDoubleAuction.envs.exchg import state_helper as sh  # noqa: E402
from gym_continuousDoubleAuction.config_loader import load  # noqa: E402

cfg = TrainConfig()


def space(env):
    a = env.agents[0]
    return env.get_observation_space(a), env.get_action_space(a)


obs_t, act_t = space(continuousDoubleAuctionEnv(cfg.env_config))
bare = continuousDoubleAuctionEnv({})
obs_b, _ = space(bare)
levels = continuousDoubleAuctionEnv({**cfg.env_config, "book_mode": "levels"})
obs_l, _ = space(levels)
facts["obs"] = {
    "train_width": int(obs_t.shape[0]),
    "bare_width": int(obs_b.shape[0]),
    "levels_width": int(obs_l.shape[0]),
    "n_hist": cfg.n_hist,
    "grid_snapshot": int(continuousDoubleAuctionEnv(cfg.env_config).snapshot_dim),
    "levels_snapshot": int(levels.snapshot_dim),
    "private_dim": len(sh.private_fields(sh.K_ROWS)),
    "private_fields": list(sh.private_fields(sh.K_ROWS)),
    "base_private": len(sh.BASE_PRIVATE_FIELDS),
    "mask_fields": len(sh.MASK_FIELDS),
    "extra_dim": load("tunable_constants.json")["observation_layout"]["extra_dim"],
}
facts["action"] = {k: str(v) for k, v in act_t.spaces.items()}
facts["action"]["_heads"] = len(act_t.spaces)

from gym_continuousDoubleAuction.train.episode_record import REWARD_TERMS  # noqa: E402

facts["reward_terms"] = list(REWARD_TERMS)

from gym_continuousDoubleAuction.train.model.encoders import selectable_encoder_types  # noqa: E402

facts["encoders"] = list(selectable_encoder_types())

facts["config"] = {
    f: load(f)
    for f in (
        "train_config.json",
        "env_defaults.json",
        "tunable_constants.json",
        "cli_defaults.json",
        "runtime_profiles.json",
    )
}
facts["train_defaults"] = {
    "num_agents": cfg.num_agents,
    "num_trained_agents": cfg.num_trained_agents,
    "max_step": cfg.max_step,
    "init_cash": cfg.init_cash,
    "num_iters": cfg.num_iters,
}

flags = {}
for mod in (
    "CDA_rand",
    "train.train",
    "train.probe",
    "train.compare",
    "train.evaluate",
    "train.export",
    "visualize.run_all",
):
    out = subprocess.run(
        [sys.executable, "-m", f"gym_continuousDoubleAuction.{mod}", "--help"],
        capture_output=True,
        text=True,
    ).stdout
    flags[mod] = sorted(set(re.findall(r"(--[a-z][a-z0-9-]*)", out)))
facts["flags"] = flags

tree = []
for dirpath, dirnames, filenames in os.walk("deprecated/gym_continuousDoubleAuction"):
    dirnames[:] = [d for d in dirnames if d not in ("__pycache__", "test")]
    tree += [os.path.join(dirpath, f) for f in filenames if f.endswith((".py", ".ipynb"))]
facts["files"] = sorted(tree)

# Code size, as docs/14 states it: every tracked Python file in the repository.
# `git ls-files` rather than a walk, so a gitignored build copy or a virtualenv
# is not counted; a walk is the fallback outside a checkout.
try:
    tracked = subprocess.run(
        ["git", "ls-files", "*.py"], capture_output=True, text=True, check=True
    ).stdout.split()
except (OSError, subprocess.CalledProcessError):
    tracked = [
        os.path.join(d, f)
        for d, ds, fs in os.walk(".")
        for f in fs
        if f.endswith(".py") and ".venv" not in d
    ]
facts["code"] = {
    "files": len(tracked),
    "lines": sum(
        len(Path(p).read_text(encoding="utf-8", errors="ignore").splitlines())
        for p in tracked
        if os.path.isfile(p)
    ),
}

Path(OUT).write_text(json.dumps(facts, indent=1, default=str), encoding="utf-8")
print(
    json.dumps(
        {k: v for k, v in facts.items() if k not in ("config", "files", "flags")}, default=str
    )[:3000]
)
