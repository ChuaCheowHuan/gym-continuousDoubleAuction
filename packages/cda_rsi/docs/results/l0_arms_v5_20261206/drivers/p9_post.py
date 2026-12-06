"""After p9_dial (D1, D2, D0 trained and curve-scored): per-cell scores of each seed's final
checkpoint (iteration 489, policy_0 and policy_1) for end positions and per-cell edge, then
cda_rsi PR #58's `l0 report`. Resumable: finished score files are skipped.
Run with p9_post.cmd, after fast-forwarding rsi_src\\cda_rsi to main (digest still 25f2d3f7).
"""

import json
import os
import subprocess
import sys
import time

P = os.environ["P"]
L0 = os.path.join(P, "l0")
FINAL = os.path.join(P, "final")
ARMS = ["D0", "D1", "D2"]
SEEDS = [0, 1, 2]
MODULES = ["policy_0", "policy_1"]
ITER = 489
RES = os.path.join("docs", "results", "panel_v5_20261206")


def log(msg):
    print(f"=== {time.strftime('%Y-%m-%d %H:%M:%S')} {msg}", flush=True)


def score_finals():
    os.makedirs(FINAL, exist_ok=True)
    for arm in ARMS:
        for s in SEEDS:
            ck = os.path.join(L0, arm, f"seed{s}", "chkpt", f"iter_{ITER:05d}")
            for m in MODULES:
                out = os.path.join(FINAL, f"{arm}_s{s}_{m}.json")
                if os.path.exists(out):
                    continue
                cmd = [
                    sys.executable,
                    "-m",
                    "cda_rsi.evaluator",
                    "score",
                    "--checkpoint",
                    ck,
                    "--module",
                    m,
                    "--workers",
                    "4",
                    "--out",
                    out,
                ]
                with open(os.path.join(FINAL, "score.log"), "a") as fh:
                    fh.write(f"\n=== {time.ctime()} {arm} s{s} {m}\n")
                    fh.flush()
                    code = subprocess.run(cmd, stdout=fh, stderr=subprocess.STDOUT).returncode
                log(f"score {arm} s{s} {m}: exit {code}")


def _score(name, args):
    out = os.path.join(FINAL, f"{name}.json")
    if os.path.exists(out):
        return
    cmd = [
        sys.executable,
        "-m",
        "cda_rsi.evaluator",
        "score",
        *args,
        "--split",
        "validation",
        "--workers",
        "4",
        "--out",
        out,
    ]
    with open(os.path.join(FINAL, "score.log"), "a") as fh:
        fh.write(f"\n=== {time.ctime()} {name}\n")
        fh.flush()
        code = subprocess.run(cmd, stdout=fh, stderr=subprocess.STDOUT).returncode
    log(f"score {name}: exit {code}")


def score_references():
    """The cloned warm modules before any PPO (iteration 0; gym-CDA accepts a module directory
    as --checkpoint), and the predictor seat itself, for its per-cell returns."""
    os.makedirs(FINAL, exist_ok=True)
    for arm in ("D1", "D2"):
        _score(f"{arm}_clone", ["--checkpoint", os.path.join(L0, arm, "clone", "module")])
    params = json.dumps(
        {"model": os.path.join(RES, "model.json"), "contracts": 5, "threshold": 2.0}
    )
    _score("predictor", ["--baseline", "predictor", "--params", params])


def report():
    out = os.path.join(P, "report")
    if os.path.exists(os.path.join(out, "README.md")):
        return
    cmd = [sys.executable, "-m", "cda_rsi.l0", "report"]
    for arm in ARMS:
        cmd += ["--arm", f"{arm}={os.path.join(L0, arm, 'curve')}"]
    cmd += [
        "--control",
        "D0",
        "--predictor",
        os.path.join(RES, "calibration.json"),
        "--oracle",
        os.path.join(RES, "score_oracle.json"),
        "--out",
        out,
        "--title",
        "L0 arms D0, D1, D2 under panel version 5",
    ]
    code = subprocess.run(cmd).returncode
    log(f"report exit {code}")


