"""Stage 2: train and judge the population seeds named in the frozen plan.

Resumable: finished seeds are skipped and an interrupted seed continues from its
last checkpoint, so the launcher can simply start this again after a crash (P12).

    python scripts/stage2.py --plan docs/stage2_plan.json --out RUN_DIR
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import jax  # noqa: E402

from cda_selfplay import stage2  # noqa: E402


def main(argv=None) -> None:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--plan", type=str, required=True)
    p.add_argument("--out", type=str, required=True)
    p.add_argument(
        "--option-h", action="store_true", help="Offer the paired 16-tick quote in every phase"
    )
    a = p.parse_args(argv)
    with open(a.plan, "rb") as fh:
        raw = fh.read()
    digest = hashlib.sha256(raw).hexdigest()
    plan = json.loads(raw)
    os.makedirs(a.out, exist_ok=True)
    log_path = os.path.join(a.out, "progress.jsonl")
    if a.option_h:
        for phase in plan["curriculum"]["phases"]:
            phase["overrides"]["paired_offset"] = 16
    settings = dict(plan_sha256=digest, paired_offset=16 if a.option_h else 0)
    if os.path.exists(log_path) and os.path.getsize(log_path):
        with open(log_path, encoding="utf-8") as stream:
            previous = json.loads(stream.readline())
        if (
            previous["plan_sha256"] != digest
            or previous.get("paired_offset", 0) != settings["paired_offset"]
        ):
            raise ValueError("Use a separate run directory for a different plan or paired offset")

    def log(row):
        print(json.dumps(row), flush=True)
        with open(log_path, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(row) + "\n")

    log(
        {
            **settings,
            "device": str(jax.devices()[0]),
            "jax": jax.__version__,
            "precision": jax.default_matmul_precision.value,
        }
    )
    results = [stage2.train_seed(s, a.out, plan, log) for s in plan["seeds"]]
    cfg_eval = stage2.phase_config(plan["curriculum"]["phases"][-1], random_order_prob_max=0.0)
    baseline = stage2.random_baseline(
        cfg_eval, jax.random.PRNGKey(2_000_000), plan["final_eval_episodes"]
    )
    verdict = stage2.judge(results, plan)
    summary = {
        **settings,
        "verdict": verdict,
        "random_baseline": baseline,
        "seeds": [{k: v for k, v in r.items() if k != "history"} for r in results],
    }
    with open(os.path.join(a.out, "summary.json"), "w", encoding="utf-8") as fh:
        json.dump(summary, fh, indent=2)
    log(
        {
            "done": True,
            "passed": verdict["passed"],
            "criteria": {k: v["seeds_passed"] for k, v in verdict["criteria"].items()},
        }
    )


if __name__ == "__main__":
    main()
