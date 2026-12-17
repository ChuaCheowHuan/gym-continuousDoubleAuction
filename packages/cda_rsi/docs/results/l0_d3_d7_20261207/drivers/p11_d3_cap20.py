"""D3 with the pinned 20-lot overlay (scoring only), 2026-12-06: the same gate as A5 cap20
(gate_overlay.py: phi max_position 20, inv_soft 10, inv_skew 1.0, max_loss 0) on all 18 kept D3
rows, validation split, shared baselines. Saves each full record (cells) too, runs seed-plan
look 1 on the capped scores, and scores the best capped row's checkpoint uncapped for the
per-cell comparison. Resumable. Run with p11_d3_cap20.cmd.
"""

import json
import os
import subprocess
import sys
import time

from cda_rsi import sanity_gate as sg
from cda_rsi.evaluator import score as score_mod
from cda_rsi.execution import overlay as overlay_mod

P = os.environ["P"]
ARM = os.path.join(P, "l0", "D3")
OUT = os.path.join(ARM, "cap20")
RECS = os.path.join(OUT, "records")
ITERS = ("iter_00392", "iter_00441", "iter_00489")
SEEDS = ("seed0", "seed1", "seed2")
PHI = overlay_mod.validate({"max_position": 20, "inv_soft": 10, "inv_skew": 1.0, "max_loss": 0.0})


def log(msg):
    print(f"=== {time.strftime('%Y-%m-%d %H:%M:%S')} {msg}", flush=True)


def gate_rows(base):
    path = os.path.join(OUT, "gate_cap20.json")
    rows = json.load(open(path)) if os.path.exists(path) else []
    done = {(r["seed"], r["iter"], r["module"]) for r in rows}
    for seed in SEEDS:
        for it in ITERS:
            ck = os.path.join(ARM, seed, "chkpt", it)
            for mod in ("policy_0", "policy_1"):
                if (seed, it, mod) in done:
                    continue
                spec = sg.module_spec(ck, mod, f"D3:{seed}:{it}:{mod}+cap20")
                spec["overlay"] = PHI
                rec = score_mod.score(spec, split="validation", workers=4)
                with open(os.path.join(RECS, f"{seed}_{it}_{mod}_cap20.json"), "w") as fh:
                    json.dump(rec, fh, indent=1, default=str)
                d = sg.decide(rec, base)
                rows.append(
                    {
                        "seed": seed,
                        "iter": it,
                        "module": mod,
                        "passed": d["passed"],
                        "edge_score": rec.get("edge_score"),
                        "no_harm_score": rec.get("no_harm_score"),
                        "no_harm": d.get("no_harm"),
                        "tests": d.get("tests"),
                    }
                )
                with open(path, "w") as fh:
                    json.dump(rows, fh, indent=1, default=str)
                t = d.get("tests") or {}
                log(
                    f"{seed} {it} {mod} {'PASS' if d['passed'] else 'fail'} edge "
                    f"{rec.get('edge_score'):+.4%} vs passive p {t.get('passive', {}).get('p')} "
                    f"no-harm {(d.get('no_harm') or {}).get('diff')}"
                )
    return rows


