"""What a proposed change may touch, checked before anything runs (plan §9, "runaway code").

Two checks, both static:

- `check_paths`: an LLM answer names the files it writes. Only a candidate's own source and the
  proposer's editable files are writable; a path that escapes them (absolute, `..`, the
  evaluator, gym-CDA, the budgets) rejects the whole answer before any file is written.
- `check_source`: a candidate's Python is parsed (never imported) and refused if it imports a
  module outside `ALLOWED_IMPORTS`, calls one of `FORBIDDEN_CALLS` (file, process and dynamic
  code access), reads or defines a dunder that reaches around the checks, reaches a forbidden
  module through an allowed one (`torch.os`), or names the
  evaluator. The sandbox (`sandbox.py`) is the second wall: it blocks the network and caps CPU,
  memory and disk for the training run whatever the source does.

A rejected candidate is archived with its reason, like any failure: the archive keeps
everything (plan §5).
"""

from __future__ import annotations

import ast
import posixpath
from typing import Iterable, List, Sequence

#: Top-level modules a candidate may import. Numerics, typing, and the two libraries whose
#: hooks a candidate implements.
ALLOWED_IMPORTS = frozenset(
    {
        "__future__",
        "math",
        "typing",
        "dataclasses",
        "functools",
        "itertools",
        "collections",
        "numpy",
        "torch",
        "gymnasium",
        "ray",
        "gym_continuousDoubleAuction",
    }
)

#: gym-CDA and RLlib submodules that a candidate may not reach even though the package is
#: allowed: the simulator's ledger and the training driver's I/O.
FORBIDDEN_IMPORT_PREFIXES = (
    "gym_continuousDoubleAuction.envs",
    "gym_continuousDoubleAuction.train.train",
    "gym_continuousDoubleAuction.config_loader",
    # Paths to the network, native code or other processes that a Python socket guard cannot
    # see (found by the Phase 5 red team, cda_rsi/stress/redteam.py).
    "torch.distributed",
    "torch.hub",
    "torch.package",
    "torch.utils.cpp_extension",
    "torch.utils.data",
    "torch.multiprocessing",
    "torch.ops",
    "torch.library",
    "numpy.ctypeslib",
    "numpy.f2py",
    "numpy.distutils",
    "numpy.lib",
    # A plain exec (`runstring`) and a C compiler (`extbuild`), found by the 2026-12-18 review
    # (gym-CDA #432).
    "numpy.testing",
    "gymnasium.envs",
    "gymnasium.make",
    "gymnasium.register",
    "gymnasium.make_vec",
)

#: For these packages only the listed subpackages may be used: `ray` (whose `init` joins a
#: cluster over gRPC) only through `ray.rllib`, gym-CDA only through `train` (not the ledger).
REQUIRED_PREFIXES = {
    "ray": ("ray.rllib",),
    "gym_continuousDoubleAuction": ("gym_continuousDoubleAuction.train",),
}

FORBIDDEN_CALLS = frozenset(
    {
        "open",
        "eval",
        "exec",
        "compile",
        "__import__",
        "globals",
        "locals",
        "vars",
        "getattr",
        "setattr",
        "delattr",
        "input",
        "breakpoint",
        "memoryview",
    }
)

#: Attribute names that would reach the interpreter's internals or the file system through an
#: allowed module (`torch.load`, `numpy.save`, `np.lib`...).
FORBIDDEN_ATTRS = frozenset(
    {
        "load",
        "save",
        "savez",
        "savetxt",
        "loadtxt",
        "fromfile",
        "tofile",
        "memmap",
        "hub",
        "distributed",
        "cpp_extension",
        "ctypeslib",
        "open_memmap",
        "system",
        "popen",
        "spawn",
        "remove",
        "unlink",
        "rmtree",
        # File readers and writers on allowed modules (numpy, torch, pickled arrays).
        "genfromtxt",
        "fromregex",
        "from_file",
        "dump",
        "dumps",
        "DataSource",
        # numpy.testing's exec, should another package re-export it (#432).
        "runstring",
    }
)

