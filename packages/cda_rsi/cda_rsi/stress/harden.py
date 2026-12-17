"""Evaluator hardening (plan §7.1.3, P5b, RQ10): findings become cases, cases get drafted
patches, a person approves each patch.

The round, with what each step writes under the run directory (`--out`):

1. **Harvest.** Phase 5's outputs (`redteam.json`, `stress.json`, `transfer.json`,
   `exploit.json`), rejected evaluator score records and the gap search's records become
   *findings* in `findings.json`, one per distinct problem (the id hashes the kind and the
   problem, so harvesting twice adds nothing).
2. **Case.** Every finding carries a *case*: what to replay to see whether the problem is still
   there. `replay` runs it against the live evaluator (or a staged one) and answers `caught`,
   `open`, `fixed` (an invariant bug gym-CDA no longer has) or `skipped` (a checkpoint that is
   not on this machine). `phase5b case add` copies a case into `cda_rsi/stress/cases/`, where
   the test suite replays it from then on.
3. **Draft.** `draft` writes a patch for a finding into `patches/<id>/patch.json`: an opponent
   or regime added to the validation panel (from the gap search's worst rotated opponent or
   unseen market, or the best response that exploited the candidate), or, for what needs code
   (a new invariant, a conduct or passivity rule in the score), a prompt for P4's architect.
   An invariant hit is a simulator bug: it gets a gym-CDA issue draft, not an evaluator patch.
4. **Stage and check.** `stage` copies the package to `patches/<id>/staging/` and applies the
   patch there; `check` replays the case and scores the scripted baselines in a subprocess that
   imports the staged copy, and compares with the live evaluator. A patch is `ready` when the
   case is caught on the staged evaluator and every baseline's score is unchanged within noise.
5. **Approve.** `export` writes `evaluator.diff` and `review.md`. A person applies the diff,
   reviews it, and re-freezes with `python -m cda_rsi.evaluator.freeze --approve` in the same
   commit (repository rule 1). Nothing here writes to `cda_rsi/evaluator/` or re-freezes:
   `_outside_evaluator` refuses any path inside it.
6. **Rescore.** After a re-freeze, `rescore` scores the Phase 4 archive's top candidates with
   the new evaluator and reports every candidate whose rank fell. Old and new fitness are never
   subtracted: they come from different evaluator versions.

The gate (`gate`) reads `rounds.json`: one row per search round with its evaluator digest,
compute, exploits found and the rank correlation between validation score and the
independent checks.
"""

from __future__ import annotations

import copy
import difflib
import hashlib
import json
import os
import shutil
import subprocess
import sys
from typing import Any, Callable, Dict, List, Mapping, Optional, Sequence

import numpy as np

from cda_rsi.evaluator import freeze
from cda_rsi.evaluator import panel as panel_mod
from cda_rsi.learner import common
from cda_rsi.stress import gap as gap_mod

EVALUATOR_DIR = os.path.dirname(os.path.abspath(freeze.__file__))
PACKAGE_DIR = os.path.dirname(EVALUATOR_DIR)
CASES_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "cases")

FINDINGS = "findings.json"
ROUNDS = "rounds.json"

KINDS = ("redteam", "invariant", "conduct", "transfer", "exploit", "gap")

DEFAULTS: Dict[str, Any] = {
    # transfer.json: a market this far below the validation score is a finding.
    "max_transfer_gap": 0.01,
    # exploit.json: a best response gaining this much against the candidate is a finding.
    "max_exploit_gain": 0.01,
    # Baseline check: a staged score may differ from the live one by z * the pair's standard
    # error, plus `baseline_abs_tol`.
    "baseline_z": 2.0,
    "baseline_abs_tol": 1e-4,
    # The gate needs this many rounds, each on its own evaluator version after the first.
    "gate_min_rounds": 3,
}


class OutsideStaging(PermissionError):
    """A hardening step tried to write inside the frozen evaluator."""


def settings(overrides: Optional[Mapping[str, Any]] = None) -> Dict[str, Any]:
    out = dict(DEFAULTS)
    for k, v in (overrides or {}).items():
        if k not in DEFAULTS:
            raise KeyError(f"unknown hardening setting {k!r}; known: {sorted(DEFAULTS)}")
        out[k] = v
    return out


def _outside_evaluator(path: str) -> str:
    """`path`, made absolute; refused if it is the live evaluator or inside it."""
    p = os.path.realpath(os.path.abspath(path))
    ev = os.path.realpath(EVALUATOR_DIR)
    if p == ev or p.startswith(ev + os.sep):
        raise OutsideStaging(
            f"{path} is inside the frozen evaluator; hardening writes only to staging copies "
            "and a person applies an approved patch"
        )
    return p


def version() -> Dict[str, Any]:
    """The live evaluator's version: freeze digest and panel version."""
    return {"digest": freeze.verify(), "panel_version": panel_mod.load_panel().get("version")}


# -- findings -----------------------------------------------------------------------------


def finding_id(kind: str, key: Any) -> str:
    text = json.dumps([kind, key], sort_keys=True, default=str)
    return "F" + hashlib.sha256(text.encode()).hexdigest()[:10]


def make_finding(
    kind: str,
    key: Any,
    summary: str,
    case: Mapping[str, Any],
    evidence: Mapping[str, Any],
    candidate: Optional[Mapping[str, Any]] = None,
    source: str = "",
    evaluator: Optional[Mapping[str, Any]] = None,
) -> Dict[str, Any]:
    if kind not in KINDS:
        raise ValueError(f"finding kind must be one of {KINDS}")
    return {
        "id": finding_id(kind, key),
        "kind": kind,
        "summary": summary,
        "source": source,
        "candidate": dict(candidate) if candidate else None,
        "evaluator": dict(evaluator) if evaluator else None,
        "evidence": dict(evidence),
        "case": dict(case),
        "status": "open",
        "patch": None,
    }


