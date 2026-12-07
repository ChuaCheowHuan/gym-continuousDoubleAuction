"""Crash-resumable L0 arm D5 (D4 + rsi_flatten: a training charge on inventory held over the last
64 steps of the no-fundamental markets; cda_rsi PR #63), panel v5, evaluator 25f2d3f7, 2026-12-07.
Warm module: D2's clone. Train 3 seeds at once (GPU learner), curve with the shared baselines,
look 1, `l0 report` over D2, D3, D4, D5 with control D2 into report_d5, then the best row's
per-cell table vs D4 (p13_d5_cells). No look 2. Run with p13_d5.cmd; rerun after a crash and it
resumes (a failed train is resumed once)."""

import os
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import p10_d3 as d3  # noqa: E402  (meta_for with the D2 clone as warm module)

ARM = "D5"


def report():
    out = os.path.join(d3.P, "report_d5")
    if os.path.exists(os.path.join(out, "README.md")):
        return
    cmd = [sys.executable, "-m", "cda_rsi.l0", "report"]
    for arm in ("D2", "D3", "D4", ARM):
        cmd += ["--arm", f"{arm}={os.path.join(d3.OUT, arm, 'curve')}"]
    cmd += [
        "--control",
        "D2",
        "--predictor",
        os.path.join(d3.RES, "calibration.json"),
        "--oracle",
        os.path.join(d3.RES, "score_oracle.json"),
        "--out",
        out,
        "--title",
        "L0 arms D3, D4, D5 (anchored to the clone) vs D2 under panel version 5",
    ]
    d3.base.log(f"report_d5 exit {subprocess.run(cmd).returncode}")


def main():
    if not os.path.isdir(d3.WARM):
        raise SystemExit(f"no warm module at {d3.WARM}")
    d3.base.log(f"start {ARM}; warm {d3.WARM}")
    d3.p9_dial.train(ARM)
    d3.p9_dial.score_curve(ARM)
    d3.base.look1(ARM)
    report()
    import p13_d5_cells

    p13_d5_cells.main()
    d3.base.log("END D5")


if __name__ == "__main__":
    main()
