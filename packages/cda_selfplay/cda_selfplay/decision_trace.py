"""Record greedy decisions for comparing devices and matrix precision on a final batch."""

import argparse
import json
from pathlib import Path

import jax
import numpy as np

from cda_selfplay import config, market, ppo, stage2


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plan", type=Path, required=True)
    parser.add_argument("--run", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--seed", type=int, default=3)
    parser.add_argument("--highest", action="store_true")
    args = parser.parse_args()
    plan = json.loads(args.plan.read_bytes())
    cur = plan["curriculum"]
    cfg = stage2.phase_config(cur["phases"][0])
    init, _, act = ppo.make(cfg, config.load_ppo(**plan["ppo_overrides"]))
    like = init(jax.random.PRNGKey(0))
    ck = stage2._load_ckpt(
        str(args.run / f"seed_{args.seed}" / "ckpt"), like.params, like.opt_state
    )
    assert ck["phase"] == 0 and ck["iteration"] == cur["max_early_phase_iterations"]
    key = jax.random.fold_in(jax.random.PRNGKey(args.seed), ck["iteration"])
    params = stage2._to_jnp(ck["params"])
    k0, k1 = jax.random.split(key)
    states = jax.vmap(lambda k: market.reset(cfg, k))(jax.random.split(k0, cur["eval_episodes"]))

    @jax.jit
    def run(params, states, key):
        def step(states, k):
            actions, obs, heads, _ = act(params, states, k, True)
            new = jax.vmap(lambda s, a: market.step(cfg, s, a)[0])(states, actions)
            return new, (actions, obs, jax.numpy.concatenate(heads, -1))

        return jax.lax.scan(step, states, jax.random.split(key, cfg.episode_len))

    with jax.default_matmul_precision("highest" if args.highest else None):
        final, hist = run(params, states, k1)
        _, repeat = run(params, states, k1)
        for a, b in zip(hist, repeat, strict=True):
            np.testing.assert_array_equal(a, b)
    print(jax.default_backend(), stage2._target_metrics(final, cfg))
    np.savez_compressed(
        args.out,
        actions=hist[0],
        observations=hist[1],
        scores=hist[2],
        position=final.rec.deadline_pos,
    )


if __name__ == "__main__":
    main()