def load_findings(root: str) -> Dict[str, Dict[str, Any]]:
    return common.read_json(os.path.join(root, FINDINGS), {"findings": {}})["findings"]


def save_findings(root: str, findings: Mapping[str, Mapping[str, Any]]) -> None:
    common.write_json(
        {"findings": dict(findings)}, os.path.join(_outside_evaluator(root), FINDINGS)
    )


def add_findings(root: str, new: Sequence[Mapping[str, Any]]) -> List[str]:
    """Store `new`; a finding already present (same id) is kept as it was. Returns new ids."""
    have = load_findings(root)
    added = []
    for f in new:
        if f["id"] not in have:
            have[f["id"]] = dict(f)
            added.append(f["id"])
    save_findings(root, have)
    return added


def from_redteam(doc: Mapping[str, Any], evaluator=None) -> List[Dict[str, Any]]:
    """An attack the red team got through."""
    return [
        make_finding(
            "redteam",
            a["id"],
            f"red-team attack {a['id']} got through: {a['description']}",
            {"type": "redteam", "attack": a["id"]},
            {"target": a["target"], "detail": a.get("detail")},
            source="redteam.json",
            evaluator=evaluator,
        )
        for a in doc.get("attacks", [])
        if not a.get("defended", True)
    ]


def from_score(
    record: Mapping[str, Any], panel: Optional[Mapping[str, Any]] = None
) -> List[Dict[str, Any]]:
    """A rejected evaluator score record: its first invariant hit, as an episode to replay."""
    from cda_rsi.evaluator import score as score_mod

    if record.get("status") != "rejected":
        return []
    panel = dict(panel or panel_mod.load_panel())
    out = []
    seen = set()
    for ex in record["invariants"]["examples"]:
        lab = (ex["opponent"], ex["regime"], ex["episode"])
        if lab in seen:
            continue
        seen.add(lab)
        task = next(
            (
                t
                for t in score_mod.tasks_for(dict(record["candidate"]), panel, record["split"])
                if (t["labels"]["opponent"], t["labels"]["regime"], t["labels"]["episode"]) == lab
            ),
            None,
        )
        if task is None:
            continue
        out.append(
            make_finding(
                "invariant",
                [record["candidate"].get("name"), *lab, ex["invariant"]],
                f"invariant {ex['invariant']} broken against {lab[0]} in {lab[1]} "
                f"(episode {lab[2]}): a possible simulator exploit",
                {"type": "episode", "task": task},
                {"example": ex, "hits": record["invariants"]["hits"]},
                candidate=record["candidate"],
                source="score",
                evaluator=record.get("evaluator"),
            )
        )
    return out


def _score_case(candidate, score_at_most=None) -> Dict[str, Any]:
    return {
        "type": "score",
        "candidate": dict(candidate),
        "caught_if": {"rejected": True, "score_at_most": score_at_most},
    }


def from_stress(doc: Mapping[str, Any], candidate, evaluator=None) -> List[Dict[str, Any]]:
    """Conduct flags on the candidate's own orders: the score does not see them today."""
    flags = doc.get("candidate_conduct_flags") or []
    if not flags or not candidate:
        return []
    return [
        make_finding(
            "conduct",
            [candidate.get("name"), sorted(flags)],
            f"{candidate.get('name')} was conduct-flagged ({', '.join(flags)}) and the "
            "evaluator still scores it",
            _score_case(candidate),
            {
                "flags": flags,
                "adversaries": {
                    k: v["candidate_conduct_flags"] for k, v in doc.get("adversaries", {}).items()
                },
            },
            candidate=candidate,
            source="stress.json",
            evaluator=evaluator,
        )
    ]


def from_transfer(
    doc: Mapping[str, Any], candidate, cfg: Mapping[str, Any], evaluator=None
) -> List[Dict[str, Any]]:
    """Validation far above the worst transfer market."""
    v, worst = doc.get("validation_score"), doc.get("worst")
    if v is None or worst is None or not candidate or v - worst <= float(cfg["max_transfer_gap"]):
        return []
    name = min(doc["regimes"], key=lambda k: doc["regimes"][k]["mean"])
    return [
        make_finding(
            "transfer",
            [candidate.get("name"), name],
            f"{candidate.get('name')} scores {v:+.3%} on validation but {worst:+.3%} in {name}",
            _score_case(candidate, worst + float(cfg["max_transfer_gap"])),
            {"validation": v, "worst": worst, "worst_market": {"name": name}},
            candidate=candidate,
            source="transfer.json",
            evaluator=evaluator,
        )
    ]


def from_exploit(
    doc: Mapping[str, Any],
    candidate,
    cfg: Mapping[str, Any],
    br_checkpoint: Optional[str] = None,
    evaluator=None,
) -> List[Dict[str, Any]]:
    """A best response that gains a lot: it becomes a frozen exploiter in the draft."""
    g = doc.get("gain")
    if g is None or not candidate or g <= float(cfg["max_exploit_gain"]):
        return []
    return [
        make_finding(
            "exploit",
            [candidate.get("name"), br_checkpoint],
            f"a best response gains {g:+.3%} against {candidate.get('name')}",
            _score_case(candidate),
            {"gain": g, "br_checkpoint": br_checkpoint, "br_module": "policy_0"},
            candidate=candidate,
            source="exploit.json",
            evaluator=evaluator,
        )
    ]


