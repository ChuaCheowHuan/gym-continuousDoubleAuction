"""The sanity gate: no loop above L0 runs until an L0 agent beats doing nothing and trading at
random under the frozen evaluator.

    python -m cda_rsi.sanity_gate baselines --workers 4
    python -m cda_rsi.sanity_gate check  --checkpoint CK --module policy_0 --workers 4
    python -m cda_rsi.sanity_gate status
    python -m cda_rsi.sanity_gate calibrate --workers 4
    python -m cda_rsi.sanity_gate curve  --run RUN_DIR --out OUT --workers 4 [--watch]

Why: a design review found the base L0 agent losing about 1.2% at settlement, no better than a
random trader, while a seat that never trades scores 0. A curriculum, a learner search or code
evolution built on that agent would be improving a policy that is worse than doing nothing, and
its gains would be measured against the wrong floor.

The rule (`decide`). The candidate, the passive seat (the evaluator's `idle`) and the random
trader (`random`) are scored on the validation split of the frozen evaluator, so all three play
the same cells with the same seeds. The candidate passes when its record is `ok` (no invariant
hits) and, against each baseline, its cell means over the panel's `edge` cells are higher on
average and a one-sided paired t-test over those cells separates them after Holm's correction for
the two baselines; and over the `no_harm` cells its mean is at most the panel's `no_harm_margin`
below passive (panel version 4; an older record has no roles and every cell is an edge cell).
The score is the evaluator's: liquidation value in the closed regimes, settlement at the
fundamental in the exogenous ones, never the mark.

`calibrate` checks the panel itself: a known public rule (the validation market maker under panel
version 4; the dial-market predictor, `--baseline predictor`, under version 5) must pass clearly
and the random trader must not, or no agent could pass it either (docs/sanity_gate.md).

A pass is stored in the gate file (`CDA_RSI_SANITY_GATE`, default `~/.cda_rsi/sanity_gate.json`)
with the evaluator digest it was measured under. `require` is called by every loop above L0
before it trains or searches, and refuses unless the file holds a pass under the evaluator as it
is now: re-freezing the evaluator closes the gate until an agent passes again.

Gated: Phase 2 `run` (L1), Phase 6b `build` (feeds L1), Phase 3 `tune`, `run`, `pbt`, `meta`,
`league` (L2), Phase 3b `search`, `pbt`, `gate` (loop 1, inside L2), Phase 4 `run` (L3) and
Phase 5c `tune`, `replay-tune` (loop 5, which tunes around the L0 alpha). Not gated: scoring and
reports, L0 training itself (`noise_floor`, gym-CDA), Phase 1, calibration (loop 2, the market),
red-teaming and evaluator hardening (Phase 5, 5b) and Phase 7, which has its own promotion gate.

`CDA_RSI_SANITY_GATE_OVERRIDE=<reason>` lets a gated command run anyway, for checking a pipeline
on a toy budget; each use is appended to `CDA_RSI_SANITY_GATE_LOG` (default
`~/.cda_rsi/sanity_gate_overrides.jsonl`), like the sealed test split's access log.

`curve` scores every saved checkpoint of a long L0 run against the same two baselines, which is
how to see whether more compute alone gets L0 past the gate.
"""

from __future__ import annotations

import argparse
import datetime as _dt
import glob
import json
import os
import re
import sys
import time
from typing import Any, Dict, List, Optional, Sequence

import numpy as np

BASELINES = {
    "passive": {"name": "passive", "kind": "idle"},
    "random": {"name": "random", "kind": "random"},
}
ALPHA = 0.05
SPLIT = "validation"
#: The do-no-harm margin for records that do not carry one (panel version 3 and earlier have no
#: `no_harm` cells, so it is never used for them).
NO_HARM_MARGIN = 1e-4


class SanityGateClosed(RuntimeError):
    """A loop above L0 was started before any agent passed the sanity gate."""


def gate_file() -> str:
    return os.path.expanduser(os.environ.get("CDA_RSI_SANITY_GATE", "~/.cda_rsi/sanity_gate.json"))


def override_log() -> str:
    return os.path.expanduser(
        os.environ.get("CDA_RSI_SANITY_GATE_LOG", "~/.cda_rsi/sanity_gate_overrides.jsonl")
    )