def write_md(rows):
    lines = [
        "# D3 + 20-lot overlay (phi max_position 20, inv_soft 10, inv_skew 1.0), validation",
        "",
        "| seed | iter | module | edge | vs passive (p) | vs random (p) | no-harm vs passive | gate |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for r in rows:
        tp, tr = r["tests"]["passive"], r["tests"]["random"]
        nh = (r["no_harm"] or {}).get("diff")
        lines.append(
            f"| {r['seed']} | {r['iter'][5:].lstrip('0')} | {r['module']} | "
            f"{r['edge_score']:+.4%} | {tp['diff']:+.4%} ({tp['p']:.3g}) | "
            f"{tr['diff']:+.4%} ({tr['p']:.3g}) | {nh:+.4%} | "
            f"{'pass' if r['passed'] else 'fail'} |"
        )
    lines.append(f"\nPasses: {sum(r['passed'] for r in rows)} / {len(rows)}")
    with open(os.path.join(OUT, "gate_cap20.md"), "w", newline="\n") as fh:
        fh.write("\n".join(lines) + "\n")


def look1(rows):
    out = os.path.join(OUT, "seedplan_cap20.json")
    records = []
    for seed in SEEDS:
        sr = [r for r in rows if r["seed"] == seed]
        final = [r for r in sr if r["iter"] == ITERS[-1]]
        edges = [r["edge_score"] for r in final]
        records.append(
            {
                "seed": int(seed[4:]),
                "score": sum(edges) / len(edges),
                "gate_passed": any(r["passed"] for r in sr),
                "final_iteration": 489,
                "modules": {r["module"]: r["edge_score"] for r in final},
                "passing_checkpoints": [
                    {"iteration": int(r["iter"][5:]), "module": r["module"]}
                    for r in sr
                    if r["passed"]
                ],
            }
        )
    sp = os.path.join(OUT, "seeds_cap20.json")
    with open(sp, "w", newline="\n") as fh:
        json.dump(records, fh, indent=1)
    res = subprocess.run(
        [sys.executable, "-m", "cda_rsi.seedplan", "decide", "--scores", sp],
        capture_output=True,
        text=True,
    )
    with open(out, "w", newline="\n") as fh:
        fh.write(res.stdout)
    log(f"look 1 capped: {json.loads(res.stdout)['decision']} (exit {res.returncode})")


def best_uncapped(rows):
    """The best capped row: passing rows by no-harm, else the best no-harm; score its checkpoint
    uncapped for the per-cell comparison."""
    pool = [r for r in rows if r["passed"]] or rows
    best = max(pool, key=lambda r: ((r["no_harm"] or {}).get("diff", -1), r["edge_score"]))
    name = f"{best['seed']}_{best['iter']}_{best['module']}"
    path = os.path.join(RECS, f"{name}_uncapped.json")
    if not os.path.exists(path):
        spec = sg.module_spec(
            os.path.join(ARM, best["seed"], "chkpt", best["iter"]), best["module"], f"D3:{name}"
        )
        rec = score_mod.score(spec, split="validation", workers=4)
        with open(path, "w") as fh:
            json.dump(rec, fh, indent=1, default=str)
    capped = json.load(open(os.path.join(RECS, f"{name}_cap20.json")))
    unc = json.load(open(path))
    key = lambda c: (c["role"], c["regime"], c["opponent"])  # noqa: E731
    ucells = {key(c): c for c in unc["cells"]}
    lines = [
        f"# Best capped row {name}: per cell, capped vs uncapped",
        "",
        f"capped edge {capped['edge_score']:+.4%} no-harm {capped['no_harm_score']:+.4%}; "
        f"uncapped edge {unc['edge_score']:+.4%} no-harm {unc['no_harm_score']:+.4%}",
        "",
        "| role | regime | opponent | return capped | return uncapped | marked capped | marked uncapped | abs end pos capped | abs end pos uncapped | trades capped | trades uncapped |",
        "|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for c in sorted(capped["cells"], key=key):
        u = ucells[key(c)]
        lines.append(
            f"| {c['role']} | {c['regime']} | {c['opponent']} | {c['return_mean']:+.4%} | "
            f"{u['return_mean']:+.4%} | {c['marked_return_mean']:+.4%} | "
            f"{u['marked_return_mean']:+.4%} | {c['final_position_mean_abs']:.1f} | "
            f"{u['final_position_mean_abs']:.1f} | {c['trades']:.1f} | {u['trades']:.1f} |"
        )
    with open(os.path.join(OUT, "best_row_cells.md"), "w", newline="\n") as fh:
        fh.write("\n".join(lines) + "\n")
    log(f"best row {name} cell table written")


def main():
    from cda_rsi.evaluator import freeze

    digest = freeze.verify()
    if not digest.startswith("25f2d3f7"):
        raise SystemExit(f"digest {digest}")
    os.makedirs(RECS, exist_ok=True)
    base = sg.score_baselines(4, os.path.join(ARM, "curve", "baselines.json"))
    log(f"start D3 cap20; digest {digest[:8]}; phi {PHI}")
    rows = gate_rows(base)
    write_md(rows)
    log(f"gate cap20: {sum(r['passed'] for r in rows)} / {len(rows)} pass")
    look1(rows)
    best_uncapped(rows)
    log("END D3 cap20")


if __name__ == "__main__":
    main()
