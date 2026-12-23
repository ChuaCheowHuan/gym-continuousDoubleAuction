"""Generate the Stage 2 judge fixture (Phase 7h-ii) from `cda_selfplay`: the criteria of seed results and the verdict over seeds, under the frozen plan.

    PYTHONPATH=packages/cda_selfplay python gym_continuousDoubleAuction_jax/test/golden/generate_stage2.py [out.json]

The results are made-up dicts of the shape `train_seed` returns, chosen to sit on both sides of every threshold (and a stalled seed, one without a final evaluation, nan
inputs); the plan is `docs/stage2_plan.json` and the curriculum the packaged `config/curriculum.json`. Run in a process that has not imported `gym_continuousDoubleAuction_jax`.
"""

import itertools
import json
import sys
from pathlib import Path

import numpy as np

from cda_selfplay import stage2

ROOT = Path(__file__).resolve().parents[3]
PLAN = json.loads((ROOT / "packages/cda_selfplay/docs/stage2_plan.json").read_text())


def num(x):
    x = float(x)
    return "nan" if np.isnan(x) else x


def result(completion, first_last, max_pos, rate, facts, presence):
    return {
        "seed": 0,
        "stalled": False,
        "final": {
            "completion": completion,
            "max_abs_position_over_cap": max_pos,
            "trade_floor_median_rate": rate,
            "facts_in_band": facts,
            "presence": presence,
        },
        "cost_first_last": first_last,
    }


GOOD_FACTS = {
    k: True for k in ("kurtosis", "vol_clustering", "abs_acf10", "bounce", "flow_moves_price")
}
GOOD_PRES = {"maker": 0.9, "informed": 0.9, "executor": 0.9}


def cases():
    out = []
    for c in (0.94, 0.95, 0.96, float("nan")):
        out.append(result(c, [3.0, 2.0], 1.0, 2.0, GOOD_FACTS, GOOD_PRES))
    for fl in ([3.0, 2.0], [2.0, 2.0], [2.0, 3.0], [float("nan"), 1.0], [1.0, float("nan")], None):
        out.append(result(1.0, fl, 1.0, 2.0, GOOD_FACTS, GOOD_PRES))
    for mp in (0.0, 1.0, 1.01):
        out.append(result(1.0, [3.0, 2.0], mp, 2.0, GOOD_FACTS, GOOD_PRES))
    for r in (0.99, 1.0, 1.01):
        out.append(result(1.0, [3.0, 2.0], 1.0, r, GOOD_FACTS, GOOD_PRES))
    for k in GOOD_FACTS:
        out.append(result(1.0, [3.0, 2.0], 1.0, 2.0, {**GOOD_FACTS, k: False}, GOOD_PRES))
    for k, v in itertools.product(GOOD_PRES, (0.79, 0.8, float("nan"))):
        out.append(result(1.0, [3.0, 2.0], 1.0, 2.0, GOOD_FACTS, {**GOOD_PRES, k: v}))
    out.append({"seed": 1, "stalled": True, "iterations": 10})
    out.append({"seed": 2, "stalled": False, "iterations": 10})
    return out


def jsonable(x):
    if isinstance(x, dict):
        return {k: jsonable(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [jsonable(v) for v in x]
    if isinstance(x, float) and np.isnan(x):
        return "nan"
    return x


def build():
    rs = cases()
    verdicts = []
    per = [stage2.seed_criteria(r, PLAN) for r in rs]
    counts = sorted({sum(int(c[k]) for c in per) for k in stage2.CRITERIA})
    # a count of seeds met exactly is a pass
    for need, n in [(1, len(rs)), (3, 6), (len(rs), len(rs))] + [(c, len(rs)) for c in counts]:
        plan = {**PLAN, "seeds_required": need}
        verdicts.append({"need": need, "verdict": stage2.judge(rs[:n], plan), "n": n})
    cur = stage2.load_curriculum()
    return {
        "results": jsonable(rs),
        "criteria": [stage2.seed_criteria(r, PLAN) for r in rs],
        "verdicts": verdicts,
        "plan": {
            k: PLAN[k] for k in ("seeds", "seeds_required", "criteria", "final_eval_episodes")
        },
        "curriculum": cur,
    }


if __name__ == "__main__":
    text = json.dumps(build(), indent=1)
    if len(sys.argv) > 1:
        Path(sys.argv[1]).write_text(text + "\n")
    else:
        print(text)
