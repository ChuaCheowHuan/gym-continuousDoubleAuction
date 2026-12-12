"""Stress test of G2's best point (Huan, 2026-12-12 07:37 UTC: "stress-test G2 first").
Panel v6 VALIDATION only (the sealed test is not touched). Scratch and unofficial: nothing here
enters the ledger. Seat: gated_predictor, C1's model (docs/results/v6_20261212/c1/model_c1.json),
G2's point {threshold 2.4519, contracts 2, max_position 140, gate_window 8, min_prints 1.0771,
warmup 7, persist 2, flatten_last 4}.

Pre-registered (written to prereg.json before any score); "pass" = sanity_gate.decide (alpha 0.05)
AND edge >= +0.03% AND no-harm >= -0.01% (G2's candidate rule):
A. Each setting moved about 25% down and up, one at a time, on the official validation episodes
   (baselines reused from v6_baselines_20261212, same episodes): threshold 1.84/3.06, contracts
   1/3, max_position 105/175, gate_window 6/10, min_prints 0.81/1.35, warmup 5/9, persist 1/3,
   flatten_last 3/5; plus G2's point itself (must reproduce the holdout, +0.0466%/-0.0084%).
   Robust if >= 13 of 16 pass and all 16 have edge > 0 and pass the sanity gate.
B. Five more seed sets: salts 101-105 (ledger.salted_panel, outside the ledger's range).
   Robust if >= 4 of 5 pass.
C. Fees: every edge regime with maker 0 / taker 20 bps. Reported (pass/fail).
D. Size scale: every validation regime with an exogenous market gets noise traders of 1-15 lots
   and, where informed traders trade, informed sizes uniform 1-15 (the sealed test's size range,
   in validation markets). Reported (pass/fail): a dry run of the test's size shift.
Each record is cached; a rerun skips what is saved. usage: python stress.py PART [WORKERS]
"""

import copy
import json
import os
import shutil
import sys
from datetime import datetime, timezone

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
    "threshold": (1.84, 3.06),
    "contracts": (1, 3),
    "max_position": (105, 175),
    "gate_window": (6, 10),
    "min_prints": (0.81, 1.35),
    "warmup": (5, 9),
    "persist": (1, 3),
    "flatten_last": (3, 5),
}
SALTS = [101, 102, 103, 104, 105]


def edited(panel, fn, role=None):
    p = copy.deepcopy(panel)
    for r in p["regimes"]:
        if r.get("split") == "validation" and (role is None or r.get("role") == role):
            fn(r["env"])
    p["_stress"] = True
    return p


def fees(env):
    env["maker_fee_bps"] = 0
    env["taker_fee_bps"] = 20


def sizes15(env):
    exo = env.get("exogenous")
    if not exo or not exo.get("enabled"):
        return
    exo.setdefault("noise_traders", {})["max_size"] = 15
    inf = exo.setdefault("informed_traders", {})
    if inf.get("count", 1) != 0:
        inf["size_mode"] = "uniform"
        inf["max_size"] = 15


def main():
    from cda_rsi import gate_search as gs, ledger, sanity_gate as sg
    from cda_rsi.evaluator import freeze, panel as panel_mod, score as score_mod

    part = sys.argv[1]
    workers = int(sys.argv[2]) if len(sys.argv) > 2 else 4
    panel = panel_mod.load_panel()
    model = json.load(open(MODEL))
    pre = os.path.join(OUT, "prereg.json")
    if not os.path.exists(pre):
        json.dump(
            {
                "written": datetime.now(timezone.utc).isoformat(),
                "digest": freeze.digest(freeze.current()),
                "point": POINT,
                "model_sha256": gs.sha256_file(MODEL),
                "protocol": __doc__,
            },
            open(pre, "w"),
            indent=1,
        )

    def gate(folder, params, p, reuse=False):
        os.makedirs(folder, exist_ok=True)
        if reuse:
            for b in ("passive", "random"):
                t = os.path.join(folder, f"{b}.json")
                if not os.path.exists(t):
                    shutil.copy(os.path.join(BASE, f"{b}.json"), t)
        g = gs.gate_check(
            folder,
            params,
            model,
            lambda s, pp: score_mod.score(s, "validation", workers, panel=pp),
            p,
            None,
        )
        d = g["decision"]
        edge = sg.role_score(g["candidate"], "edge")
        nh = (d["no_harm"] or {}).get("diff")
        row = {
            "gate": d["passed"],
            "edge": edge,
            "no_harm": nh,
            "passed": bool(
                d["passed"]
                and edge is not None
                and edge >= 0.0003
                and nh is not None
                and nh >= -0.0001
            ),
            "p_passive": d["tests"]["passive"]["p"],
            "vs_random": d["tests"]["random"]["diff"],
            "p_random": d["tests"]["random"]["p"],
        }
        print(folder.replace(OUT, ""), json.dumps(row), flush=True)
        return row

    rows = {}
    if part == "A":
        rows["point"] = gate(os.path.join(OUT, "A", "point"), POINT, panel, reuse=True)
        for k, vals in VARIANTS.items():
            for v in vals:
                rows[f"{k}_{v}"] = gate(
                    os.path.join(OUT, "A", f"{k}_{v}"), dict(POINT, **{k: v}), panel, reuse=True
                )
    elif part == "B":
        for s in SALTS:
            rows[f"salt_{s}"] = gate(
                os.path.join(OUT, "B", f"salt_{s}"), POINT, ledger.salted_panel(panel, s)
            )
    elif part == "C":
        rows["taker_20bps"] = gate(os.path.join(OUT, "C"), POINT, edited(panel, fees, "edge"))
    elif part == "D":
        rows["sizes_1_15"] = gate(os.path.join(OUT, "D"), POINT, edited(panel, sizes15))
    json.dump(rows, open(os.path.join(OUT, f"result_{part}.json"), "w"), indent=1, default=float)
    print("DONE", part, flush=True)


if __name__ == "__main__":
    main()
