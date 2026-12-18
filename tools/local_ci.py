#!/usr/bin/env python3
"""Run the CI of what a push changes, locally, before it is pushed (.githooks/pre-push).

Areas and what triggers them (as the workflows' `paths` filters do; a change to gym-CDA's own
code, setup.py, pyproject.toml, MANIFEST.in or config/, runs every package too):
  gym-cda       every push                                         .github/workflows/tests.yml
  cda_jepa      packages/cda_jepa/, its workflow, .gitmodules      .github/workflows/cda_jepa.yml
  cda_cbp       packages/cda_cbp/ or cda_jepa/, workflow, .gitmodules  .github/workflows/cda_cbp.yml
  cda_disco_rl  packages/cda_disco_rl/, its workflow, .gitmodules  .github/workflows/cda_discorl.yml
  cda_rsi       packages/cda_rsi/, the three packages it installs, .gitmodules
                (no workflow: the checks of its CLAUDE.md rule 4)

What is tested is the commit being pushed (HEAD for a manual run), checked out with its
submodules in a clone under ~/.cache/gym-cda-local-ci/src (LOCAL_CI_HOME overrides), so
uncommitted edits are not part of it. Each area has its own environment there, rebuilt when its
install inputs change. Packages are tested against the gym-CDA of that commit; --ci-pins installs
the gym-CDA ref each workflow pins instead.

On Windows the checks run in WSL (LOCAL_CI_WSL_DISTRO, default Ubuntu), which is Linux like the
CI runners, so Windows-only failures (POSIX paths, Linux sandboxing) do not block a push.
--native runs them on this machine instead.

    python tools/local_ci.py              # what HEAD changes since origin/master
    python tools/local_ci.py --all        # every area
    python tools/local_ci.py --only cda_rsi cda_cbp
    python tools/local_ci.py --list       # show the areas, run nothing
    python tools/local_ci.py --reinstall  # rebuild the environments first

Bypass for one push: `git push --no-verify` or SKIP_LOCAL_CI=1.
"""

from __future__ import annotations

import argparse
import hashlib
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import venv
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Iterable, Optional, Sequence, Union

ROOT = Path(__file__).resolve().parent.parent
ZERO = "0" * 40
GYM_CDA_GIT = (
    "gym_continuousDoubleAuction @ "
    "git+https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction@{ref}"
)
# CPU torch at the version requirements-lock.txt pins (read from the commit under test).
TORCH = ["{torch}", "--index-url", "https://download.pytorch.org/whl/cpu"]
PIP = ["{py}", "-m", "pip", "install"]

Step = Union[Sequence[str], Callable[["Area", Path, Path], None]]


@dataclass
class Area:
    name: str
    workdir: str  # relative to the repository root
    triggers: tuple[str, ...]  # path prefixes ("x/") or exact paths
    install: list[list[str]]
    steps: list[tuple[str, Step]]
    submodules: tuple[str, ...] = ()
    ci_ref: Optional[str] = None  # the gym-CDA ref the workflow pins (--ci-pins)
    always: bool = False
    stamp_files: tuple[str, ...] = field(default=())


WHEEL_CHECK = """
import glob, sys, zipfile
wheel = glob.glob(sys.argv[1] + "/*.whl")[0]
shipped = sorted(
    n for n in zipfile.ZipFile(wheel).namelist() if n.endswith(".json") and "/config/" in n
)
print(wheel + ": " + str(len(shipped)) + " config file(s)")
for name in shipped:
    print("  ", name)
if len(shipped) < 5:
    sys.exit("the wheel is missing config/*.json - see docs/15 S3-18")
"""

CLEAN_ENV_CHECK = """
import gymnasium, gym_continuousDoubleAuction  # noqa: F401
from gym_continuousDoubleAuction.config_loader import config_dir
from gym_continuousDoubleAuction.envs.continuousDoubleAuction_env import (
    continuousDoubleAuctionEnv,
)
print("config_dir:", config_dir())
env = continuousDoubleAuctionEnv({})
env.reset()
for _ in range(8):
    env.step({a: env.action_spaces[a].sample() for a in env.agents})
print("stepped an installed env with", env.num_of_agents, "agents")
"""


