"""Scratch: would the gate be passable if every validation cell carried information?"""

import copy, json, sys
from scipy import stats
from cda_rsi.evaluator import panel as P, score as S


def main():
    base = P.load_panel()
    p = copy.deepcopy(base)
    exo = {"exogenous": {"enabled": True}, "terminal_valuation": "settlement"}
    p["regimes"] = [r for r in base["regimes"] if r["split"] != "validation"] + [
        {"name": "exo_settlement", "split": "validation", "env": dict(exo)},
        {"name": "exo_batch", "split": "validation", "env": dict(exo, step_clearing="batch")},
        {
            "name": "exo_taker_10bps",
            "split": "validation",
            "env": dict(exo, maker_fee_bps=0, taker_fee_bps=10),
        },
        {"name": "exo_settlement_b", "split": "validation", "env": dict(exo, initial_price_min=40)},
    ]
    eps = int(sys.argv[1]) if len(sys.argv) > 1 else 4
    p["protocol"]["episodes_per_cell"] = eps
    if len(sys.argv) > 3:
        p["protocol"]["base_seed"] = int(sys.argv[3])
    cands = [
        {"name": "oracle", "kind": "oracle", "params": {"contracts": 6, "threshold": 1.0}},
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
    out = {}
    for c in cands:
        r = S.score(
            c, panel=p, check_freeze=False, workers=int(sys.argv[2]) if len(sys.argv) > 2 else 4
        )
        m = [x["return_mean"] for x in r["cells"]]
        pv = stats.ttest_1samp(m, 0, alternative="greater").pvalue
        out[c["name"]] = {
            "score_pct": r["score"] * 100,
            "p_vs_passive": pv,
            "cells": [
                (x["opponent"], x["regime"], round(x["return_mean"] * 100, 4)) for x in r["cells"]
            ],
        }
        print(c["name"], f"{r['score'] * 100:+.4f}%", "p", round(pv, 4), flush=True)
    json.dump(
        out, open(f"/tmp/proto/result_{eps}_{p['protocol']['base_seed']}.json", "w"), indent=1
    )


if __name__ == "__main__":
    main()