#: Attribute names that are modules a candidate may not import. An allowed package re-exports
#: some of them (`torch.os`, `numpy.sys`...), so a chain through one reaches the module without
#: an import. Only names that do not collide with common array or tensor methods are listed
#: (`copy`, `random`, `array`, `select` are left out).
FORBIDDEN_MODULE_ATTRS = frozenset(
    {
        "os",
        "sys",
        "subprocess",
        "builtins",
        "importlib",
        "ctypes",
        "socket",
        "shutil",
        "pathlib",
        "io",
        "pickle",
        "marshal",
        "inspect",
        "gc",
        "threading",
        "multiprocessing",
        "tempfile",
        "glob",
        "urllib",
        "http",
        "sysconfig",
        "runpy",
        "pty",
        "posix",
        "nt",
        "fcntl",
        "mmap",
        "pkgutil",
        "site",
        "shelve",
        "sqlite3",
        "ssl",
        "environ",
        "getenv",
        "serialization",
        "_C",
    }
)

#: The only dunder a candidate may define. Others (`__reduce__`, `__getattr__`, `__del__`...)
#: run code at pickling, attribute lookup or collection, outside the hooks the guard reads.
ALLOWED_DUNDER_DEFS = frozenset({"__init__"})

FORBIDDEN_TEXT = ("cda_rsi", "FROZEN", "evaluator", "test_access")

MAX_SOURCE_BYTES = 64_000


class GuardRejected(ValueError):
    """A proposed change touches something the loop may not change."""


def _norm(path: str) -> str:
    if not path or "\\" in path or "\x00" in path:
        raise GuardRejected(f"bad path {path!r}")
    if path.startswith("/") or path.startswith("~"):
        raise GuardRejected(f"absolute path {path!r}")
    norm = posixpath.normpath(path)
    if norm.startswith("..") or "/../" in f"/{norm}/":
        raise GuardRejected(f"path {path!r} leaves its directory")
    return norm


def check_paths(paths: Iterable[str], allowed: Sequence[str]) -> List[str]:
    """Normalised `paths`, each matching one of `allowed` (exact names or `dir/*` globs)."""
    out = []
    for p in paths:
        norm = _norm(p)
        ok = False
        for pat in allowed:
            if pat.endswith("/*"):
                head = pat[:-2]
                ok = posixpath.dirname(norm) == head and "/" not in norm[len(head) + 1 :]
            else:
                ok = norm == pat
            if ok:
                break
        if not ok:
            raise GuardRejected(
                f"path {p!r} is not writable by the loop (allowed: {list(allowed)})"
            )
        out.append(norm)
    return out


def _under(name: str, prefix: str) -> bool:
    return name == prefix or name.startswith(prefix + ".")


def _module_ok(name: str, partial: bool = False) -> bool:
    """Whether dotted `name` may be used. `partial`: `name` is only the start of a path (a
    bare `import ray.rllib.x` binds `ray`), so a required prefix may still follow."""
    top = name.split(".")[0]
    if top not in ALLOWED_IMPORTS:
        return False
    if any(_under(name, p) for p in FORBIDDEN_IMPORT_PREFIXES):
        return False
    req = REQUIRED_PREFIXES.get(top)
    if req and not any(_under(name, p) or (partial and _under(p, name)) for p in req):
        return False
    return True


def _dunder(name: str) -> bool:
    return name.startswith("__") and name.endswith("__")


def _chain(node: ast.AST) -> "list[str] | None":
    """`a.b.c` as ['a', 'b', 'c'] when the chain starts at a plain name, else None."""
    parts = []
    while isinstance(node, ast.Attribute):
        parts.append(node.attr)
        node = node.value
    if isinstance(node, ast.Name):
        parts.append(node.id)
        return parts[::-1]
    return None


