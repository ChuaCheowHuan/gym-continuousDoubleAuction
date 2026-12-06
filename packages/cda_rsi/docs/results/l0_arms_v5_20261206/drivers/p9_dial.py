"""Crash-resumable dial-market L0 arms D1, D2, D0 (panel v5, evaluator 25f2d3f7, cda_rsi PR #57).
Run with p9_dial.cmd; rerun after a reboot or crash and it picks up where it stopped.

Steps (each skipped when its stamp exists): baselines cache, warm starts D1 and D2 (cloned
dial-market predictor), then per arm in order D1, D2, D0: train seeds 0-2 at once (GPU learner,
gym-CDA default num_gpus_per_learner 0.25; resumed from the newest checkpoint), score the curve
against the cached baselines, seed-plan look 1. A failed train is retried once from its
checkpoints; a second failure stops the queue.
"""

import json
import os
import shutil
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import p5_arms_resume as base  # noqa: E402
from cda_rsi.l0 import config, speed  # noqa: E402

P = os.environ["P"]
OUT = base.OUT  # P\l0
BASELINES = os.path.join(P, "baselines.json")
ARMS = ["D1", "D2", "D0"]
WARM = ["D1", "D2"]
MODEL = os.path.join("docs", "results", "panel_v5_20261206", "model.json")
PARAMS = json.dumps({"contracts": 5, "threshold": 2.0})


def baselines():
    if os.path.exists(BASELINES):
        return
    cmd = [
        sys.executable,
        "-m",
        "cda_rsi.sanity_gate",
        "baselines",
        "--workers",
        "4",
        "--cache",
        BASELINES,
    ]
    code = base.run(cmd, logfile=os.path.join(P, "baselines.log"))
    base.log(f"baselines exit {code}")
    if code or not os.path.exists(BASELINES):
        raise SystemExit("baselines failed")


def warmstart(arm):
    rec = os.path.join(OUT, arm, "clone", "clone.json")
    if os.path.exists(rec):
        return
    os.makedirs(os.path.join(OUT, arm), exist_ok=True)
    cmd = [
        sys.executable,
        "-m",
        "cda_rsi.l0",
        "warmstart",
        "--arm",
        arm,
        "--out",
        OUT,
        "--rule",
        "predictor",
        "--model",
        MODEL,
        "--params",
        PARAMS,
    ]
    wlog = os.path.join(OUT, arm, "warmstart.log")
    code = base.run(cmd, logfile=wlog)
    base.log(f"{arm} warmstart (GPU visible) exit {code}")
    if code:
        base.log(f"{arm} warmstart retry with CUDA_VISIBLE_DEVICES=-1")
        code = base.run(cmd, env=dict(os.environ, CUDA_VISIBLE_DEVICES="-1"), logfile=wlog)
        base.log(f"{arm} warmstart (CPU) exit {code}")
    if code or not os.path.exists(rec):
        raise SystemExit(f"{arm} warmstart failed: {code}")


def meta_for(arm):
    path = os.path.join(OUT, arm, config.META_FILE)
    if os.path.exists(path):
        with open(path) as fh:
            return json.load(fh)
    warm = None
    if arm in WARM:
        with open(os.path.join(OUT, arm, "clone", "clone.json")) as fh:
            warm = json.load(fh)["module"]
    # Same as `l0 train --arm ARM --speed --parallel 3`.
    return config.prepare(arm, OUT, warm_module=warm, speed=speed.preset(None, 3))


base.meta_for = meta_for


def train(arm):
    try:
        base.train(arm)
    except SystemExit as exc:
        base.log(f"{arm} train failed ({exc}); resuming once from the last checkpoints")
        base.train(arm)


def score_curve(arm):
    run_dir = os.path.join(OUT, arm)
    if os.path.exists(os.path.join(run_dir, "seedplan.json")):
        return
    base.ray_stop()
    # `curve` has no --baselines flag: it caches them at <out>/baselines.json, so seed that file
    # with the shared baselines scored above.
    cdir = os.path.join(run_dir, "curve")
    os.makedirs(cdir, exist_ok=True)
    if not os.path.exists(os.path.join(cdir, "baselines.json")):
        shutil.copyfile(BASELINES, os.path.join(cdir, "baselines.json"))
    cmd = [sys.executable, "-m", "cda_rsi.sanity_gate", "curve", "--run"]
    cmd += [os.path.join(run_dir, f"seed{s}") for s in base.SEEDS]
    cmd += ["--out", cdir, "--workers", "4", "--every", "1"]
    code = base.run(cmd)
    base.log(f"{arm} curve exit {code}")
    if code:
        raise SystemExit(f"{arm}: curve failed")


def main():
    base.log(f"start dial arms {ARMS}; OUT={OUT}")
    baselines()
    for arm in WARM:
        warmstart(arm)
    for arm in ARMS:
        train(arm)
        score_curve(arm)
        base.look1(arm)
    base.log("END dial arms")


if __name__ == "__main__":
    main()
