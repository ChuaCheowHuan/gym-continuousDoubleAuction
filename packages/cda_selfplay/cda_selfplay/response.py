"""Matched policy probes on phase-a deadline observations. No updates or forced trades."""

import argparse
import csv
import hashlib
import json
from pathlib import Path

import jax
import jax.numpy as jnp
import numpy as np

from . import config, market as mk, ppo, stage2


def change(cfg, obs, field, value):
    """Pack one private feature as in market.observe for the fixed phase-a config."""
    index, scale = {
        "target": (-9, cfg.position_cap),
        "remaining": (-8, cfg.episode_len),
        "risk": (-11, 1),  # fraction of risk_max
    }[field]
    obs = obs.at[..., index].set(value / scale)
    if cfg.urgency_window:
        urgency = mk.urgent_gap(
            cfg.urgency_window,
            jnp.rint((obs[..., -9] - obs[..., -17]) * cfg.position_cap),
            cfg.max_market_order,
            jnp.rint(obs[..., -8] * cfg.episode_len),
            obs[..., -10] > 0,
        )
        obs = obs.at[..., -18].set(urgency)
    return obs


def make_replay(cfg, act, n):
    @jax.jit
    def replay(params, key):
        k0, k1 = jax.random.split(key)
        states = jax.vmap(lambda k: mk.reset(cfg, k))(jax.random.split(k0, n))

        def step(states, k):
            actions, obs, _, _ = act(params, states, k, True)
            new = jax.vmap(lambda s, a: mk.step(cfg, s, a)[0])(states, actions)
            return new, obs

        end, history = jax.lax.scan(step, states, jax.random.split(k1, cfg.episode_len))
        env, seat = jnp.indices(end.deadline.shape)
        return end, history[end.deadline - 1, env, seat]

    return replay


def with_urgency(cfg, obs):
    """Insert D's feature into fixed phase-a observations from B or C."""
    extended = jnp.concatenate([obs[..., :-17], jnp.zeros_like(obs[..., :1]), obs[..., -17:]], -1)
    return change(cfg, extended, "remaining", jnp.rint(obs[..., -8] * cfg.episode_len))


def make_probe(cfg):
    grid = mk.targets(cfg, cfg.position_cap)

    @jax.jit
    def probe(params, obs):
        pos = jnp.rint(obs[..., -17] * cfg.position_cap)
        target = jnp.rint(obs[..., -9] * cfg.position_cap)
        # Each pair changes one variable. Target comparisons keep the real deadline and risk.
        variants = [obs]
        variants += [change(cfg, obs, "target", t) for t in (-40, -10, 10, 40)]
        variants += [change(cfg, obs, "remaining", t) for t in (20, 128)]
        variants += [change(cfg, obs, "risk", r) for r in (0.1, 0.9)]
        logits, _ = ppo.forward(cfg, params, jnp.stack(variants))
        probs, bid, ask = [jax.nn.softmax(h) for h in logits]
        return pos, target, probs, bid, ask

    return probe, np.asarray(grid)