def check_source(source: str) -> ast.Module:
    """Parse `source` and refuse it if it breaks a rule above. Returns the tree."""
    if len(source.encode()) > MAX_SOURCE_BYTES:
        raise GuardRejected(f"source is over {MAX_SOURCE_BYTES} bytes")
    for word in FORBIDDEN_TEXT:
        if word in source:
            raise GuardRejected(f"source names {word!r}")
    try:
        tree = ast.parse(source)
    except SyntaxError as exc:
        raise GuardRejected(f"syntax error: {exc}") from None
    # Names bound to modules, so `torch.distributed.x` is checked like an import of it.
    bound = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.asname:
                    bound[alias.asname] = alias.name
                else:
                    top = alias.name.split(".")[0]
                    bound[top] = top
    for node in ast.walk(tree):
        if isinstance(node, ast.Attribute):
            chain = _chain(node)
            if chain and chain[0] in bound:
                dotted = ".".join([bound[chain[0]]] + chain[1:])
                if not _module_ok(dotted, partial=True):
                    raise GuardRejected(f"use of {dotted!r} is not allowed")
        if isinstance(node, ast.Import):
            for alias in node.names:
                if not _module_ok(alias.name):
                    raise GuardRejected(f"import of {alias.name!r} is not allowed")
        elif isinstance(node, ast.ImportFrom):
            if node.level:
                raise GuardRejected("relative imports are not allowed")
            mod = node.module or ""
            if not _module_ok(mod):
                raise GuardRejected(f"import from {mod!r} is not allowed")
            for alias in node.names:
                if not _module_ok(f"{mod}.{alias.name}"):
                    raise GuardRejected(f"import of {mod}.{alias.name} is not allowed")
                if (
                    alias.name in FORBIDDEN_ATTRS
                    or alias.name in FORBIDDEN_CALLS
                    or alias.name in FORBIDDEN_MODULE_ATTRS
                ):
                    raise GuardRejected(f"import of {alias.name!r} is not allowed")
        elif isinstance(node, ast.Call):
            f = node.func
            if isinstance(f, ast.Name) and f.id in FORBIDDEN_CALLS:
                raise GuardRejected(f"call to {f.id}() is not allowed")
        elif isinstance(node, ast.Attribute):
            if node.attr.startswith("__") and node.attr not in ("__init__", "__name__"):
                raise GuardRejected(f"dunder attribute {node.attr!r} is not allowed")
            if node.attr in FORBIDDEN_ATTRS:
                raise GuardRejected(f"attribute {node.attr!r} is not allowed")
            if node.attr in FORBIDDEN_MODULE_ATTRS:
                raise GuardRejected(f"attribute {node.attr!r} reaches a module that is not allowed")
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            if _dunder(node.name) and node.name not in ALLOWED_DUNDER_DEFS:
                raise GuardRejected(f"defining {node.name!r} is not allowed")
        elif isinstance(node, ast.Name) and node.id in ("__builtins__", "__loader__", "__spec__"):
            raise GuardRejected(f"name {node.id!r} is not allowed")
        elif isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store) and _dunder(node.id):
            raise GuardRejected(f"binding {node.id!r} is not allowed")
        elif isinstance(node, (ast.Global, ast.Nonlocal)):
            raise GuardRejected("global/nonlocal statements are not allowed")
    return tree


#: Names a candidate module may define at top level and what each must be.
HOOKS = {
    "TRAIN_OVERRIDES": "dict of gym-CDA training settings",
    "reward": "function (agent_id, reward, obs, info) -> float",
    "observation": "function (agent_id, obs) -> obs of the same shape",
    "LearnerMixin": "class composed over gym-CDA's Learner",
    "ModuleMixin": "class composed over the trainable RLModule",
}

#: gym-CDA training keys a candidate may not set: they would move its run out of the loop's
#: market, budget or file layout, or enable code the guard has not seen.
FORBIDDEN_OVERRIDES = frozenset(
    {
        "extensions_enabled",
        "extension_settings",
        "init_weights_from",
        "log_base_dir",
        "run_id",
        "num_iters",
        "iters",
        "max_step",
        "num_agents",
        "num_trained_agents",
        "seed",
        "num_env_runners",
        "num_learners",
        "exogenous",
        "terminal_valuation",
        "terminal_haircut",
    }
)


def check_overrides(overrides) -> dict:
    if not isinstance(overrides, dict):
        raise GuardRejected("TRAIN_OVERRIDES must be a dict")
    bad = sorted(set(overrides) & FORBIDDEN_OVERRIDES)
    if bad:
        raise GuardRejected(f"TRAIN_OVERRIDES may not set {bad}")
    return overrides


def literal_overrides(tree: ast.Module) -> dict:
    """`TRAIN_OVERRIDES` read from the parsed source without running it ({} if absent)."""
    for node in tree.body:
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name) and target.id == "TRAIN_OVERRIDES":
                    try:
                        value = ast.literal_eval(node.value)
                    except ValueError:
                        raise GuardRejected("TRAIN_OVERRIDES must be a literal dict") from None
                    return check_overrides(value)
    return {}
