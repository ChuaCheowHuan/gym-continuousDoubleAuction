"""Exploratory, validation: G2's point with a signal-aware unwind (site/unwind_patch.py).
usage: CDA_HOLD_TICKS=<h> PYTHONPATH=site python diag2.py NAME FLATTEN [WORKERS]"""

import json
import os
import shutil
import sys

OUT = os.path.dirname(os.path.abspath(__file__))
MODEL = "/home/user/cda_rsi/docs/results/v6_20261212/c1/model_c1.json"
BASE = "/mnt/project-files/rsi/v6_baselines_20261212"
POINT = {
    "threshold": 2.4519,
    "contracts": 2,
    "max_position": 140,
    "gate_window": 8,
    "min_prints": 1.0771,
    "warmup": 7,
    "persist": 2,
    "flatten_last": 4,
}


def main():
    from cda_rsi import gate_search as gs, sanity_gate as sg
    from cda_rsi.evaluator import baselines as bl, panel as pm, score as sm

    assert bl.GatedPredictor._order.__module__ == "unwind_patch", "patch not loaded"
    name, flatten = sys.argv[1], int(sys.argv[2])
    workers = int(sys.argv[3]) if len(sys.argv) > 3 else 4
    panel = pm.load_panel()
    model = json.load(open(MODEL))
    d = os.path.join(OUT, name)
    os.makedirs(d, exist_ok=True)
    for b in ("passive", "random"):
        if not os.path.exists(os.path.join(d, f"{b}.json")):
            shutil.copy(os.path.join(BASE, f"{b}.json"), os.path.join(d, f"{b}.json"))
    g = gs.gate_check(
        d,
        dict(POINT, flatten_last=flatten),
        model,
        lambda s, pp: sm.score(s, "validation", workers, panel=pp),
        panel,
        None,
    )
    c = g["candidate"]["cells"]
    nm = lambda reg, key: 100 * sum(x[key] for x in c if x["regime"] == reg) / 4
    row = {
        "hold_ticks": float(os.environ["CDA_HOLD_TICKS"]),
        "flatten": flatten,
        "passed": g["decision"]["passed"],
        "edge": sg.role_score(g["candidate"], "edge"),
        "no_harm": (g["decision"]["no_harm"] or {}).get("diff"),
        "nm1_liq": nm("noise_mm_1tick", "return_mean"),
        "nm1_mark": nm("noise_mm_1tick", "marked_return_mean"),
        "trades": (g["candidate"].get("activity") or {}).get("trades"),
    }
    rp = os.path.join(OUT, "result2.json")
    rows = json.load(open(rp)) if os.path.exists(rp) else {}
    rows[name] = row
    json.dump(rows, open(rp, "w"), indent=1)
    print(name, json.dumps(row), flush=True)


if __name__ == "__main__":
    main()