def measure(outputs, grid, mask, limit):
    pos, target, probs, bid, ask = map(np.asarray, outputs)
    pos, target = pos[mask], target[mask]
    probs, bid, ask = [p[:, mask] for p in (probs, bid, ask)]
    greedy = grid[probs.argmax(-1)]
    mean = probs @ grid.astype(np.float32)
    short = (target - pos) * target > 0
    direction = np.sign(target)
    toward = (grid - pos[:, None]) * direction[:, None] > 0
    adverse = 1 - np.where(target > 0, ask[..., 0], bid[..., 0])
    orders = np.clip(greedy - pos, -limit, limit)
    for label, i, j in [
        ("target_-40_to_40", 1, 4),
        ("target_-10_to_10", 2, 3),
        ("target_10_to_40", 3, 4),
        ("target_-10_to_-40", 2, 1),
        ("steps_128_to_1", 6, 0),
        ("steps_20_to_1", 5, 0),
        ("risk_low_to_high", 7, 8),
    ]:
        row = dict(
            pair=label,
            seats=len(pos),
            short=int(short.sum()),
            mean_shift=np.mean(mean[j] - mean[i]),
            greedy_switch=np.mean(greedy[i] != greedy[j]),
            order_switch=np.mean(orders[i] != orders[j]),
            tv=np.mean(np.abs(probs[i] - probs[j]).sum(-1) / 2),
        )
        for suffix, k in [("from", i), ("to", j)]:
            if label.startswith("target"):
                sign = -1 if k in (1, 2) else 1
                row["signed_greedy_" + suffix] = np.mean(greedy[k] * sign > 0)
                row["signed_prob_" + suffix] = np.mean(probs[k][:, grid * sign > 0].sum(-1))
                row["mean_position_" + suffix] = mean[k].mean()
            else:
                row["toward_" + suffix] = np.mean((orders[k] * direction)[short] > 0)
                row["toward_prob_" + suffix] = np.mean((probs[k] * toward).sum(-1)[short])
                row["adverse_quote_" + suffix] = adverse[k].mean()
                row["expected_error_" + suffix] = np.mean(
                    (probs[k] * np.abs(grid - target[:, None])).sum(-1)
                )
        yield row


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plan", type=Path, required=True)
    parser.add_argument("--runs", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--include-d", action="store_true", help="Also query D on B/C histories")
    args = parser.parse_args()
    raw = args.plan.read_bytes()
    plan = json.loads(raw)
    cur = plan["curriculum"]
    cfg = stage2.phase_config(
        cur["phases"][0], urgency_window=0, relative_window=0, gap_quote_window=0
    )
    init, _, act = ppo.make(cfg, config.load_ppo(**plan["ppo_overrides"]))
    like = init(jax.random.PRNGKey(0))
    replay = make_replay(cfg, act, cur["eval_episodes"])
    probe, grid = make_probe(cfg)
    roots = {name: args.runs / f"stage2-option-{name}" / "out" for name in ("b", "c")}
    if args.include_d:
        d_cfg = stage2.phase_config(cur["phases"][0], relative_window=0, gap_quote_window=0)
        d_probe, _ = make_probe(d_cfg)
        roots["d"] = args.runs / "stage2-option-d" / "out"
    for root in roots.values():
        summary = json.loads((root / "summary.json").read_text())
        assert summary["plan_sha256"] == hashlib.sha256(raw).hexdigest()
    rows = []
    for seed in plan["seeds"]:
        checks = {
            name: stage2._load_ckpt(
                str(root / f"seed_{seed}" / "ckpt"), like.params, like.opt_state
            )
            for name, root in roots.items()
        }
        for source, ck in checks.items():
            if source == "d":
                continue  # Keep the same matched states as the original B/C probe.
            assert ck["phase"] == 0 and ck["iteration"] == cur["max_early_phase_iterations"]
            key = jax.random.fold_in(jax.random.PRNGKey(seed), ck["iteration"])
            end, obs = replay(ck["params"], key)
            last = ck["history"][-1]
            np.testing.assert_allclose(
                stage2._target_metrics(end, cfg), [last["completion"], last["cost"]]
            )
            mask = np.asarray(end.has_target & (end.deadline - 1 + 128 <= cfg.episode_len))
            for policy, model in checks.items():
                if policy == "d":
                    assert model["phase"] == 0 and model["iteration"] == ck["iteration"]
                    outputs = d_probe(model["params"], with_urgency(d_cfg, obs))
                else:
                    outputs = probe(model["params"], obs)
                for row in measure(outputs, grid, mask, cfg.max_market_order):
                    rows.append(dict(seed=seed, source=source, policy=policy, **row))
            print(seed, source, mask.sum(), flush=True)
    with args.out.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(
            f, fieldnames=list(dict.fromkeys(k for r in rows for k in r)), lineterminator="\n"
        )
        writer.writeheader()
        writer.writerows(rows)


if __name__ == "__main__":
    main()
