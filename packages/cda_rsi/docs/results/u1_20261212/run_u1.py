"""U1 (pre-registered in prereg.json): G2's point + signal-aware unwind, on validation and fresh
seed sets. Resumable: every score is cached under OUT. usage: python run_u1.py OUT [WORKERS]"""

import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", "..", ".."))


def main():
    from cda_rsi import gate_search as gs, sanity_gate as sg
    from cda_rsi.evaluator import panel as pm, score as sm

    out, workers = sys.argv[1], int(sys.argv[2]) if len(sys.argv) > 2 else 4
    pre = json.load(open(os.path.join(HERE, "prereg.json")))
    assert os.path.basename(os.path.abspath(out)) == pre["arm"]
    model = json.load(open(os.path.join(ROOT, pre["model"])))
    panel = pm.load_panel()
    point = pre["params"]

    def scorer(s, pp):
        return sm.score(s, "validation", workers, panel=pp)

    g = gs.gate_check(os.path.join(out, "validation"), point, model, scorer, panel, None)
    edge = sg.role_score(g["candidate"], "edge")
    nh = (g["decision"]["no_harm"] or {}).get("diff")
    val_ok = bool(g["decision"]["passed"]) and edge >= 3e-4 and nh is not None and nh >= -1e-4
    print("validation", json.dumps({"passed": val_ok, "edge": edge, "no_harm": nh}), flush=True)
    rep = gs.replicate(out, {"replicates": 5}, point, model, scorer, panel)
    for r in rep["rows"]:
        print(
            "salt",
            r["salt"],
            json.dumps(
                {
                    k: r[k]
                    for k in ("passed", "edge_vs_passive", "p_vs_passive", "p_vs_random", "no_harm")
                }
            ),
            flush=True,
        )
    result = {
        "validation": {"passed": val_ok, "edge": edge, "no_harm": nh, "gate": g["decision"]},
        "replication": rep,
        "passed": val_ok and rep["replicated"],
    }
    json.dump(result, open(os.path.join(out, "result.json"), "w"), indent=1, default=str)
    print("DONE", "PASS" if result["passed"] else "FAIL", flush=True)


if __name__ == "__main__":
    main()
