"""Crash-resumable L0 arm D4 (D3 with the anchor only in markets with a fundamental; rsi_anchor
edge_only, cda_rsi PR #62), panel v5, evaluator 25f2d3f7, 2026-12-06. Warm module: D2's clone.
Train 3 seeds at once (GPU learner), curve with the shared baselines, look 1, then `l0 report`
over D2, D3, D4 with control D2 into report_d4. No look 2. Run with p12_d4.cmd; rerun after a
crash and it resumes (a failed train is resumed once)."""

import os
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import p10_d3 as d3  # noqa: E402  (meta_for with the D2 clone as warm module)

ARM = "D4"


def report():
    out = os.path.join(d3.P, "report_d4")
    if os.path.exists(os.path.join(out, "README.md")):
        return
    cmd = [sys.executable, "-m", "cda_rsi.l0", "report"]
    for arm in ("D2", "D3", ARM):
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
        "L0 arms D3 and D4 (anchored to the clone) vs D2 under panel version 5",
    ]
    d3.base.log(f"report_d4 exit {subprocess.run(cmd).returncode}")


def main():
    if not os.path.isdir(d3.WARM):
        raise SystemExit(f"no warm module at {d3.WARM}")
    d3.base.log(f"start {ARM}; warm {d3.WARM}")
    d3.p9_dial.train(ARM)
    d3.p9_dial.score_curve(ARM)
    d3.base.look1(ARM)
    report()
    d3.base.log("END D4")


if __name__ == "__main__":
    main()
