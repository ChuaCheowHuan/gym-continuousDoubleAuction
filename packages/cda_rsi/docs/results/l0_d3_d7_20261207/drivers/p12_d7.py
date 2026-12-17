"""Crash-resumable L0 arm D7 (D6 + `rsi_activity`: how busy the market is, from the tape, as an
input; cda_rsi PR #68), panel v5, evaluator 25f2d3f7, 2026-12-08. No warm module (same as
`l0 train --arm D7 --seeds 0 1 2 --speed --parallel 3`). Train 3 seeds at once (GPU learner),
curve with the shared baselines (--every 1), look 1, `l0 report` over D7, D6, D6-noaux with
control D6 into report_d7, then the best rows of D7 and D6 scored cell by cell (uncapped,
validation) and their no-harm cells compared into l0/D7/cells/best_row_vs_D6.md. D7q is not run.
Run with p12_d7.cmd; rerun after a crash and it resumes (a failed train is resumed once)."""

import json
import os
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import p9_dial  # noqa: E402  (sets base.meta_for: no warm module for arms outside D1/D2)
import p13_d5_cells as cells  # noqa: E402  (summary, GROUPS)

base = p9_dial.base
P = os.environ["P"]
OUT = base.OUT
ARM = "D7"
RES = os.path.join("docs", "results", "panel_v5_20261206")


def checks():
    from cda_rsi.evaluator import freeze
    from gym_continuousDoubleAuction.train import extensions

    d = freeze.verify()
    base.log(f"digest {d}; extension {extensions.load('rsi_activity').name}")
    if not str(d).startswith("25f2d3f7"):
        raise SystemExit("evaluator digest changed")


def report():
    out = os.path.join(P, "report_d7")
    if os.path.exists(os.path.join(out, "README.md")):
        return
    cmd = [sys.executable, "-m", "cda_rsi.l0", "report"]
    for arm in (ARM, "D6", "D6-noaux"):
        cmd += ["--arm", f"{arm}={os.path.join(OUT, arm, 'curve')}"]
    cmd += [
        "--control",
        "D6",
        "--predictor",
        os.path.join(RES, "calibration.json"),
        "--oracle",
        os.path.join(RES, "score_oracle.json"),
        "--out",
        out,
        "--title",
        "L0 arm D7 (market activity as an input) vs D6",
    ]
    base.log(f"report_d7 exit {subprocess.run(cmd).returncode}")


def best_row(arm):
    rows = []
    for s in base.SEEDS:
        with open(os.path.join(OUT, arm, "curve", f"seed{s}", "curve.jsonl")) as fh:
            rows += [json.loads(line) for line in fh if line.strip()]
    pool = [r for r in rows if r["passed"]] or rows
    return max(pool, key=lambda r: (r["no_harm"]["diff"], r["edge_score"]))


def cell_record(arm):
    from cda_rsi import sanity_gate as sg
    from cda_rsi.evaluator import score as score_mod

    b = best_row(arm)
    name = (
        os.path.basename(os.path.dirname(os.path.dirname(b["checkpoint"])))
        + "_"
        + os.path.basename(b["checkpoint"])
        + "_"
        + b["module"]
    )
    odir = os.path.join(OUT, arm, "cells")
    os.makedirs(odir, exist_ok=True)
    path = os.path.join(odir, f"{name}.json")
    if not os.path.exists(path):
        base.log(f"scoring {arm} best row {name} cell by cell")
        rec = score_mod.score(
            sg.module_spec(b["checkpoint"], b["module"], f"{arm}:{name}"),
            split="validation",
            workers=4,
        )
        with open(path, "w") as fh:
            json.dump(rec, fh, indent=1, default=str)
    with open(path) as fh:
        return name, json.load(fh)


def groups(rec):
    nh = [c for c in rec["cells"] if c["role"] != "edge"]
    return {name: cells.summary([c for c in nh if f(c)]) for name, f in cells.GROUPS}


def compare():
    out = os.path.join(OUT, ARM, "cells", "best_row_vs_D6.md")
    if os.path.exists(out):
        return
    base.ray_stop()
    n7, d7 = cell_record(ARM)
    n6, d6 = cell_record("D6")
    g7, g6 = groups(d7), groups(d6)
    lines = [
        f"# D7 best row {n7} vs D6 best row {n6} (both uncapped), no-harm cells",
        "",
        f"D7: edge {d7['edge_score']:+.4%}, no-harm {d7['no_harm_score']:+.4%}; "
        f"D6: edge {d6['edge_score']:+.4%}, no-harm {d6['no_harm_score']:+.4%}",
        "",
        "| cells | arm | return | marked | liquidation gap | abs end pos | trades |",
        "|---|---|---|---|---|---|---|",
    ]
    for k in g7:
        for arm, g in (("D6", g6), ("D7", g7)):
            x = g[k]
            lines.append(
                f"| {k} | {arm} | {x['return']:+.4%} | {x['marked']:+.4%} | "
                f"{x['liq_gap']:+.4%} | {x['pos']:.1f} | {x['trades']:.1f} |"
            )
    key = lambda c: (c["role"], c["regime"], c["opponent"])  # noqa: E731
    c6 = {key(c): c for c in d6["cells"]}
    lines += [
        "",
        "| role | regime | opponent | D7 return | D6 return | D7 marked | D6 marked | "
        "D7 abs end pos | D6 abs end pos | D7 trades | D6 trades |",
        "|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for c in sorted(d7["cells"], key=key):
        o = c6[key(c)]
        lines.append(
            f"| {c['role']} | {c['regime']} | {c['opponent']} | {c['return_mean']:+.4%} | "
            f"{o['return_mean']:+.4%} | {c['marked_return_mean']:+.4%} | "
            f"{o['marked_return_mean']:+.4%} | {c['final_position_mean_abs']:.1f} | "
            f"{o['final_position_mean_abs']:.1f} | {c['trades']:.1f} | {o['trades']:.1f} |"
        )
    with open(out, "w", newline="\n") as fh:
        fh.write("\n".join(lines) + "\n")
    print("\n".join(lines[:14]), flush=True)


def main():
    checks()
    base.log(f"start {ARM}; OUT={OUT}; from scratch")
    p9_dial.train(ARM)
    p9_dial.score_curve(ARM)
    base.look1(ARM)
    report()
    compare()
    base.log("END D7")


if __name__ == "__main__":
    main()
