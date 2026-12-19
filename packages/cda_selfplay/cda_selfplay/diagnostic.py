"""Replay frozen phase-a policies. Run python -m cda_selfplay.diagnostic --help."""

import argparse
import hashlib
import json
from pathlib import Path

import jax
import jax.numpy as jnp
import numpy as np

from . import config, market as mk, ppo, stage2


def backstop(cash, pos, seat, request, fill, enabled, ref):
    """External counterparty for residual market quantity, off tape, zero fees."""
    extra = jnp.where(enabled, request - fill, 0)
    return cash.at[seat].add(-ref * extra), pos.at[seat].add(extra)


def make_replay(cfg, act, n, window):
    size = cfg.learning_seats

    def step(s, a, force, liquid, protect):
        remaining = s.deadline - s.t
        live = s.has_target & s.active[:size] & (remaining > 0) & (remaining <= window)
        grid = mk.targets(cfg, s.ep.cap[:size])
        idx = jnp.argmin(jnp.abs(grid - s.target[:, None]), axis=1)
        a = a.at[:, 0].set(jnp.where(live & force, idx, a[:, 0]))
        # At the deadline suppress only the quote that would reduce signed completion.
        guard = live & protect & (remaining == 1)
        a = a.at[:, 1].set(jnp.where(guard & (s.target < 0), 0, a[:, 1]))
        a = a.at[:, 2].set(jnp.where(guard & (s.target > 0), 0, a[:, 2]))

        def probe(c, seat, ref, pos, request):
            fill = c[2][seat] - pos
            enabled = (seat < size) & live[seat] & liquid
            cash, inventory = backstop(c[1], c[2], seat, request, fill, enabled, ref)
            return (c[0], cash, inventory) + c[3:], jnp.stack([pos, request, fill])

        (new, *_), (order, trace) = mk._step(cfg, s, a, probe)
        return new, trace[jnp.argsort(order)[:size]]

    @jax.jit
    def run(params, key, force, liquid, protect):
        k0, k1 = jax.random.split(key)
        states = jax.vmap(lambda k: mk.reset(cfg, k))(jax.random.split(k0, n))

        def one(states, k):
            actions = act(params, states, k, True)[0]
            return jax.vmap(step, (0, 0, None, None, None))(states, actions, force, liquid, protect)

        return jax.lax.scan(one, states, jax.random.split(k1, cfg.episode_len))

    return run


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plan", type=Path, required=True)
    parser.add_argument("--run", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--window", type=int, required=True)
    args = parser.parse_args()
    raw = args.plan.read_bytes()
    plan = json.loads(raw)
    summary = json.loads((args.run / "summary.json").read_text())
    assert hashlib.sha256(raw).hexdigest() == summary["plan_sha256"]
    cur = plan["curriculum"]
    cfg = stage2.phase_config(cur["phases"][0], urgency_window=0)
    assert cfg.maker_fee_bps == cfg.taker_fee_bps == 0 and args.window > 0
    init, _, act = ppo.make(cfg, config.load_ppo(**plan["ppo_overrides"]))
    like = init(jax.random.PRNGKey(0))
    replay = make_replay(cfg, act, cur["eval_episodes"], args.window)
    args.out.mkdir(parents=True, exist_ok=True)
    for seed in plan["seeds"]:
        path = args.run / f"seed_{seed}" / "ckpt"
        ck = stage2._load_ckpt(str(path), like.params, like.opt_state)
        assert ck["phase"] == 0 and ck["iteration"] == cur["max_early_phase_iterations"]
        key = jax.random.fold_in(jax.random.PRNGKey(seed), ck["iteration"])
        for mode, force, liquid, protect in [
            ("base", False, False, False),
            ("liquid", False, True, False),
            ("direct", True, False, False),
            ("both", True, True, False),
            ("guard", False, False, True),
            ("protected", True, False, True),
        ]:
            s, trace = replay(ck["params"], key, force, liquid, protect)
            completion, cost = stage2._target_metrics(s, cfg)
            if mode == "base":
                last = ck["history"][-1]
                np.testing.assert_allclose([completion, cost], [last["completion"], last["cost"]])
            np.savez_compressed(
                args.out / f"{seed}_{mode}.npz",
                trace=trace,
                deadline=s.deadline,
                target=s.target,
                risk=s.risk,
                has=s.has_target & s.active[:, : cfg.learning_seats],
                position=s.rec.deadline_pos,
                window=args.window,
                completion=completion,
            )
            print(seed, mode, completion, flush=True)


if __name__ == "__main__":
    main()
