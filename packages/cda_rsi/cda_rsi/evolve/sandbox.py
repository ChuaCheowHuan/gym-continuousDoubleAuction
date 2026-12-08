"""Run one candidate's training in a sandbox, then score it with the frozen evaluator.

The sandbox is a subprocess (gym-CDA's trainer) with:

- the candidate named by `CDA_RSI_CANDIDATE` and its SHA-256 in the run's settings, enabled as
  the `rsi_evolved` extension (`candidate.py`), which re-checks the source and blocks
  non-loopback sockets in every process that loads it;
- resource limits (`resource.setrlimit`): CPU seconds, address space and largest file, plus a
  wall-clock timeout. A platform without them (Windows) cannot hold a candidate, so the
  sandbox refuses to start there (`SandboxUnsupported`) rather than run it unlimited (#36);
- its own run directory as the working directory, and only that is written;
- optionally its own network namespace (`netns: true`, Linux, needs `unshare` and user
  namespaces): then even the loopback is the sandbox's own;
- or, with `limits["isolation"]` naming a backend other than `process`, OS-level isolation
  (`cda_rsi/isolation.py`, #26): bubblewrap on Linux, bubblewrap in WSL2 or Docker on Windows.
  The repository, the evaluator and the candidate file are read-only, only the run directory
  is writable, there is no network, and the limits are applied inside the sandbox, so this
  path needs no `preexec_fn` and runs from a Windows host.

The score comes from the evaluator in the loop's process, never from the sandbox: a candidate
cannot report its own fitness. `evaluate` returns a record the loop archives.
"""

from __future__ import annotations

import importlib.util
import os
import shutil
import subprocess
import sys
import time
from typing import Any, Callable, Dict, List, Mapping, Optional, Sequence

from cda_rsi import isolation, noise_floor
from cda_rsi.evolve import candidate as cand_mod
from cda_rsi.evolve import guard
from cda_rsi.learner import common, menu

DEFAULT_LIMITS = {
    "cpu_s": 4 * 3600,  # CPU seconds over all of the run's processes' parent (RLIMIT_CPU)
    "memory_gb": 16.0,  # address space (RLIMIT_AS); 0 = no limit
    "file_mb": 2048,  # largest single file (RLIMIT_FSIZE)
    "wall_s": 3 * 3600,
    "netns": False,
    # OS-level isolation (`cda_rsi.isolation` settings); `process` is the sandbox above alone.
    "isolation": {"backend": "process"},
}


class SandboxUnsupported(RuntimeError):
    """This platform cannot apply the sandbox's limits, so no candidate runs on it."""


#: Environment variables the candidate's training run inherits; everything else (tokens, cloud
#: keys, broker accounts) stays in the parent. Exact names, then prefixes.
ENV_ALLOW = frozenset(
    {
        "PATH",
        "HOME",
        "USER",
        "LOGNAME",
        "LANG",
        "LANGUAGE",
        "TZ",
        "TERM",
        "TMPDIR",
        "TEMP",
        "TMP",
        "SHELL",
        "VIRTUAL_ENV",
        "CONDA_PREFIX",
        "LD_LIBRARY_PATH",
        "SYSTEMROOT",
        "SYSTEMDRIVE",
        "WINDIR",
        "COMSPEC",
        "PATHEXT",
        "USERPROFILE",
        "LOCALAPPDATA",
        "APPDATA",
        "NUMBER_OF_PROCESSORS",
    }
)
ENV_ALLOW_PREFIXES = ("CDA_", "RAY_", "PYTHON", "OMP_", "MKL_", "CUDA_", "NVIDIA_", "LC_")
#: Names refused even when a prefix would let them through.
ENV_DENY_WORDS = ("TOKEN", "SECRET", "PASSWORD", "API_KEY", "CREDENTIAL")


