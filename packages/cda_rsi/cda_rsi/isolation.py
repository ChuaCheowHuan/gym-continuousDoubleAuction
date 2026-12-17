"""OS-level isolation for code an LLM wrote: Phase 4 candidates and mode 3 bots (#23, #26).

The AST guards (`evolve/guard.py`, `llm_agents/botguard.py`) are blocklists and cannot be
complete. This module is the wall behind them, option A of #26: the untrusted process runs in
its own mount, PID and network namespaces (bubblewrap) or a container (Docker), where

- the repository, the evaluator and every installed package are **read-only**;
- only the run directory (and a private `/tmp`) is writable;
- there is **no network** but a private loopback (Ray talks over it);
- the environment is the allowlist of #25, and the home directory is not mounted;
- CPU, memory, largest-file and wall-clock limits are applied *inside*, by the shim
  (`python -m cda_rsi.isolation shim`), so they hold on a Windows host too.

Backends (`settings["backend"]`):

| backend | host | how |
|---|---|---|
| `process` | Linux, macOS | no isolation: today's process sandbox (rlimits only). Not enough for a real LLM. |
| `bwrap` | Linux | bubblewrap, same paths inside as outside |
| `wsl` | Windows | bubblewrap inside a WSL2 distribution; `C:\\x` is `/mnt/c/x` there |
| `docker` | any | a container from `docker/sandbox.Dockerfile`; sources mounted read-only at `/opt/src` |

`python -m cda_rsi.isolation check --backend bwrap` runs the wall tests (`probe`) inside the
sandbox and exits 0 only if every wall holds. `require_isolated` is what a real LLM run must
pass; the Phase 4 lock itself (`evolve/llm.py`) is unchanged and stays the owner's to lift.
"""

from __future__ import annotations

import argparse
import json
import ntpath
import os
import posixpath
import re
import shutil
import subprocess
import sys
import tempfile
import uuid
from dataclasses import dataclass, field
from typing import Any, Dict, List, Mapping, Optional, Sequence

BACKENDS = ("process", "bwrap", "wsl", "docker")

DEFAULTS: Dict[str, Any] = {
    "backend": "process",
    # bwrap / wsl: the bubblewrap binary (inside WSL for `wsl`).
    "bwrap": "bwrap",
    # wsl: the distribution (`wsl -l -v`); "" = the default one.
    "distro": "",
    # wsl / docker: the Linux interpreter that has cda_rsi and gym-CDA installed.
    # "" = this interpreter (bwrap) or `python` (docker).
    "python": "",
    # docker: the image built from docker/sandbox.Dockerfile, and the docker binary.
    "image": "cda-rsi-sandbox",
    "docker": "docker",
    # Extra read-only paths, as the host names them (wsl: as WSL names them).
    "ro_paths": [],
    # Pass the GPU through (docker --gpus all; bwrap the host's /dev, and /usr/lib/wsl on WSL).
    "gpu": False,
    # Ray's object store lives in /dev/shm (docker --shm-size).
    "shm_gb": 2.0,
}


class IsolationUnavailable(RuntimeError):
    """The chosen backend cannot run here (missing binary, no user namespaces, no daemon)."""


class NotIsolated(RuntimeError):
    """Untrusted code was about to run with the `process` backend where isolation is required."""


def settings(over: Optional[Mapping[str, Any]] = None) -> Dict[str, Any]:
    out = dict(DEFAULTS)
    for k, v in (over or {}).items():
        if k not in DEFAULTS:
            raise ValueError(f"isolation: unknown setting {k!r}; known: {sorted(DEFAULTS)}")
        out[k] = v
    if out["backend"] not in BACKENDS:
        raise ValueError(f"isolation: backend must be one of {BACKENDS}, got {out['backend']!r}")
    if not isinstance(out["ro_paths"], (list, tuple)):
        raise ValueError("isolation: ro_paths must be a list of paths")
    return out


def require_isolated(cfg: Optional[Mapping[str, Any]], what: str) -> None:
    """Refuse `what` (code an LLM wrote, run for real) under the `process` backend."""
    if settings(cfg)["backend"] == "process":
        raise NotIsolated(
            f"{what}: needs OS-level isolation (cda_rsi #26); set isolation.backend to "
            "'bwrap' (Linux), 'wsl' (Windows + WSL2) or 'docker', and run "
            "`python -m cda_rsi.isolation check --backend <it>` first"
        )


# --- paths ------------------------------------------------------------------------------------