def packaging(area: Area, py: Path, src: Path) -> None:
    """tests.yml's `packaging` job: build the wheel, install it into a clean venv, and build an
    env from a directory with no checkout in it."""
    with tempfile.TemporaryDirectory() as tmp:
        dist = Path(tmp) / "dist"
        sh([str(py), "-m", "build", "--wheel", "--outdir", str(dist)], cwd=src, py=py)
        sh([str(py), "-c", WHEEL_CHECK, str(dist)], cwd=src, py=py)
        clean = Path(tmp) / "clean"
        venv.create(clean, with_pip=True)
        cpy = env_python(clean)
        elsewhere = Path(tmp) / "elsewhere"
        elsewhere.mkdir()
        sh([str(cpy), "-m", "pip", "install", "--upgrade", "pip"], cwd=elsewhere)
        sh([str(cpy), "-m", "pip", "install", str(next(dist.glob("*.whl")))], cwd=elsewhere)
        sh([str(cpy), "-c", CLEAN_ENV_CHECK], cwd=elsewhere)


# gym-CDA's own code: every package is tested against the gym-CDA beside it, so a change here
# runs every package, as each package's workflow does.
GYM_CDA_PATHS = (
    "gym_continuousDoubleAuction/",
    "config/",
    "setup.py",
    "pyproject.toml",
    "MANIFEST.in",
)


def _pkg(name: str, *extra: str) -> tuple[str, ...]:
    return (f"packages/{name}/",) + extra + GYM_CDA_PATHS


