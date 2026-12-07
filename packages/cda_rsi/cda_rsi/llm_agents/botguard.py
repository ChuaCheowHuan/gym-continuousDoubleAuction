"""Mode 3's first wall: a bot's source is checked before it runs, and loaded with a narrow API.

A bot is one module defining a class `Bot` with `reset(self, seed)` and `act(self, view)`;
`view` is the plain dict of `view.py` and `act` returns an intent dict (`intents.py`). A bot
needs nothing else, so the guard is tighter than Phase 4's (`evolve/guard.py`, whose checks on
calls, attributes, dunders and names it runs too):

- imports only from `BOT_IMPORTS` (math, numpy, collections, dataclasses, typing): no torch,
  ray, gymnasium or gym-CDA, no `random` (a bot seeds `numpy.random.default_rng(seed)`);
- the module's top level holds only imports, classes, functions, constant assignments and a
  docstring, so loading it defines things and runs nothing;
- `Bot` must exist with `reset` and `act`.

`load` then executes the checked source with a reduced `__builtins__` (no `open`, `exec`,
`eval`, `compile`, `input`, `getattr`...) and an `__import__` that admits only `BOT_IMPORTS`, in
the sandboxed child (`child.py`). The child is the second wall (`seats.BotSeat`): no network,
resource limits, a per-step time budget.
"""

from __future__ import annotations

import ast
import builtins
import hashlib
from typing import Any, Dict

from cda_rsi.evolve import guard

BOT_IMPORTS = frozenset({"__future__", "math", "numpy", "collections", "dataclasses", "typing"})
MAX_BOT_BYTES = 32_000

#: Builtins a bot may use: pure functions and types. Nothing that reads files, runs code,
#: reaches attributes by name or the interpreter.
SAFE_BUILTINS = (
    "abs all any bool dict divmod enumerate filter float frozenset int isinstance issubclass "
    "iter len list map max min next object pow property range repr reversed round set "
    "slice sorted staticmethod classmethod str sum tuple zip super hasattr callable hash "
    "ValueError TypeError KeyError IndexError ZeroDivisionError ArithmeticError Exception "
    "StopIteration RuntimeError AssertionError NotImplementedError True False None"
).split()


class BotRejected(ValueError):
    """The bot's source breaks a rule above."""


def _top_ok(node: ast.stmt) -> bool:
    if isinstance(node, (ast.Import, ast.ImportFrom, ast.ClassDef, ast.FunctionDef)):
        return True
    if isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant):
        return True  # a docstring
    if isinstance(node, (ast.Assign, ast.AnnAssign)):
        value = node.value
        if value is None:
            return True
        try:
            ast.literal_eval(value)
            return True
        except ValueError:
            return False
    return False


def check(source: str) -> ast.Module:
    """Parse and check a bot's source; returns the tree or raises `BotRejected`."""
    if len(source.encode()) > MAX_BOT_BYTES:
        raise BotRejected(f"bot source is over {MAX_BOT_BYTES} bytes")
    try:
        tree = guard.check_source(source)
    except guard.GuardRejected as exc:
        raise BotRejected(str(exc)) from None
    for node in ast.walk(tree):
        names = []
        if isinstance(node, ast.Import):
            names = [a.name for a in node.names]
        elif isinstance(node, ast.ImportFrom):
            names = [node.module or ""]
        for n in names:
            if n.split(".")[0] not in BOT_IMPORTS:
                raise BotRejected(f"a bot may import only {sorted(BOT_IMPORTS)}, not {n!r}")
    for node in tree.body:
        if not _top_ok(node):
            raise BotRejected(
                f"line {node.lineno}: a bot's top level may hold only imports, classes, "
                "functions and constants"
            )
    bot = next((n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "Bot"), None)
    if bot is None:
        raise BotRejected("a bot module must define class Bot")
    methods = {n.name for n in bot.body if isinstance(n, ast.FunctionDef)}
    missing = {"reset", "act"} - methods
    if missing:
        raise BotRejected(f"class Bot lacks {sorted(missing)}")
    return tree


def sha256(source: str) -> str:
    return hashlib.sha256(source.encode()).hexdigest()


def _safe_import(name, globals=None, locals=None, fromlist=(), level=0):
    if level or name.split(".")[0] not in BOT_IMPORTS:
        raise ImportError(f"a bot may not import {name!r}")
    return builtins.__import__(name, globals, locals, fromlist, level)


def safe_builtins() -> Dict[str, Any]:
    out = {n: getattr(builtins, n) for n in SAFE_BUILTINS if hasattr(builtins, n)}
    out["__import__"] = _safe_import
    out["__build_class__"] = builtins.__build_class__
    return out


def load(source: str, expect_sha256: str | None = None):
    """Check `source` (and its hash) and return a new `Bot` instance."""
    if expect_sha256 is not None and sha256(source) != expect_sha256:
        raise BotRejected("the bot's source does not match its recorded sha256")
    tree = check(source)
    namespace: Dict[str, Any] = {"__builtins__": safe_builtins(), "__name__": "llm_bot"}
    exec(compile(tree, "<llm_bot>", "exec"), namespace)  # noqa: S102 - checked source only
    return namespace["Bot"]()
