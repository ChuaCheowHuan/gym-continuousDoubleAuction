"""Audit quote synchronization and sensitivity on the native G panel traces."""

import argparse
import csv
import json
from pathlib import Path

import jax
import jax.numpy as jnp
import numpy as np

from . import config, ppo, stage2


def quote_stats(actions):
    """Pre-submission intent, excluding caps, the F rule and the random seats."""
    side = actions[..., 1:] > 0
    one = side.sum(-1) == 1
    d = side[..., 0].astype(int) - side[..., 1]
    i, j = np.triu_indices(side.shape[-2], 1)

    def agree(right):
        products = d[..., i] * right[..., j]
        return (products == 1).sum() / max((products != 0).sum(), 1)

    return dict(
        one=one.mean(),
        both=side.all(-1).mean(),
        market_both=side.any(-2).all(-1).mean(),
        unanimous=(np.abs(d.sum(-1)) == d.shape[-1]).mean(),
        within=agree(d),
        across=agree(np.roll(d, 1, axis=1)),
    )


def make_probe(cfg):
    @jax.jit
    def probe(params, obs):
        # Stage 2 private feature layout in market.observe, normalized to ticks.
        high = obs.at[..., -14:-11].set(jnp.array([0.0, 0.0, 1.0]))
        shifted = [high.at[..., -15].set(x / cfg.signal_sd_low) for x in (-20.0, 20.0)]
        variants = [obs, *shifted, obs.at[..., -11].set(0.1), obs.at[..., -11].set(0.9)]
        data = jnp.stack(variants)
        # The anchor only reindexes the inventory logits. Use the real anchor for all variants.
        live = (
            (obs[..., -10] > 0)
            & (obs[..., -8] > 0)
            & (obs[..., -8] * cfg.episode_len <= cfg.relative_window)
        )
        center = cfg.target_bins // 2
        anchor = center + jnp.where(live, jnp.rint(obs[..., -9] * center).astype(jnp.int32), 0)
        heads, _ = ppo.forward(cfg, params, data, jnp.broadcast_to(anchor, data.shape[:-1]))
        return jnp.stack([x.argmax(-1) for x in heads], -1)

    return probe


def changes(a, b):
    side = lambda x: (x[..., 1] > 0).astype(int) - (x[..., 2] > 0)
    return (
        (a[..., 0] != b[..., 0]).mean(),
        (a[..., 1:] != b[..., 1:]).any(-1).mean(),
        (side(a) != side(b)).mean(),
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("plan", "run", "out"):
        parser.add_argument("--" + name, required=True, type=Path)
    args = parser.parse_args()
    plan = json.loads(args.plan.read_bytes())
    cfg = stage2.phase_config(plan["curriculum"]["phases"][-1])
    init, _, _ = ppo.make(cfg, config.load_ppo(**plan["ppo_overrides"]))
    like = init(jax.random.PRNGKey(0))
    probe = make_probe(cfg)
    with (args.out / "choices.csv").open("w", newline="") as f:
        writer = None
        for seed in plan["seeds"]:
            path = args.run / f"seed_{seed}"
            phase = json.loads((path / "result.json").read_bytes())["phase_reached"]
            if phase == "a":
                continue
            params = stage2._load_ckpt(str(path / "ckpt"), like.params, like.opt_state)["params"]
            for random in (0, 1):
                with np.load(args.out / f"{seed}_{random}_0.npz") as x:
                    actions = x["actions"]
                    base, low, high, r1, r2 = np.asarray(probe(params, x["obs"]))
                    row = dict(
                        seed=seed,
                        phase=phase,
                        random=random,
                        **quote_stats(actions),
                        replay_diff=(base != actions).any(-1).mean(),
                    )
                    for name, pair in [("signal", (low, high)), ("risk", (r1, r2))]:
                        for k, v in zip(
                            ("inventory", "quote", "direction"), changes(*pair), strict=True
                        ):
                            row[name + "_" + k] = v
                    if writer is None:
                        writer = csv.DictWriter(f, fieldnames=list(row), lineterminator="\n")
                        writer.writeheader()
                    writer.writerow(row)


if __name__ == "__main__":
    main()
