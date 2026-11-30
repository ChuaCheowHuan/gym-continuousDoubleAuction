"""The proposer as data: the part of the improver that the improver may rewrite (plan §7 P4).

A proposer is one JSON document (`default_proposer.json` is the first):

- `system`, `interface`: the prompt text every mutation starts with;
- `operators`: the mutation operators, each a name, an instruction, a sampling weight and the
  role that runs it (`mutator`: DeepSeek, cheap; `architect`: Claude Code);
- `selection`: how a parent is drawn (`p_best`, `temperature`, `top_k`) and how many
  inspiration programs the prompt shows;
- `notes`: free text the proposer keeps for itself (what it has learned).

The self-editing step (DGM / HGM) asks the architect for a new version of this document; it
is checked by `validate`, archived with its parent, and then competes for use with the others
(`meta.py`). Because it is data, a self-edit cannot reach the evaluator, the sandbox or the
budgets: those are code outside the loop's reach.
"""

from __future__ import annotations

import copy
import hashlib
import json
import os
from typing import Any, Dict, List, Mapping, Optional, Sequence

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_FILE = os.path.join(HERE, "default_proposer.json")

ROLES = ("mutator", "architect")
MAX_TEXT = 8000
MAX_OPERATORS = 16
SELECTION_BOUNDS = {
    "p_best": (0.0, 1.0),
    "temperature": (1e-4, 10.0),
    "inspirations": (0, 6),
    "top_k": (1, 32),
}


class InvalidProposer(ValueError):
    pass


def default() -> Dict[str, Any]:
    with open(DEFAULT_FILE) as fh:
        return json.load(fh)


def digest(p: Mapping[str, Any]) -> str:
    return hashlib.sha256(json.dumps(p, sort_keys=True).encode()).hexdigest()[:12]


def validate(p: Any) -> Dict[str, Any]:
    """A proposer document, checked and normalised; raises `InvalidProposer`."""
    if not isinstance(p, dict):
        raise InvalidProposer("a proposer is a JSON object")
    extra = set(p) - {"system", "interface", "operators", "selection", "notes"}
    if extra:
        raise InvalidProposer(f"unknown keys {sorted(extra)}")
    out = copy.deepcopy(p)
    for key in ("system", "interface", "notes"):
        val = out.get(key, "")
        if not isinstance(val, str) or len(val) > MAX_TEXT:
            raise InvalidProposer(f"{key} must be a string of at most {MAX_TEXT} characters")
        out[key] = val
    if not out["system"].strip():
        raise InvalidProposer("system may not be empty")
    ops = out.get("operators")
    if not isinstance(ops, list) or not 1 <= len(ops) <= MAX_OPERATORS:
        raise InvalidProposer(f"operators must be a list of 1 to {MAX_OPERATORS}")
    names = set()
    for op in ops:
        if not isinstance(op, dict) or set(op) - {"name", "role", "weight", "instruction"}:
            raise InvalidProposer(f"bad operator {op!r}")
        if not isinstance(op.get("name"), str) or not op["name"] or op["name"] in names:
            raise InvalidProposer(f"operator names must be unique strings ({op.get('name')!r})")
        names.add(op["name"])
        if op.get("role") not in ROLES:
            raise InvalidProposer(f"operator {op['name']}: role must be one of {ROLES}")
        w = op.get("weight")
        if not isinstance(w, (int, float)) or not 0 <= float(w) <= 100 or w != w:
            raise InvalidProposer(f"operator {op['name']}: weight must be in [0, 100]")
        if not isinstance(op.get("instruction"), str) or len(op["instruction"]) > MAX_TEXT:
            raise InvalidProposer(f"operator {op['name']}: instruction must be a short string")
    if sum(float(op["weight"]) for op in ops) <= 0:
        raise InvalidProposer("at least one operator needs a positive weight")
    sel = out.get("selection")
    if not isinstance(sel, dict) or set(sel) != set(SELECTION_BOUNDS):
        raise InvalidProposer(f"selection must have exactly {sorted(SELECTION_BOUNDS)}")
    for k, (lo, hi) in SELECTION_BOUNDS.items():
        v = sel[k]
        if not isinstance(v, (int, float)) or not lo <= v <= hi:
            raise InvalidProposer(f"selection.{k} must be in [{lo}, {hi}]")
        if k in ("inspirations", "top_k") and int(v) != v:
            raise InvalidProposer(f"selection.{k} must be an integer")
    return out


