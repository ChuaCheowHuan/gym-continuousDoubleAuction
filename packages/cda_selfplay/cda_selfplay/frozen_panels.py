"""Hold each final phase-a checkpoint fixed across its original evaluation keys."""

import argparse
import csv
import hashlib
import json
from pathlib import Path

import jax
import numpy as np

from . import config, diagnostic, instruments, ppo, stage2


def execution_metrics(s, cfg):
    n = cfg.learning_seats
    mask = np.asarray(s.has_target & s.active[:, :n])
    pos = np.asarray(s.rec.deadline_pos)[mask]
    target = np.asarray(s.target)[mask]
    lots = np.asarray(s.rec.taker_q[:, :n])[mask].sum()
    slip = np.asarray(s.rec.slip[:, :n])[mask].sum()
    rate, floor = instruments.trade_floor(s, cfg)
    return dict(
        seats=len(pos),
        exact=int((pos == target).sum()),
        overshot=int(((pos - target) * np.sign(target) > 0).sum()),
        error=np.abs(pos - target).mean(),
        floor_passes=int(floor.sum()),
        fill_rate=np.median(rate),
        ticks_per_lot=slip / lots if lots else np.nan,
        taker_lots_per_seat=lots / len(pos) if len(pos) else np.nan,
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plan", type=Path, required=True)
    parser.add_argument("--run", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument(
        "--final-only", action="store_true", help="Only the saved checkpoint's batch"
    )
    windows = parser.add_mutually_exclusive_group()
    windows.add_argument("--trained-gap-window", type=int, help="Window used to train F")
    windows.add_argument(
        "--gap-window", type=int, help="Also test gap-limited quotes for this many steps"
    )
    args = parser.parse_args()
    raw = args.plan.read_bytes()
    plan = json.loads(raw)
    summary = json.loads((args.run / "summary.json").read_text())
    assert summary["plan_sha256"] == hashlib.sha256(raw).hexdigest()
    cur = plan["curriculum"]
    cfg = stage2.phase_config(cur["phases"][0], gap_quote_window=args.trained_gap_window or 0)
    init, _, act = ppo.make(cfg, config.load_ppo(**plan["ppo_overrides"]))
    like = init(jax.random.PRNGKey(0))

    @jax.jit
    def play(params, key):
        return ppo.evaluate(cfg, act, params, key, cur["eval_episodes"], greedy=True)

    if args.gap_window is not None:
        if args.gap_window <= 0:
            parser.error("The gap window must be positive")
        replay = diagnostic.make_replay(
            cfg, act, cur["eval_episodes"], args.gap_window, gap_quotes=True
        )

    rows = []
    for seed in plan["seeds"]:
        ck = stage2._load_ckpt(str(args.run / f"seed_{seed}" / "ckpt"), like.params, like.opt_state)
        assert ck["phase"] == 0 and ck["iteration"] == cur["max_early_phase_iterations"]
        for h in ck["history"]:
            if args.final_only and h["iteration"] != ck["iteration"]:
                continue
            key = jax.random.fold_in(jax.random.PRNGKey(seed), h["iteration"])
            s = play(ck["params"], key)
            completion, cost = stage2._target_metrics(s, cfg)
            floor = np.mean(instruments.trade_floor(s, cfg)[1])
            if h["iteration"] == ck["iteration"]:
                np.testing.assert_allclose([completion, cost], [h["completion"], h["cost"]])
                np.testing.assert_allclose(floor, h["floor_ok"])
            extra = execution_metrics(s, cfg) if args.final_only else {}
            if args.gap_window is not None:
                gap, _ = replay(ck["params"], key, False, False, True)
                extra = execution_metrics(s, cfg)
                extra["gap_completion"], extra["gap_cost"] = stage2._target_metrics(gap, cfg)
                extra.update({"gap_" + k: v for k, v in execution_metrics(gap, cfg).items()})
            rows.append(
                dict(
                    seed=seed,
                    iteration=h["iteration"],
                    original=h["completion"],
                    frozen=completion,
                    floor_share=floor,
                    cost=cost,
                    **extra,
                )
            )
        print(seed, completion, flush=True)
    with args.out.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


if __name__ == "__main__":
    main()
