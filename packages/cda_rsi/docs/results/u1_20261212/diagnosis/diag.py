"""Diagnostic (exploratory, validation, not pre-registered as a candidate): does G2's no-harm loss
come from inventory left at the episode's end? G2's point with flatten_last 32/64/128 and caps
20/50, on the official validation episodes (baselines reused). Cached per variant.
usage: python diag.py [WORKERS]"""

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
VARIANTS = {
    "flatten_32": {"flatten_last": 32},
    "flatten_64": {"flatten_last": 64},
    "flatten_128": {"flatten_last": 128},
    "cap_50": {"max_position": 50},
    "cap_20": {"max_position": 20},
}


def main():
    from cda_rsi import gate_search as gs, sanity_gate as sg
    from cda_rsi.evaluator import panel as pm, score as sm

    workers = int(sys.argv[1]) if len(sys.argv) > 1 else 4
    panel = pm.load_panel()
    model = json.load(open(MODEL))
    rows = {}
    for name, over in VARIANTS.items():
        d = os.path.join(OUT, name)
        os.makedirs(d, exist_ok=True)
        for b in ("passive", "random"):
            if not os.path.exists(os.path.join(d, f"{b}.json")):
                shutil.copy(os.path.join(BASE, f"{b}.json"), os.path.join(d, f"{b}.json"))
        g = gs.gate_check(
            d,
            dict(POINT, **over),
            model,
            lambda s, pp: sm.score(s, "validation", workers, panel=pp),
            panel,
            None,
        )
        c = g["candidate"]["cells"]
        nm = lambda reg, key: 100 * sum(x[key] for x in c if x["regime"] == reg) / 4
        rows[name] = {
            "passed": g["decision"]["passed"],
            "edge": sg.role_score(g["candidate"], "edge"),
            "no_harm": (g["decision"]["no_harm"] or {}).get("diff"),
            "nm1_liq": nm("noise_mm_1tick", "return_mean"),
            "nm1_mark": nm("noise_mm_1tick", "marked_return_mean"),
            "trades": (g["candidate"].get("activity") or {}).get("trades"),
        }
        print(name, json.dumps(rows[name]), flush=True)
        json.dump(rows, open(os.path.join(OUT, "result.json"), "w"), indent=1)
    print("DONE", flush=True)


if __name__ == "__main__":
    main()