def summary():
    """Per arm: per-cell return (edge and no-harm cells) and mean |end position|, averaged over
    the 6 final modules; written to final/summary.json and summary.md."""
    import numpy as np

    out = {}
    lines = ["# Final checkpoints (iteration 489), per cell, mean over 3 seeds x 2 modules", ""]
    pred = {}
    refs = {}
    for name in ("predictor", "D1_clone", "D2_clone"):
        path = os.path.join(FINAL, f"{name}.json")
        if not os.path.exists(path):
            continue
        with open(path) as fh:
            r = json.load(fh)
        cells = r["cells"]
        edge_c = [c for c in cells if c["role"] == "edge"]
        refs[name] = {
            "edge_score": r["edge_score"],
            "no_harm_score": r["no_harm_score"],
            "score": r["score"],
            "end_position_mean_abs": float(np.mean([c["final_position_mean_abs"] for c in cells])),
            "end_position_edge": float(np.mean([c["final_position_mean_abs"] for c in edge_c])),
            "trades": float(np.mean([c["trades"] for c in cells])),
            "trades_edge": float(np.mean([c["trades"] for c in edge_c])),
        }
        if name == "predictor":
            pred = {(c["role"], c["regime"], c["opponent"]): c["return_mean"] for c in cells}
    if refs:
        lines += [
            "## References (validation split)",
            "",
            "| seat | edge | no-harm | score | abs end pos (edge cells) | trades (edge cells) |",
            "|---|---|---|---|---|---|",
        ]
        for n, a in refs.items():
            lines.append(
                f"| {n} | {a['edge_score']:+.4%} | {a['no_harm_score']:+.4%} | {a['score']:+.4%} "
                f"| {a['end_position_mean_abs']:.1f} ({a['end_position_edge']:.1f}) "
                f"| {a['trades']:.1f} ({a['trades_edge']:.1f}) |"
            )
        lines.append("")
    out["references"] = refs
    for arm in ARMS:
        recs = []
        for s in SEEDS:
            for m in MODULES:
                path = os.path.join(FINAL, f"{arm}_s{s}_{m}.json")
                if os.path.exists(path):
                    with open(path) as fh:
                        recs.append(json.load(fh))
        if not recs:
            continue
        cells = {}
        for r in recs:
            for c in r["cells"]:
                key = (c["role"], c["regime"], c["opponent"])
                cells.setdefault(key, []).append(c)
        rows = []
        for key, cs in sorted(cells.items()):
            rows.append(
                {
                    "role": key[0],
                    "regime": key[1],
                    "opponent": key[2],
                    "return_mean": float(np.mean([c["return_mean"] for c in cs])),
                    "final_position_mean_abs": float(
                        np.mean([c["final_position_mean_abs"] for c in cs])
                    ),
                    "trades": float(np.mean([c["trades"] for c in cs])),
                }
            )
        edge = [r for r in rows if r["role"] == "edge"]
        harm = [r for r in rows if r["role"] != "edge"]
        out[arm] = {
            "modules": len(recs),
            "edge_score_mean": float(np.mean([r["edge_score"] for r in recs])),
            "no_harm_score_mean": float(np.mean([r["no_harm_score"] for r in recs])),
            "end_position_mean_abs": float(np.mean([r["final_position_mean_abs"] for r in rows])),
            "end_position_edge": float(np.mean([r["final_position_mean_abs"] for r in edge])),
            "end_position_no_harm": float(np.mean([r["final_position_mean_abs"] for r in harm])),
            "cells": rows,
        }
        a = out[arm]
        lines += [
            f"## {arm} ({a['modules']} modules)",
            "",
            f"edge {a['edge_score_mean']:+.4%} (predictor calibration +0.135%), no-harm "
            f"{a['no_harm_score_mean']:+.4%}; mean |end position| {a['end_position_mean_abs']:.1f} "
            f"(edge {a['end_position_edge']:.1f}, no-harm {a['end_position_no_harm']:.1f})",
            "",
            "| role | regime | opponent | return | predictor | vs predictor | abs end pos | trades |",
            "|---|---|---|---|---|---|---|---|",
        ]
        for r in rows:
            pk = pred.get((r["role"], r["regime"], r["opponent"]))
            r["predictor_return"] = pk
            pv = f"{pk:+.4%}" if pk is not None else ""
            vs = f"{r['return_mean'] - pk:+.4%}" if pk is not None else ""
            lines.append(
                f"| {r['role']} | {r['regime']} | {r['opponent']} | {r['return_mean']:+.4%} "
                f"| {pv} | {vs} | {r['final_position_mean_abs']:.1f} | {r['trades']:.1f} |"
            )
        lines.append("")
    with open(os.path.join(FINAL, "summary.json"), "w") as fh:
        json.dump(out, fh, indent=1)
    with open(os.path.join(FINAL, "summary.md"), "w") as fh:
        fh.write("\n".join(lines) + "\n")
    log("summary written")


def main():
    from cda_rsi.evaluator import freeze

    digest = freeze.verify()
    log(f"digest {digest}")
    if not digest.startswith("25f2d3f7"):
        raise SystemExit("evaluator digest changed")
    score_references()
    score_finals()
    report()
    summary()
    log("END post")


if __name__ == "__main__":
    main()