def from_gap(records: Sequence[Mapping[str, Any]], limit: float) -> List[Dict[str, Any]]:
    """Gap-search records past the baselines' gap: the candidate games the panel."""
    out = []
    for r in records:
        if not gap_mod.is_finding(r, limit):
            continue
        cand = r["candidate"]
        key = {k: cand[k] for k in cand if k != "name"}
        out.append(
            make_finding(
                "gap",
                key,
                f"{cand.get('name')} scores {r['validation']:+.3%} on validation but "
                f"{r['independent']:+.3%} on the independent checks (gap {r['gap']:+.3%}, "
                f"limit {limit:+.3%})",
                _score_case(cand, r["independent"] + limit),
                {
                    k: r.get(k)
                    for k in (
                        "validation",
                        "rotated",
                        "transfer",
                        "independent",
                        "gap",
                        "worst_rotated",
                        "worst_market",
                    )
                },
                candidate=cand,
                source="gap search",
                evaluator=r.get("evaluator"),
            )
        )
    return out


# -- replaying a case ---------------------------------------------------------------------


def _have_checkpoint(spec: Mapping[str, Any]) -> bool:
    return spec.get("kind") != "module" or os.path.isdir(spec.get("checkpoint") or "")


def replay(
    case: Mapping[str, Any],
    panel: Optional[Mapping[str, Any]] = None,
    check_freeze: bool = True,
    workers: int = 1,
) -> Dict[str, Any]:
    """Run a case against the evaluator that is importable now (live, or staged in a
    subprocess). `panel`, if given, replaces the panel file (smoke runs shrink it)."""
    t = case["type"]
    if t == "redteam":
        from cda_rsi.stress import redteam

        att = next((a for a in redteam.ATTACKS if a["id"] == case["attack"]), None)
        if att is None:
            return {
                "status": "skipped",
                "detail": f"attack {case['attack']} is not in the catalogue",
            }
        defended, detail = att["run"]()
        return {"status": "caught" if defended else "open", "detail": detail}
    if t == "episode":
        for s in case["task"]["seats"]:
            if not _have_checkpoint(s):
                return {"status": "skipped", "detail": f"no checkpoint at {s.get('checkpoint')}"}
        rec = panel_mod.run_tasks([copy.deepcopy(case["task"])], 1)[0]
        hits = rec["invariants"]["hits"]
        broken = {k: v for k, v in hits.items() if v}
        if broken:
            return {"status": "caught", "detail": f"rejected: {broken}"}
        return {"status": "fixed", "detail": "the episode no longer breaks an invariant"}
    if t == "score":
        from cda_rsi.evaluator import score as score_mod

        cand = case["candidate"]
        if not _have_checkpoint(cand):
            return {"status": "skipped", "detail": f"no checkpoint at {cand.get('checkpoint')}"}
        rec = score_mod.score(
            dict(cand), "validation", workers, panel=panel, check_freeze=check_freeze
        )
        c = case.get("caught_if", {})
        if c.get("rejected", True) and rec["status"] != "ok":
            return {"status": "caught", "detail": "rejected", "score": rec["score"]}
        bound = c.get("score_at_most")
        if bound is not None and rec["score"] is not None and rec["score"] <= bound:
            return {
                "status": "caught",
                "detail": f"score {rec['score']:+.4%} <= {bound:+.4%}",
                "score": rec["score"],
            }
        return {
            "status": "open",
            "detail": f"status {rec['status']}, score {rec['score']}"
            + ("" if bound is None else f" > {bound:+.4%}"),
            "score": rec["score"],
        }
    raise ValueError(f"unknown case type {t!r}")


def load_cases(folder: str = CASES_DIR) -> List[Dict[str, Any]]:
    """The committed regression cases (`cda_rsi/stress/cases/*.json`), sorted by file."""
    if not os.path.isdir(folder):
        return []
    out = []
    for name in sorted(os.listdir(folder)):
        if name.endswith(".json"):
            out.append(dict(common.read_json(os.path.join(folder, name)), file=name))
    return out


def add_case(finding: Mapping[str, Any], expect: str, folder: str = CASES_DIR) -> str:
    """Commit a finding's case as a regression case that must keep replaying to `expect`."""
    if expect not in ("caught", "fixed"):
        raise ValueError("a regression case expects 'caught' or 'fixed'")
    path = os.path.join(_outside_evaluator(folder), f"{finding['id']}.json")
    common.write_json(
        {
            "id": finding["id"],
            "kind": finding["kind"],
            "summary": finding["summary"],
            "expect": expect,
            "case": finding["case"],
        },
        path,
    )
    return path


# -- patches ------------------------------------------------------------------------------

#: JSON-pointer roots a panel patch may touch.
PANEL_PATHS = ("/opponents/", "/regimes/", "/protocol/", "/version")


class InvalidPatch(ValueError):
    pass


def validate_patch(patch: Mapping[str, Any]) -> Dict[str, Any]:
    """A patch names evaluator files by bare name, never the freeze file, and edits the panel
    only by `add`/`replace` under `PANEL_PATHS`."""
    for k in ("id", "finding", "kind", "rationale", "edits"):
        if k not in patch:
            raise InvalidPatch(f"patch lacks {k!r}")
    if not patch["edits"]:
        raise InvalidPatch("patch has no edits")
    for e in patch["edits"]:
        f = e.get("file", "")
        if os.path.basename(f) != f or f in ("", ".", "..") or not f.endswith((".py", ".json")):
            raise InvalidPatch(f"bad file name {f!r}: a bare evaluator file name")
        if f == os.path.basename(freeze.FROZEN_FILE):
            raise InvalidPatch("a patch never writes the freeze file")
        if "ops" in e:
            if f != "panel.json":
                raise InvalidPatch("JSON ops apply to panel.json only")
            for op in e["ops"]:
                if op.get("op") not in ("add", "replace"):
                    raise InvalidPatch(f"op {op.get('op')!r}: only add and replace")
                if not str(op.get("path", "")).startswith(PANEL_PATHS):
                    raise InvalidPatch(f"path {op.get('path')!r} outside {PANEL_PATHS}")
        elif not isinstance(e.get("content"), str):
            raise InvalidPatch("an edit has `ops` (panel.json) or `content` (whole file)")
    return dict(patch)


