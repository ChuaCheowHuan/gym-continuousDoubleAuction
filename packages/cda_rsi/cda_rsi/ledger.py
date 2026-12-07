"""The arms ledger: every L0 arm judged on a panel's validation split, and a fresh-seed
replication before a candidate may spend the sealed test split.

    python -m cda_rsi.ledger show
    python -m cda_rsi.ledger add --arm D8 --decision fail --edge 0.0001 --source docs/l0.md
    python -m cda_rsi.ledger replicate --arm D8 --checkpoint CK --module policy_0 --salt 1 \\
        --workers 4 --out runs/D8/replication.json
    python -m cda_rsi.ledger ready --arm D8

Why: the seed plan (`seedplan.py`) bounds the error of one arm's test. It says nothing about how
many arms were tried before it. Panel version 5's validation cells have judged ten arms (D0 to
D7, D6-noaux, D3 capped), and the markets, thresholds and charges of later arms were chosen after
reading earlier arms' cell tables. The more arms are judged on the same cells, the likelier one
passes by luck. Panel version 4 showed the cost: A5 with a 20-lot cap passed look 2 on
validation and lost on the sealed test (-0.0725%, 0 of 30 rows).

The rule. Before `--unseal-test`, the candidate must
1. hold a validation pass in the ledger (the seed plan said `pass`, or it is a public rule whose
   gate check passed), and
2. pass the sanity gate again on the validation regimes and opponents with **fresh episode
   seeds** (`replicate`): the frozen panel with its `base_seed` replaced by one drawn from a
   salt no earlier replication used, the candidate, passive and random all scored on those
   seeds, at alpha 0.05 / k, where k is the number of arms the ledger holds for that panel
   version (Bonferroni across the arms tried, Holm across the two baselines as the gate does).

`ready` checks both and exits 0 or 1. The evaluator itself is unchanged (its code is verified
before every replication score), so the rule is a step of the runbook, not enforced inside
`score --unseal-test`: doing that would mean a re-freeze, which is Huan's call.

The ledger file is `docs/results/arms_ledger.json` (`CDA_RSI_LEDGER` overrides it). It only
grows: entries are appended, never edited (CLAUDE.md rule 6).
"""

from __future__ import annotations

import argparse
import copy
import json
import os
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Sequence

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_LEDGER = os.path.join(os.path.dirname(HERE), "docs", "results", "arms_ledger.json")
FAMILY_ALPHA = 0.05
DECISIONS = ("pass", "more", "fail")
#: A validation pass the ledger accepts: the seed plan's `pass`.
PASSING = ("pass",)


def ledger_file() -> str:
    return os.environ.get("CDA_RSI_LEDGER", DEFAULT_LEDGER)


def _utc() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def load(path: Optional[str] = None) -> Dict[str, Any]:
    path = path or ledger_file()
    if not os.path.exists(path):
        return {"arms": [], "replications": []}
    with open(path) as fh:
        data = json.load(fh)
    data.setdefault("arms", [])
    data.setdefault("replications", [])
    return data


def save(data: Dict[str, Any], path: Optional[str] = None) -> None:
    path = path or ledger_file()
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w") as fh:
        json.dump(data, fh, indent=2)
        fh.write("\n")


# --- arms -----------------------------------------------------------------------------------


def arms_on(data: Dict[str, Any], panel_version: int) -> List[Dict[str, Any]]:
    return [a for a in data["arms"] if int(a["panel_version"]) == int(panel_version)]


def tried(data: Dict[str, Any], panel_version: int) -> int:
    """k: how many distinct arms were judged on this panel version's validation split."""
    return len({a["arm"] for a in arms_on(data, panel_version)})


def alpha_for(data: Dict[str, Any], panel_version: int, family: float = FAMILY_ALPHA) -> float:
    """The replication's alpha: the family's, split over every arm tried on this panel."""
    return family / max(1, tried(data, panel_version))


def add_arm(
    data: Dict[str, Any],
    arm: str,
    panel_version: int,
    decision: str,
    digest: Optional[str] = None,
    edge: Optional[float] = None,
    seeds: Optional[int] = None,
    source: Optional[str] = None,
    note: Optional[str] = None,
    date: Optional[str] = None,
) -> Dict[str, Any]:
    """Append one judgement of `arm` on a panel's validation split. An arm judged again (look 2)
    gets a second entry; it still counts once in k."""
    if decision not in DECISIONS:
        raise ValueError(f"decision must be one of {DECISIONS}, got {decision!r}")
    entry = {
        "arm": arm,
        "panel_version": int(panel_version),
        "digest": digest,
        "decision": decision,
        "edge": edge,
        "seeds": seeds,
        "source": source,
        "note": note,
        "date": date or _utc()[:10],
    }
    data["arms"].append(entry)
    return entry


# --- replication ----------------------------------------------------------------------------