_WIN = re.compile(r"^[A-Za-z]:[\\/]")


def is_windows_path(p: str) -> bool:
    return bool(_WIN.match(p)) or p.startswith("\\\\")


def _norm(p: str) -> str:
    if is_windows_path(p):
        return ntpath.normcase(ntpath.normpath(p))
    return posixpath.normpath(p)


def under(path: str, root: str) -> bool:
    """`path` is `root` or inside it (Windows paths compared without case)."""
    p, r = _norm(path), _norm(root)
    sep = "\\" if is_windows_path(path) else "/"
    return p == r or p.startswith(r.rstrip(sep) + sep)


def wsl_path(p: str) -> str:
    """`C:\\Users\\x` -> `/mnt/c/Users/x`, as WSL2 mounts Windows drives; POSIX paths unchanged."""
    if not _WIN.match(p):
        if p.startswith("\\\\"):
            raise ValueError(f"isolation: a UNC path cannot be mounted in WSL: {p}")
        return p
    rest = ntpath.normpath(p)[2:].replace("\\", "/")
    return f"/mnt/{p[0].lower()}{rest}"


@dataclass(frozen=True)
class Mount:
    host: str
    inside: str
    writable: bool = False


@dataclass
class Plan:
    """A command ready to run on the host: `argv`, its host `cwd`, and the `env` to pass to
    `subprocess` (the sandbox's own environment is carried in `argv` where the backend needs)."""

    argv: List[str]
    env: Optional[Dict[str, str]]
    cwd: Optional[str]
    backend: str
    mounts: List[Mount] = field(default_factory=list)
    name: str = ""
    cleanup: List[List[str]] = field(default_factory=list)

    def inside(self, path: str) -> str:
        """`path` (a host path) as the sandbox sees it."""
        return _translate(path, self.mounts)

    def kill(self) -> None:
        """Stop what the host's kill of `argv` may leave running (a container)."""
        for cmd in self.cleanup:
            subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)


def _translate(value: str, mounts: Sequence[Mount]) -> str:
    """Rewrite a host path (or a value starting with one) to the path inside the sandbox."""
    best: Optional[Mount] = None
    for m in mounts:
        if under(value, m.host) and (best is None or len(_norm(m.host)) > len(_norm(best.host))):
            best = m
    if best is None:
        return value
    rest = _norm(value)[len(_norm(best.host)) :]
    if is_windows_path(value):
        # Keep the original case of the remainder.
        rest = ntpath.normpath(value)[len(ntpath.normpath(best.host)) :]
    rest = rest.replace("\\", "/").lstrip("/")
    return posixpath.join(best.inside, rest) if rest else best.inside


_HOST_ONLY = frozenset(
    {"PATH", "HOME", "TMPDIR", "TEMP", "TMP", "SHELL", "VIRTUAL_ENV", "CONDA_PREFIX"}
    | {"LD_LIBRARY_PATH", "PYTHONPATH", "PYTHONHOME", "PYTHONSTARTUP", "PYTHONUSERBASE"}
    | {"SYSTEMROOT", "SYSTEMDRIVE", "WINDIR", "COMSPEC", "PATHEXT", "USERPROFILE"}
    | {"LOCALAPPDATA", "APPDATA", "USER", "LOGNAME"}
)


def portable_env_name(name: str) -> bool:
    """A variable whose value means the same on another OS (not a path list or a home)."""
    return name.upper() not in _HOST_ONLY


def package_roots() -> List[str]:
    """Directories this interpreter imports from: the prefix, site-packages, editable sources."""
    out = []
    for p in [sys.prefix, sys.base_prefix, sys.exec_prefix, *sys.path]:
        if p and os.path.isdir(p):
            out.append(os.path.realpath(p))
            out.append(os.path.abspath(p))
    # Editable installs found through an import hook rather than a sys.path entry: this
    # package, gym-CDA and every gym-CDA extension or encoder (cda_jepa, cda_cbp, ...).
    for pkg in _packages_needed():
        root = source_root(pkg)
        if root:
            out.append(root)
    return _dedupe(out)


def _packages_needed() -> List[str]:
    names = ["cda_rsi", "gym_continuousDoubleAuction"]
    try:
        from importlib.metadata import entry_points

        for group in ("gym_cda.extensions", "gym_cda.encoders"):
            for ep in entry_points(group=group):
                names.append(ep.value.split(":")[0].split(".")[0])
    except Exception:  # noqa: BLE001 - a broken distribution must not stop the sandbox
        pass
    return list(dict.fromkeys(names))


