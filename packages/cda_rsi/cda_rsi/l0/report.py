"""The results report for a set of L0 arms: the seed plan and the sanity gate, from the files
`sanity_gate curve` leaves behind (docs/l0.md, "Reporting a set of arms").

Written for the panel version 5 arms D0, D1 and D2, so their results are recorded the same way
as A1 to A5 were, and quickly. It reads; it scores nothing and never touches the evaluator.

For each arm and each seed (seeds in the fixed order seed0, seed1, ...):

- **score**: the mean edge score of the seed's modules at its final scored iteration (or
  `--iteration`), as the seed plan has used since panel version 4 (docs/seed_plan.md);
- **gate_passed**: whether any scored checkpoint of the seed passed the sanity gate (vs passive
  and random, with no harm), as `sanity_gate curve` decided it.

The seed records go through `seedplan.decide` unchanged: look 1 at 3 seeds (futility only),
look 2 at 5, look 3 at 8. Beside the rule, and deciding nothing, the report compares each seed
with reference seats scored under the same evaluator: the public dial-market predictor
(`--predictor`, its edge score from `sanity_gate calibrate --baseline predictor`) and the oracle
ceiling (`--oracle`, a scored record); and each arm with a control arm on the same seeds
(`--control`, a paired difference). Every input must carry one evaluator digest, or it refuses.

    python -m cda_rsi.l0 report --arm D0=runs/l0/D0/curve --arm D1=runs/l0/D1/curve \\
        --arm D2=runs/l0/D2/curve --control D0 \\
        --predictor docs/results/panel_v5_20261206/calibration.json \\
        --oracle docs/results/panel_v5_20261206/score_oracle.json --out OUT
"""

from __future__ import annotations

import datetime as _dt
import glob
import json
import os
import re
from typing import Any, Dict, List, Optional, Sequence

import numpy as np

from cda_rsi import seedplan

#: The words a seed-plan decision is reported with.
VERDICT = {
    "pass": "**pass**",
    "fail": "**fail**",
    "incomplete": "incomplete",
}


def _seed_key(name: str):
    m = re.search(r"(\d+)$", name)
    return (0, int(m.group(1)), name) if m else (1, 0, name)


def load_curve(curve_dir: str) -> Dict[str, List[Dict[str, Any]]]:
    """Rows per seed from a `sanity_gate curve --out` directory: `<seed>/curve.jsonl` each."""
    out: Dict[str, List[Dict[str, Any]]] = {}
    for path in glob.glob(os.path.join(curve_dir, "*", "curve.jsonl")):
        seed = os.path.basename(os.path.dirname(path))
        with open(path) as fh:
            rows = [json.loads(line) for line in fh if line.strip()]
        if rows:
            out[seed] = rows
    if not out:
        raise FileNotFoundError(f"no <seed>/curve.jsonl under {curve_dir}")
    return dict(sorted(out.items(), key=lambda kv: _seed_key(kv[0])))


def seed_record(
    seed: str, rows: Sequence[Dict[str, Any]], iteration: Optional[int] = None
) -> Dict[str, Any]:
    """One seed's record for the seed plan, plus what the report shows about it."""
    its = sorted({int(r["iteration"]) for r in rows})
    it = its[-1] if iteration is None else int(iteration)
    final = [r for r in rows if int(r["iteration"]) == it]
    if not final:
        raise ValueError(f"{seed}: no row at iteration {it} (scored: {its})")
    if any(r.get("edge_score") is None for r in final):
        raise ValueError(f"{seed}: a row at iteration {it} has no edge score (panel v3 or older?)")
    passed = [r for r in rows if r.get("passed")]
    return {
        "seed": seed,
        "score": float(np.mean([r["edge_score"] for r in final])),
        "gate_passed": bool(passed),
        "iteration": it,
        "env_steps": final[0].get("env_steps"),
        "modules": {r["module"]: float(r["edge_score"]) for r in final},
        "overall": float(np.mean([r["score"] for r in final])),
        "no_harm": _mean([(r.get("no_harm") or {}).get("diff") for r in final]),
        "rows_passed": len(passed),
        "rows": len(rows),
        "passed_at": sorted({f"{r['iteration']}/{r['module']}" for r in passed}),
    }


def _mean(vals) -> Optional[float]:
    vals = [v for v in vals if v is not None]
    return float(np.mean(vals)) if vals else None


def _digest_of(obj: Dict[str, Any]) -> Optional[str]:
    if "rule_result" in obj:
        return obj["rule_result"].get("digest") or obj.get("digest")
    return obj.get("digest") or (obj.get("evaluator") or {}).get("digest")


