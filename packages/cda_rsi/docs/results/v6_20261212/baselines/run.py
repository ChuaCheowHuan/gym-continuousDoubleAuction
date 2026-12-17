"""Panel v6 baselines on the validation split (evaluator 57a4355c, cda_rsi PR 102).

Seats: passive (idle), random, the oracle (reads the hidden fundamental; reference only),
large_print (default settings) and the 7 Dec hand gate with the frozen panel v5 model
(reads print size). Each seat's record is cached, so a rerun resumes where it stopped.
Judged with sanity_gate.decide against passive and random, unchanged.
"""

import json
import os
import sys

OUT = os.path.dirname(os.path.abspath(__file__))


def main():
    from cda_rsi import gate_search as gs, sanity_gate as sg
    from cda_rsi.evaluator import freeze, score as score_mod

    workers = int(sys.argv[1]) if len(sys.argv) > 1 else 4
    digest = freeze.digest(freeze.current())
    model = json.load(open(gs.model_path(gs.DEFAULTS)))
    hand = gs.spec("hand_gate_7dec", gs.KIND, gs.REFERENCES["hand_gate_7dec"]["params"], model)

    def cached(name, s):
        path = os.path.join(OUT, f"{name}.json")
        if os.path.exists(path):
            return json.load(open(path))
        rec = sg._slim(score_mod.score(s, "validation", workers))
        json.dump(rec, open(path, "w"), indent=1, default=float)
        print("scored", name, flush=True)
        return rec

    base = {n: cached(n, s) for n, s in sg.BASELINES.items()}
    seats = {
        "oracle": {"name": "oracle", "kind": "oracle", "params": {}},
        "large_print": {"name": "large_print", "kind": "large_print", "params": {}},
        "hand_gate_v5model": hand,
    }
    out = {"digest": digest, "split": "validation", "seats": {}}
    for name, s in seats.items():
        rec = cached(name, s)
        d = sg.decide(rec, base)
        cells = rec.get("cells") or {}
        out["seats"][name] = {
            "passed": bool(d["passed"]),
            "edge": sg.role_score(rec, "edge"),
            "no_harm": (d.get("no_harm") or {}).get("diff"),
            "vs_passive": d["tests"]["passive"],
            "vs_random": d["tests"]["random"],
            "cells": cells,
        }
    out["baseline_cells"] = {n: b.get("cells") for n, b in base.items()}
    json.dump(out, open(os.path.join(OUT, "result.json"), "w"), indent=1, default=float)
    for n, r in out["seats"].items():
        print(
            "DONE", n, "passed", r["passed"], "edge", r["edge"], "no_harm", r["no_harm"], flush=True
        )


if __name__ == "__main__":
    main()