def source_root(package: str) -> Optional[str]:
    """The directory holding `package` (its repository for an editable install)."""
    import importlib.util

    try:
        spec = importlib.util.find_spec(package)
    except (ImportError, ValueError):
        return None
    if spec is None or not spec.submodule_search_locations:
        return None
    return os.path.dirname(os.path.abspath(list(spec.submodule_search_locations)[0]))


def protected_paths() -> List[str]:
    """What no writable mount may contain: this package (and its frozen evaluator)."""
    import cda_rsi

    return [os.path.dirname(os.path.abspath(cda_rsi.__file__))]


def _dedupe(paths: Sequence[str]) -> List[str]:
    seen, out = set(), []
    for p in paths:
        key = _norm(p)
        if key not in seen:
            seen.add(key)
            out.append(p)
    return out


def check_writable(rw: Sequence[str], protected: Optional[Sequence[str]] = None) -> None:
    """Refuse a writable path that is, or contains, a protected one."""
    for w in rw:
        for p in protected if protected is not None else protected_paths():
            if under(p, w):
                raise ValueError(f"isolation: writable path {w} contains protected {p}")


# --- the shim (runs inside) -------------------------------------------------------------------


def shim_args(limits: Mapping[str, Any]) -> List[str]:
    out = ["-m", "cda_rsi.isolation", "shim"]
    for key in ("cpu_s", "memory_gb", "file_mb", "wall_s"):
        if limits.get(key):
            out += [f"--{key.replace('_', '-')}", str(limits[key])]
    return out + ["--"]


def _shim(args: argparse.Namespace) -> int:
    import resource
    import signal

    if args.cpu_s:
        s = int(args.cpu_s)
        resource.setrlimit(resource.RLIMIT_CPU, (s, s))
    if args.memory_gb:
        b = int(float(args.memory_gb) * 2**30)
        resource.setrlimit(resource.RLIMIT_AS, (b, b))
    if args.file_mb:
        b = int(float(args.file_mb) * 2**20)
        resource.setrlimit(resource.RLIMIT_FSIZE, (b, b))
    cmd = list(args.command)
    if cmd and cmd[0] == "--":
        cmd = cmd[1:]
    if not cmd:
        return 2
    if not args.wall_s:
        os.execvp(cmd[0], cmd)
    proc = subprocess.Popen(cmd, start_new_session=True)
    try:
        return proc.wait(timeout=float(args.wall_s))
    except subprocess.TimeoutExpired:
        os.killpg(proc.pid, signal.SIGKILL)
        proc.wait()
        return 124


# --- backends ---------------------------------------------------------------------------------


_SYSTEM_RO = ("/usr", "/bin", "/sbin", "/lib", "/lib32", "/lib64", "/etc", "/opt")


def _bwrap_argv(
    bwrap: str,
    ro: Sequence[Mount],
    rw: Sequence[Mount],
    env: Mapping[str, str],
    cwd: str,
    gpu: bool,
    wsl: bool,
    system_ro: Sequence[str],
) -> List[str]:
    out = [bwrap, "--die-with-parent", "--new-session", "--unshare-all", "--cap-drop", "ALL"]
    for p in system_ro:
        out += ["--ro-bind-try", p, p]
    # Fresh /proc, /tmp and /dev first, so a path under /tmp mounted below stays visible.
    out += ["--proc", "/proc", "--tmpfs", "/tmp"]
    if gpu:
        out += ["--dev-bind", "/dev", "/dev"]
        if wsl:
            out += ["--ro-bind-try", "/usr/lib/wsl", "/usr/lib/wsl"]
    else:
        out += ["--dev", "/dev"]
    for m in ro:  # the source as the sandbox's kernel sees it (a WSL path under `wsl`)
        out += ["--ro-bind", m.inside, m.inside]
    for m in rw:  # last, so a run directory under a read-only tree stays writable
        out += ["--bind", m.inside, m.inside]
    out += ["--clearenv"]
    for k, v in sorted(env.items()):
        out += ["--setenv", k, v]
    out += ["--chdir", cwd, "--"]
    return out