def pick_operator(
    p: Mapping[str, Any], rng: np.random.Generator, roles: Sequence[str] = ROLES
) -> Optional[Dict[str, Any]]:
    """An operator by weight, among those whose role is available (None if none is)."""
    ops = [op for op in p["operators"] if op["role"] in roles and float(op["weight"]) > 0]
    if not ops:
        return None
    w = np.array([float(op["weight"]) for op in ops])
    return dict(ops[int(rng.choice(len(ops), p=w / w.sum()))])


def _fmt_score(c: Mapping[str, Any]) -> str:
    f = c.get("fitness")
    return "rejected or failed" if f is None else f"{f:+.4%}"


def mutation_prompt(
    p: Mapping[str, Any],
    op: Mapping[str, Any],
    parent: Mapping[str, Any],
    parent_source: str,
    inspirations: Sequence[tuple],
) -> str:
    """The prompt for one child: interface, task, the parent and the inspirations with scores."""
    parts: List[str] = [p["interface"], "", f"TASK ({op['name']}): {op['instruction']}", ""]
    parts += [
        f"PARENT {parent['id']} (score {_fmt_score(parent)}; idea: {parent.get('idea') or '-'})",
        "```python",
        parent_source.rstrip(),
        "```",
    ]
    for cand, source in inspirations:
        parts += [
            "",
            f"INSPIRATION {cand['id']} (score {_fmt_score(cand)}; idea: {cand.get('idea') or '-'})",
            "```python",
            source.rstrip(),
            "```",
        ]
    if p.get("notes"):
        parts += ["", "NOTES FROM EARLIER GENERATIONS:", p["notes"]]
    parts += ["", "Answer: 'IDEA: ...' then the complete new candidate in one ```python block."]
    return "\n".join(parts)


def self_edit_prompt(
    p: Mapping[str, Any], stats: Mapping[str, Any], history: Sequence[Mapping[str, Any]]
) -> str:
    """The prompt asking the architect to rewrite the proposer itself (the recursive step)."""
    lines = [
        "You are improving the PROPOSER of a code-evolution loop: the prompts, mutation operators",
        "and parent-selection settings that decide which changes an LLM tries next on a trading",
        "agent's training code. Below is the current proposer, how well its children did by",
        "operator, and the recent history of attempts. Write a better proposer: reweight or",
        "rewrite operators, add new ones, change the selection settings, and keep notes for",
        "yourself. Children are judged only by the frozen evaluator; you cannot change that.",
        "",
        "Rules: keys system, interface, operators, selection, notes; at most "
        f"{MAX_OPERATORS} operators, each with name, role (mutator or architect), weight in "
        f"[0, 100] and instruction; selection keys {sorted(SELECTION_BOUNDS)} within "
        f"{SELECTION_BOUNDS}.",
        "",
        "CURRENT PROPOSER:",
        "```json",
        json.dumps(p, indent=2),
        "```",
        "",
        "OPERATOR STATISTICS (children, share that beat their parent, mean gain):",
        "```json",
        json.dumps(stats, indent=2, default=float),
        "```",
        "",
        "RECENT ATTEMPTS (newest last):",
    ]
    for h in history:
        lines.append(
            f"- {h['id']} op={h.get('operator')} parent={h.get('parent')} "
            f"score={_fmt_score(h)} status={h.get('status')} idea={h.get('idea') or '-'}"
        )
    lines += ["", "Answer: 'IDEA: ...' then the complete new proposer in one ```json block."]
    return "\n".join(lines)
