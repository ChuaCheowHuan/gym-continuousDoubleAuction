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
# gym-CDA is the JAX package at the repository root. The deprecated RLlib package, while it is
# still in deprecated/ (deprecated/MOVED.md), keeps its own unit and integration suites, which
# are counted when present; nothing else here reads it (issue #552).
DEPRECATED = os.path.join(ROOT, "deprecated")
REFERENCE_TESTS = "deprecated/gym_continuousDoubleAuction/test"
HAS_REFERENCE = os.path.isdir(REFERENCE_TESTS)
sys.path.insert(0, ROOT)
os.environ["PYTHONPATH"] = os.pathsep.join(
    p for p in ((DEPRECATED if HAS_REFERENCE else None), ROOT, os.environ.get("PYTHONPATH")) if p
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
    found = re.search(r"(\d+) tests? collected", out)
    return (int(found.group(1)) if found else 0), per_file


# The unit suite is what `pytest` runs by default (pyproject.toml testpaths): the repository
# checks in tests/, and the deprecated package's own tests while it exists.
if HAS_REFERENCE:
    unit, unit_files = collect("tests", REFERENCE_TESTS, ignore=REFERENCE_TESTS + "/integration")
    integ, integ_files = collect(REFERENCE_TESTS + "/integration")
else:
    (unit, unit_files), (integ, integ_files) = collect("tests"), (0, {})
facts["tests"] = {
    "unit": unit,
    "integration": integ,
    "total": unit + integ,
    "per_file": {**unit_files, **integ_files},
    "unit_files": len(unit_files),
    "integration_files": len(integ_files),
}

from gym_continuousDoubleAuction_jax.config_loader import config_dir, load  # noqa: E402
from gym_continuousDoubleAuction_jax.envs import layout_version  # noqa: E402
from gym_continuousDoubleAuction_jax.envs.continuousDoubleAuction_env import (  # noqa: E402
    continuousDoubleAuctionEnv,
)
from gym_continuousDoubleAuction_jax.train.train import RunConfig  # noqa: E402

run = RunConfig()
env_config = run.env_config()
train_env = continuousDoubleAuctionEnv(env_config)
levels = continuousDoubleAuctionEnv({**env_config, "book_mode": "levels"})
k_rows = int(load("tunable_constants.json")["observation_layout"]["k_rows"])
private = layout_version.private_fields(k_rows)
facts["obs"] = {
    "train_width": int(train_env.obs_dim),
    "bare_width": int(continuousDoubleAuctionEnv({}).obs_dim),
    "levels_width": int(levels.obs_dim),
    "n_hist": int(train_env.cfg.state.n_hist),
    "grid_snapshot": int(train_env.cfg.state.snapshot_dim),
    "levels_snapshot": int(levels.cfg.state.snapshot_dim),
    "private_dim": len(private),
    "private_fields": list(private),
    "base_private": len(layout_version.BASE_PRIVATE_FIELDS),
    "mask_fields": len(layout_version.MASK_FIELDS),
    "extra_dim": load("tunable_constants.json")["observation_layout"]["extra_dim"],
}
heads = layout_version.action_head_sizes()
facts["action"] = {k: str(v) for k, v in heads.items()}
facts["action"]["_heads"] = len(heads)

from gym_continuousDoubleAuction_jax.train.episode_record import REWARD_TERMS  # noqa: E402
from gym_continuousDoubleAuction_jax.train.probe.features import ENCODERS  # noqa: E402

facts["reward_terms"] = list(REWARD_TERMS)
facts["encoders"] = list(ENCODERS)

facts["config"] = {p.name: load(p.name) for p in sorted(Path(config_dir()).glob("*.json"))}
facts["train_defaults"] = {
    "num_agents": run.num_agents,
    "num_trained_agents": run.num_trained_agents,
    "max_step": run.max_step,
    "init_cash": env_config["init_cash"],
    "num_iters": run.num_iters,
}

flags = {}
for mod in ("CDA_rand", "train.cli", "train.probe", "visualize.run_all"):
    out = subprocess.run(
        [sys.executable, "-m", f"gym_continuousDoubleAuction_jax.{mod}", "--help"],
        capture_output=True,
        text=True,
        env={**os.environ, "JAX_PLATFORMS": "cpu", "MPLBACKEND": "Agg"},
    ).stdout
    flags[mod] = sorted(set(re.findall(r"(--[a-z][a-z0-9-]*)", out)))
facts["flags"] = flags

tree = []
for dirpath, dirnames, filenames in os.walk("gym_continuousDoubleAuction_jax"):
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