def fresh_base_seed(base_seed: int, salt: int) -> int:
    """A base seed for the panel's cell seeds that no earlier score used. Salt 0 is the panel's
    own seed and is refused."""
    if int(salt) < 1:
        raise ValueError("salt must be 1 or more (0 would replay the panel's own seeds)")
    state = np.random.SeedSequence([int(base_seed), 0x5EED, int(salt)]).generate_state(1)[0]
    return int(state) & 0x7FFFFFFF


def salted_panel(panel: Dict[str, Any], salt: int) -> Dict[str, Any]:
    out = copy.deepcopy(panel)
    base = int(panel["protocol"]["base_seed"])
    out["protocol"]["base_seed"] = fresh_base_seed(base, salt)
    out["protocol"]["replication_salt"] = int(salt)
    return out


def used_salts(data: Dict[str, Any], panel_version: int) -> List[int]:
    return sorted(
        int(r["salt"]) for r in data["replications"] if int(r["panel_version"]) == panel_version
    )


def replicate(
    arm: str,
    candidate: Dict[str, Any],
    salt: int,
    workers: int = 1,
    data: Optional[Dict[str, Any]] = None,
    panel: Optional[Dict[str, Any]] = None,
    score_fn=None,
) -> Dict[str, Any]:
    """Score `candidate`, passive and random on the validation split with fresh seeds and apply
    the sanity gate at the ledger's alpha. Returns the result; the caller records it."""
    from cda_rsi import sanity_gate
    from cda_rsi.evaluator import panel as panel_mod

    data = data if data is not None else load()
    panel = panel or panel_mod.load_panel()
    version = int(panel.get("version") or 0)
    if not any(a["arm"] == arm for a in arms_on(data, version)):
        raise ValueError(
            f"{arm!r} has no validation entry for panel version {version}: add it first, so it "
            "counts among the arms tried"
        )
    if int(salt) in used_salts(data, version):
        raise ValueError(f"salt {salt} was already used on panel version {version}: not fresh")
    if score_fn is None:
        from cda_rsi.evaluator.score import score as score_fn
    salted = salted_panel(panel, salt)
    split = sanity_gate.SPLIT

    def run(spec):
        return sanity_gate._slim(score_fn(spec, split, workers, panel=salted))

    base = {n: run(spec) for n, spec in sanity_gate.BASELINES.items()}
    rec = run(candidate)
    alpha = alpha_for(data, version)
    result = sanity_gate.decide(rec, base, alpha=alpha)
    return {
        "arm": arm,
        "panel_version": version,
        "salt": int(salt),
        "base_seed": salted["protocol"]["base_seed"],
        "arms_tried": tried(data, version),
        "alpha": alpha,
        "passed": bool(result["passed"]),
        "edge_vs_passive": result["tests"]["passive"]["diff"],
        "p_vs_passive": result["tests"]["passive"]["p"],
        "edge_vs_random": result["tests"]["random"]["diff"],
        "p_vs_random": result["tests"]["random"]["p"],
        "no_harm": (result["no_harm"] or {}).get("diff"),
        "no_harm_held": bool((result["no_harm"] or {"held": True})["held"]),
        "candidate_ok": bool(result["candidate_ok"]),
        "digest": result["digest"],
        "candidate": candidate,
        "utc": _utc(),
        "decision": result,
    }


def record_replication(data: Dict[str, Any], result: Dict[str, Any]) -> Dict[str, Any]:
    entry = {k: v for k, v in result.items() if k != "decision"}
    data["replications"].append(entry)
    return entry


def holds_at(rep: Dict[str, Any], alpha: float) -> bool:
    """Whether a recorded replication still passes the gate at `alpha` (Holm over the two
    baselines, as `sanity_gate.decide`)."""
    from cda_rsi.evaluator.stats import holm

    if not (rep.get("passed") and rep.get("candidate_ok", True) and rep.get("no_harm_held")):
        return False
    diffs = [rep.get("edge_vs_passive"), rep.get("edge_vs_random")]
    if any(d is None or d <= 0 for d in diffs):
        return False
    return all(holm([rep.get("p_vs_passive"), rep.get("p_vs_random")], alpha))


def ready(data: Dict[str, Any], arm: str, panel_version: int) -> Dict[str, Any]:
    """May `arm` spend the sealed test split of this panel version?"""
    entries = [a for a in arms_on(data, panel_version) if a["arm"] == arm]
    validated = any(a["decision"] in PASSING for a in entries)
    alpha = alpha_for(data, panel_version)
    reps = [
        r for r in data["replications"] if r["arm"] == arm and r["panel_version"] == panel_version
    ]
    # A replication counts only at the alpha the ledger holds now: arms added since lower it.
    good = [r for r in reps if holds_at(r, alpha)]
    reasons = []
    if not entries:
        reasons.append(f"no validation entry for {arm} on panel version {panel_version}")
    elif not validated:
        reasons.append("no validation pass (the seed plan never said pass)")
    if not good:
        reasons.append(
            f"no passing fresh-seed replication at alpha {alpha:.4g} "
            f"({tried(data, panel_version)} arms tried)"
        )
    return {
        "arm": arm,
        "panel_version": panel_version,
        "ready": not reasons,
        "alpha": alpha,
        "arms_tried": tried(data, panel_version),
        "replications": len(reps),
        "reasons": reasons,
    }


