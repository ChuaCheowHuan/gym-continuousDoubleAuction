#!/usr/bin/env python3
"""Build (or update) one venv with gym-CDA and every package under packages/, all editable.

    python3.12 tools/dev_env.py                  # .venv, CPU torch (as the lock file and CI)
    py -3.12 tools/dev_env.py --torch cu132      # the CUDA build used on the GPU PC
    python tools/dev_env.py --recreate           # start from an empty venv
    python tools/dev_env.py --check-only         # verify an existing venv, install nothing

It checks out the four fork submodules (LF, so they are byte-identical to the forks), creates
the venv with this interpreter (Python 3.12), installs torch, the lock file without its torch
line, then gym-CDA `[dev,plot]` and each package with its extras in one pip call, so pip resolves
them together. Then it checks that every package imports from this checkout, `pip check`, and
cda_rsi's evaluator freeze (which needs an LF checkout: `git config core.autocrlf false`).

pip runs with PIP_NO_CACHE_DIR (on Windows pip hung writing its HTTP cache, and only the env var
reaches the pip that installs build dependencies) and git with core.autocrlf=false (the lejepa
extra is a git checkout; cda_jepa checks its bytes). Needs only the standard library.
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
import venv
from pathlib import Path
from typing import Mapping, Optional

ROOT = Path(__file__).resolve().parent.parent

# Every package under packages/ and the extras the full dev venv installs for it
# (test_dev_env checks this matches the folder).
PACKAGE_EXTRAS = {
    "cda_jepa": "test,lejepa",
    "cda_cbp": "dev",
    "cda_disco_rl": "test",
    "cda_rsi": "dev,live,calibrate",
}

# torch build -> (default version, index). cpu takes the version requirements-lock.txt pins (the
# one place torch is pinned, as on CI); cu132 is the CUDA build verified on the GPU PC
# (2026-12-17). --torch-version overrides either.
TORCH = {
    "cpu": (None, "https://download.pytorch.org/whl/cpu"),
    "cu132": ("2.15.0", "https://download.pytorch.org/whl/cu132"),
}

IMPORT_CHECK = """
import importlib, os, sys
root = os.path.realpath(sys.argv[1])
bad = []
for m in ["gym_continuousDoubleAuction", "cda_jepa", "cda_cbp", "cda_discorl", "disco_rl",
          "lop.utils.AdamGnT", "cda_rsi"]:
    f = os.path.realpath(importlib.import_module(m).__file__)
    print(f"  {m:28s} {os.path.relpath(f, root) if f.startswith(root) else f}")
    if not f.startswith(root):
        bad.append(m)
import torch
print(f"  torch {torch.__version__}, CUDA available: {torch.cuda.is_available()}")
sys.exit(f"not from this checkout: {bad}" if bad else 0)
"""


def lock_without_torch(text: str) -> str:
    """requirements-lock.txt without its torch pin (the torch build is chosen separately)."""
    return "".join(
        line for line in text.splitlines(keepends=True) if not line.startswith("torch==")
    )


def lock_torch(lock: Path) -> str:
    """The version requirements-lock.txt pins torch to."""
    for line in lock.read_text().splitlines():
        if line.startswith("torch=="):
            return line.strip().split("==", 1)[1]
    sys.exit(f"no torch== line in {lock}")


def torch_install(
    py: Path, variant: str, version: Optional[str], lock: Path = ROOT / "requirements-lock.txt"
) -> list[str]:
    default, index = TORCH[variant]
    default = default or lock_torch(lock)
    return [str(py), "-m", "pip", "install", f"torch=={version or default}", "--index-url", index]


def main_install(py: Path, lock: Path) -> list[str]:
    argv = [str(py), "-m", "pip", "install", "-r", str(lock), "-e", ".[dev,plot]"]
    for name, extras in PACKAGE_EXTRAS.items():
        argv += ["-e", f"packages/{name}" + (f"[{extras}]" if extras else "")]
    return argv


def install_env(base: Mapping[str, str]) -> dict[str, str]:
    env = {k: v for k, v in base.items() if not k.startswith("GIT_")}
    env["PIP_NO_CACHE_DIR"] = "1"
    env["PIP_DISABLE_PIP_VERSION_CHECK"] = "1"
    env["GIT_CONFIG_COUNT"] = "1"
    env["GIT_CONFIG_KEY_0"] = "core.autocrlf"
    env["GIT_CONFIG_VALUE_0"] = "false"
    return env


def run(argv: list[str], cwd: Path = ROOT) -> None:
    print("\n$ " + " ".join(argv), flush=True)
    if subprocess.run(argv, cwd=cwd, env=install_env(os.environ)).returncode:
        sys.exit(f"failed: {' '.join(argv)}")


def venv_python(env_dir: Path) -> Path:
    return env_dir / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def check(py: Path) -> int:
    print("\n--- checking the venv", flush=True)
    failed = 0
    for title, argv, cwd in [
        ("imports", [str(py), "-c", IMPORT_CHECK, str(ROOT)], ROOT),
        ("pip check", [str(py), "-m", "pip", "check"], ROOT),
        (
            "cda_rsi's evaluator freeze",
            [str(py), "-m", "cda_rsi.evaluator.freeze"],
            ROOT / "packages" / "cda_rsi",
        ),
    ]:
        print(f"\n{title}:", flush=True)
        if subprocess.run(argv, cwd=cwd, env=install_env(os.environ)).returncode:
            failed += 1
            if title.startswith("cda_rsi"):
                print(
                    "  (a CRLF checkout changes the evaluator's bytes: run `git config "
                    "core.autocrlf false`, then check out again)"
                )
    print("\nall checks passed" if not failed else f"\n{failed} check(s) failed")
    return 1 if failed else 0


def main(argv: Optional[list[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--venv", default=str(ROOT / ".venv"), help="the venv to build (default .venv)")
    ap.add_argument(
        "--torch", choices=sorted(TORCH), default="cpu", help="torch build (default cpu)"
    )
    ap.add_argument("--torch-version", help="override the torch build's default version")
    ap.add_argument("--recreate", action="store_true", help="delete the venv first")
    ap.add_argument("--check-only", action="store_true", help="only verify the venv")
    args = ap.parse_args(argv)

    env_dir = Path(args.venv).resolve()
    py = venv_python(env_dir)
    if args.check_only:
        return check(py)
    if sys.version_info[:2] != (3, 12):
        sys.exit(
            f"run this with Python 3.12 (this is {sys.version.split()[0]}): gym-CDA "
            "supports only the minor version CI tests"
        )

    run(["git", "-c", "core.autocrlf=false", "submodule", "update", "--init"])
    if args.recreate and env_dir.exists():
        print(f"removing {env_dir}", flush=True)
        shutil.rmtree(env_dir)
    if not py.exists():
        print(f"creating {env_dir}", flush=True)
        venv.create(env_dir, with_pip=True)
    run([str(py), "-m", "pip", "install", "--upgrade", "pip"])
    run(torch_install(py, args.torch, args.torch_version))
    with tempfile.TemporaryDirectory() as tmp:
        lock = Path(tmp) / "requirements-lock-without-torch.txt"
        lock.write_text(lock_without_torch((ROOT / "requirements-lock.txt").read_text()))
        run(main_install(py, lock))
    return check(py)


if __name__ == "__main__":
    sys.exit(main())
