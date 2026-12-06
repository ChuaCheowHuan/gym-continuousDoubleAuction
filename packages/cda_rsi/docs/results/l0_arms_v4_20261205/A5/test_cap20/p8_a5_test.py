"""ONE-TIME sealed test-split score of A5 + pinned overlay 20-lot cap (approved by Huan, 2026-12-06).

Protocol (fixed before any test-split episode runs; written to prereg.json first):
- Candidate: A5 (cda_rsi PR #51) + overlay phi {"max_position": 20, "inv_soft": 10,
  "inv_skew": 1.0, "max_loss": 0.0}, exactly as gated on validation (gate_overlay.py).
- Rows: every kept checkpoint (iter 392/441/489) x module (policy_0/1) x seeds 0-4 = 30 rows.
  No retraining, no tuning. Baselines passive and random are scored on the test split too
  (the gate's paired test needs the same cells; passive must be exactly 0).
- Primary decision: the rule A5 passed on validation, unchanged: `seedplan.look` at 5 seeds.
  Per seed, score = mean test score of the two iter-489 modules; gate_passed = any of the
  seed's 6 rows passes `sanity_gate.decide` against the test-split baselines. Pass needs
  >= 3 of 5 seeds gate-passed and one-sided t p < 0.025.
- Secondary (reported, not deciding): same t p against 0.05; per-row gate results.
- Resumable only for rows whose records are already saved; a saved row is never re-scored.
usage: python p8_a5_test.py OUT_DIR
"""

import glob
import json
import os
import sys
from datetime import datetime, timezone

from cda_rsi import sanity_gate as sg, seedplan
from cda_rsi.evaluator import freeze, score as score_mod
from cda_rsi.execution import overlay as overlay_mod

ARM = r"C:\Users\User\Documents\Code\GitHub\gym_CDA\rsi_runs\out\p_20261205\l0\A5"
ITERS = ("iter_00392", "iter_00441", "iter_00489")
MODULES = ("policy_0", "policy_1")
SEEDS = ("seed0", "seed1", "seed2", "seed3", "seed4")
PHI = {"max_position": 20, "inv_soft": 10, "inv_skew": 1.0, "max_loss": 0.0}
REASON = (
    "A5 + 20-lot cap: single sealed test-split use approved by Huan 2026-12-06 after "
    "seed-plan look 2 pass on validation (cda_rsi PR #55)"
)


def dump(path, obj):
    tmp = path + ".tmp"
    with open(tmp, "w") as fh:
        json.dump(obj, fh, indent=1, default=str)
    os.replace(tmp, path)


def main():
    out = sys.argv[1]
    os.makedirs(out, exist_ok=True)
    workers = int(os.environ.get("WORKERS", "6"))
    digest = freeze.verify()
    phi = overlay_mod.validate(dict(PHI))
    prereg = os.path.join(out, "prereg.json")
    if not os.path.exists(prereg):
        dump(
            prereg,
            {
                "written": datetime.now(timezone.utc).isoformat(),
                "digest": digest,
                "arm": ARM,
                "phi": phi,
                "iters": ITERS,
                "modules": MODULES,
                "seeds": SEEDS,
                "reason": REASON,
                "protocol": __doc__,
            },
        )
    recs_path = os.path.join(out, "records.json")
    recs = json.load(open(recs_path)) if os.path.exists(recs_path) else {}

    for name, spec in sg.BASELINES.items():
        if name not in recs:
            rec = score_mod.score(
                spec, split="test", workers=workers, unseal_test=REASON + f" [baseline {name}]"
            )
            recs[name] = sg._slim(rec)
            dump(recs_path, recs)
            print("baseline", name, rec["score"], flush=True)
    base = {n: recs[n] for n in sg.BASELINES}
    assert all(c["return_mean"] == 0.0 for c in base["passive"]["cells"]), "passive not 0"

    rows = []
    for seed in SEEDS:
        for it in ITERS:
            ck = os.path.join(ARM, seed, "chkpt", it)
            for mod in MODULES:
                key = f"{seed}:{it}:{mod}"
                if key not in recs:
                    spec = sg.module_spec(ck, mod, f"A5:{key}+cap20")
                    spec["overlay"] = phi
                    rec = score_mod.score(
                        spec, split="test", workers=workers, unseal_test=REASON + f" [{key}]"
                    )
                    recs[key] = sg._slim(rec)
                    dump(recs_path, recs)
                rec = recs[key]
                d = sg.decide(rec, base)
                t = d["tests"]
                rows.append(
                    {
                        "seed": seed,
                        "iter": it,
                        "module": mod,
                        "status": rec["status"],
                        "score": rec["score"],
                        "score_sem": rec["score_sem"],
                        "passed": d["passed"],
                        "diff_passive": t["passive"]["diff"],
                        "p_passive": t["passive"]["p"],
                        "wins_passive": t["passive"]["wins"],
                        "diff_random": t["random"]["diff"],
                        "p_random": t["random"]["p"],
                    }
                )
                r = rows[-1]
                print(
                    key,
                    "PASS" if r["passed"] else "fail",
                    "score",
                    r["score"],
                    "p_passive",
                    r["p_passive"],
                    "p_random",
                    r["p_random"],
                    flush=True,
                )

    seeds = []
    for seed in SEEDS:
        mine = [r for r in rows if r["seed"] == seed]
        fin = [r for r in mine if r["iter"] == ITERS[-1]]
        seeds.append(
            {
                "seed": seed,
                "score": sum(r["score"] for r in fin) / len(fin),
                "gate_passed": any(r["passed"] for r in mine),
            }
        )
    look = seedplan.look([s["score"] for s in seeds], [s["gate_passed"] for s in seeds])
    result = {
        "digest": digest,
        "split": "test",
        "phi": phi,
        "rows": rows,
        "seeds": seeds,
        "look": look,
        "secondary_t_p_lt_0.05": bool(look["p_t"] is not None and look["p_t"] < 0.05),
        "baseline_scores": {n: base[n]["score"] for n in base},
        "finished": datetime.now(timezone.utc).isoformat(),
    }
    dump(os.path.join(out, "result.json"), result)
    print(json.dumps({"seeds": seeds, "look": look}, indent=1, default=str))


if __name__ == "__main__":
    main()