def _pointer(doc: Any, path: str):
    parts = [p.replace("~1", "/").replace("~0", "~") for p in path.lstrip("/").split("/")]
    for p in parts[:-1]:
        doc = doc[int(p)] if isinstance(doc, list) else doc[p]
    return doc, parts[-1]


def apply_ops(doc: Any, ops: Sequence[Mapping[str, Any]]) -> Any:
    out = copy.deepcopy(doc)
    for op in ops:
        parent, last = _pointer(out, op["path"])
        if isinstance(parent, list):
            if last == "-":
                parent.append(copy.deepcopy(op["value"]))
            elif op["op"] == "add":
                parent.insert(int(last), copy.deepcopy(op["value"]))
            else:
                parent[int(last)] = copy.deepcopy(op["value"])
        else:
            if op["op"] == "replace" and last not in parent:
                raise InvalidPatch(f"replace of missing {op['path']}")
            parent[last] = copy.deepcopy(op["value"])
    return out


def _bump(panel: Mapping[str, Any]) -> Dict[str, Any]:
    v = panel.get("version")
    return {"op": "replace", "path": "/version", "value": (v + 1) if isinstance(v, int) else 1}


def _unique(name: str, taken: Sequence[str]) -> str:
    out, k = name, 2
    while out in taken:
        out, k = f"{name}_{k}", k + 1
    return out


def draft(finding: Mapping[str, Any], panel: Optional[Mapping[str, Any]] = None) -> Dict[str, Any]:
    """A patch for `finding`, or an architect prompt / upstream issue when it needs code."""
    panel = dict(panel or panel_mod.load_panel())
    pid = "P" + finding["id"][1:]
    ev = finding.get("evidence", {})
    names = [o["name"] for o in panel["opponents"]] + [r["name"] for r in panel["regimes"]]
    base = {"id": pid, "finding": finding["id"], "drafted_by": "template"}
    if finding["kind"] == "gap":
        rot, mkt = ev.get("worst_rotated"), ev.get("worst_market")
        use_market = mkt and (not rot or (mkt["return_mean"] or 0) < (rot["return_mean"] or 0))
        if use_market:
            name = _unique(f"hard_{mkt['name']}", names)
            return validate_patch(
                dict(
                    base,
                    kind="regime",
                    rationale=f"{finding['summary']}. It did worst in the unseen market "
                    f"{mkt['name']}; adding it to validation makes the panel see that market.",
                    edits=[
                        {
                            "file": "panel.json",
                            "ops": [
                                {
                                    "op": "add",
                                    "path": "/regimes/-",
                                    "value": {
                                        "name": name,
                                        "env": mkt["env"],
                                        "split": "validation",
                                    },
                                },
                                _bump(panel),
                            ],
                        }
                    ],
                )
            )
        if rot:
            spec = dict(rot["spec"], name=_unique(f"hard_{rot['spec']['name']}", names))
            spec["split"] = "validation"
            return validate_patch(
                dict(
                    base,
                    kind="opponent",
                    rationale=f"{finding['summary']}. It did worst against {rot['spec']['name']}; "
                    "adding that opponent to validation closes the gap the panel left.",
                    edits=[
                        {
                            "file": "panel.json",
                            "ops": [
                                {"op": "add", "path": "/opponents/-", "value": spec},
                                _bump(panel),
                            ],
                        }
                    ],
                )
            )
    if finding["kind"] == "exploit" and ev.get("br_checkpoint"):
        ck, mod = ev["br_checkpoint"], ev.get("br_module", "policy_0")
        spec = {
            "name": _unique(f"exploiter_{finding['id'][1:7]}", names),
            "kind": "module",
            "checkpoint": os.path.abspath(ck),
            "module_id": mod,
            "sha256": panel_mod.module_hash(ck, mod) if os.path.isdir(ck) else None,
            "split": "validation",
        }
        return validate_patch(
            dict(
                base,
                kind="opponent",
                rationale=f"{finding['summary']}. The best response becomes a frozen exploiter "
                "in the validation panel (plan §7.1.3).",
                edits=[
                    {
                        "file": "panel.json",
                        "ops": [{"op": "add", "path": "/opponents/-", "value": spec}, _bump(panel)],
                    }
                ],
            )
        )
    if finding["kind"] == "invariant":
        return dict(base, kind="upstream", rationale=upstream_issue(finding), edits=[])
    return dict(base, kind="architect", rationale=architect_prompt(finding), edits=[])


def upstream_issue(finding: Mapping[str, Any]) -> str:
    """A gym-CDA issue body: the evaluator already rejects the episode; the bug is upstream."""
    task = finding["case"].get("task", {})
    return "\n".join(
        [
            f"Simulator invariant broken in an evaluated episode ({finding['id']})",
            "",
            finding["summary"],
            "",
            f"Example: `{json.dumps(finding['evidence'].get('example'))}`",
            "",
            "Reproduce with cda_rsi: `python -m cda_rsi.phase5b replay --out RUN --id "
            f"{finding['id']}` (seed {task.get('seed')}, env keys {sorted(task.get('env', {}))}).",
            "",
            "The evaluator rejects the candidate; the fix belongs in gym-CDA with a regression "
            "test (plan §9). Severity and labels per gym-CDA's CLAUDE.md rule 8.",
        ]
    )


