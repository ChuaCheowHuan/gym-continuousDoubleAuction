"""Hold each final phase-a checkpoint fixed across its original evaluation keys."""

import argparse
import csv
import hashlib
import json
from pathlib import Path

import jax
import numpy as np

from . import config, instruments, ppo, stage2


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plan", type=Path, required=True)
    parser.add_argument("--run", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    raw = args.plan.read_bytes()
    plan = json.loads(raw)
    summary = json.loads((args.run / "summary.json").read_text())
    assert summary["plan_sha256"] == hashlib.sha256(raw).hexdigest()
    cur = plan["curriculum"]
    cfg = stage2.phase_config(cur["phases"][0])
    init, _, act = ppo.make(cfg, config.load_ppo(**plan["ppo_overrides"]))
    like = init(jax.random.PRNGKey(0))

    @jax.jit
    def play(params, key):
        return ppo.evaluate(cfg, act, params, key, cur["eval_episodes"], greedy=True)

    rows = []
    for seed in plan["seeds"]:
        ck = stage2._load_ckpt(str(args.run / f"seed_{seed}" / "ckpt"), like.params, like.opt_state)
        assert ck["phase"] == 0 and ck["iteration"] == cur["max_early_phase_iterations"]
        for h in ck["history"]:
            key = jax.random.fold_in(jax.random.PRNGKey(seed), h["iteration"])
            s = play(ck["params"], key)
            completion, cost = stage2._target_metrics(s, cfg)
            floor = np.mean(instruments.trade_floor(s, cfg)[1])
            if h["iteration"] == ck["iteration"]:
                np.testing.assert_allclose([completion, cost], [h["completion"], h["cost"]])
            rows.append(
                dict(
                    seed=seed,
                    iteration=h["iteration"],
                    original=h["completion"],
                    frozen=completion,
                    floor_share=floor,
                    cost=cost,
                )
            )
        print(seed, completion, flush=True)
    with args.out.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


if __name__ == "__main__":
    main()