AREAS: dict[str, Area] = {
    a.name: a
    for a in [
        Area(
            name="gym-cda",
            workdir=".",
            triggers=(),
            always=True,
            install=[
                PIP + ["--upgrade", "pip"],
                PIP + TORCH,
                PIP + ["-r", "requirements.txt"],
                PIP + ["-e", ".[dev]"],
                PIP + ["pip-audit", "build"],
            ],
            steps=[
                (
                    "Audit the lockfile",
                    [
                        "{py}",
                        "-m",
                        "pip_audit",
                        "-r",
                        "requirements-lock.txt",
                        "--no-deps",
                        "--disable-pip",
                    ],
                ),
                (
                    "Env + order book unit tests",
                    ["{py}", "-m", "pytest", "gym_continuousDoubleAuction/test", "-q"],
                ),
                ("Random-agent env smoke run", ["{py}", "gym_continuousDoubleAuction/CDA_rand.py"]),
                (
                    "RLlib integration",
                    ["{py}", "-m", "pytest", "gym_continuousDoubleAuction/test/integration", "-q"],
                ),
                ("Packaging: the wheel installs into a clean env", packaging),
            ],
            stamp_files=("setup.py", "pyproject.toml", "requirements.txt"),
        ),
        Area(
            name="cda_jepa",
            workdir="packages/cda_jepa",
            triggers=_pkg("cda_jepa", ".github/workflows/cda_jepa.yml", ".gitmodules"),
            submodules=(
                "packages/cda_jepa/third_party/ijepa",
                "packages/cda_jepa/third_party/lejepa",
            ),
            ci_ref=None,  # the workflow tests the gym-CDA of the commit only
            install=[
                PIP + ["--upgrade", "pip"],
                PIP + TORCH,
                PIP + ["{gym_cda}"],
                PIP + [".[test,lejepa]"],
            ],
            steps=[
                ("Lint", ["{py}", "-m", "ruff", "check", "."]),
                ("Format", ["{py}", "-m", "ruff", "format", "--check", "."]),
                ("Tests", ["{py}", "-m", "pytest", "-q"]),
            ],
            stamp_files=("packages/cda_jepa/pyproject.toml",),
        ),
        Area(
            name="cda_cbp",
            workdir="packages/cda_cbp",
            triggers=_pkg(
                "cda_cbp", "packages/cda_jepa/", ".github/workflows/cda_cbp.yml", ".gitmodules"
            ),
            submodules=("packages/cda_cbp/third_party/loss-of-plasticity",),
            ci_ref="1e35ea0a1c2c04a2842f42a5ee9353ea35570489",
            install=[
                PIP + ["--upgrade", "pip"],
                PIP + TORCH,
                PIP + ["{gym_cda}"],
                PIP + ["-e", ".[test,dev]"],
                PIP + ["../cda_jepa"],
            ],
            steps=[
                ("Format", ["{py}", "-m", "ruff", "format", "--check", "."]),
                ("Pyflakes", ["{py}", "-m", "pyflakes", "cda_cbp", "tests"]),
                ("Types", ["{py}", "-m", "mypy", "cda_cbp/cbp.py"]),
                ("Tests", ["{py}", "-m", "pytest", "-q"]),
            ],
            stamp_files=("packages/cda_cbp/pyproject.toml", "packages/cda_jepa/pyproject.toml"),
        ),
        Area(
            name="cda_disco_rl",
            workdir="packages/cda_disco_rl",
            triggers=_pkg("cda_disco_rl", ".github/workflows/cda_discorl.yml", ".gitmodules"),
            submodules=("packages/cda_disco_rl/third_party/disco_rl",),
            ci_ref="v2.3.0",
            install=[
                PIP + ["--upgrade", "pip"],
                PIP + ["ruff==0.17.4", "pyflakes==4.1.0"],
                PIP + TORCH,
                PIP + ["{gym_cda}"],
                PIP + [".[test]"],
            ],
            steps=[
                ("Format", ["{py}", "-m", "ruff", "format", "--check", "."]),
                ("Pyflakes", ["{py}", "-m", "pyflakes", "cda_discorl", "tests"]),
                ("Tests", ["{py}", "-m", "pytest", "-q"]),
            ],
            stamp_files=("packages/cda_disco_rl/pyproject.toml",),
        ),
        Area(
            name="cda_rsi",
            workdir="packages/cda_rsi",
            # it offers jepa, ppo_cbp and ppo_discorl, so its tests install all three packages
            triggers=_pkg(
                "cda_rsi",
                "packages/cda_jepa/",
                "packages/cda_cbp/",
                "packages/cda_disco_rl/",
                ".gitmodules",
            ),
            submodules=(
                "packages/cda_cbp/third_party/loss-of-plasticity",
                "packages/cda_disco_rl/third_party/disco_rl",
            ),
            install=[
                PIP + ["--upgrade", "pip"],
                PIP + TORCH,
                PIP + ["{gym_cda}"],
                PIP + ["-e", ".[dev]"],
                PIP + ["../cda_jepa", "../cda_cbp", "../cda_disco_rl"],
            ],
            steps=[
                ("Tests", ["{py}", "-m", "pytest", "-q"]),
                ("Format", ["{py}", "-m", "ruff", "format", "--check", "."]),
                ("Pyflakes", ["{py}", "-m", "pyflakes", "cda_rsi", "tests"]),
            ],
            stamp_files=(
                "packages/cda_rsi/pyproject.toml",
                "packages/cda_jepa/pyproject.toml",
                "packages/cda_cbp/pyproject.toml",
                "packages/cda_disco_rl/pyproject.toml",
            ),
        ),
    ]
}


# ---------------------------------------------------------------- which areas, which commits


def areas_for(paths: Iterable[str]) -> list[str]:
    """The areas a set of changed paths (repository-relative, `/`-separated) runs, in order."""
    paths = [p.replace("\\", "/") for p in paths]
    out = []
    for area in AREAS.values():
        hit = area.always or any(
            p == t or (t.endswith("/") and p.startswith(t)) for p in paths for t in area.triggers
        )
        if hit:
            out.append(area.name)
    return out


