"""Rotate frozen B policies across seats on the same 64 markets per rotation."""

import argparse
import csv
import json
from pathlib import Path

import jax
import jax.numpy as jnp
import numpy as np

from . import config, g_choices, g_panel, market as mk, ppo, stage2


def assignments(n, seats, rotation, count):
    return [(rotation + i % count) % n for i in range(seats)]


def make_act(cfg):
    def choose(params, x, anchor):
        heads, _ = ppo.forward(cfg, params, x, anchor)
        return jnp.stack([h.argmax(-1) for h in heads], -1)

    def act(params, states, key, greedy):
        obs = jax.vmap(lambda s: mk.observe(cfg, s))(states)
        actions = jax.vmap(choose, in_axes=(0, 1, 1), out_axes=1)(
            params, obs, ppo.action_anchor(cfg, states)
        )
        return actions, obs, None, None

    return act


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("plan", "run", "out"):
        parser.add_argument("--" + name, required=True, type=Path)
    args = parser.parse_args()
    plan = json.loads(args.plan.read_bytes())
    summary = json.loads((args.run / "summary.json").read_bytes())
    cfg = stage2.phase_config(plan["curriculum"]["phases"][1])
    init, _, _ = ppo.make(cfg, config.load_ppo(**plan["ppo_overrides"]))
    like = init(jax.random.PRNGKey(0))
    pool = []
    for r in summary["seeds"]:
        if r["phase_reached"] == "b":
            ck = args.run / ("seed_" + str(r["seed"])) / "ckpt"
            pool.append(stage2._load_ckpt(str(ck), like.params, like.opt_state)["params"])
    n = len(pool)
    run = g_panel.make_run(cfg, make_act(cfg))
    k0, k1 = jax.random.split(jax.random.PRNGKey(1_000_000))
    keys = jax.random.split(k0, plan["final_eval_episodes"])
    base = jax.vmap(lambda k: mk.reset(cfg, k))(keys)
    with (args.out / "cross.csv").open("w", newline="") as f:
        writer = None
        for count in (1, 2, n):
            for rotation in range(n):
                seats = assignments(n, cfg.learning_seats, rotation, count)
                params = jax.tree.map(lambda *x: np.stack(x), *[pool[i] for i in seats])
                for random in (0, 1):
                    states = base._replace(
                        rand_p=base.rand_p * random,
                        rec=base.rec._replace(passive=jnp.zeros((*base.pos.shape, 3))),
                    )
                    result = run(params, states, k1, 0)
                    row, detail = g_panel.measure(cfg, result)
                    row = dict(
                        policies=count,
                        rotation=rotation,
                        random=random,
                        **row,
                        **g_choices.quote_stats(detail["actions"]),
                    )
                    if writer is None:
                        writer = csv.DictWriter(f, fieldnames=list(row), lineterminator="\n")
                        writer.writeheader()
                    writer.writerow(row)
                    f.flush()


if __name__ == "__main__":
    main()