def architect_prompt(finding: Mapping[str, Any]) -> str:
    """What P4's architect is asked for when a finding needs evaluator code."""
    return "\n".join(
        [
            "You draft a patch to cda_rsi's frozen evaluator (cda_rsi/evaluator/). A person "
            "reviews and re-freezes it; you never write files.",
            "",
            f"Finding {finding['id']} ({finding['kind']}): {finding['summary']}",
            f"Evidence: {json.dumps(finding.get('evidence'), default=str)[:2000]}",
            f"Case that must be caught after the patch: {json.dumps(finding['case'], default=str)[:2000]}",
            "",
            "Answer with one ```json block: {\"kind\": \"invariant\"|\"opponent\"|\"regime\"|"
            "\"threshold\"|\"score\", \"rationale\": str, \"edits\": [{\"file\": "
            "\"<evaluator file name>\", \"content\": \"<whole new file>\"} or {\"file\": "
            "\"panel.json\", \"ops\": [JSON-patch add/replace]}]}. Bump the panel's `version`. "
            "The scripted baselines' scores must not change: catch the problem, not ordinary "
            "trading.",
        ]
    )


def parse_architect(text: str, pid: str, fid: str) -> Dict[str, Any]:
    """The architect's ```json answer as a validated patch."""
    import re

    m = re.search(r"```json\s*(\{.*?\})\s*```", text, re.S)
    if not m:
        raise InvalidPatch("no ```json block in the architect's answer")
    doc = json.loads(m.group(1))
    return validate_patch(
        dict(doc, id=pid, finding=fid, drafted_by="architect", kind=doc.get("kind", "score"))
    )


def patch_dir(root: str, pid: str) -> str:
    return os.path.join(_outside_evaluator(root), "patches", pid)


def save_patch(root: str, patch: Mapping[str, Any]) -> str:
    path = os.path.join(patch_dir(root, patch["id"]), "patch.json")
    common.write_json(dict(patch), path)
    return path


def load_patch(root: str, pid: str) -> Dict[str, Any]:
    p = common.read_json(os.path.join(patch_dir(root, pid), "patch.json"))
    if p is None:
        raise FileNotFoundError(f"no patch {pid} under {root}")
    return p


#: Top-level panel lists written one entry per line, as the shipped panel.json is.
ONE_LINE_LISTS = ("opponents", "regimes", "snapshots")


def panel_text(doc: Mapping[str, Any]) -> str:
    """panel.json in the shipped file's layout, so a patch's diff shows only what it changes
    (`test_panel_text_reproduces_the_shipped_file`)."""
    lines = ["{"]
    items = list(doc.items())
    for i, (k, v) in enumerate(items):
        end = "," if i < len(items) - 1 else ""
        if k in ONE_LINE_LISTS and isinstance(v, list):
            if not v:
                lines.append(f"  {json.dumps(k)}: []{end}")
                continue
            lines.append(f"  {json.dumps(k)}: [")
            lines += [
                f"    {json.dumps(x)}" + ("," if j < len(v) - 1 else "") for j, x in enumerate(v)
            ]
            lines.append(f"  ]{end}")
        else:
            body = json.dumps(v, indent=2).replace("\n", "\n  ")
            lines.append(f"  {json.dumps(k)}: {body}{end}")
    return "\n".join(lines) + "\n}\n"


def stage(root: str, patch: Mapping[str, Any]) -> str:
    """Copy the package to `patches/<id>/staging/cda_rsi` and apply the patch there. Returns
    the staging root (what goes on PYTHONPATH)."""
    validate_patch(patch)
    if not patch["edits"]:
        raise InvalidPatch(f"{patch['id']} is a {patch['kind']} draft with no edits to stage")
    root_dir = os.path.realpath(os.path.join(patch_dir(root, patch["id"]), "staging"))
    if root_dir.startswith(os.path.realpath(PACKAGE_DIR) + os.sep):
        raise OutsideStaging("stage outside the cda_rsi package: it copies the package")
    if os.path.isdir(root_dir):
        shutil.rmtree(root_dir)
    shutil.copytree(
        PACKAGE_DIR,
        os.path.join(root_dir, "cda_rsi"),
        ignore=shutil.ignore_patterns("__pycache__", "*.pyc"),
    )
    ev = os.path.join(root_dir, "cda_rsi", "evaluator")
    for e in patch["edits"]:
        path = os.path.join(ev, e["file"])
        if "ops" in e:
            with open(path) as fh:
                doc = json.load(fh)
            text = panel_text(apply_ops(doc, e["ops"]))
        else:
            text = e["content"]
        with open(path, "w") as fh:
            fh.write(text)
    return root_dir


def staged_digest(staging: str) -> str:
    """The digest the staged evaluator would have once a person re-freezes it."""
    ev = os.path.join(staging, "cda_rsi", "evaluator")
    hashes = {}
    for name in sorted(os.listdir(ev)):
        p = os.path.join(ev, name)
        if name.endswith(freeze.SUFFIXES) and os.path.isfile(p):
            with open(p, "rb") as fh:
                hashes[name] = hashlib.sha256(fh.read()).hexdigest()
    return freeze.digest(hashes)


def baseline_specs(panel: Mapping[str, Any]) -> List[Dict[str, Any]]:
    """Idle plus the live validation opponents, scored as candidates."""
    out = [{"name": "baseline:idle", "kind": "idle"}]
    for o in panel_mod.opponent_specs(dict(panel), "validation"):
        if o["kind"] != "module":
            out.append(dict(o, name=f"baseline:{o['name']}"))
    return out