# --- command line ---------------------------------------------------------------------------


def _pct(v: Optional[float]) -> str:
    return "-" if v is None else f"{v:+.4%}"


def render(data: Dict[str, Any]) -> str:
    lines = []
    for version in sorted({int(a["panel_version"]) for a in data["arms"]}):
        k = tried(data, version)
        lines.append(
            f"Panel version {version}: {k} arms tried, replication alpha "
            f"{alpha_for(data, version):.4g}"
        )
        lines.append("| Arm | Decision | Edge | Seeds | Date | Source |")
        lines.append("|---|---|---|---|---|---|")
        for a in arms_on(data, version):
            lines.append(
                f"| {a['arm']} | {a['decision']} | {_pct(a.get('edge'))} | "
                f"{a.get('seeds') or '-'} | {a.get('date') or '-'} | {a.get('source') or '-'} |"
            )
        reps = [r for r in data["replications"] if int(r["panel_version"]) == version]
        for r in reps:
            lines.append(
                f"  replication {r['arm']} salt {r['salt']}: "
                f"{'pass' if r['passed'] else 'fail'}, edge {_pct(r['edge_vs_passive'])} "
                f"p {r['p_vs_passive']}, no-harm {_pct(r['no_harm'])}, alpha {r['alpha']:.4g}"
            )
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def _current_version() -> int:
    from cda_rsi.evaluator import panel as panel_mod

    return int(panel_mod.load_panel().get("version") or 0)


def main(argv: Optional[Sequence[str]] = None) -> int:
    p = argparse.ArgumentParser(prog="python -m cda_rsi.ledger", description=__doc__.split("\n")[0])
    p.add_argument("--ledger", default=None, help="the ledger file (default docs/results/...)")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("show", help="every arm judged, per panel version, and k")
    a = sub.add_parser("add", help="append one arm's validation judgement")
    a.add_argument("--arm", required=True)
    a.add_argument("--decision", required=True, choices=DECISIONS)
    a.add_argument("--panel-version", type=int, default=None, help="default: the shipped panel")
    a.add_argument("--digest", default=None)
    a.add_argument("--edge", type=float, default=None, help="mean edge score, as a fraction")
    a.add_argument("--seeds", type=int, default=None)
    a.add_argument("--source", default=None)
    a.add_argument("--note", default=None)
    r = sub.add_parser("replicate", help="the gate again on fresh validation seeds")
    r.add_argument("--arm", required=True)
    r.add_argument("--salt", type=int, required=True, help="1 or more, unused on this panel")
    r.add_argument("--checkpoint", default=None)
    r.add_argument("--module", default="policy_0")
    r.add_argument("--spec", default=None, help="a policy spec JSON instead of a checkpoint")
    r.add_argument("--workers", type=int, default=1)
    r.add_argument("--out", default=None, help="also write the full result here")
    y = sub.add_parser("ready", help="may this arm spend the sealed test split?")
    y.add_argument("--arm", required=True)
    y.add_argument("--panel-version", type=int, default=None)
    args = p.parse_args(argv)

    path = args.ledger or ledger_file()
    data = load(path)
    if args.cmd == "show":
        print(render(data), end="")
        return 0
    if args.cmd == "add":
        version = args.panel_version or _current_version()
        entry = add_arm(
            data,
            args.arm,
            version,
            args.decision,
            digest=args.digest,
            edge=args.edge,
            seeds=args.seeds,
            source=args.source,
            note=args.note,
        )
        save(data, path)
        print(json.dumps(entry))
        print(f"panel version {version}: {tried(data, version)} arms tried")
        return 0
    if args.cmd == "replicate":
        if bool(args.checkpoint) == bool(args.spec):
            raise SystemExit("give exactly one of --checkpoint and --spec")
        if args.spec:
            with open(args.spec) as fh:
                candidate = json.load(fh)
        else:
            from cda_rsi.sanity_gate import module_spec

            candidate = module_spec(args.checkpoint, args.module)
        result = replicate(args.arm, candidate, args.salt, args.workers, data=data)
        record_replication(data, result)
        save(data, path)
        if args.out:
            os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
            with open(args.out, "w") as fh:
                json.dump(result, fh, indent=2, default=str)
        print(
            f"{args.arm} salt {args.salt}: {'PASS' if result['passed'] else 'fail'} at alpha "
            f"{result['alpha']:.4g} ({result['arms_tried']} arms tried); edge "
            f"{_pct(result['edge_vs_passive'])} p {result['p_vs_passive']}, no-harm "
            f"{_pct(result['no_harm'])}"
        )
        return 0 if result["passed"] else 1
    if args.cmd == "ready":
        version = args.panel_version or _current_version()
        res = ready(data, args.arm, version)
        print(
            ("READY: " if res["ready"] else "NOT READY: ")
            + (
                "validation pass and a fresh-seed replication"
                if res["ready"]
                else "; ".join(res["reasons"])
            )
        )
        return 0 if res["ready"] else 1
    return 2


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
