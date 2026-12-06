"""Scratch, unfrozen: can public data predict the hidden mispricing in the dial market?
Ridge on PublicView's 13 features (cda_rsi.baseline), passive recorder, seeds 7,000,000+.
Then score the predictor rule in that market. Never touches the test split."""

import copy, json, math, sys
import numpy as np
from cda_rsi.baseline import dataset as D, episodes as E
from cda_rsi.evaluator import panel as P, score as S

WORKERS = int(sys.argv[1]) if len(sys.argv) > 1 else 4
SEEDS = int(sys.argv[2]) if len(sys.argv) > 2 else 64
OUTDIR = sys.argv[3] if len(sys.argv) > 3 else "."


def market(lag, noise, vol):
    return {
        "exogenous": {
            "enabled": True,
            "fundamental": {"volatility_ticks": 0.5 * vol, "jump_ticks": 4.0 * vol},
            "informed_traders": {"count": 1, "lag_steps": lag, "signal_noise_ticks": noise},
        },
        "terminal_valuation": "settlement",
    }


MARKETS = {
    "today_lag0_n0.5_v1": market(0, 0.5, 1),
    "dial_lag4_n0.5_v4": market(4, 0.5, 4),
    "dial_lag16_n0.5_v4": market(16, 0.5, 4),
}


def main():
    base = P.load_panel()
    out = {}
    for name, regime_env in MARKETS.items():
        env = P.env_for(base, {"name": name, "split": "validation", "env": regime_env})
        E.exo_env = lambda steps=None, regime=None, _e=env: dict(_e)
        data = D.collect(SEEDS, workers=WORKERS)
        model = D.fit(data)
        rep = model["report"]
        te = data["test"]
        pred = D.predict(model, te["X"])
        y = te["y"]
        stats = {
            "test_r2": rep["test_r2"],
            "validation_r2": rep["validation_r2"],
            "target_sd_ticks": rep["target_sd_ticks"],
            "lambda": model["lambda"],
            "share_abs_y_gt1": float((abs(y) > 1).mean()),
            "share_abs_y_gt2": float((abs(y) > 2).mean()),
            "share_abs_pred_gt1": float((abs(pred) > 1).mean()),
            "share_abs_pred_gt2": float((abs(pred) > 2).mean()),
            "sign_hit_when_pred_gt2": float((np.sign(pred) == np.sign(y))[abs(pred) > 2].mean())
            if (abs(pred) > 2).any()
            else None,
            "mean_y_when_pred_gt2_signed": float((np.sign(pred) * y)[abs(pred) > 2].mean())
            if (abs(pred) > 2).any()
            else None,
            "weights": rep["weights"],
        }
        print(name, json.dumps({k: v for k, v in stats.items() if k != "weights"}), flush=True)
        json.dump(model, open(f"{OUTDIR}/model_{name}.json", "w"))
        # score the predictor rule in this market (validation opponents, 8 eps per cell)
        p = copy.deepcopy(base)
        p["regimes"] = [r for r in base["regimes"] if r["split"] != "validation"] + [
            {"name": name, "split": "validation", "role": "edge", "env": regime_env}
        ]
        p["protocol"]["episodes_per_cell"] = 8
        scores = {}
        for contracts in (5, 10):
            for thr in (1.0, 2.0, 3.0):
                c = {
                    "name": f"pred_c{contracts}_t{thr}",
                    "kind": "predictor",
                    "params": {"model": model, "contracts": contracts, "threshold": thr},
                }
                r = S.score(c, panel=p, check_freeze=False, workers=WORKERS)
                cells = r["cells"]
                m = sum(x["return_mean"] for x in cells) / len(cells)
                sem = math.sqrt(sum(x["return_sem"] ** 2 for x in cells)) / len(cells)
                pv = 0.5 * math.erfc((m / sem if sem else 0) / math.sqrt(2))
                scores[c["name"]] = {
                    "pct": m * 100,
                    "sem_pct": sem * 100,
                    "p_gt0": pv,
                    "cells": {x["opponent"]: round(x["return_mean"] * 100, 4) for x in cells},
                }
                print(
                    f"  {c['name']:16} {m * 100:+.4f}% sem {sem * 100:.4f} p {pv:.4f}", flush=True
                )
        out[name] = {"env": regime_env, "fit": stats, "predictor_scores": scores}
        json.dump(out, open(f"{OUTDIR}/predict_check.json", "w"), indent=1)


if __name__ == "__main__":
    main()