def reference(path: str) -> Dict[str, Any]:
    """A reference seat's edge score and digest: a `sanity_gate calibrate` result (its rule),
    a `sanity_gate check` result, or a scored record."""
    with open(path) as fh:
        obj = json.load(fh)
    if "rule_result" in obj:
        rule = obj.get("rule") or {}
        name = rule.get("name", "rule")
        params = {k: v for k, v in (rule.get("params") or {}).items() if k != "model"}
        edge = obj["rule_result"]["edge_score"]
    elif "cells" in obj:
        from cda_rsi.sanity_gate import role_score

        name = (obj.get("candidate") or {}).get("name", "record")
        params = (obj.get("candidate") or {}).get("params") or {}
        edge = obj.get("edge_score")
        if edge is None:
            edge = role_score(obj, "edge")
    elif "edge_score" in obj:
        name, params, edge = obj.get("name", "seat"), {}, obj["edge_score"]
    else:
        raise ValueError(f"{path}: no edge score found")
    return {
        "name": name,
        "params": params,
        "edge_score": float(edge),
        "digest": _digest_of(obj),
        "path": path,
    }


def compare(xs: Sequence[float], level: float) -> Dict[str, Any]:
    """Seed scores against a fixed reference level: mean gap, seeds above, one-sided t p."""
    d = np.asarray(xs, float) - float(level)
    return {
        "level": float(level),
        "mean_diff": float(d.mean()) if d.size else None,
        "above": int((d > 0).sum()),
        "seeds": int(d.size),
        "p_t": seedplan.t_greater(d),
    }


def paired(arm: Dict[str, Any], control: Dict[str, Any]) -> Dict[str, Any]:
    """An arm minus a control on the seeds both ran (same seed names): mean, wins, one-sided p."""
    a = {r["seed"]: r["score"] for r in arm["records"]}
    b = {r["seed"]: r["score"] for r in control["records"]}
    seeds = sorted(set(a) & set(b), key=_seed_key)
    d = np.array([a[s] - b[s] for s in seeds])
    return {
        "control": control["name"],
        "seeds": seeds,
        "diffs": [float(x) for x in d],
        "mean_diff": float(d.mean()) if d.size else None,
        "wins": int((d > 0).sum()),
        "p_t": seedplan.t_greater(d),
    }


