"""ONE-TIME sealed test-split score of the 7 Dec hand gate (Huan typed "Unseal for the hand gate",
2026-12-11 14:25 UTC, after `ledger ready --arm hand_gate_7dec` returned READY).

Protocol (fixed before any test-split episode runs; written to prereg.json first):
- Candidate: gated_predictor with gate_search.REFERENCES["hand_gate_7dec"] params (threshold 2,
  contracts 5, max_position 200, gate_window 32, min_prints 1.2, warmup 16, persist 1,
  flatten_last 0) and the frozen panel v5 model.json. No tuning, nothing changed.
- Baselines passive and random scored on the test split too (same cells and seeds).
- Primary decision: `sanity_gate.decide(candidate, {passive, random})` at its default alpha
  0.05 (Holm over the two baselines) -- the rule it passed on validation, unchanged:
  beats passive and random on the edge cells AND no-harm >= -0.01% on the no-harm cells.
- Secondary (reported, not deciding): edge >= +0.03% (the gate search's min_edge); per-cell rows.
- Resumable: each record is cached as a file; a saved record is never re-scored.
usage: python test.py [WORKERS]
"""

import json
import os
import sys
from datetime import datetime, timezone

OUT = os.path.dirname(os.path.abspath(__file__))
ARM = "hand_gate_7dec"
REASON = (
    "hand_gate_7dec: single sealed test-split use, typed OK by Huan 2026-12-11 14:25 UTC "
    "after ledger ready (validation pass + 4/5 fresh-seed replications, cda_rsi PR 98)"
)


def main():
    from cda_rsi import gate_search as gs, sanity_gate as sg
    from cda_rsi.evaluator import freeze, score as score_mod

    workers = int(sys.argv[1]) if len(sys.argv) > 1 else 4
    model_file = gs.model_path(gs.DEFAULTS)
    model = json.load(open(model_file))
    params = gs.REFERENCES[ARM]["params"]
    digest = freeze.digest(freeze.current())
    pre = os.path.join(OUT, "prereg.json")
    if not os.path.exists(pre):
        json.dump(
            {
                "written": datetime.now(timezone.utc).isoformat(),
                "digest": digest,
                "arm": ARM,
                "kind": gs.KIND,
                "params": params,
                "model_sha256": gs.sha256_file(model_file),
                "reason": REASON,
                "protocol": __doc__,
            },
            open(pre, "w"),
            indent=1,
        )

    def cached(name, s):
        path = os.path.join(OUT, f"{name}.json")
        if os.path.exists(path):
            return json.load(open(path))
        rec = sg._slim(score_mod.score(s, "test", workers, unseal_test=REASON + f" [{name}]"))
        json.dump(rec, open(path, "w"), indent=1, default=float)
        return rec

    base = {n: cached(n, s) for n, s in sg.BASELINES.items()}
    rec = cached("candidate", gs.spec(ARM, gs.KIND, params, model))
    d = sg.decide(rec, base)
    edge = sg.role_score(rec, "edge")
    out = {
        "arm": ARM,
        "split": "test",
        "digest": digest,
        "passed": bool(d["passed"]),
        "edge": edge,
        "edge_bar_met": edge is not None and edge >= gs.DEFAULTS["min_edge"],
        "decision": d,
        "cells": rec.get("cells"),
        "baseline_cells": {n: b.get("cells") for n, b in base.items()},
    }
    json.dump(out, open(os.path.join(OUT, "result.json"), "w"), indent=1, default=float)
    t = d["tests"]
    print(
        "DONE passed",
        out["passed"],
        "edge",
        edge,
        "score",
        d["score"],
        "vs passive",
        t["passive"]["diff"],
        t["passive"]["p"],
        "vs random",
        t["random"]["diff"],
        t["random"]["p"],
        "no_harm",
        (d["no_harm"] or {}).get("diff"),
        flush=True,
    )


if __name__ == "__main__":
    main()