def child_env(parent: Mapping[str, str]) -> Dict[str, str]:
    """The allowlisted part of `parent` (#25)."""
    out = {}
    for name, value in parent.items():
        up = name.upper()
        if any(w in up for w in ENV_DENY_WORDS):
            continue
        if up in ENV_ALLOW or up.startswith(ENV_ALLOW_PREFIXES):
            out[name] = value
    return out


def object_store_env(limits: Mapping[str, Any], env: Mapping[str, str]) -> Dict[str, str]:
    """Keep Ray's object store under the file-size cap. Ray backs it with one file in /dev/shm
    sized at 30% of RAM; past `file_mb` the kernel kills the raylet with SIGXFSZ and every
    candidate run failed at `ray.init` ("node timed out during startup")."""
    if not limits.get("file_mb"):
        return {}
    cap = int(int(limits["file_mb"]) * 2**20 * 3 // 4)
    have = env.get(RAY_STORE_CAP)
    if have and have.isdigit() and int(have) <= cap:
        return {}
    return {RAY_STORE_CAP: str(cap)}


RAY_STORE_CAP = "RAY_DEFAULT_OBJECT_STORE_MAX_MEMORY_BYTES"


def limits_supported() -> bool:
    """True where `resource.setrlimit` and `preexec_fn` exist (Linux, macOS), not on Windows."""
    return os.name == "posix" and importlib.util.find_spec("resource") is not None


def require_limits() -> None:
    if not limits_supported():
        raise SandboxUnsupported(
            f"the Phase 4 sandbox needs resource limits, which {sys.platform} lacks "
            "(no resource.setrlimit / preexec_fn); run candidates on Linux (cda_rsi #36)"
        )


def _limit_fn(limits: Mapping[str, Any]) -> Callable[[], None]:
    def apply():
        import resource

        if limits.get("cpu_s"):
            s = int(limits["cpu_s"])
            resource.setrlimit(resource.RLIMIT_CPU, (s, s))
        if limits.get("memory_gb"):
            b = int(float(limits["memory_gb"]) * 2**30)
            resource.setrlimit(resource.RLIMIT_AS, (b, b))
        if limits.get("file_mb"):
            b = int(limits["file_mb"]) * 2**20
            resource.setrlimit(resource.RLIMIT_FSIZE, (b, b))
        os.setsid()

    return apply


def overrides_for(source: str, sha256: str) -> Dict[str, Any]:
    """The run's gym-CDA overrides: the base market, the candidate's own, the extension."""
    tree = guard.check_source(source)
    own = guard.literal_overrides(tree)
    out = menu.merge(menu.base_overrides(), own)
    return menu.merge(
        out,
        {
            "extensions_enabled": [cand_mod.NAME],
            "extension_settings": {cand_mod.NAME: {"sha256": sha256}},
        },
    )


def command(
    seed: int, run_dir: str, tier: Mapping[str, int], trained: int, config: str, netns: bool
) -> List[str]:
    cmd = noise_floor.train_command(seed, run_dir, dict(tier), trained, config)
    if netns:
        if shutil.which("unshare") is None:
            raise RuntimeError("sandbox netns: 'unshare' is not installed")
        # A new user and network namespace; bring its own loopback up for Ray.
        inner = " ".join(_q(c) for c in cmd)
        cmd = ["unshare", "-rn", "sh", "-c", f"ip link set lo up 2>/dev/null; exec {inner}"]
    return cmd


def _q(s: str) -> str:
    return "'" + s.replace("'", "'\\''") + "'"


def train(
    source_path: str,
    run_dir: str,
    seed: int,
    tier: Mapping[str, int],
    trained: int = 2,
    limits: Optional[Mapping[str, Any]] = None,
    runner: Callable[..., subprocess.CompletedProcess] = subprocess.run,
) -> Dict[str, Any]:
    """Train the candidate once; returns `{"exit": code, "checkpoint": path or None, ...}`."""
    lim = dict(DEFAULT_LIMITS, **(limits or {}))
    iso = isolation.settings(lim.get("isolation"))
    if iso["backend"] == "process":
        require_limits()
    else:
        why = isolation.available(iso)
        if why:
            raise isolation.IsolationUnavailable(why)
    with open(source_path) as fh:
        source = fh.read()
    sha = cand_mod.sha256_file(source_path)
    os.makedirs(run_dir, exist_ok=True)
    config = noise_floor.write_config(
        overrides_for(source, sha), os.path.join(run_dir, "train_overrides.json")
    )
    env = child_env(os.environ)
    env.update(OMP_NUM_THREADS="1", CDA_RSI_SANDBOX="1")
    env[cand_mod.ENV_VAR] = os.path.abspath(source_path)
    env.setdefault("CDA_LOG_LEVEL", "WARNING")
    env.update(object_store_env(lim, env))
    netns = bool(lim["netns"]) and iso["backend"] == "process"  # the others have no network
    cmd = command(seed, os.path.join(run_dir, "train"), tier, trained, config, netns)
    kwargs: Dict[str, Any] = {"env": env, "cwd": run_dir, "preexec_fn": _limit_fn(lim)}
    timeout = float(lim["wall_s"])
    plan = None
    if iso["backend"] != "process":
        plan = isolation.wrap(
            cmd,
            cfg=iso,
            cwd=run_dir,
            env=env,
            rw=[run_dir],
            ro=[source_path],
            limits={k: lim[k] for k in ("cpu_s", "memory_gb", "file_mb", "wall_s")},
        )
        cmd = plan.argv
        kwargs = {"env": plan.env, "cwd": plan.cwd}
        timeout += 120.0  # the shim inside stops the run at wall_s; this is the backstop
    started = time.time()
    with open(os.path.join(run_dir, "train.log"), "w") as log:
        try:
            proc = runner(cmd, stdout=log, stderr=subprocess.STDOUT, timeout=timeout, **kwargs)
            code = proc.returncode
        except subprocess.TimeoutExpired:
            if plan is not None:
                plan.kill()
            code = -9
    return {
        "exit": code,
        "wall_s": time.time() - started,
        "checkpoint": noise_floor.final_checkpoint(os.path.join(run_dir, "train")),
    }


def evaluate(
    source_path: str,
    run_dir: str,
    seeds: Sequence[int],
    tier_name: str,
    workers: int = 1,
    limits: Optional[Mapping[str, Any]] = None,
    trained: int = 2,
    score_fn: Callable[..., List[Dict[str, Any]]] = common.score_checkpoint,
    train_fn: Callable[..., Dict[str, Any]] = train,
) -> Dict[str, Any]:
    """Train on each seed and score every run; fitness is the mean over seeds (None if any
    seed failed or was rejected by an invariant)."""
    tier = noise_floor.TIERS[tier_name]
    runs, per_seed = [], []
    for seed in seeds:
        rd = os.path.join(run_dir, f"{tier_name}_seed{seed}")
        res = train_fn(source_path, rd, seed, tier, trained, limits)
        if res["exit"] != 0 or not res["checkpoint"]:
            runs.append(dict(res, seed=seed, status="failed"))
            return {
                "fitness": None,
                "status": "failed",
                "runs": runs,
                "reason": f"seed {seed} exit {res['exit']}",
            }
        rows = score_fn(res["checkpoint"], f"{os.path.basename(run_dir)}:{seed}", workers)
        fit = common.fitness(rows)
        runs.append(dict(res, seed=seed, fitness=fit, rows=rows))
        if fit is None:
            return {
                "fitness": None,
                "status": "rejected",
                "runs": runs,
                "reason": "invariant or unscored",
            }
        per_seed.append(fit)
    return {
        "fitness": float(sum(per_seed) / len(per_seed)),
        "per_seed": per_seed,
        "status": "scored",
        "runs": runs,
    }
