"""Panel v6, candidate C2: C1's size-free predictor refitted with noise-only markets in its data
(pre-registered before running). C1 (v6_c1_20261212) failed no-harm: it traded noise flow in
noise_mm_1tick (-0.28%) and noise_mm_3tick (-0.14%). Here the fit also sees those markets (fresh
recorder seeds, not the panel's), where flow predicts nothing, so its weights shrink where flow
carries no information. Everything else as C1.

- Seat: gated_predictor with the 7 Dec hand gate settings unchanged (threshold 2, contracts 5,
  max_position 200, gate_window 32, min_prints 1.2, warmup 16, persist 1, flatten_last 0).
- Model: ridge (dataset.fit, its lambdas) on SIZE-FREE features only: count_1/4/16/cum,
  flow_norm_1/4/16/cum, touch_imbalance, depth_imbalance, spread_ticks, mid_move_ticks, time_left.
  No large_* and no flow_* (signed-volume sums scale with order size).
- Data: 256 recorder episodes each in v6's dial_settlement (seeds from 7,200,000),
  dial_settlement_u (7,300,000), noise_mm_1tick (7,400,000) and noise_mm_3tick (7,500,000),
  splits concatenated. Validation-split markets only; the test split is not touched.
- Primary rule: sanity_gate.decide on panel v6 VALIDATION (alpha 0.05, Holm over passive and
  random, no-harm margin -0.01%) passes AND edge >= +0.03%. Baselines: v6_baselines_20261212.
- Exploratory, not part of the rule: thresholds 1 and 3; edge in tell vs _u cells.
- If it passes: ledger add (panel v6, k=2), replicate on 5 fresh salts, sealed test only on
  Huan's typed OK.
Resumable: the model and each score are cached. usage: python c1.py [WORKERS]
"""

import json
import os
import sys
from datetime import datetime, timezone

import numpy as np

OUT = os.path.dirname(os.path.abspath(__file__))
BASE = "/mnt/project-files/rsi/v6_baselines_20261212"
FEATURES = (
    "count_1",
    "count_4",
    "count_16",
    "count_cum",
    "flow_norm_1",
    "flow_norm_4",
    "flow_norm_16",
    "flow_norm_cum",
    "touch_imbalance",
    "depth_imbalance",
    "spread_ticks",
    "mid_move_ticks",
    "time_left",
)
N = 256
MARKETS = (
    ("dial_settlement", 7_200_000),
    ("dial_settlement_u", 7_300_000),
    ("noise_mm_1tick", 7_400_000),
    ("noise_mm_3tick", 7_500_000),
)


def main():
    from cda_rsi import gate_search as gs, sanity_gate as sg
    from cda_rsi.baseline import dataset as D, episodes as E
    from cda_rsi.evaluator import freeze, panel as pm, score as sm

    workers = int(sys.argv[1]) if len(sys.argv) > 1 else 4
    digest = freeze.digest(freeze.current())
    hand = dict(gs.REFERENCES["hand_gate_7dec"]["params"])
    pre = os.path.join(OUT, "prereg.json")
    if not os.path.exists(pre):
        json.dump(
            {
                "written": datetime.now(timezone.utc).isoformat(),
                "digest": digest,
                "params": hand,
                "features": list(FEATURES),
                "markets": MARKETS,
                "episodes_per_market": N,
                "protocol": __doc__,
            },
            open(pre, "w"),
            indent=1,
        )
    prereg = json.load(open(pre))
    assert prereg["digest"] == digest, "evaluator changed since pre-registration"

    mpath = os.path.join(OUT, "model_c2.json")
    if not os.path.exists(mpath):
        panel = pm.load_panel()
        sets = {}
        for name, base in MARKETS:
            reg = next(r for r in panel["regimes"] if r["name"] == name)
            env = pm.env_for(panel, reg)
            E.exo_env = lambda steps=None, regime=None, _e=env: dict(_e)
            sets[name] = D.collect(N, workers=workers, base=base)
        mixed = {
            k: {
                "X": np.concatenate([sets[m][k]["X"] for m in sets]),
                "y": np.concatenate([sets[m][k]["y"] for m in sets]),
            }
            for k in D.SPLITS
        }
        model = D.fit(mixed, features=FEATURES)
        rep = model["report"]
        rep["r2_by_market"] = {
            m: D.r2(
                sets[m]["test"]["y"], D.predict(model, D.columns(sets[m], FEATURES)["test"]["X"])
            )
            for m in sets
        }
        json.dump(model, open(mpath, "w"), indent=1)
    model = json.load(open(mpath))
    print(
        "FIT",
        json.dumps(model["report"].get("r2_by_market")),
        {k: round(v, 3) for k, v in model["report"]["weights"].items()},
        flush=True,
    )

    base = {n: json.load(open(os.path.join(BASE, f"{n}.json"))) for n in sg.BASELINES}
    rows = {}
    for thr in (2.0, 1.0, 3.0):
        name = f"thr{thr:g}"
        path = os.path.join(OUT, f"{name}.json")
        if not os.path.exists(path):
            s = gs.spec(f"c2_{name}", gs.KIND, dict(hand, threshold=thr), model)
            json.dump(
                sg._slim(sm.score(s, "validation", workers)),
                open(path, "w"),
                indent=1,
                default=float,
            )
        rec = json.load(open(path))
        d = sg.decide(rec, base)
        edge = sg.role_score(rec, "edge")
        cells = rec.get("cells") or []

        def grp(u):
            v = [
                c["return_mean"]
                for c in cells
                if c.get("role") == "edge" and c["regime"].endswith("_u") == u
            ]
            return float(np.mean(v)) if v else None

        rows[name] = {
            "passed": bool(d["passed"]),
            "edge": edge,
            "edge_bar_met": edge is not None and edge >= gs.DEFAULTS["min_edge"],
            "p_passive": d["tests"]["passive"]["p"],
            "vs_random": d["tests"]["random"]["diff"],
            "p_random": d["tests"]["random"]["p"],
            "no_harm": (d["no_harm"] or {}).get("diff"),
            "edge_tell": grp(False),
            "edge_u": grp(True),
        }
        print(name, json.dumps(rows[name], default=float), flush=True)
        json.dump(
            {"digest": digest, "rows": rows},
            open(os.path.join(OUT, "result.json"), "w"),
            indent=1,
            default=float,
        )
    r = rows["thr2"]
    print("DONE primary", r["passed"] and r["edge_bar_met"], flush=True)


if __name__ == "__main__":
    main()