def _utc() -> str:
    return _dt.datetime.now(_dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


# --- the rule -------------------------------------------------------------------------------


def role(cell: Dict[str, Any]) -> str:
    """A cell's role: `edge` (carries information) or `no_harm`. Records from panel version 3
    and earlier have no roles, and every cell counts as `edge`, as the gate always did."""
    return cell.get("role", "edge")


def _cell_means(record: Dict[str, Any], which: Optional[str] = None) -> Dict[tuple, float]:
    return {
        (c["opponent"], c["regime"]): float(c["return_mean"])
        for c in record["cells"]
        if which is None or role(c) == which
    }


def paired_test(
    candidate: Dict[str, Any], baseline: Dict[str, Any], which: Optional[str] = "edge"
) -> Dict[str, Any]:
    """Candidate minus baseline over the cells both played (by default the `edge` cells):
    mean, wins and a one-sided p."""
    from scipy import stats as st

    a, b = _cell_means(candidate, which), _cell_means(baseline, which)
    keys = sorted(set(a) & set(b))
    if set(a) != set(b):
        raise ValueError("candidate and baseline were scored on different cells")
    d = np.array([a[k] - b[k] for k in keys])
    p: Optional[float]
    if d.size < 2:
        p = None
    elif np.ptp(d) <= 1e-12 * max(1.0, abs(float(d.mean()))):
        # Every cell moved by the same amount: no spread to test against.
        p = 0.0 if d.mean() > 0 else 1.0
    else:
        p = float(st.ttest_1samp(d, 0.0, alternative="greater").pvalue)
    return {
        "diff": float(d.mean()) if d.size else None,
        "wins": int((d > 0).sum()),
        "cells": int(d.size),
        "p": p,
    }


def no_harm(candidate: Dict[str, Any], passive: Dict[str, Any]) -> Dict[str, Any]:
    """The do-no-harm check (panel version 4): over the `no_harm` cells, the candidate's mean
    minus passive's is at least `-no_harm_margin`. No such cells: nothing to check, it holds."""
    a, b = _cell_means(candidate, "no_harm"), _cell_means(passive, "no_harm")
    if set(a) != set(b):
        raise ValueError("candidate and passive were scored on different no-harm cells")
    margin = candidate.get("no_harm_margin")
    margin = NO_HARM_MARGIN if margin is None else float(margin)
    if not a:
        return {"cells": 0, "diff": None, "margin": margin, "held": True}
    diff = float(np.mean([a[k] - b[k] for k in a]))
    return {"cells": len(a), "diff": diff, "margin": margin, "held": bool(diff >= -margin)}


def decide(
    candidate: Dict[str, Any], baselines: Dict[str, Dict[str, Any]], alpha: float = ALPHA
) -> Dict[str, Any]:
    """Whether `candidate` beats every baseline record on the edge cells and does no harm on
    the no-harm cells; all records from one evaluator."""
    from cda_rsi.evaluator import stats

    digests = {r["evaluator"]["digest"] for r in [candidate, *baselines.values()]}
    if len(digests) != 1:
        raise ValueError(f"records come from different evaluators: {sorted(map(str, digests))}")
    names = sorted(baselines)
    tests = {n: paired_test(candidate, baselines[n]) for n in names}
    separated = stats.holm([tests[n]["p"] for n in names], alpha)
    for n, sep in zip(names, separated):
        tests[n]["separated"] = bool(sep)
        tests[n]["beaten"] = bool(sep and (tests[n]["diff"] or 0.0) > 0)
    harm = no_harm(candidate, baselines["passive"]) if "passive" in baselines else None
    ok = candidate["status"] == "ok"
    # A seat that reads the hidden fundamental (the oracle) is a ceiling, not a candidate.
    hidden = bool(candidate.get("reads_hidden_state"))
    beaten = all(t["beaten"] for t in tests.values())
    return {
        "passed": bool(ok and not hidden and beaten and (harm is None or harm["held"])),
        "candidate_ok": ok,
        "reads_hidden_state": hidden,
        "alpha": alpha,
        "tests": tests,
        "no_harm": harm,
        "score": candidate["score"],
        "baseline_scores": {n: baselines[n]["score"] for n in names},
        "edge_score": role_score(candidate, "edge"),
        "baseline_edge_scores": {n: role_score(baselines[n], "edge") for n in names},
        "exo_score": exo_score(candidate),
        "baseline_exo_scores": {n: exo_score(baselines[n]) for n in names},
        "digest": candidate["evaluator"]["digest"],
    }


def exo_score(record: Dict[str, Any]) -> Optional[float]:
    """The mean over the exogenous-market cells (regimes named `exo_*`)."""
    vals = [c["return_mean"] for c in record["cells"] if c["regime"].startswith("exo_")]
    return float(np.mean(vals)) if vals else None


def role_score(record: Dict[str, Any], which: str) -> Optional[float]:
    vals = [c["return_mean"] for c in record["cells"] if role(c) == which]
    return float(np.mean(vals)) if vals else None


# --- scoring --------------------------------------------------------------------------------


def _slim(record: Dict[str, Any]) -> Dict[str, Any]:
    keep = ("evaluator", "candidate", "split", "status", "score", "score_sem", "marked_score")
    out = {k: record[k] for k in keep}
    for k in ("edge_score", "no_harm_score", "no_harm_margin", "reads_hidden_state"):
        if k in record:
            out[k] = record[k]
    out["cells"] = [
        {
            k: c[k]
            for k in (
                "opponent",
                "regime",
                "role",
                "return_mean",
                "return_sem",
                "marked_return_mean",
            )
            if k in c
        }
        for c in record["cells"]
    ]
    out["invariant_hits"] = record["invariants"]["hits"]
    out["activity"] = record.get("activity", {})
    return out


def score_baselines(workers: int, cache: Optional[str] = None) -> Dict[str, Dict[str, Any]]:
    """The two baseline records under the current evaluator, read from `cache` when it holds
    records under the same digest."""
    from cda_rsi.evaluator import freeze
    from cda_rsi.evaluator.score import score

    digest = freeze.verify()
    if cache and os.path.exists(cache):
        with open(cache) as fh:
            cached = json.load(fh)
        if all(cached.get(n, {}).get("evaluator", {}).get("digest") == digest for n in BASELINES):
            return {n: cached[n] for n in BASELINES}
    out = {n: _slim(score(spec, SPLIT, workers)) for n, spec in BASELINES.items()}
    if cache:
        os.makedirs(os.path.dirname(os.path.abspath(cache)), exist_ok=True)
        with open(cache, "w") as fh:
            json.dump(out, fh, indent=2, default=str)
    return out


def module_spec(checkpoint: str, module_id: str, name: Optional[str] = None) -> Dict[str, Any]:
    return {
        "name": name or f"{os.path.basename(os.path.normpath(checkpoint))}:{module_id}",
        "kind": "module",
        "checkpoint": os.path.abspath(checkpoint),
        "module_id": module_id,
    }


def check(
    checkpoint: str,
    module_id: str,
    workers: int,
    baselines_cache: Optional[str] = None,
    write_gate: bool = True,
) -> Dict[str, Any]:
    """Score one trained module against both baselines; store it in the gate file if it passes."""
    from cda_rsi.evaluator import panel as panel_mod
    from cda_rsi.evaluator.score import score

    base = score_baselines(workers, baselines_cache)
    rec = _slim(score(module_spec(checkpoint, module_id), SPLIT, workers))
    result = decide(rec, base)
    result.update(
        {
            "utc": _utc(),
            "candidate": rec["candidate"],
            "module_sha256": panel_mod.module_hash(checkpoint, module_id),
            "gym_cda": rec["evaluator"].get("gym_cda"),
        }
    )
    if result["passed"] and write_gate:
        path = gate_file()
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as fh:
            json.dump(result, fh, indent=2, default=str)
    return result


# --- calibration ----------------------------------------------------------------------------

#: The public rule the panel must let pass (panel version 4): the validation market maker.
CALIBRATION_RULE = "mm_tight"
#: How clearly it must pass: its edge-cell p against passive.
CALIBRATION_P = 0.01


def calibration(
    rule: Dict[str, Any], base: Dict[str, Dict[str, Any]], p_max: float = CALIBRATION_P
) -> Dict[str, Any]:
    """Whether the panel can say yes and no. Run before a panel is frozen; a panel that fails
    cannot pass any agent.

    - `rule_separates`: a known public rule (`rule`, a slim record) beats both baselines on
      the edge cells, with its p against passive below `p_max`;
    - `gate_reachable`: the same rule sitting out the no-harm cells (its edge cells, passive's
      no-harm cells) passes the whole gate, so a policy that tells the markets apart can pass;
    - `random_fails`: the random trader neither beats passive on the edge cells nor holds the
      do-no-harm check.

    The rule's own no-harm result is reported, not required: a scripted market maker quotes in
    every market, and knowing where not to is what the gate asks of a learned policy."""
    res = decide(rule, base)
    reach_rec = dict(
        rule,
        cells=[
            c if role(c) == "edge" else dict(c, return_mean=float(p["return_mean"]))
            for c, p in zip(
                sorted(rule["cells"], key=lambda c: (c["opponent"], c["regime"])),
                sorted(base["passive"]["cells"], key=lambda c: (c["opponent"], c["regime"])),
            )
        ],
    )
    reach = decide(reach_rec, base)
    rand = paired_test(base["random"], base["passive"])
    rand_harm = no_harm(base["random"], base["passive"])
    checks = {
        "rule_separates": bool(
            all(t["beaten"] for t in res["tests"].values())
            and (res["tests"]["passive"]["p"] if res["tests"]["passive"]["p"] is not None else 1.0)
            < p_max
        ),
        "gate_reachable": bool(reach["passed"]),
        "random_fails": not bool((rand["diff"] or 0.0) > 0 and (rand["p"] or 1.0) < ALPHA)
        and not (rand_harm["cells"] and rand_harm["held"]),
    }
    return {
        "calibrated": all(checks.values()),
        "checks": checks,
        "p_max": p_max,
        "rule": rule["candidate"],
        "rule_result": res,
        "rule_sitting_out_no_harm": reach,
        "random_vs_passive": rand,
        "random_no_harm": rand_harm,
        "digest": rule["evaluator"]["digest"],
    }


def calibrate(
    workers: int,
    rule_name: str = CALIBRATION_RULE,
    baselines_cache: Optional[str] = None,
    p_max: float = CALIBRATION_P,
    rule_spec: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Score the panel's validation opponent `rule_name`, or a public baseline seat given as
    `rule_spec` (panel version 5 is calibrated on the dial-market predictor), as a candidate
    and run `calibration`."""
    from cda_rsi.evaluator import baselines as seats
    from cda_rsi.evaluator import panel as panel_mod
    from cda_rsi.evaluator.score import score

    if rule_spec is not None:
        if rule_spec.get("kind") in seats.HIDDEN:
            raise ValueError("a rule that reads the hidden state cannot calibrate the panel")
        spec = dict(rule_spec)
    else:
        specs = {o["name"]: o for o in panel_mod.opponent_specs(panel_mod.load_panel(), SPLIT)}
        if rule_name not in specs:
            raise ValueError(f"no validation opponent {rule_name!r}; known: {sorted(specs)}")
        spec = {k: v for k, v in specs[rule_name].items() if k != "split"}
    base = score_baselines(workers, baselines_cache)
    return dict(calibration(_slim(score(spec, SPLIT, workers)), base, p_max), utc=_utc())


# --- the gate -------------------------------------------------------------------------------


def status() -> Dict[str, Any]:
    """The gate file and whether it opens the gate under the current evaluator."""
    from cda_rsi.evaluator import freeze

    path = gate_file()
    digest = freeze.verify()
    if not os.path.exists(path):
        return {"open": False, "reason": f"no agent has passed: {path} does not exist"}
    with open(path) as fh:
        rec = json.load(fh)
    if not rec.get("passed"):
        return {"open": False, "reason": f"{path} does not record a pass", "record": rec}
    if rec.get("digest") != digest:
        return {
            "open": False,
            "reason": f"the pass was measured under evaluator {str(rec.get('digest'))[:8]}, "
            f"and the evaluator is now {digest[:8]}: an agent has to pass again",
            "record": rec,
        }
    return {"open": True, "reason": "passed under the current evaluator", "record": rec}


def require(what: str) -> None:
    """Refuse to start `what`, a loop above L0, unless an agent has passed the gate."""
    reason = os.environ.get("CDA_RSI_SANITY_GATE_OVERRIDE", "").strip()
    if reason:
        path = override_log()
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "a") as fh:
            fh.write(json.dumps({"utc": _utc(), "what": what, "reason": reason}) + "\n")
        print(
            f"WARNING: sanity gate overridden for {what!r} ({reason}); logged to {path}",
            file=sys.stderr,
            flush=True,
        )
        return
    st = status()
    if not st["open"]:
        raise SanityGateClosed(
            f"{what} is a loop above L0 and the sanity gate is closed: {st['reason']}. "
            "An L0 agent must first beat both the passive and the random baseline under the "
            "frozen evaluator (python -m cda_rsi.sanity_gate check --checkpoint CK --module M)."
        )


def guard(what: str) -> int:
    """`require` for a command line: 0 to go on, 3 (with the reason on stderr) to stop."""
    try:
        require(what)
    except SanityGateClosed as e:
        print(f"refused: {e}", file=sys.stderr, flush=True)
        return 3
    return 0


# --- the learning curve ---------------------------------------------------------------------

_ITER = re.compile(r"iter_(\d+)$")


def checkpoints(run_dir: str) -> List[tuple]:
    """`(iteration, path)` of every `iter_*` checkpoint under `run_dir`, in order."""
    found = []
    for path in glob.glob(os.path.join(run_dir, "**", "chkpt", "iter_*"), recursive=True):
        m = _ITER.search(os.path.normpath(path))
        if m and os.path.exists(os.path.join(path, "league_state.json")):
            found.append((int(m.group(1)), path))
    return sorted(found)


def env_steps(run_dir: str) -> Dict[int, int]:
    """Iteration -> env steps sampled so far, from gym-CDA's progress.jsonl."""
    out: Dict[int, int] = {}
    for path in glob.glob(os.path.join(run_dir, "**", "progress.jsonl"), recursive=True):
        with open(path) as fh:
            for line in fh:
                try:
                    row = json.loads(line)
                except json.JSONDecodeError:
                    continue
                it = row.get("training_iteration")
                steps = row.get("num_env_steps_sampled_lifetime")
                if steps is None:
                    steps = (row.get("env_runners") or {}).get("num_env_steps_sampled_lifetime")
                if it is not None and steps is not None:
                    out[int(it)] = int(steps)
    return out


def curve(
    run_dir: str,
    out: str,
    workers: int,
    every: int = 1,
    modules: Sequence[str] = ("policy_0", "policy_1"),
    baselines_cache: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """Score each not-yet-scored checkpoint whose iteration is a multiple of `every`; append a
    row per module to `out/curve.jsonl`; return every row so far. The baseline records are
    cached in `baselines_cache` (default `out/baselines.json`)."""
    from cda_rsi.evaluator.score import score

    os.makedirs(out, exist_ok=True)
    rows_path = os.path.join(out, "curve.jsonl")
    rows = _read_rows(rows_path)
    done = {(r["iteration"], r["module"]) for r in rows}
    base = score_baselines(workers, baselines_cache or os.path.join(out, "baselines.json"))
    steps = env_steps(run_dir)
    for it, ck in checkpoints(run_dir):
        if it % max(1, every):
            continue
        for module in modules:
            if (it, module) in done:
                continue
            started = time.time()
            rec = _slim(score(module_spec(ck, module), SPLIT, workers))
            res = decide(rec, base)
            row = {
                "iteration": it,
                "env_steps": steps.get(it),
                "module": module,
                "checkpoint": os.path.abspath(ck),
                "status": rec["status"],
                "score": rec["score"],
                "score_sem": rec["score_sem"],
                "marked_score": rec["marked_score"],
                "exo_score": res["exo_score"],
                "edge_score": res["edge_score"],
                "passed": res["passed"],
                "tests": res["tests"],
                "no_harm": res["no_harm"],
                "baseline_scores": res["baseline_scores"],
                "baseline_exo_scores": res["baseline_exo_scores"],
                "baseline_edge_scores": res["baseline_edge_scores"],
                "digest": res["digest"],
                "score_wall_s": time.time() - started,
            }
            with open(rows_path, "a") as fh:
                fh.write(json.dumps(row, default=str) + "\n")
            rows.append(row)
            harm = res["no_harm"] or {}
            print(
                f"iter {it} ({row['env_steps']} steps) {module}: {rec['score']:+.3%} "
                f"edge {_pct(res['edge_score'])} no-harm {_pct(harm.get('diff'))} vs passive {res['tests']['passive']['diff']:+.3%} "
                f"(p {_p(res['tests']['passive']['p'])}), random "
                f"{res['tests']['random']['diff']:+.3%} (p {_p(res['tests']['random']['p'])}) "
                f"-> {'PASS' if res['passed'] else 'fail'}",
                flush=True,
            )
    return rows


def _p(p: Optional[float]) -> str:
    return "-" if p is None else f"{p:.3g}"


def _pct(v: Optional[float]) -> str:
    return "-" if v is None else f"{v:+.3%}"


def _read_rows(path: str) -> List[Dict[str, Any]]:
    if not os.path.exists(path):
        return []
    with open(path) as fh:
        return [json.loads(line) for line in fh if line.strip()]


def render_curve(rows: Sequence[Dict[str, Any]], base: Dict[str, Dict[str, Any]]) -> str:
    def pct(v):
        return "-" if v is None else f"{v:+.3%}"

    lines = [
        f"Passive: {pct(base['passive']['score'])} (edge "
        f"{pct(role_score(base['passive'], 'edge'))}); random: {pct(base['random']['score'])} "
        f"(edge {pct(role_score(base['random'], 'edge'))}).",
        "",
        "| run | iteration | env steps | module | score | sem | edge cells | no-harm vs passive "
        "| vs passive (p) | vs random (p) | gate |",
        "|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for r in sorted(rows, key=lambda r: (r.get("run", ""), r["iteration"], r["module"])):
        t = r["tests"]
        harm = r.get("no_harm") or {}
        lines.append(
            f"| {r.get('run', '')} | {r['iteration']} | {r['env_steps'] or '-'} | {r['module']} | "
            f"{pct(r['score'])} | {r['score_sem']:.3%} | {pct(r.get('edge_score'))} | "
            f"{pct(harm.get('diff'))} | "
            f"{pct(t['passive']['diff'])} ({_p(t['passive']['p'])}) | "
            f"{pct(t['random']['diff'])} ({_p(t['random']['p'])}) | "
            f"{'pass' if r['passed'] else 'fail'} |"
        )
    return "\n".join(lines)


def plot_curve(rows: Sequence[Dict[str, Any]], base: Dict[str, Dict[str, Any]], path: str):
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    fig, axes = plt.subplots(1, 2, figsize=(12, 4.5), sharex=True)
    for ax, key, title in (
        (axes[0], "score", "Validation score (all regimes)"),
        (axes[1], "edge_score", "Edge cells (the gate's tests)"),
    ):
        series: Dict[str, List[tuple]] = {}
        for r in rows:
            x = r["env_steps"] if r["env_steps"] is not None else r["iteration"]
            series.setdefault(f"{r.get('run', '')} {r['module']}".strip(), []).append(
                (x, 100 * (r.get(key) or 0.0))
            )
        for label, pts in sorted(series.items()):
            pts.sort()
            ax.plot([p[0] for p in pts], [p[1] for p in pts], marker="o", ms=3, label=label)
        for name, style in (("passive", "--"), ("random", ":")):
            v = base[name]["score"] if key == "score" else role_score(base[name], "edge")
            ax.axhline(100 * v, color="k", ls=style, lw=1, label=f"{name} {v:+.2%}")
        ax.set_title(title)
        ax.set_xlabel("env steps")
        ax.set_ylabel("return, %")
        ax.grid(alpha=0.3)
    axes[1].legend(fontsize=7, loc="best")
    fig.tight_layout()
    fig.savefig(path, dpi=120)
    plt.close(fig)


# --- command line ---------------------------------------------------------------------------


def main(argv=None) -> int:
    p = argparse.ArgumentParser(
        prog="python -m cda_rsi.sanity_gate", description=__doc__.split("\n")[0]
    )
    sub = p.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("baselines", help="score the passive and random seats")
    b.add_argument("--workers", type=int, default=1)
    b.add_argument("--cache", default=None, help="read and write the records here")
    c = sub.add_parser("check", help="one trained module against both baselines")
    c.add_argument("--checkpoint", required=True)
    c.add_argument("--module", default="policy_0")
    c.add_argument("--workers", type=int, default=1)
    c.add_argument("--baselines", default=None, help="cache for the baseline records")
    c.add_argument("--out", default=None, help="also write the result here")
    sub.add_parser("status", help="is the gate open under the current evaluator?")
    ca = sub.add_parser("calibrate", help="can the panel pass a known public rule?")
    ca.add_argument("--rule", default=CALIBRATION_RULE, help="a validation opponent's name")
    ca.add_argument(
        "--baseline",
        default=None,
        choices=["large_print", "predictor"],
        help="calibrate on a public baseline seat instead of an opponent (panel version 5: "
        "predictor)",
    )
    ca.add_argument("--params", default=None, help="the baseline's settings, JSON")
    ca.add_argument("--model", default=None, help="predictor: the fitted model.json")
    ca.add_argument("--workers", type=int, default=1)
    ca.add_argument("--baselines", default=None, help="cache for the baseline records")
    ca.add_argument("--out", default=None, help="also write the result here")
    cu = sub.add_parser("curve", help="score a run's checkpoints against both baselines")
    cu.add_argument("--run", nargs="+", required=True, help="gym-CDA run directories")
    cu.add_argument("--out", required=True)
    cu.add_argument("--workers", type=int, default=1)
    cu.add_argument("--every", type=int, default=1, help="only iterations divisible by this")
    cu.add_argument("--modules", nargs="+", default=["policy_0", "policy_1"])
    cu.add_argument("--watch", action="store_true", help="keep scoring new checkpoints")
    cu.add_argument("--poll-s", type=float, default=120.0)
    cu.add_argument(
        "--until-iter", type=int, default=None, help="with --watch, stop after this iteration"
    )
    args = p.parse_args(argv)

    if args.cmd == "baselines":
        base = score_baselines(args.workers, args.cache)
        for n, r in base.items():
            print(
                f"{n}: {r['score']:+.4%} (edge {_pct(role_score(r, 'edge'))}, no-harm "
                f"{_pct(role_score(r, 'no_harm'))}) [{r['status']}]"
            )
        return 0
    if args.cmd == "status":
        st = status()
        print(("OPEN: " if st["open"] else "CLOSED: ") + st["reason"])
        return 0 if st["open"] else 3
    if args.cmd == "calibrate":
        rule_spec = None
        if args.baseline:
            params = json.loads(args.params) if args.params else {}
            if args.baseline == "predictor":
                if not args.model:
                    raise SystemExit("--model is required for the predictor")
                with open(args.model) as fh:
                    params["model"] = json.load(fh)
            rule_spec = {"name": args.baseline, "kind": args.baseline, "params": params}
            args.rule = args.baseline
        res = calibrate(args.workers, args.rule, args.baselines, rule_spec=rule_spec)
        text = json.dumps(res, indent=2, default=str)
        if args.out:
            with open(args.out, "w") as fh:
                fh.write(text + "\n")
        r, harm = res["rule_result"], res["rule_result"]["no_harm"] or {}
        print(
            f"{args.rule}: edge {_pct(r['edge_score'])}, vs passive "
            f"{_pct(r['tests']['passive']['diff'])} (p {_p(r['tests']['passive']['p'])}), vs "
            f"random (p {_p(r['tests']['random']['p'])}), no-harm {_pct(harm.get('diff'))}; "
            f"checks {res['checks']} -> {'CALIBRATED' if res['calibrated'] else 'NOT calibrated'}"
        )
        return 0 if res["calibrated"] else 1
    if args.cmd == "check":
        res = check(args.checkpoint, args.module, args.workers, args.baselines)
        text = json.dumps(res, indent=2, default=str)
        print(text)
        if args.out:
            with open(args.out, "w") as fh:
                fh.write(text + "\n")
        print("PASSED: gate file written to " + gate_file() if res["passed"] else "not passed")
        return 0 if res["passed"] else 1
    if args.cmd == "curve":
        return _curve_cli(args)
    return 2


def _curve_cli(args) -> int:
    cache = os.path.join(args.out, "baselines.json")
    while True:
        rows: List[Dict[str, Any]] = []
        for run in args.run:
            sub_out = os.path.join(args.out, os.path.basename(os.path.normpath(run)))
            for r in curve(run, sub_out, args.workers, args.every, args.modules, cache):
                rows.append(dict(r, run=os.path.basename(os.path.normpath(run))))
        base = score_baselines(args.workers, cache)
        if rows:
            with open(os.path.join(args.out, "curve.md"), "w") as fh:
                fh.write(render_curve(rows, base) + "\n")
            plot_curve(rows, base, os.path.join(args.out, "curve.png"))
        if not args.watch:
            return 0
        if args.until_iter is not None:
            reached = {r["run"] for r in rows if r["iteration"] >= args.until_iter}
            if all(os.path.basename(os.path.normpath(run)) in reached for run in args.run):
                return 0
        time.sleep(args.poll_s)


if __name__ == "__main__":
    sys.exit(main())
