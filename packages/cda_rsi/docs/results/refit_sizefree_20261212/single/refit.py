"""Size-free predictor refit (Huan chose "Refit without size, then panel v6", 2026-12-12 00:10 UTC).
Scratch, VALIDATION only (panel v5's test split is spent); no ledger entry, no evaluator change.

Pre-registered (written to prereg.json before the fit and any score):
- Data: panel v5's default dial regime with the informed trader capped at 10 lots and drawing its
  size uniformly 1..10 like the noise traders (CDA_SIZETELL=random, the 2026-12-07 patch), 256
  episodes (dataset.collect: 1/2 train, 1/4 lambda choice, 1/4 test), dataset seeds, not panel seeds.
- Features: PublicView's 13 minus large_1, large_4, large_16, large_cum (their columns are zeroed
  before the fit, so their weights are 0 and they are ignored wherever they fire).
- Seat: gated_predictor with the 7 Dec hand gate's settings unchanged (threshold 2, contracts 5,
  max_position 200, gate_window 32, min_prints 1.2, warmup 16, persist 1, flatten_last 0) and the
  new model. No tuning on panel episodes.
- Primary: `sanity_gate.decide` (alpha 0.05) on panel v5 validation in BOTH markets: (1) no size
  tell (every edge regime: informed max 10, random sizes) and (2) panel v5 as frozen. Pass = both.
- Secondary (reported, not deciding): thresholds 1 and 3 in both markets; fit R2; weights.
usage: CDA_SIZETELL=random PYTHONPATH=site python refit.py [WORKERS]
"""

import copy
import json
import os
import shutil
import sys
from datetime import datetime, timezone

import numpy as np

OUT = os.path.dirname(os.path.abspath(__file__))
DROP = ("large_1", "large_4", "large_16", "large_cum")
N_EPISODES = 256
STRESS = "/mnt/project-files/rsi/handgate_stress_20261211"
REP = "/mnt/project-files/rsi/handgate_rep_20261211/validation"


def no_tell(env):
    env["exogenous"]["informed_traders"]["max_size"] = 10


def main():
    assert os.environ.get("CDA_SIZETELL") == "random", "run with CDA_SIZETELL=random"
    from cda_rsi import gate_search as gs, sanity_gate as sg
    from cda_rsi.baseline import dataset as D, episodes as E
    from cda_rsi.baseline.public import PublicView
    from cda_rsi.evaluator import freeze, panel as pm, score as sm

    workers = int(sys.argv[1]) if len(sys.argv) > 1 else 4
    panel = pm.load_panel()
    hand = dict(gs.REFERENCES["hand_gate_7dec"]["params"])
    pre = os.path.join(OUT, "prereg.json")
    if not os.path.exists(pre):
        json.dump(
            {
                "written": datetime.now(timezone.utc).isoformat(),
                "digest": freeze.digest(freeze.current()),
                "params": hand,
                "drop": list(DROP),
                "episodes": N_EPISODES,
                "protocol": __doc__,
            },
            open(pre, "w"),
            indent=1,
        )

    mpath = os.path.join(OUT, "model_sizefree.json")
    if not os.path.exists(mpath):
        reg_name = E.default_regime(panel)
        reg = copy.deepcopy(next(r for r in panel["regimes"] if r["name"] == reg_name))
        no_tell(reg["env"])
        env = pm.env_for(panel, reg)
        E.exo_env = lambda steps=None, regime=None, _e=env: dict(_e)
        data = D.collect(N_EPISODES, workers=workers)
        idx = [PublicView.FEATURES.index(f) for f in DROP]
        for split in data.values():
            split["X"][:, idx] = 0.0
        model = D.fit(data)
        model["report"]["dropped"] = list(DROP)
        model["report"]["regime"] = reg_name
        model["report"]["market"] = (
            "informed max_size 10, sizes uniform 1..10 (CDA_SIZETELL=random)"
        )
        old = json.load(open(gs.model_path(gs.DEFAULTS)))
        te = data["test"]
        model["report"]["frozen_v5_model_r2_here"] = D.r2(te["y"], D.predict(old, te["X"]))
        pred = D.predict(model, te["X"])
        big = np.abs(pred) > 2
        model["report"]["share_abs_pred_gt2"] = float(big.mean())
        model["report"]["sign_hit_abs_pred_gt2"] = (
            float((np.sign(pred) == np.sign(te["y"]))[big].mean()) if big.any() else None
        )
        json.dump(model, open(mpath, "w"), indent=1)
    model = json.load(open(mpath))
    rep = model["report"]
    print(
        "FIT test_r2",
        rep["test_r2"],
        "frozen model r2 here",
        rep["frozen_v5_model_r2_here"],
        "weights",
        {k: round(v, 3) for k, v in rep["weights"].items()},
        flush=True,
    )

    markets = {"no_tell": (copy.deepcopy(panel), os.path.join(STRESS, "C")), "v5": (panel, REP)}
    for r in markets["no_tell"][0]["regimes"]:
        if r.get("split") == "validation" and r.get("role") == "edge":
            no_tell(r["env"])
    rows = {}
    for mk, (p, base_dir) in markets.items():
        for thr in (2.0, 1.0, 3.0):
            folder = os.path.join(OUT, f"{mk}_thr{thr:g}")
            os.makedirs(folder, exist_ok=True)
            for b in ("passive", "random"):  # same episodes and market: reuse the baselines
                t = os.path.join(folder, f"{b}.json")
                if not os.path.exists(t):
                    shutil.copy(os.path.join(base_dir, f"{b}.json"), t)
            g = gs.gate_check(
                folder,
                dict(hand, threshold=thr),
                model,
                lambda s, pp: sm.score(s, "validation", workers, panel=pp),
                p,
                None,
            )
            d = g["decision"]
            rows[f"{mk}_thr{thr:g}"] = row = {
                "passed": d["passed"],
                "edge": sg.role_score(g["candidate"], "edge"),
                "p_passive": d["tests"]["passive"]["p"],
                "vs_random": d["tests"]["random"]["diff"],
                "p_random": d["tests"]["random"]["p"],
                "no_harm": (d["no_harm"] or {}).get("diff"),
            }
            print(mk, thr, json.dumps(row), flush=True)
            json.dump(rows, open(os.path.join(OUT, "result.json"), "w"), indent=1, default=float)
    prim = rows["no_tell_thr2"]["passed"] and rows["v5_thr2"]["passed"]
    print("DONE primary", prim, flush=True)


if __name__ == "__main__":
    main()
