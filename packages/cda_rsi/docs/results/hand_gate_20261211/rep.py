"""Resumable: the 7 Dec hand gate's validation gate check and 5 fresh-seed replications.

Every score is cached as a file under OUT (gate_search.gate_check), so a rerun picks up where it
stopped. Ledger alpha counts the hand gate as one more arm (k = arms tried + 1).
"""

import json
import os
import sys

OUT = os.path.dirname(os.path.abspath(__file__))
ARM = "hand_gate_7dec"


def main():
    from cda_rsi import gate_search as gs, ledger
    from cda_rsi.evaluator import panel as panel_mod, score as score_mod

    workers = int(sys.argv[1]) if len(sys.argv) > 1 else 4
    panel = panel_mod.load_panel()
    model = json.load(open(gs.model_path(gs.DEFAULTS)))
    params = gs.REFERENCES[ARM]["params"]

    def scorer(spec, p):
        return score_mod.score(spec, "validation", workers, panel=p)

    data = ledger.load()
    version = int(panel["version"])
    k = ledger.tried(data, version) + (
        0 if any(a["arm"] == ARM for a in ledger.arms_on(data, version)) else 1
    )
    alpha = ledger.FAMILY_ALPHA / k
    out = {"arm": ARM, "params": params, "k": k, "alpha": alpha}
    v = gs.gate_check(os.path.join(OUT, "validation"), params, model, scorer, panel, None)
    out["validation"] = v["decision"]
    print(
        "validation",
        v["decision"]["passed"],
        v["decision"]["tests"]["passive"]["diff"],
        (v["decision"]["no_harm"] or {}).get("diff"),
        flush=True,
    )
    salts_path = os.path.join(OUT, "salts.json")
    if os.path.exists(salts_path):
        salts = json.load(open(salts_path))
    else:
        used = ledger.used_salts(data, version)
        first = (max(used) + 1) if used else 1
        salts = list(range(first, first + 5))
        json.dump(salts, open(salts_path, "w"))
    rows = []
    for s in salts:
        salted = ledger.salted_panel(panel, s)
        g = gs.gate_check(os.path.join(OUT, f"salt_{s}"), params, model, scorer, salted, alpha)
        d = g["decision"]
        t = d["tests"]
        row = {
            "arm": ARM,
            "panel_version": version,
            "salt": s,
            "base_seed": salted["protocol"]["base_seed"],
            "arms_tried": k,
            "alpha": alpha,
            "passed": bool(d["passed"]),
            "edge_vs_passive": t["passive"]["diff"],
            "p_vs_passive": t["passive"]["p"],
            "edge_vs_random": t["random"]["diff"],
            "p_vs_random": t["random"]["p"],
            "no_harm": (d["no_harm"] or {}).get("diff"),
            "no_harm_held": bool((d["no_harm"] or {"held": True})["held"]),
            "candidate_ok": bool(d["candidate_ok"]),
            "digest": d["digest"],
            "candidate": {"name": ARM, "kind": gs.KIND, "params": params},
        }
        rows.append(row)
        print(
            "salt",
            s,
            row["passed"],
            row["edge_vs_passive"],
            row["p_vs_passive"],
            row["no_harm"],
            flush=True,
        )
    out["replications"] = rows
    out["replicated"] = all(r["passed"] for r in rows)
    json.dump(out, open(os.path.join(OUT, "result.json"), "w"), indent=2, default=float)
    print("DONE replicated", out["replicated"], flush=True)


if __name__ == "__main__":
    main()