def build(
    arms: Dict[str, str],
    predictor: Optional[str] = None,
    oracle: Optional[str] = None,
    control: Optional[str] = None,
    iteration: Optional[int] = None,
) -> Dict[str, Any]:
    """The whole report as data: per arm its seed records, the seed-plan verdict and the
    comparisons; refuses inputs from more than one evaluator."""
    refs = {k: reference(p) for k, p in (("predictor", predictor), ("oracle", oracle)) if p}
    out_arms: List[Dict[str, Any]] = []
    digests = {r["digest"] for r in refs.values() if r["digest"]}
    baselines: Dict[str, float] = {}
    for name, path in arms.items():
        by_seed = load_curve(path)
        for rows in by_seed.values():
            digests |= {r["digest"] for r in rows if r.get("digest")}
            for r in rows:
                for k, v in (r.get("baseline_edge_scores") or {}).items():
                    if v is not None and abs(baselines.setdefault(k, v) - v) > 1e-12:
                        raise ValueError(
                            f"baseline {k} differs between rows ({v} vs {baselines[k]})"
                        )
        records = [seed_record(s, rows, iteration) for s, rows in by_seed.items()]
        plan = seedplan.decide(
            [{k: r[k] for k in ("seed", "score", "gate_passed")} for r in records]
        )
        used = plan.get("seeds_used", len(records))
        scores = [r["score"] for r in records[:used]]
        arm = {
            "name": name,
            "path": path,
            "records": records,
            "seedplan": plan,
            "vs": {k: compare(scores, ref["edge_score"]) for k, ref in refs.items()},
        }
        out_arms.append(arm)
    if len(digests) > 1:
        raise ValueError(f"inputs come from different evaluators: {sorted(digests)}")
    if control is not None:
        ctrl = next((a for a in out_arms if a["name"] == control), None)
        if ctrl is None:
            raise ValueError(f"control arm {control!r} is not among {list(arms)}")
        for a in out_arms:
            if a is not ctrl:
                a["paired"] = paired(a, ctrl)
    return {
        "digest": digests.pop() if digests else None,
        "baselines": baselines,
        "references": refs,
        "control": control,
        "arms": out_arms,
        "utc": _dt.datetime.now(_dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }


# --- markdown -------------------------------------------------------------------------------


def _pct(v: Optional[float], digits: int = 4) -> str:
    return "-" if v is None else f"{100 * v:+.{digits}f}%"


def _sd(v: Optional[float]) -> str:
    return "-" if v is None else f"{100 * v:.4f}%"


def _p(p: Optional[float]) -> str:
    return "-" if p is None else f"{p:.3g}"


def _verdict(plan: Dict[str, Any]) -> str:
    d = plan["decision"]
    if d == "incomplete":
        n = len(plan["looks"])
        said = f"look {n}: continue; " if n else ""
        return f"incomplete ({said}run to {plan['seeds_needed']} seeds)"
    return f"{VERDICT[d]} at look {len(plan['looks'])}"


def render(rep: Dict[str, Any], title: str = "L0 arms") -> str:
    refs = rep["references"]
    base = rep["baselines"]
    lines = [
        f"# {title}",
        "",
        f"Evaluator `{(rep['digest'] or '?')[:8]}`. Written by `python -m cda_rsi.l0 report` at "
        f"{rep['utc']} from each arm's `sanity_gate curve` output; the numbers below are copied, "
        "not re-scored.",
        "",
        "A seed's score is the mean edge score of its modules at its final scored iteration; it "
        "passed the gate if any of its scored checkpoints passed `sanity_gate` (beats passive and "
        "random on the edge cells, no harm on the no-harm cells). The seed plan "
        "([seed_plan.md](../../seed_plan.md)) decides; the reference columns do not.",
        "",
        "Reference edge scores: passive "
        + _pct(base.get("passive"))
        + ", random "
        + _pct(base.get("random"))
        + "".join(
            f", {k}{'' if v['name'] == k else ' (' + v['name'] + ')'} {_pct(v['edge_score'])}"
            for k, v in refs.items()
        )
        + ".",
        "",
        "## Verdicts",
        "",
    ]
    head = "| Arm | Seed plan | Seeds | Mean edge | sd | t p | Gate passes |"
    sep = "|---|---|---|---|---|---|---|"
    for k in refs:
        head += f" vs {k} (above, p) |"
        sep += "---|"
    if rep["control"]:
        head += f" vs {rep['control']} (wins, p) |"
        sep += "---|"
    lines += [head, sep]
    for a in rep["arms"]:
        plan = a["seedplan"]
        last = plan["looks"][-1] if plan["looks"] else None
        row = (
            f"| {a['name']} | {_verdict(plan)} | {last['seeds'] if last else len(a['records'])} | "
            f"{_pct(last['mean']) if last else '-'} | {_sd(last['sd']) if last else '-'} | "
            f"{_p(last['p_t']) if last else '-'} | "
            f"{str(last['gate_passes']) + '/' + str(last['seeds']) + ' (need ' + str(last['gate_needed']) + ')' if last else '-'} |"
        )
        for k in refs:
            c = a["vs"][k]
            row += f" {_pct(c['mean_diff'])} ({c['above']}/{c['seeds']}, {_p(c['p_t'])}) |"
        if rep["control"]:
            pr = a.get("paired")
            row += (
                " - |"
                if pr is None
                else f" {_pct(pr['mean_diff'])} ({pr['wins']}/{len(pr['seeds'])}, {_p(pr['p_t'])}) |"
            )
        lines.append(row)
    lines += [
        "",
        "## Seeds",
        "",
        "| Arm | Seed | Iteration | Env steps | Edge score | Per module | No-harm vs passive "
        "| Overall | Rows passed | Passed at |",
        "|---|---|---|---|---|---|---|---|---|---|",
    ]
    for a in rep["arms"]:
        for r in a["records"]:
            mods = ", ".join(f"{m} {_pct(v)}" for m, v in sorted(r["modules"].items()))
            lines.append(
                f"| {a['name']} | {r['seed']} | {r['iteration']} | {r['env_steps'] or '-'} | "
                f"{_pct(r['score'])} | {mods} | {_pct(r['no_harm'])} | {_pct(r['overall'])} | "
                f"{r['rows_passed']}/{r['rows']} | {', '.join(r['passed_at']) or '-'} |"
            )
    lines += [
        "",
        "## Notes (fill in by hand)",
        "",
        "- Commits: gym-CDA `?`, cda_rsi `?`; machine and learner (GPU or CPU).",
        "- Training: steps per seed, seeds at once, any stop and resume.",
        "- Warm start (D1, D2): the clone's category accuracy against the majority action.",
        "- Files left on the PC (per-seed `curve.jsonl`, `curve.png`).",
        "- What it means, and the next step the seed plan allows.",
        "",
    ]
    return "\n".join(lines)


def write(rep: Dict[str, Any], out: str, title: str = "L0 arms") -> List[str]:
    """`report.json`, `seeds_<arm>.json` (the seed plan's input) and `README.md` in `out`."""
    os.makedirs(out, exist_ok=True)
    paths = [os.path.join(out, "report.json"), os.path.join(out, "README.md")]
    with open(paths[0], "w") as fh:
        json.dump(rep, fh, indent=1, default=str)
    with open(paths[1], "w") as fh:
        fh.write(render(rep, title))
    for a in rep["arms"]:
        p = os.path.join(out, f"seeds_{a['name']}.json")
        with open(p, "w") as fh:
            json.dump(
                [{k: r[k] for k in ("seed", "score", "gate_passed")} for r in a["records"]],
                fh,
                indent=1,
            )
        paths.append(p)
    return paths
