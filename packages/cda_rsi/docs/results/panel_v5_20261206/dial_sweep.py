"""Scratch, unfrozen: edge-dial sweep. How much edge does the exo market give, as the
informed trader slows down / gets noisier and the fundamental moves more (in ticks)?
Scripted candidates only. Validation opponents, one exo regime per setting, never the test split."""

import copy, json, math, sys, time
from cda_rsi.evaluator import panel as P, score as S

EPS = int(sys.argv[1]) if len(sys.argv) > 1 else 16
WORKERS = int(sys.argv[2]) if len(sys.argv) > 2 else 4
OUT = sys.argv[3] if len(sys.argv) > 3 else "dial_result.json"


def setting(lag, noise, vol, informed=1):
    fund = {"volatility_ticks": 0.5 * vol, "jump_ticks": 4.0 * vol}
    inf = {"count": informed, "lag_steps": lag, "signal_noise_ticks": noise}
    return {
        "exogenous": {"enabled": True, "fundamental": fund, "informed_traders": inf},
        "terminal_valuation": "settlement",
    }


SETTINGS = {}
for vol in (1, 4):
    SETTINGS[f"noinf_v{vol}"] = setting(0, 0.5, vol, informed=0)
    for lag in (0, 4, 16):
        for noise in (0.5, 2.0):
            SETTINGS[f"lag{lag}_n{noise}_v{vol}"] = setting(lag, noise, vol)

CANDS = [
    {"name": "oracle_t1", "kind": "oracle", "params": {"contracts": 6, "threshold": 1.0}},
    {"name": "oracle_t2", "kind": "oracle", "params": {"contracts": 10, "threshold": 2.0}},
    {
        "name": "large_print",
        "kind": "large_print",
        "params": {"contracts": 5, "trigger": 25.0, "window": 4},
    },
    {
        "name": "mm_tight",
        "kind": "market_maker",
        "params": {"half_spread": 1, "size": 0.02, "max_inventory": 50, "refresh_every": 8},
    },
    {"name": "random", "kind": "random"},
]


def main():
    base = P.load_panel()
    out = {"episodes_per_cell": EPS, "settings": {}}
    for sname, env in SETTINGS.items():
        p = copy.deepcopy(base)
        p["regimes"] = [r for r in base["regimes"] if r["split"] != "validation"] + [
            {"name": sname, "split": "validation", "role": "edge", "env": env}
        ]
        p["protocol"]["episodes_per_cell"] = EPS
        res = {}
        for c in CANDS:
            t = time.time()
            r = S.score(c, panel=p, check_freeze=False, workers=WORKERS)
            cells = r["cells"]
            m = sum(x["return_mean"] for x in cells) / len(cells)
            sem = math.sqrt(sum(x["return_sem"] ** 2 for x in cells)) / len(cells)
            z = m / sem if sem > 0 else 0.0
            pval = 0.5 * math.erfc(z / math.sqrt(2))
            res[c["name"]] = {
                "pct": m * 100,
                "sem_pct": sem * 100,
                "p_gt0": pval,
                "cells": {x["opponent"]: round(x["return_mean"] * 100, 4) for x in cells},
                "pos": round(sum(x["final_position_mean_abs"] for x in cells) / len(cells), 1),
                "trades": round(sum(x["trades"] for x in cells) / len(cells), 1),
            }
            print(
                f"{sname:20} {c['name']:12} {m * 100:+.4f}% sem {sem * 100:.4f} p {pval:.4f} ({time.time() - t:.0f}s)",
                flush=True,
            )
        out["settings"][sname] = {"env": env, "results": res}
        json.dump(out, open(OUT, "w"), indent=1)


if __name__ == "__main__":
    main()