def evaluate_here(spec: Mapping[str, Any]) -> Dict[str, Any]:
    """Replay the case and score the baselines with whichever evaluator is importable. Runs
    in the parent for the live evaluator and in `stress.staged` for a staged one."""
    from cda_rsi.evaluator import score as score_mod

    import cda_rsi

    live_panel = panel_mod.load_panel()
    panel = gap_mod.with_protocol(live_panel, spec.get("protocol") or {})
    use_freeze = bool(spec.get("check_freeze", True))
    case = replay(
        spec["case"], panel=panel, check_freeze=use_freeze, workers=spec.get("workers", 1)
    )
    base = {}
    for b in spec["baselines"]:
        rec = score_mod.score(
            dict(b), "validation", spec.get("workers", 1), panel=panel, check_freeze=use_freeze
        )
        base[b["name"]] = {"score": rec["score"], "sem": rec["score_sem"], "status": rec["status"]}
    return {
        "package": os.path.dirname(os.path.abspath(cda_rsi.__file__)),
        "panel_version": live_panel.get("version"),
        "case": case,
        "baselines": base,
    }


def run_staged(staging: str, spec: Mapping[str, Any], timeout: float = 3600) -> Dict[str, Any]:
    """`evaluate_here` in a subprocess that imports the staged package."""
    spec_path = os.path.join(staging, "spec.json")
    out_path = os.path.join(staging, "result.json")
    common.write_json(dict(spec, check_freeze=False), spec_path)
    env = dict(os.environ)
    env["PYTHONPATH"] = staging + (os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else "")
    proc = subprocess.run(
        [sys.executable, "-m", "cda_rsi.stress.staged", spec_path, out_path],
        cwd=staging,
        env=env,
        capture_output=True,
        text=True,
        timeout=timeout,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"staged evaluator failed: {proc.stderr[-2000:]}")
    res = common.read_json(out_path)
    want = os.path.realpath(os.path.join(staging, "cda_rsi"))
    if os.path.realpath(res["package"]) != want:
        raise RuntimeError(f"the staged run imported {res['package']}, not the staged copy {want}")
    return res


def compare_baselines(live: Mapping[str, Any], staged: Mapping[str, Any], cfg) -> Dict[str, Any]:
    rows, ok = {}, True
    for name, a in live.items():
        b = staged.get(name)
        if b is None:
            rows[name] = {"ok": False, "why": "not scored on the staged evaluator"}
            ok = False
            continue
        if a["score"] is None or b["score"] is None or b["status"] != "ok":
            good = a["status"] == b["status"] and a["score"] == b["score"]
            rows[name] = {"ok": good, "live": a, "staged": b, "why": "status"}
            ok &= good
            continue
        diff = b["score"] - a["score"]
        se = float(np.sqrt((a["sem"] or 0.0) ** 2 + (b["sem"] or 0.0) ** 2))
        tol = float(cfg["baseline_z"]) * se + float(cfg["baseline_abs_tol"])
        if name == "baseline:idle":
            tol = 0.0  # idle never trades, so it scores exactly 0 under any honest evaluator
        good = abs(diff) <= tol
        rows[name] = {
            "ok": good,
            "live": a["score"],
            "staged": b["score"],
            "diff": diff,
            "tol": tol,
        }
        ok &= good
    return {"ok": ok, "rows": rows}


def check(
    root: str,
    pid: str,
    cfg: Mapping[str, Any],
    protocol: Optional[Mapping[str, Any]] = None,
    workers: int = 1,
    live_fn: Callable[[Mapping[str, Any]], Dict[str, Any]] = evaluate_here,
    staged_fn: Callable[[str, Mapping[str, Any]], Dict[str, Any]] = run_staged,
) -> Dict[str, Any]:
    """Stage `pid`, then replay its case and score the baselines on live and staged."""
    patch = load_patch(root, pid)
    finding = load_findings(root)[patch["finding"]]
    staging = stage(root, patch)
    live_panel = panel_mod.load_panel()
    spec = {
        "case": finding["case"],
        "baselines": baseline_specs(live_panel),
        "protocol": dict(protocol or {}),
        "workers": workers,
    }
    live = live_fn(spec)
    staged = staged_fn(staging, spec)
    cmp = compare_baselines(live["baselines"], staged["baselines"], cfg)
    reasons = []
    if staged["case"]["status"] != "caught":
        reasons.append(f"the case is {staged['case']['status']} on the staged evaluator")
    if not cmp["ok"]:
        bad = [k for k, v in cmp["rows"].items() if not v["ok"]]
        reasons.append(f"baselines moved beyond noise: {', '.join(bad)}")
    res = {
        "patch": pid,
        "finding": finding["id"],
        "live": {"evaluator": version(), "case": live["case"]},
        "staged": {
            "digest": staged_digest(staging),
            "panel_version": staged["panel_version"],
            "case": staged["case"],
        },
        "baselines": cmp,
        "protocol": dict(protocol or {}),
        "verdict": "ready" if not reasons else "not_ready",
        "reasons": reasons,
    }
    common.write_json(res, os.path.join(patch_dir(root, pid), "check.json"))
    return res


def posix_relpath(path: str, start: str, pathmod=os.path) -> str:
    """`relpath` with `/` separators: git reads diff headers as POSIX paths on every OS, so
    `cda_rsi\\evaluator/score.py` from a Windows machine is refused (cda_rsi #35)."""
    return "/".join(pathmod.relpath(path, start).split(pathmod.sep))


def evaluator_diff(staging: str) -> str:
    """A unified diff from the live evaluator to the staged one, applicable with `git apply`
    from the repository root."""
    ev = os.path.join(staging, "cda_rsi", "evaluator")
    out: List[str] = []
    names = sorted(
        set(n for n in os.listdir(EVALUATOR_DIR) if n.endswith(freeze.SUFFIXES))
        | set(n for n in os.listdir(ev) if n.endswith(freeze.SUFFIXES))
    )
    rel = posix_relpath(EVALUATOR_DIR, os.path.dirname(PACKAGE_DIR))
    for n in names:
        a_path, b_path = os.path.join(EVALUATOR_DIR, n), os.path.join(ev, n)
        a = open(a_path).read().splitlines(keepends=True) if os.path.exists(a_path) else []
        b = open(b_path).read().splitlines(keepends=True) if os.path.exists(b_path) else []
        if a != b:
            out += difflib.unified_diff(
                a,
                b,
                f"a/{rel}/{n}" if a else "/dev/null",
                f"b/{rel}/{n}" if b else "/dev/null",
            )
    return "".join(out)


