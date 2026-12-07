"""After p13_d5: score D5's best curve row cell by cell (uncapped, validation) and compare its
no-harm cells with D4's best row (seed0 iter 441 policy_0, from p12_d4_cells): return, marked
return, liquidation gap (return minus marked), mean abs end position and trades per episode, with
the mm_tight cells listed on their own. Called at the end of p13_d5.py."""

import json
import os

import numpy as np
from cda_rsi import sanity_gate as sg
from cda_rsi.evaluator import score as score_mod

P = os.environ["P"]
L0 = os.path.join(P, "l0")
OUT = os.path.join(L0, "D5", "cells")
D4_REC = os.path.join(L0, "D4", "cells", "seed0_iter_00441_policy_0.json")


def best_row():
    rows = []
    for s in (0, 1, 2):
        with open(os.path.join(L0, "D5", "curve", f"seed{s}", "curve.jsonl")) as fh:
            rows += [json.loads(line) for line in fh if line.strip()]
    pool = [r for r in rows if r["passed"]] or rows
    return max(pool, key=lambda r: (r["no_harm"]["diff"], r["edge_score"]))


def summary(cells):
    ret = float(np.mean([c["return_mean"] for c in cells]))
    mk = float(np.mean([c["marked_return_mean"] for c in cells]))
    return {
        "return": ret,
        "marked": mk,
        "liq_gap": ret - mk,
        "pos": float(np.mean([c["final_position_mean_abs"] for c in cells])),
        "trades": float(np.mean([c["trades"] for c in cells])),
    }


GROUPS = (
    (
        "no fundamental (base, batch_clearing, taker_10bps)",
        lambda c: c["regime"] != "exo_replay_btc",
    ),
    (
        "no fundamental vs mm_tight",
        lambda c: c["regime"] != "exo_replay_btc" and c["opponent"] == "mm_tight",
    ),
    ("exo_replay_btc", lambda c: c["regime"] == "exo_replay_btc"),
    ("all no-harm", lambda c: True),
)


def groups(rec):
    nh = [c for c in rec["cells"] if c["role"] != "edge"]
    return {name: summary([c for c in nh if f(c)]) for name, f in GROUPS}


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
            sg.module_spec(b["checkpoint"], b["module"], f"D5:{name}"),
            split="validation",
            workers=4,
        )
        with open(path, "w") as fh:
            json.dump(rec, fh, indent=1, default=str)
    d5 = json.load(open(path))
    d4 = json.load(open(D4_REC))
    g5, g4 = groups(d5), groups(d4)
    lines = [
        f"# D5 best row {name} vs D4 seed0_iter_00441_policy_0 (both uncapped), no-harm cells",
        "",
        f"D5: edge {d5['edge_score']:+.4%}, no-harm {d5['no_harm_score']:+.4%}; "
        f"D4: edge {d4['edge_score']:+.4%}, no-harm {d4['no_harm_score']:+.4%}",
        "",
        "| cells | arm | return | marked | liquidation gap | abs end pos | trades |",
        "|---|---|---|---|---|---|---|",
    ]
    for k in g5:
        for arm, g in (("D4", g4), ("D5", g5)):
            x = g[k]
            lines.append(
                f"| {k} | {arm} | {x['return']:+.4%} | {x['marked']:+.4%} | "
                f"{x['liq_gap']:+.4%} | {x['pos']:.1f} | {x['trades']:.1f} |"
            )
    key = lambda c: (c["role"], c["regime"], c["opponent"])  # noqa: E731
    c4 = {key(c): c for c in d4["cells"]}
    lines += [
        "",
        "| role | regime | opponent | D5 return | D4 return | D5 marked | D4 marked | D5 abs end pos | D4 abs end pos | D5 trades | D4 trades |",
        "|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for c in sorted(d5["cells"], key=key):
        o = c4[key(c)]
        lines.append(
            f"| {c['role']} | {c['regime']} | {c['opponent']} | {c['return_mean']:+.4%} | "
            f"{o['return_mean']:+.4%} | {c['marked_return_mean']:+.4%} | "
            f"{o['marked_return_mean']:+.4%} | {c['final_position_mean_abs']:.1f} | "
            f"{o['final_position_mean_abs']:.1f} | {c['trades']:.1f} | {o['trades']:.1f} |"
        )
    with open(os.path.join(OUT, "best_row_vs_D4.md"), "w", newline="\n") as fh:
        fh.write("\n".join(lines) + "\n")
    print("\n".join(lines[:14]), flush=True)


if __name__ == "__main__":
    main()