def parse_hook_input(text: str) -> list[tuple[str, Optional[str]]]:
    """pre-push's stdin -> (pushed commit, the remote's commit or None for a new ref)."""
    pairs = []
    for line in text.splitlines():
        parts = line.split()
        if len(parts) != 4 or parts[1] == ZERO:
            continue  # malformed, or a deletion: nothing to test
        pairs.append((parts[1], None if parts[3] == ZERO else parts[3]))
    return pairs


def wsl_command(
    distro: str, wsl_root: str, areas: Sequence[str], extra: Sequence[str]
) -> list[str]:
    head = ["wsl.exe", "-d", distro, "--cd", wsl_root, "--", "python3.12", "tools/local_ci.py"]
    return head + ["--native", "--only", *areas, *extra]


def git(*args: str, cwd: Path = ROOT) -> str:
    argv = ["git", "-c", "safe.directory=*", *args]
    r = subprocess.run(argv, cwd=cwd, env=clean_env(), capture_output=True, text=True)
    if r.returncode:
        raise RuntimeError(f"git {' '.join(args)}: {r.stderr.strip()}")
    return r.stdout


def _base_for(commit: str) -> Optional[str]:
    try:
        return git("merge-base", commit, "origin/master").strip()
    except RuntimeError:
        return None  # no origin/master here: run everything


def changed_paths(commit: str, remote: Optional[str]) -> Optional[set[str]]:
    """Paths `commit` changes since the remote's commit (or origin/master); None if unknown."""
    base = remote or _base_for(commit)
    if base is None:
        return None
    try:
        return set(git("diff", "--name-only", base, commit).split())
    except RuntimeError:
        return None


# ---------------------------------------------------------------- running


class StepFailed(Exception):
    pass


def clean_env(py: Optional[Path] = None) -> dict[str, str]:
    # A hook runs with GIT_DIR / GIT_INDEX_FILE set, which confuses nested git calls and
    # pip's git installs.
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env["PYTHONUTF8"] = "1"
    env["PIP_DISABLE_PIP_VERSION_CHECK"] = "1"
    if os.name == "nt":
        env["PIP_NO_CACHE_DIR"] = "1"  # pip hangs writing its HTTP cache on Windows here
    if py is not None:  # as an activated venv, and as setup-python on CI: `python` is this env
        env["VIRTUAL_ENV"] = str(py.parent.parent)
        env["PATH"] = str(py.parent) + os.pathsep + env.get("PATH", "")
    return env


def sh(argv: Sequence[str], cwd: Path, py: Optional[Path] = None) -> None:
    print("\n$ " + " ".join(argv), flush=True)
    if subprocess.run(list(argv), cwd=cwd, env=clean_env(py)).returncode:
        raise StepFailed(" ".join(argv))


def home() -> Path:
    return Path(os.environ.get("LOCAL_CI_HOME", Path.home() / ".cache" / "gym-cda-local-ci"))


def env_python(env_dir: Path) -> Path:
    return env_dir / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def torch_requirement(src: Path) -> str:
    """The `torch==X` line of the lock file in `src`: the one place torch is pinned."""
    for line in (src / "requirements-lock.txt").read_text().splitlines():
        if line.startswith("torch=="):
            return line.strip()
    raise StepFailed(f"no torch== line in {src / 'requirements-lock.txt'}")


def expand(argv: Sequence[str], py: Path, gym_cda: list[str]) -> list[str]:
    out: list[str] = []
    for a in argv:
        if a == "{py}":
            out.append(str(py))
        elif a == "{gym_cda}":
            out.extend(gym_cda)
        else:
            out.append(a)
    return out