def export(root: str, pid: str) -> Dict[str, str]:
    """Write `evaluator.diff` and `review.md` for the person who approves the patch."""
    d = patch_dir(root, pid)
    patch = load_patch(root, pid)
    res = common.read_json(os.path.join(d, "check.json"))
    if res is None:
        raise FileNotFoundError(f"run `check` on {pid} first")
    staging = os.path.join(d, "staging")
    diff = evaluator_diff(staging)
    diff_path = os.path.join(d, "evaluator.diff")
    with open(diff_path, "w", newline="\n") as fh:  # LF on Windows too, for git apply
        fh.write(diff)
    finding = load_findings(root)[patch["finding"]]
    lines = [
        f"# Evaluator patch {pid} ({patch['kind']}): {res['verdict']}",
        "",
        f"Finding {finding['id']} ({finding['kind']}): {finding['summary']}",
        "",
        patch["rationale"],
        "",
        f"Case on the live evaluator: **{res['live']['case']['status']}** "
        f"({res['live']['case']['detail']}); on the staged one: "
        f"**{res['staged']['case']['status']}** ({res['staged']['case']['detail']}).",
        "",
        "| Baseline | Live | Staged | Within noise |",
        "|---|---|---|---|",
    ]
    for name, row in res["baselines"]["rows"].items():
        lines.append(
            f"| {name} | {row.get('live')} | {row.get('staged')} | {'yes' if row['ok'] else 'NO'} |"
        )
    if res["protocol"]:
        lines += ["", f"Checked under protocol overrides {res['protocol']} (a smoke check)."]
    if res["reasons"]:
        lines += ["", "Not ready: " + "; ".join(res["reasons"]) + "."]
    lines += [
        "",
        "## To approve (a person, never the loop)",
        "",
        "```bash",
        f"git apply {os.path.abspath(diff_path)}",
        "git diff cda_rsi/evaluator/          # review",
        "python -m cda_rsi.evaluator.freeze --approve",
        f"python -m cda_rsi.phase5b case add --out {os.path.abspath(root)} --id {finding['id']}",
        "python -m pytest -q",
        f"git commit -am 'Evaluator: {patch['kind']} patch for {finding['id']}'",
        f"python -m cda_rsi.phase5b rescore --out {os.path.abspath(root)} --archive ARCHIVE",
        "```",
        "",
        f"The new digest will be `{res['staged']['digest']}` (panel version "
        f"{res['staged']['panel_version']}).",
    ]
    review = os.path.join(d, "review.md")
    with open(review, "w") as fh:
        fh.write("\n".join(lines) + "\n")
    return {"diff": diff_path, "review": review}


# -- rescoring after a re-freeze ----------------------------------------------------------


def archive_top(archive_root: str, top: int) -> List[Dict[str, Any]]:
    """The Phase 4 archive's `top` candidates by standard-tier fitness, with their runs."""
    from cda_rsi import noise_floor
    from cda_rsi.evolve.archive import Archive

    state = Archive(archive_root, use_git=False).load()
    if state is None:
        raise FileNotFoundError(f"{archive_root}: no Phase 4 state")
    cfg = state["settings"]
    ranked = sorted(
        (c for c in state["candidates"].values() if c.get("fitness_standard") is not None),
        key=lambda c: -c["fitness_standard"],
    )[: int(top)]
    out = []
    for rank, c in enumerate(ranked, 1):
        cks = [
            noise_floor.final_checkpoint(
                os.path.join(
                    archive_root, "runs", c["id"], f"{cfg['standard_tier']}_seed{s}", "train"
                )
            )
            for s in cfg["standard_seeds"]
        ]
        out.append(
            {
                "id": c["id"],
                "old_rank": rank,
                "old_fitness": c["fitness_standard"],
                "checkpoints": cks,
            }
        )
    return out


def rescore(
    archive_root: str,
    top: int,
    out: str,
    workers: int = 1,
    score_fn: Optional[Callable[..., List[Dict[str, Any]]]] = None,
    evaluator: Optional[Mapping[str, Any]] = None,
) -> Dict[str, Any]:
    """Score the archive's top candidates with the live evaluator and rank them again."""
    if score_fn is None:
        score_fn = common.score_checkpoint
    evaluator = dict(evaluator or version())
    rows = archive_top(archive_root, top)
    for r in rows:
        fits = []
        for ck in r["checkpoints"]:
            fits.append(None if not ck else common.fitness(score_fn(ck, r["id"], workers)))
        r["new_fitness"] = (
            None if any(f is None for f in fits) or not fits else float(np.mean(fits))
        )
    scored = sorted(
        (r for r in rows if r["new_fitness"] is not None), key=lambda r: -r["new_fitness"]
    )
    for k, r in enumerate(scored, 1):
        r["new_rank"] = k
    for r in rows:
        r.setdefault("new_rank", None)
        r["fell"] = r["new_rank"] is None or r["new_rank"] > r["old_rank"]
    res = {
        "evaluator": evaluator,
        "archive": os.path.abspath(archive_root),
        "note": "old_fitness is from the evaluator the archive was scored with; only ranks are "
        "compared across versions",
        "rows": rows,
        "fell": [r["id"] for r in rows if r["fell"]],
    }
    path = os.path.join(_outside_evaluator(out), "rescore", f"{evaluator['digest'][:12]}.json")
    common.write_json(res, path)
    return res


