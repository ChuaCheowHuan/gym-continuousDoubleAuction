"""Follow-up to refit_sizefree (pre-registered before running): the size-free ridge fitted on BOTH
markets mixed, because the predictor fitted in the no-tell market alone passed there (+0.213%) and
had no edge in panel v5 (+0.001%). Scratch, VALIDATION only.

- Data: 256 episodes in the no-tell dial market (informed max 10, sizes 1..10; dataset seeds from
  7,000,000) + 256 in panel v5's dial market as frozen (seeds from 7,100,000); splits concatenated.
  The patch here applies only where informed max_size <= 10, so both markets run in one process.
- Features: all but large_1, large_4, large_16, large_cum (zeroed). Diagnostic: R2 of each
  single-market model on the other market's test rows.
- Seat and primary rule as in refit_sizefree: hand gate settings, threshold 2, `decide` alpha 0.05
  on panel v5 validation in both markets; pass = both. Thresholds 1 and 3 reported.
usage: CDA_SIZETELL=random PYTHONPATH=site python refit_mixed.py [WORKERS]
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
N = 256
STRESS = "/mnt/project-files/rsi/handgate_stress_20261211"
REP = "/mnt/project-files/rsi/handgate_rep_20261211/validation"
FIRST = "/mnt/project-files/rsi/refit_sizefree_20261212/model_sizefree.json"


def no_tell(env):
    env["exogenous"]["informed_traders"]["max_size"] = 10


def main():
    assert os.environ.get("CDA_SIZETELL") == "random"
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
                "episodes_per_market": N,
                "protocol": __doc__,
            },
            open(pre, "w"),
            indent=1,
        )
    mpath = os.path.join(OUT, "model_mixed.json")
    if not os.path.exists(mpath):
        reg_name = E.default_regime(panel)
        reg = next(r for r in panel["regimes"] if r["name"] == reg_name)
        nt = copy.deepcopy(reg)
        no_tell(nt["env"])
        idx = [PublicView.FEATURES.index(f) for f in DROP]
        sets = {}
        for name, r, base in (("no_tell", nt, 7_000_000), ("v5", reg, 7_100_000)):
            env = pm.env_for(panel, r)
            E.exo_env = lambda steps=None, regime=None, _e=env: dict(_e)
            d = D.collect(N, workers=workers, base=base)
            for s in d.values():
                s["X"][:, idx] = 0.0
            sets[name] = d
        mixed = {
            k: {
                "X": np.concatenate([sets[m][k]["X"] for m in sets]),
                "y": np.concatenate([sets[m][k]["y"] for m in sets]),
            }
            for k in D.SPLITS
        }
        model = D.fit(mixed)
        first = json.load(open(FIRST))
        v5only = D.fit(sets["v5"])
        rep = model["report"]
        rep["dropped"] = list(DROP)
        rep["r2_by_market"] = {
            m: {
                "mixed": D.r2(sets[m]["test"]["y"], D.predict(model, sets[m]["test"]["X"])),
                "fit_no_tell_only": D.r2(
                    sets[m]["test"]["y"], D.predict(first, sets[m]["test"]["X"])
                ),
                "fit_v5_only": D.r2(sets[m]["test"]["y"], D.predict(v5only, sets[m]["test"]["X"])),
            }
            for m in sets
        }
        rep["v5_only_weights"] = v5only["report"]["weights"]
        json.dump(model, open(mpath, "w"), indent=1)
    model = json.load(open(mpath))
    rep = model["report"]
    print(
        "FIT",
        json.dumps(rep["r2_by_market"]),
        {k: round(v, 3) for k, v in rep["weights"].items()},
        "v5-only",
        {k: round(v, 3) for k, v in rep["v5_only_weights"].items()},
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
            for b in ("passive", "random"):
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
    print("DONE primary", rows["no_tell_thr2"]["passed"] and rows["v5_thr2"]["passed"], flush=True)


if __name__ == "__main__":
    main()