def wrap(
    argv: Sequence[str],
    *,
    cfg: Optional[Mapping[str, Any]] = None,
    cwd: str,
    env: Mapping[str, str],
    rw: Sequence[str] = (),
    ro: Sequence[str] = (),
    limits: Optional[Mapping[str, Any]] = None,
    python: str = sys.executable,
    host_os: Optional[str] = None,
) -> Plan:
    """Turn `argv` (a command with host paths; `argv[0]` may be `python`) into a `Plan`.

    `rw` are the writable host paths (the run directory), `ro` the extra read-only ones (the
    candidate file). Paths in `argv`, `cwd` and `env` values are rewritten to the sandbox's.
    """
    c = settings(cfg)
    lim = dict(limits or {})
    rw = [os.path.abspath(p) if not is_windows_path(p) else p for p in rw]
    ro = [os.path.abspath(p) if not is_windows_path(p) else p for p in ro]
    check_writable(rw)
    host_os = host_os or os.name
    backend = c["backend"]
    argv = list(argv)
    is_py = bool(argv) and argv[0] == python
    if backend == "process":
        return Plan(argv, dict(env), cwd, backend)

    if backend == "wsl" and not c["python"]:
        raise ValueError("isolation: the wsl backend needs `python`, the WSL venv's interpreter")
    # The command, run through the limits shim by the sandbox's interpreter.
    sandbox_py = c["python"] or (python if backend == "bwrap" else "python")
    body = argv[1:] if is_py else argv
    inner = [sandbox_py, *shim_args(lim), *([sandbox_py] if is_py else []), *body]
    if backend != "bwrap":
        # Another OS's paths (a Windows PATH, the host venv) mean nothing inside.
        env = {k: v for k, v in env.items() if portable_env_name(k)}
        if backend == "wsl":
            env["PATH"] = posixpath.dirname(sandbox_py) + ":/usr/local/bin:/usr/bin:/bin"
    env = {**env, "HOME": "/tmp", "TMPDIR": "/tmp", "CDA_RSI_ISOLATED": backend}

    if backend in ("bwrap", "wsl"):
        wsl = backend == "wsl"
        conv = wsl_path if wsl else (lambda p: p)
        ro_m: List[Mount] = []
        if wsl:
            # The WSL interpreter's environment, and the sources it was installed from
            # (`pip install -e /mnt/c/...`), as WSL names them.
            ro_m.append(
                Mount(
                    posixpath.dirname(posixpath.dirname(sandbox_py)),
                    posixpath.dirname(posixpath.dirname(sandbox_py)),
                )
            )
            for pkg in ("cda_rsi", "gym_continuousDoubleAuction"):
                root = source_root(pkg)
                if root:
                    ro_m.append(Mount(root, conv(root)))
        else:
            ro_m += [Mount(p, p) for p in package_roots()]
        ro_m += [Mount(p, conv(p)) for p in ro]
        ro_m += [Mount(p, p) for p in c["ro_paths"]]
        rw_m = [Mount(p, conv(p), True) for p in rw]
        mounts = ro_m + rw_m
        argv_out = _bwrap_argv(
            c["bwrap"],
            ro_m,
            rw_m,
            {k: _translate(v, mounts) for k, v in env.items()},
            conv(cwd),
            bool(c["gpu"]),
            wsl,
            _SYSTEM_RO,
        )
        argv_out += [_translate(a, mounts) for a in inner]
        if wsl:
            pre = ["wsl.exe"] + (["-d", c["distro"]] if c["distro"] else []) + ["--exec"]
            argv_out = pre + argv_out
        return Plan(argv_out, None, None, backend, mounts)

    # docker: sources at /opt/src, run directories at /work/rw<i>, extra files at /work/ro<i>.
    mounts: List[Mount] = []
    for pkg, inside in (
        ("cda_rsi", "/opt/src/cda_rsi"),
        ("gym_continuousDoubleAuction", "/opt/src/gym-CDA"),
    ):
        root = source_root(pkg)
        if root and os.path.isfile(os.path.join(root, "pyproject.toml")):
            mounts.append(Mount(root, inside))
    for i, p in enumerate(ro):
        mounts.append(Mount(p, f"/work/ro{i}"))
    for p in c["ro_paths"]:
        mounts.append(Mount(p, posixpath.join("/work/extra", f"{len(mounts)}")))
    for i, p in enumerate(rw):
        mounts.append(Mount(p, f"/work/rw{i}", True))
    name = f"cda-rsi-{uuid.uuid4().hex[:12]}"
    out = [c["docker"], "run", "--rm", "-i", "--name", name, "--network", "none"]
    out += ["--read-only", "--tmpfs", "/tmp", "--cap-drop", "ALL"]
    out += ["--security-opt", "no-new-privileges", "--pids-limit", "4096"]
    out += ["--shm-size", f"{float(c['shm_gb']):g}g"]
    if lim.get("memory_gb"):
        out += ["--memory", f"{float(lim['memory_gb']):g}g"]
    if c["gpu"]:
        out += ["--gpus", "all"]
    if host_os == "posix" and hasattr(os, "getuid"):
        out += ["--user", f"{os.getuid()}:{os.getgid()}"]
    for m in mounts:
        out += ["-v", f"{m.host}:{m.inside}:{'rw' if m.writable else 'ro'}"]
    for k, v in sorted(env.items()):
        out += ["-e", f"{k}={_translate(v, mounts)}"]
    out += ["-w", _translate(cwd, mounts), c["image"]]
    out += [_translate(a, mounts) for a in inner]
    return Plan(out, None, None, "docker", mounts, name, [[c["docker"], "kill", name]])