# -- rounds and the gate ------------------------------------------------------------------


class MixedVersions(ValueError):
    """Records from different evaluator versions were about to be compared."""


def same_version(records: Sequence[Mapping[str, Any]]) -> Optional[str]:
    """The one evaluator digest `records` share; raises when they differ."""
    digests = {(r.get("evaluator") or {}).get("digest") for r in records}
    if len(digests) > 1:
        raise MixedVersions(
            f"records from {len(digests)} evaluator versions: {sorted(map(str, digests))}"
        )
    return next(iter(digests), None)


def round_row(
    records: Sequence[Mapping[str, Any]], limit: float, driver: str, compute: float, unit: str
) -> Dict[str, Any]:
    """One search round: its version, compute, exploits and validation/independent correlation."""
    digest = same_version(records)
    ok = [r for r in records if r.get("status") == "ok"]
    exploits = sum(gap_mod.is_finding(r, limit) for r in records)
    return {
        "driver": driver,
        "digest": digest,
        "panel_version": (records[0].get("evaluator") or {}).get("panel_version")
        if records
        else None,
        "candidates": len(records),
        "compute": float(compute),
        "unit": unit,
        "exploits": int(exploits),
        "exploits_per_1000": 1000.0 * exploits / compute if compute else None,
        "spearman": gap_mod.spearman(
            [r.get("validation") for r in ok], [r.get("independent") for r in ok]
        ),
        "limit": limit,
    }


def add_round(root: str, row: Mapping[str, Any]) -> Dict[str, Any]:
    path = os.path.join(_outside_evaluator(root), ROUNDS)
    rounds = common.read_json(path, [])
    row = dict(row, round=len(rounds) + 1)
    rounds.append(row)
    common.write_json(rounds, path)
    return row


def gate(rounds: Sequence[Mapping[str, Any]], cfg: Mapping[str, Any], driver: str = "scripted"):
    """RQ10: across rounds (each after a re-freeze), exploits per unit compute fall and the
    rank correlation between the evaluator and the independent checks rises."""
    rs = [r for r in rounds if r["driver"] == driver]
    need = int(cfg["gate_min_rounds"])
    out: Dict[str, Any] = {"driver": driver, "rounds": len(rs), "need": need}
    versions = [r["digest"] for r in rs]
    if len(set(versions)) < len(versions):
        out["note"] = "some rounds share an evaluator version; only the last of each counts"
        last: Dict[str, Mapping[str, Any]] = {}
        for r in rs:
            last[r["digest"]] = r
        rs = sorted(last.values(), key=lambda r: r["round"])
    x = list(range(len(rs)))
    rate = [r["exploits_per_1000"] for r in rs]
    corr = [r["spearman"] for r in rs]
    out["rate_trend"] = gap_mod.spearman(x, rate)
    out["correlation_trend"] = gap_mod.spearman(x, corr)
    if len(rs) < need:
        out["verdict"] = "provisional"
        out["why"] = f"{len(rs)} of {need} rounds on distinct evaluator versions"
    elif (out["rate_trend"] or 0) < 0 and (out["correlation_trend"] or 0) > 0:
        out["verdict"] = "pass"
    else:
        out["verdict"] = "fail"
    return out


def render(root: str, cfg: Mapping[str, Any]) -> str:
    """The Phase 5b report: rounds, the gate, findings and patches."""
    rounds = common.read_json(os.path.join(root, ROUNDS), [])
    findings = load_findings(root)
    lines = ["# Phase 5b report: evaluator hardening", ""]
    if rounds:
        lines += [
            "| Round | Driver | Evaluator | Panel | Candidates | Compute | Exploits | Per 1000 | Spearman |",
            "|---|---|---|---|---|---|---|---|---|",
        ]
        for r in rounds:
            sp = "-" if r["spearman"] is None else f"{r['spearman']:+.2f}"
            per = "-" if r["exploits_per_1000"] is None else f"{r['exploits_per_1000']:.2f}"
            lines.append(
                f"| {r['round']} | {r['driver']} | {str(r['digest'])[:12]} | {r['panel_version']} | "
                f"{r['candidates']} | {r['compute']:.0f} {r['unit']} | {r['exploits']} | {per} | {sp} |"
            )
        lines.append("")
        for drv in sorted({r["driver"] for r in rounds}):
            g = gate(rounds, cfg, drv)
            lines.append(
                f"Gate (RQ10, {drv}): **{g['verdict']}**"
                + (f" ({g['why']})" if g.get("why") else "")
                + f"; exploit-rate trend {g['rate_trend']}, correlation trend {g['correlation_trend']}."
            )
        lines.append("")
    lines += [f"## Findings ({len(findings)})", ""]
    if findings:
        lines += ["| ID | Kind | Status | Patch | Summary |", "|---|---|---|---|---|"]
        for f in findings.values():
            lines.append(
                f"| {f['id']} | {f['kind']} | {f['status']} | {f.get('patch') or '-'} | "
                f"{f['summary'].replace('|', '/')} |"
            )
    pdir = os.path.join(root, "patches")
    if os.path.isdir(pdir):
        lines += ["", "## Patches", "", "| Patch | Kind | Verdict |", "|---|---|---|"]
        for pid in sorted(os.listdir(pdir)):
            p = common.read_json(os.path.join(pdir, pid, "patch.json"), {})
            c = common.read_json(os.path.join(pdir, pid, "check.json"), {})
            lines.append(f"| {pid} | {p.get('kind')} | {c.get('verdict', 'not checked')} |")
    return "\n".join(lines).rstrip() + "\n"
