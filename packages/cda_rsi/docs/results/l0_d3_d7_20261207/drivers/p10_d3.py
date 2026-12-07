"""Crash-resumable L0 arms D3 and D3s (D2 kept near its clone: rsi_anchor KL + gentle step;
cda_rsi PR #61), panel v5, evaluator 25f2d3f7, 2026-12-06. Run with p10_d3.cmd; rerun after a
crash and it resumes. Warm module: D2's cloned predictor (same as
`l0 train --arm D3 --speed --parallel 3 --warm-module <D2 clone>`). Per arm: train 3 seeds at
once (GPU learner), `sanity_gate curve` with the shared baselines, look 1; then `l0 report` over
D2, D3, D3s with control D2 into report_d3. No look 2.
"""

import json
import os
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import p5_arms_resume as base  # noqa: E402
import p9_dial  # noqa: E402
from cda_rsi.l0 import config, speed  # noqa: E402

P = os.environ["P"]
OUT = base.OUT
ARMS = ["D3", "D3s"]
WARM = os.path.join(OUT, "D2", "clone", "module")
RES = os.path.join("docs", "results", "panel_v5_20261206")


def meta_for(arm):
    path = os.path.join(OUT, arm, config.META_FILE)
    if os.path.exists(path):
        with open(path) as fh:
            return json.load(fh)
    return config.prepare(arm, OUT, warm_module=WARM, speed=speed.preset(None, 3))


base.meta_for = meta_for


def report():
    out = os.path.join(P, "report_d3")
    if os.path.exists(os.path.join(out, "README.md")):
        return
    cmd = [sys.executable, "-m", "cda_rsi.l0", "report"]
    for arm in ["D2", *ARMS]:
        cmd += ["--arm", f"{arm}={os.path.join(OUT, arm, 'curve')}"]
    cmd += [
        "--control",
        "D2",
        "--predictor",
        os.path.join(RES, "calibration.json"),
        "--oracle",
        os.path.join(RES, "score_oracle.json"),
        "--out",
        out,
        "--title",
        f"L0 arms {', '.join(ARMS)} (anchored to the clone) vs D2 under panel version 5",
    ]
    code = subprocess.run(cmd).returncode
    base.log(f"report_d3 exit {code}")


def main():
    if not os.path.isdir(WARM):
        raise SystemExit(f"no warm module at {WARM}")
    base.log(f"start {ARMS}; OUT={OUT}; warm {WARM}")
    for arm in ARMS:
        p9_dial.train(arm)
        p9_dial.score_curve(arm)
        base.look1(arm)
    report()
    base.log("END D3 arms")


if __name__ == "__main__":
    main()