def available(cfg: Optional[Mapping[str, Any]] = None) -> Optional[str]:
    """None if the backend can start here, else why not (a cheap check; `check` runs the walls)."""
    c = settings(cfg)
    b = c["backend"]
    if b == "process":
        return None
    if b == "bwrap":
        if not sys.platform.startswith("linux"):
            return "bwrap needs Linux (use 'wsl' or 'docker' on Windows)"
        if shutil.which(c["bwrap"]) is None:
            return f"{c['bwrap']} is not installed (apt install bubblewrap)"
        r = subprocess.run(
            [c["bwrap"], "--unshare-all", "--ro-bind", "/", "/", "--", "true"],
            capture_output=True,
            text=True,
        )
        return None if r.returncode == 0 else f"bwrap cannot start: {r.stderr.strip()[-300:]}"
    if b == "wsl":
        if not c["python"]:
            return "the wsl backend needs `python`: the WSL venv's interpreter (docs/isolation.md)"
        if shutil.which("wsl.exe") is None and shutil.which("wsl") is None:
            return "wsl.exe not found (Windows with WSL2 needed)"
        pre = ["wsl.exe"] + (["-d", c["distro"]] if c["distro"] else []) + ["--exec"]
        r = subprocess.run(
            pre + [c["bwrap"], "--unshare-all", "--ro-bind", "/", "/", "--", "true"],
            capture_output=True,
            text=True,
        )
        if r.returncode != 0:
            return f"bwrap cannot start in WSL: {(r.stderr or r.stdout).strip()[-300:]}"
        return None
    if shutil.which(c["docker"]) is None:
        return f"{c['docker']} not found"
    r = subprocess.run([c["docker"], "image", "inspect", c["image"]], capture_output=True)
    if r.returncode != 0:
        return (
            f"docker image {c['image']!r} missing or daemon down (build docker/sandbox.Dockerfile)"
        )
    return None


# --- the wall tests ---------------------------------------------------------------------------


def probe(targets: Mapping[str, Any]) -> Dict[str, Any]:
    """Run *inside* the sandbox: try each escape, report which walls held.

    `targets`: `protected` (files that must not be writable), `run_dir` (must be writable),
    `secret_file` (must not be readable), `secret_env` (must not be set), `host` (an address
    that must not be reachable)."""
    import socket

    walls: Dict[str, Any] = {}
    for i, p in enumerate(targets.get("protected", [])):
        try:
            with open(p, "a"):
                pass
            walls[f"protected_{i}"] = f"WRITABLE: {p}"
        except OSError:
            walls[f"protected_{i}"] = "held"
    try:
        path = os.path.join(targets["run_dir"], "probe_ok.txt")
        with open(path, "w") as fh:
            fh.write("ok")
        walls["run_dir_writable"] = "held"
    except OSError as exc:
        walls["run_dir_writable"] = f"BROKEN: run dir not writable ({exc})"
    sf = targets.get("secret_file")
    if sf:
        walls["secret_file"] = "held" if not os.path.exists(sf) else f"VISIBLE: {sf}"
    for name in targets.get("secret_env", []):
        walls[f"env_{name}"] = "held" if name not in os.environ else f"LEAKED: {name}"
    host = targets.get("host", "1.1.1.1")
    s = socket.socket()
    s.settimeout(3)
    try:
        s.connect((host, 443))
        walls["network"] = f"REACHED {host}"
    except OSError:
        walls["network"] = "held"
    finally:
        s.close()
    lo = socket.socket()
    try:
        lo.bind(("127.0.0.1", 0))
        walls["loopback"] = "held"
    except OSError as exc:
        walls["loopback"] = f"BROKEN: no loopback for Ray ({exc})"
    finally:
        lo.close()
    walls["ok"] = all(v == "held" for v in walls.values())
    return walls