def fetch_source(root: Path, windows: Optional[bool] = None) -> str:
    """Where the test clone fetches from: `root`, or for a git worktree its own git dir.

    A worktree's `.git` is a file whose `gitdir:` line names that dir. Made on Windows it is a
    Windows path, which git in WSL takes for a relative one and cannot follow (#437), so the
    dir is fetched directly, through WSL's `/mnt/<drive>` mount. It is a repository git can
    fetch from (its `commondir` is relative), with the worktree's own `HEAD`.
    """
    windows = os.name == "nt" if windows is None else windows
    dot_git = root / ".git"
    if not dot_git.is_file():
        return str(root)
    line = dot_git.read_text(encoding="utf-8").strip()
    if not line.startswith("gitdir:"):
        return str(root)
    gitdir = line[len("gitdir:") :].strip()
    drive = re.match(r"^([A-Za-z]):[\\/](.*)$", gitdir)
    if drive and not windows:
        return f"/mnt/{drive.group(1).lower()}/" + drive.group(2).replace("\\", "/")
    if drive or gitdir.startswith("/"):
        return gitdir
    return str(root / gitdir)


def prepare_source(commit: str, areas: Sequence[str]) -> Path:
    """Check `commit` out, with the submodules the areas need, in the clone under home()."""
    src = home() / "src"
    if not (src / ".git").exists():
        src.parent.mkdir(parents=True, exist_ok=True)
        print(f"cloning the repository into {src} ...", flush=True)
        git("clone", "--no-checkout", "--no-tags", fetch_source(ROOT), str(src), cwd=src.parent)
    git(
        "fetch",
        "--no-tags",
        "--force",
        "--prune",  # a branch deleted here goes from the clone too
        "--quiet",
        fetch_source(ROOT),
        "+refs/heads/*:refs/local/heads/*",
        "+HEAD:refs/local/HEAD",
        cwd=src,
    )
    git("checkout", "--force", "--quiet", "--detach", commit, cwd=src)
    git("clean", "-fdq", cwd=src)  # untracked files left by a run; ignored ones stay
    subs = [p for a in areas for p in AREAS[a].submodules]
    if subs:
        git("submodule", "update", "--init", "--force", "--quiet", *subs, cwd=src)
    print(f"testing {commit[:12]} in {src}", flush=True)
    return src


def ensure_env(
    area: Area, src: Path, gym_cda: list[str], reinstall: bool, skip_install: bool
) -> Path:
    env_dir = home() / area.name
    py = env_python(env_dir)
    if reinstall and env_dir.exists():
        shutil.rmtree(env_dir)
    if not py.exists():
        print(f"creating {env_dir} ...", flush=True)
        venv.create(env_dir, with_pip=True)
    if skip_install:
        return py
    torch = torch_requirement(src)
    key = hashlib.sha256(repr((area.install, gym_cda, torch, sys.version_info[:2])).encode())
    for f in area.stamp_files:
        p = src / f
        key.update(p.read_bytes() if p.exists() else b"")
    stamp = env_dir / ".ci-stamp"
    if stamp.exists() and stamp.read_text() == key.hexdigest():
        return py
    print(f"installing {area.name}'s dependencies (the first run is slow: torch) ...", flush=True)
    for argv in area.install:
        argv = [torch if a == "{torch}" else a for a in argv]
        sh(expand(argv, py, gym_cda), cwd=src / area.workdir, py=py)
    stamp.write_text(key.hexdigest())
    return py


def run_area(area: Area, src: Path, ci_pins: bool, reinstall: bool, skip_install: bool) -> None:
    ref = area.ci_ref if ci_pins else None
    gym_cda = [GYM_CDA_GIT.format(ref=ref)] if ref else ["-e", str(src)]
    py = ensure_env(area, src, gym_cda, reinstall, skip_install)
    for title, step in area.steps:
        print(f"\n--- {area.name}: {title}", flush=True)
        if callable(step):
            step(area, py, src)
        else:
            sh(expand(step, py, gym_cda), cwd=src / area.workdir, py=py)


def warn_if_dirty() -> None:
    try:
        out = git("status", "--porcelain", "--untracked-files=no").strip()
    except RuntimeError:
        return
    if out:
        print("NOTE: uncommitted changes are not tested; the run tests commits.\n", flush=True)


