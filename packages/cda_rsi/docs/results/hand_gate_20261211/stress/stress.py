"""Stress test of the 2026-12-07 hand gate (Huan chose it, 2026-12-11 15:50 UTC). VALIDATION only:
panel v5's test split is spent. Scratch and unofficial: nothing here enters the ledger.

Pre-registered (written to prereg.json before any score):
A. Settings +-25%, one at a time, on the validation episodes (baseline seeds): threshold 1.5/2.5,
   contracts 4/6, gate_window 24/40, min_prints 0.9/1.5, warmup 12/20. Robust if >= 8 of 10
   pass `sanity_gate.decide` (alpha 0.05) and all 10 have edge > 0.
B. Five more seed sets: salts 101-105 through ledger.salted_panel (outside the ledger's 1..k
   range, not ledger replications). Reported: passes at alpha 0.05, edge and no-harm per set.
C. No size tell: every edge regime's informed trader capped at 10 lots and drawing its size
   uniformly 1..10 like the noise traders (scratch patch sizetell_patch.py, CDA_SIZETELL=random,
   as in the 2026-12-07 size-tell check). The frozen predictor puts most weight on large_1/4.
D. Higher fees: every edge regime with maker 0 / taker 20 bps (validation has 10 bps).
Latency: gym-CDA has no order latency setting, so it is not tested.
Each record is cached; a rerun skips what is saved. usage: python stress.py PART [WORKERS]
"""

import copy
import json
import os
import shutil
import sys
from datetime import datetime, timezone

OUT = os.path.dirname(os.path.abspath(__file__))
ARM = "hand_gate_7dec"
VARIANTS = {
    "threshold": (1.5, 2.5),
    "contracts": (4, 6),
    "gate_window": (24, 40),
    "min_prints": (0.9, 1.5),
    "warmup": (12, 20),
}
SALTS = [101, 102, 103, 104, 105]


def edge_panel(panel, fn):
    p = copy.deepcopy(panel)
    for r in p["regimes"]:
        if r.get("split") == "validation" and r.get("role") == "edge":
            fn(r["env"])
    p["_stress"] = True
    return p


def no_tell(env):
    env["exogenous"]["informed_traders"]["max_size"] = 10


def fees(env):
    env["maker_fee_bps"] = 0
    env["taker_fee_bps"] = 20


def main():
    from cda_rsi import gate_search as gs, ledger, sanity_gate as sg
    from cda_rsi.evaluator import freeze, panel as panel_mod, score as score_mod

    part = sys.argv[1]
    workers = int(sys.argv[2]) if len(sys.argv) > 2 else 4
    panel = panel_mod.load_panel()
    model_file = gs.model_path(gs.DEFAULTS)
    model = json.load(open(model_file))
    hand = dict(gs.REFERENCES[ARM]["params"])
    pre = os.path.join(OUT, "prereg.json")
    if not os.path.exists(pre):
        json.dump(
            {
                "written": datetime.now(timezone.utc).isoformat(),
                "digest": freeze.digest(freeze.current()),
                "params": hand,
                "model_sha256": gs.sha256_file(model_file),
                "protocol": __doc__,
            },
            open(pre, "w"),
            indent=1,
        )

    def gate(folder, params, p):
        os.makedirs(folder, exist_ok=True)
        g = gs.gate_check(
            folder,
            params,
            model,
            lambda s, pp: score_mod.score(s, "validation", workers, panel=pp),
            p,
            None,
        )
        d = g["decision"]
        row = {
            "passed": d["passed"],
            "edge": sg.role_score(g["candidate"], "edge"),
            "vs_passive": d["tests"]["passive"]["diff"],
            "p_passive": d["tests"]["passive"]["p"],
            "vs_random": d["tests"]["random"]["diff"],
            "p_random": d["tests"]["random"]["p"],
            "no_harm": (d["no_harm"] or {}).get("diff"),
        }
        print(folder.replace(OUT, ""), json.dumps(row), flush=True)
        return row

    res_path = os.path.join(OUT, f"result_{part}.json")
    rows = {}
    if part == "A":
        base_dir = os.path.join(OUT, "A")
        src = "/mnt/project-files/rsi/handgate_rep_20261211/validation"
        os.makedirs(base_dir, exist_ok=True)
        rows["hand"] = gate(src, hand, panel)
        for k, vals in VARIANTS.items():
            for v in vals:
                name = f"{k}_{v}"
                d = os.path.join(base_dir, name)
                os.makedirs(d, exist_ok=True)
                for b in ("passive", "random"):  # same episodes: reuse the cached baselines
                    t = os.path.join(d, f"{b}.json")
                    if not os.path.exists(t):
                        shutil.copy(os.path.join(src, f"{b}.json"), t)
                rows[name] = gate(d, dict(hand, **{k: v}), panel)
    elif part == "B":
        for s in SALTS:
            rows[f"salt_{s}"] = gate(
                os.path.join(OUT, "B", f"salt_{s}"), hand, ledger.salted_panel(panel, s)
            )
    elif part == "C":
        assert os.environ.get("CDA_SIZETELL") == "random", "run part C with CDA_SIZETELL=random"
        rows["no_size_tell"] = gate(os.path.join(OUT, "C"), hand, edge_panel(panel, no_tell))
    elif part == "D":
        rows["taker_20bps"] = gate(os.path.join(OUT, "D"), hand, edge_panel(panel, fees))
    json.dump(rows, open(res_path, "w"), indent=1, default=float)
    print("DONE", part, flush=True)


if __name__ == "__main__":
    main()