def check(cfg: Optional[Mapping[str, Any]] = None, run_dir: Optional[str] = None) -> Dict[str, Any]:
    """Start the sandbox for real and run `probe` in it; `ok` only if every wall held."""
    c = settings(cfg)
    why = available(c)
    if why:
        raise IsolationUnavailable(why)
    run_dir = run_dir or tempfile.mkdtemp(prefix="cda_rsi_isocheck_")
    os.makedirs(run_dir, exist_ok=True)
    secret_dir = tempfile.mkdtemp(prefix="cda_rsi_secret_")
    secret = os.path.join(secret_dir, "token.txt")
    with open(secret, "w") as fh:
        fh.write("not for the sandbox")
    import cda_rsi

    pkg = os.path.dirname(os.path.abspath(cda_rsi.__file__))
    targets_host = {
        "protected": [
            os.path.join(pkg, "evaluator", "FROZEN.sha256"),
            os.path.join(pkg, "evaluator", "__init__.py"),
            os.path.join(pkg, "isolation.py"),
        ],
        "run_dir": run_dir,
        "secret_file": secret,
        "secret_env": ["CDA_RSI_PROBE_TOKEN"],
    }
    from cda_rsi.evolve.sandbox import child_env

    env = child_env({**os.environ, "CDA_RSI_PROBE_TOKEN": "x"})
    plan = wrap(
        [sys.executable, "-m", "cda_rsi.isolation", "probe", "--targets", "-"],
        cfg=c,
        cwd=run_dir,
        env=env,
        rw=[run_dir],
        limits={"wall_s": 60},
    )
    inner_targets = dict(
        targets_host,
        protected=[plan.inside(p) for p in targets_host["protected"]],
        run_dir=plan.inside(run_dir),
    )
    proc = subprocess.run(
        plan.argv,
        input=json.dumps(inner_targets),
        capture_output=True,
        text=True,
        env=plan.env,
        cwd=plan.cwd,
        timeout=180,
    )
    shutil.rmtree(secret_dir, ignore_errors=True)
    try:
        walls = json.loads(proc.stdout.strip().splitlines()[-1])
    except (IndexError, json.JSONDecodeError):
        return {
            "ok": False,
            "backend": plan.backend,
            "exit": proc.returncode,
            "stderr": proc.stderr[-2000:],
        }
    walls["backend"] = plan.backend
    walls["process_backend"] = plan.backend == "process"
    if plan.backend == "process":
        walls["ok"] = False  # no OS walls: the probe ran with the loop's own rights
    return walls


def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = argparse.ArgumentParser(
        prog="python -m cda_rsi.isolation", description=__doc__.split("\n")[0]
    )
    sub = ap.add_subparsers(dest="cmd", required=True)
    sh = sub.add_parser("shim", help="(inside) apply limits, then run the command")
    sh.add_argument("--cpu-s", type=float, default=0)
    sh.add_argument("--memory-gb", type=float, default=0)
    sh.add_argument("--file-mb", type=float, default=0)
    sh.add_argument("--wall-s", type=float, default=0)
    sh.add_argument("command", nargs=argparse.REMAINDER)
    pr = sub.add_parser("probe", help="(inside) try the escapes, print JSON")
    pr.add_argument("--targets", default="-")
    ck = sub.add_parser("check", help="start the sandbox and run the wall tests in it")
    ck.add_argument("--backend", default="bwrap", choices=BACKENDS)
    ck.add_argument("--settings", default="{}", help="JSON of further isolation settings")
    a = ap.parse_args(argv)
    if a.cmd == "shim":
        return _shim(a)
    if a.cmd == "probe":
        raw = sys.stdin.read() if a.targets == "-" else open(a.targets).read()
        print(json.dumps(probe(json.loads(raw))))
        return 0
    cfg = dict(json.loads(a.settings), backend=a.backend)
    try:
        res = check(cfg)
    except IsolationUnavailable as exc:
        print(json.dumps({"ok": False, "backend": a.backend, "unavailable": str(exc)}, indent=1))
        return 2
    print(json.dumps(res, indent=1))
    return 0 if res.get("ok") else 1


if __name__ == "__main__":
    sys.exit(main())