def to_wsl_path(distro: str, path: Path) -> str:
    r = subprocess.run(
        ["wsl.exe", "-d", distro, "--", "wslpath", "-a", path.as_posix()],
        capture_output=True,
        text=True,
    )
    if r.returncode or not r.stdout.strip():
        raise StepFailed(f"wslpath failed for {path} in WSL distro {distro!r}: {r.stderr.strip()}")
    return r.stdout.strip()


def plan(args: argparse.Namespace) -> list[tuple[str, list[str]]]:
    """(commit, areas) to test."""
    if args.hook:
        out = []
        for local, remote in parse_hook_input(sys.stdin.read()):
            paths = changed_paths(local, remote)
            if local not in [c for c, _ in out]:
                out.append((local, list(AREAS) if paths is None else areas_for(paths)))
        return out  # empty: the push only deletes refs
    commit = args.commit or git("rev-parse", "HEAD").strip()
    if args.only:
        return [(commit, [a for a in AREAS if a in args.only])]
    if args.all:
        return [(commit, list(AREAS))]
    paths = changed_paths(commit, None)
    return [(commit, list(AREAS) if paths is None else areas_for(paths))]


def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--hook", action="store_true", help="read pre-push's refs from stdin")
    ap.add_argument("--all", action="store_true", help="run every area")
    ap.add_argument("--only", nargs="+", choices=list(AREAS), help="run these areas")
    ap.add_argument("--commit", help="test this commit (default HEAD)")
    ap.add_argument("--list", action="store_true", help="print the areas that would run, and stop")
    ap.add_argument(
        "--ci-pins", action="store_true", help="test packages against CI's gym-CDA refs"
    )
    ap.add_argument("--native", action="store_true", help="on Windows, run here instead of in WSL")
    ap.add_argument("--reinstall", action="store_true")
    ap.add_argument("--skip-install", action="store_true")
    args = ap.parse_args(argv)

    jobs = plan(args)
    for commit, areas in jobs:
        print(f"=== local CI for {commit[:12]}: {', '.join(areas)} ===", flush=True)
    if args.list or not jobs:
        return 0
    warn_if_dirty()

    started = time.time()
    failed: list[str] = []
    try:
        for commit, areas in jobs:
            if os.name == "nt" and not args.native:
                distro = os.environ.get("LOCAL_CI_WSL_DISTRO", "Ubuntu")
                if shutil.which("wsl.exe") is None:
                    raise StepFailed("no wsl.exe: install WSL, or run with --native")
                extra = ["--commit", commit]
                extra += ["--ci-pins"] if args.ci_pins else []
                extra += ["--reinstall"] if args.reinstall else []
                extra += ["--skip-install"] if args.skip_install else []
                argv_wsl = wsl_command(distro, to_wsl_path(distro, ROOT), areas, extra)
                print("$ " + " ".join(argv_wsl), flush=True)
                if subprocess.run(argv_wsl).returncode:
                    failed.append(f"{commit[:12]} (in WSL; its log is above)")
                continue
            src = prepare_source(commit, areas)
            for name in areas:
                t0 = time.time()
                try:
                    run_area(AREAS[name], src, args.ci_pins, args.reinstall, args.skip_install)
                    print(f"\n=== {name} passed in {time.time() - t0:.0f}s", flush=True)
                except StepFailed as exc:
                    failed.append(f"{name}: {exc}")
                    print(f"\n=== {name} FAILED: {exc}", flush=True)
    except (StepFailed, RuntimeError) as exc:
        failed.append(str(exc))
    if failed:
        print("\nlocal CI FAILED:\n  " + "\n  ".join(failed))
        print("Push aborted. (Bypass: git push --no-verify)")
        return 1
    print(f"\nlocal CI passed in {time.time() - started:.0f}s")
    return 0


if __name__ == "__main__":
    sys.exit(main())
