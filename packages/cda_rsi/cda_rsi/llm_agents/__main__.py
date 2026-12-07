"""Command line of the LLM agents (`python -m cda_rsi.llm_agents` or `cda-rsi-llm`).

check-bot <path>...                 the bot guard, nothing run
vet [--bots DIR] [--out FILE]        fingerprint and vet every bot, write the manifest
score --spec FILE [--opponents ...] [--regimes ...] [--episodes N] [--out FILE]
                                    an unofficial validation score of an external seat
"""

from __future__ import annotations

import argparse
import json
import os
import sys

from cda_rsi.llm_agents import botguard, curriculum


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="cda-rsi-llm", description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("check-bot", help="run the bot guard over files")
    c.add_argument("paths", nargs="+")
    v = sub.add_parser("vet", help="fingerprint and vet bots; write the manifest")
    v.add_argument("--bots", default=curriculum.BOTS_DIR)
    v.add_argument("--out", default=None, help="default: <bots>/manifest.json")
    v.add_argument("--episodes", type=int, default=None)
    v.add_argument("--max-step", type=int, default=None, help="shorter episodes (smoke only)")
    s = sub.add_parser("score", help="unofficial validation score of an external seat")
    s.add_argument("--spec", required=True, help="JSON file: {name, kind, params}")
    s.add_argument("--opponents", nargs="*", default=None)
    s.add_argument("--regimes", nargs="*", default=None)
    s.add_argument("--episodes", type=int, default=None)
    s.add_argument("--settings", default=None, help="JSON file of llm_agents settings")
    s.add_argument("--out", default=None)
    args = ap.parse_args(argv)

    if args.cmd == "check-bot":
        bad = 0
        for p in args.paths:
            with open(p) as fh:
                src = fh.read()
            try:
                botguard.check(src)
                print(f"ok        {p}  sha256 {botguard.sha256(src)}")
            except botguard.BotRejected as exc:
                bad += 1
                print(f"rejected  {p}: {exc}")
        return 1 if bad else 0

    if args.cmd == "vet":
        from cda_rsi.llm_agents import fingerprint

        kw = {}
        if args.episodes is not None:
            kw["episodes"] = args.episodes
        doc = fingerprint.vet(fingerprint.bot_files(args.bots), max_step=args.max_step, **kw)
        out = args.out or os.path.join(args.bots, "manifest.json")
        fingerprint.write(doc, out)
        acc = [b for b in doc["bots"] if b["status"] == "accepted"]
        for b in doc["bots"]:
            print(f"{b['status']:9s} {b['name']:24s} {b.get('reason', '')}")
        print(f"{len(acc)} of {len(doc['bots'])} accepted -> {out}")
        return 0

    if args.cmd == "score":
        from cda_rsi.llm_agents import harness

        with open(args.spec) as fh:
            spec = json.load(fh)
        settings = None
        if args.settings:
            with open(args.settings) as fh:
                settings = json.load(fh)
        rec = harness.score_unofficial(
            spec,
            opponents=args.opponents,
            regimes=args.regimes,
            episodes=args.episodes,
            settings=settings,
        )
        text = json.dumps(rec, indent=1, default=float)
        if args.out:
            with open(args.out, "w") as fh:
                fh.write(text + "\n")
        print(
            f"UNOFFICIAL score {rec['score']}, edge {rec['edge_score']}, no-harm "
            f"{rec['no_harm_score']}, valid {rec['valid']}"
        )
        return 0
    return 2  # pragma: no cover


if __name__ == "__main__":
    sys.exit(main())
