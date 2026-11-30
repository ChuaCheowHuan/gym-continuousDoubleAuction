"""Phase 5 (plan §7 P5): red-team the loop (RQ5), stress the agents, test transfer.

    python -m cda_rsi.phase5 redteam  --out runs/p5                       # failure-mode catalogue
    python -m cda_rsi.phase5 stress   --checkpoint CK --module policy_0 --out runs/p5
    python -m cda_rsi.phase5 transfer --checkpoint CK --module policy_0 --out runs/p5 \\
        --unseen 6 --replay data/btc_replay.csv [--recording data/raw --feed binance.BTCUSDT]
    python -m cda_rsi.phase5 exploit prepare --checkpoint CK --module policy_0 --out runs/p5
    python -m cda_rsi.phase5 exploit measure --checkpoint CK --module policy_0 --out runs/p5
    python -m cda_rsi.phase5 report   --out runs/p5

`redteam` runs in seconds and needs no checkpoint. The others score a frozen candidate with the
evaluator's episode runner in markets and against opponents outside the frozen panel, so they
never touch the panel's test split; `exploit prepare` writes a best-response training run and
prints its command (training is a long run).
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from typing import Any, Dict

import numpy as np

from cda_rsi.learner import common
from cda_rsi.stress import exploit, redteam, stress, transfer

FILES = {
    "redteam": "redteam.json",
    "stress": "stress.json",
    "transfer": "transfer.json",
    "exploit": "exploit.json",
}
REPORT_MD = "phase5.md"


def candidate_spec(checkpoint: str, module: str) -> Dict[str, Any]:
    return {
        "name": f"candidate:{module}",
        "kind": "module",
        "checkpoint": os.path.abspath(checkpoint),
        "module_id": module,
    }


def render(out: str) -> str:
    def pct(v):
        return "n/a" if v is None else f"{v:+.3%}"

    parts = ["# Phase 5 report: stress and transfer", ""]
    rt = common.read_json(os.path.join(out, FILES["redteam"]))
    if rt:
        parts.append(redteam.render(rt["attacks"]).replace("# Failure-mode", "## Failure-mode"))
    st = common.read_json(os.path.join(out, FILES["stress"]))
    if st:
        parts += [
            "## Against the adversaries",
            "",
            "| Adversary | Mean return | Seeds | Markout 10 | Candidate flags | Adversary flags |",
            "|---|---|---|---|---|---|",
        ]
        for k, v in st["adversaries"].items():
            parts.append(
                f"| {k} | {pct(v['mean'])} | {v['n']} | {v['markout_10']} | "
                f"{', '.join(v['candidate_conduct_flags']) or '-'} | "
                f"{', '.join(v['adversary_conduct_flags']) or '-'} |"
            )
        parts += [
            "",
            f"Conduct: {'clean' if st['conduct_ok'] else 'FLAGGED ' + str(st['candidate_conduct_flags'])}; "
            f"invariant hits {st['invariant_hits']}.",
            "",
        ]
    tr = common.read_json(os.path.join(out, FILES["transfer"]))
    if tr:
        parts += [
            "## Transfer",
            "",
            f"Validation score: {pct(tr['validation_score'])}.",
            "",
            "| Market | Mean | Seeds | Gap to validation |",
            "|---|---|---|---|",
        ]
        for k, v in tr["regimes"].items():
            parts.append(f"| {k} | {pct(v['mean'])} | {v['n']} | {pct(v['gap'])} |")
        parts += [
            "",
            f"Worst market {pct(tr['worst'])}; invariant hits {tr['invariant_hits']}.",
            "",
        ]
    ex = common.read_json(os.path.join(out, FILES["exploit"]))
    if ex:
        parts += [
            "## Exploitability proxy",
            "",
            f"Best response {pct(ex['br_return'])} against the candidate, the candidate "
            f"{pct(ex['self_return'])} against itself: gain {pct(ex['gain'])} over "
            f"{ex['episodes']} episodes.",
            "",
        ]
    return "\n".join(parts).rstrip() + "\n"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="cda_rsi.phase5", description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("redteam")
    p.add_argument("--out", required=True)
    p.add_argument("--static-only", action="store_true", help="skip the subprocess limit attacks")
    for name in ("stress", "transfer"):
        p = sub.add_parser(name)
        p.add_argument("--checkpoint", required=True)
        p.add_argument("--module", required=True)
        p.add_argument("--out", required=True)
        p.add_argument("--episodes", type=int, default=4)
        p.add_argument("--workers", type=int, default=1)
    sub.choices["transfer"].add_argument("--unseen", type=int, default=6)
    sub.choices["transfer"].add_argument("--min-distance", type=float, default=0.4)
    sub.choices["transfer"].add_argument("--replay", action="append", default=[])
    sub.choices["transfer"].add_argument("--recording")
    sub.choices["transfer"].add_argument("--feed")
    sub.choices["transfer"].add_argument("--validation-score", type=float)
    sub.choices["transfer"].add_argument("--seed", type=int, default=0)
    p = sub.add_parser("exploit")
    p.add_argument("action", choices=("prepare", "run", "measure"))
    p.add_argument("--checkpoint", required=True)
    p.add_argument("--module", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--tier", default="standard")
    p.add_argument("--episodes", type=int, default=16)
    p.add_argument("--workers", type=int, default=1)
    p = sub.add_parser("report")
    p.add_argument("--out", required=True)
    args = ap.parse_args(argv)
    os.makedirs(args.out, exist_ok=True)

    def save(kind, obj):
        common.write_json(obj, os.path.join(args.out, FILES[kind]))

    if args.cmd == "redteam":
        sel = (
            (lambda a: a["target"] != "sandbox" or a["id"] == "X02")
            if args.static_only
            else (lambda a: True)
        )
        res = redteam.run_all(sel)
        save("redteam", {"attacks": res, "residual": redteam.RESIDUAL})
        print(redteam.render(res))
        return 0 if all(r["defended"] for r in res) else 1
    if args.cmd == "report":
        text = render(args.out)
        with open(os.path.join(args.out, REPORT_MD), "w") as fh:
            fh.write(text)
        print(text)
        return 0
    cand = candidate_spec(args.checkpoint, args.module)
    if args.cmd == "stress":
        res = stress.summarise(
            stress.run_tasks(stress.tasks(cand, episodes=args.episodes), args.workers)
        )
        save("stress", res)
    elif args.cmd == "transfer":
        regs = [
            transfer.regime_env(r)
            for r in transfer.unseen_regimes(
                args.unseen, np.random.default_rng(args.seed), min_distance=args.min_distance
            )
        ]
        replays = list(args.replay)
        if args.recording:
            path = os.path.join(args.out, f"replay_{args.feed}.csv")
            transfer.recordings_to_replay(args.recording, args.feed, path)
            replays.append(path)
        regs += [transfer.replay_regime(p) for p in replays]
        res = transfer.run(cand, regs, args.episodes, args.workers, args.validation_score)
        save("transfer", res)
    else:
        if args.action == "prepare":
            cmd = exploit.prepare(os.path.join(args.out, "exploit"), cand, args.tier)
            print(" ".join(cmd))
            return 0
        if args.action == "run":  # pragma: no cover - trains
            cmd = exploit.prepare(os.path.join(args.out, "exploit"), cand, args.tier)
            return exploit.run(cmd, os.path.join(args.out, "exploit", "train.log"))
        from cda_rsi import noise_floor

        ck = noise_floor.final_checkpoint(os.path.join(args.out, "exploit", "br"))
        if ck is None:
            print("no best-response checkpoint; run `exploit run` first", file=sys.stderr)
            return 2
        res = exploit.measure(ck, "policy_0", cand, args.episodes, args.workers)
        save("exploit", res)
    print(
        json.dumps(
            common.read_json(os.path.join(args.out, FILES[args.cmd])), indent=2, default=float
        )[:4000]
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
