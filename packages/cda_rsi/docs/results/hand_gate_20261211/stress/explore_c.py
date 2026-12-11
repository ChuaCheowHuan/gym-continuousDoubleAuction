"""Exploratory, NOT pre-registered: the hand gate at threshold 0.5 in the no-size-tell market (part C),
to see whether any signal is left once large_* features never fire. usage: CDA_SIZETELL=random PYTHONPATH=site python explore_c.py"""

import importlib.util
import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))


def main():
    spec = importlib.util.spec_from_file_location("stress", os.path.join(HERE, "stress.py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    from cda_rsi import gate_search as gs, sanity_gate as sg
    from cda_rsi.evaluator import panel as pm, score as sm

    assert os.environ.get("CDA_SIZETELL") == "random"
    panel = m.edge_panel(pm.load_panel(), m.no_tell)
    model = json.load(open(gs.model_path(gs.DEFAULTS)))
    p = dict(gs.REFERENCES["hand_gate_7dec"]["params"], threshold=0.5)
    folder = os.path.join(HERE, "C_explore_thr0.5")
    g = gs.gate_check(
        folder, p, model, lambda s, pp: sm.score(s, "validation", 4, panel=pp), panel, None
    )
    d = g["decision"]
    out = {
        "threshold": 0.5,
        "passed": d["passed"],
        "edge": sg.role_score(g["candidate"], "edge"),
        "p_passive": d["tests"]["passive"]["p"],
        "no_harm": (d["no_harm"] or {}).get("diff"),
        "edge_cells": [c["return_mean"] for c in g["candidate"]["cells"] if c["role"] == "edge"],
    }
    json.dump(out, open(os.path.join(HERE, "result_C_explore.json"), "w"), indent=1)
    print("EXPLORE", json.dumps(out), flush=True)


if __name__ == "__main__":
    main()
