"""After p12_d4: score D4's best curve row cell by cell (uncapped, validation) and compare its
no-harm cells with D3's best capped row scored uncapped (seed1 iter 489 policy_0): mean abs end
position and the liquidation gap (return at liquidation minus marked return). Run with
p12_d4_cells.cmd."""

import json
import os

import numpy as np
from cda_rsi import sanity_gate as sg
from cda_rsi.evaluator import score as score_mod

P = os.environ["P"]
L0 = os.path.join(P, "l0")
OUT = os.path.join(L0, "D4", "cells")
D3_REC = os.path.join(L0, "D3", "cap20", "records", "seed1_iter_00489_policy_0_uncapped.json")


def best_row():
    rows = []
    for s in (0, 1, 2):
        with open(os.path.join(L0, "D4", "curve", f"seed{s}", "curve.jsonl")) as fh:
            rows += [json.loads(line) for line in fh if line.strip()]
    pool = [r for r in rows if r["passed"]] or rows
    return max(pool, key=lambda r: (r["no_harm"]["diff"], r["edge_score"]))


def groups(rec):
    out = {}
    nh = [c for c in rec["cells"] if c["role"] != "edge"]
    for name, f in (
        (
            "no fundamental (base, batch_clearing, taker_10bps)",
            lambda c: c["regime"] != "exo_replay_btc",
        ),
        ("exo_replay_btc", lambda c: c["regime"] == "exo_replay_btc"),
        ("all no-harm", lambda c: True),
    ):
        s = [c for c in nh if f(c)]
        ret = float(np.mean([c["return_mean"] for c in s]))
        mk = float(np.mean([c["marked_return_mean"] for c in s]))
        out[name] = {
            "return": ret,
            "marked": mk,
            "liq_gap": ret - mk,
            "pos": float(np.mean([c["final_position_mean_abs"] for c in s])),
            "trades": float(np.mean([c["trades"] for c in s])),
        }
    return out


def main():
    os.makedirs(OUT, exist_ok=True)
    b = best_row()
    name = (
        os.path.basename(os.path.dirname(os.path.dirname(b["checkpoint"])))
        + "_"
        + os.path.basename(b["checkpoint"])
        + "_"
        + b["module"]
    )
    path = os.path.join(OUT, f"{name}.json")
    if not os.path.exists(path):
        rec = score_mod.score(
            sg.module_spec(b["checkpoint"], b["module"], f"D4:{name}"),
            split="validation",
            workers=4,
        )
        with open(path, "w") as fh:
            json.dump(rec, fh, indent=1, default=str)
    d4 = json.load(open(path))
    d3 = json.load(open(D3_REC))
    g4, g3 = groups(d4), groups(d3)
    lines = [
        f"# D4 best row {name} vs D3 seed1_iter_00489_policy_0 (both uncapped), no-harm cells",
        "",
        f"D4: edge {d4['edge_score']:+.4%}, no-harm {d4['no_harm_score']:+.4%}; "
        f"D3: edge {d3['edge_score']:+.4%}, no-harm {d3['no_harm_score']:+.4%}",
        "",
        "| cells | arm | return | marked | liquidation gap | abs end pos | trades |",
        "|---|---|---|---|---|---|---|",
    ]
    for k in g4:
        for arm, g in (("D3", g3), ("D4", g4)):
            x = g[k]
            lines.append(
                f"| {k} | {arm} | {x['return']:+.4%} | {x['marked']:+.4%} | "
                f"{x['liq_gap']:+.4%} | {x['pos']:.1f} | {x['trades']:.1f} |"
            )
    key = lambda c: (c["role"], c["regime"], c["opponent"])  # noqa: E731
    c3 = {key(c): c for c in d3["cells"]}
    lines += [
        "",
        "| role | regime | opponent | D4 return | D3 return | D4 marked | D4 abs end pos | D3 abs end pos | D4 trades | D3 trades |",
        "|---|---|---|---|---|---|---|---|---|---|",
    ]
    for c in sorted(d4["cells"], key=key):
        o = c3[key(c)]
        lines.append(
            f"| {c['role']} | {c['regime']} | {c['opponent']} | {c['return_mean']:+.4%} | "
            f"{o['return_mean']:+.4%} | {c['marked_return_mean']:+.4%} | "
            f"{c['final_position_mean_abs']:.1f} | {o['final_position_mean_abs']:.1f} | "
            f"{c['trades']:.1f} | {o['trades']:.1f} |"
        )
    with open(os.path.join(OUT, "best_row_vs_D3.md"), "w", newline="\n") as fh:
        fh.write("\n".join(lines) + "\n")
    print("\n".join(lines[:12]))


if __name__ == "__main__":
    main()
