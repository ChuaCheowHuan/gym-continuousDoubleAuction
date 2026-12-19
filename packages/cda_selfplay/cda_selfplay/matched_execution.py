"""Replay E and F checkpoints on identical phase-a keys with F quotes enabled."""

import argparse
import csv
import hashlib
import json
from pathlib import Path

import jax
import numpy as np

from . import config, diagnostic, frozen_panels, ppo, stage2


def seat_metrics(trace, target, end):
    """One column per target seat, aligned to its deadline. Volumes are gross lots."""
    pos, request, fill, start, desired, _ = trace.transpose(2, 0, 1)
    sign = np.sign(target)
    gap = (target - end) * sign
    short = (target - pos) * sign > 0
    toward = short & (request * sign > 0)
    after = np.concatenate([start[1:], end[None]])
    return dict(
        completion=np.clip(end / target, 0, 1),
        shortfall=np.maximum(gap, 0),
        excess=np.maximum(-gap, 0),
        opening=np.clip(start[0] / target, 0, 1),
        reverse_lots=np.minimum(np.maximum(fill, 0).sum(0), np.maximum(-fill, 0).sum(0)),
        window_lots=np.abs(fill).sum(0),
        requested=np.where(toward, np.abs(request), 0).sum(0),
        filled=np.where(toward, np.abs(fill), 0).sum(0),
        away=np.where(short & (request * sign < 0), np.abs(request), 0).sum(0),
        aimed=(desired == target).mean(0),
        last_aimed=desired[-1] == target,
        lost=((after * sign >= np.abs(target)).any(0) & (gap > 0)),
        wrong_side=end * sign <= 0,
    )


def measure(state, trace, cfg):
    mask = np.asarray(state.has_target & state.active[:, : cfg.learning_seats])
    market, seat = np.where(mask)
    target = np.asarray(state.target)[mask]
    end = np.asarray(state.rec.deadline_pos)[mask]
    deadline = np.asarray(state.deadline)[mask]
    assert np.all(deadline >= cfg.gap_quote_window) and np.all(target != 0)
    times = deadline[None] + np.arange(-cfg.gap_quote_window, 0)[:, None]
    aligned = np.asarray(trace)[times, market, seat]
    stats = seat_metrics(aligned, target, end)
    completion, cost = stage2._target_metrics(state, cfg)
    np.testing.assert_allclose(stats["completion"].mean(), completion)
    row = frozen_panels.execution_metrics(state, cfg)
    row.update(cost=cost, **{k: v.mean() for k, v in stats.items()})
    seats = dict(
        market=market,
        seat=seat,
        target=target,
        end=end,
        deadline=deadline,
        risk=np.asarray(state.risk)[mask],
        quality=np.asarray(state.quality)[mask],
        lots=np.asarray(state.rec.taker_q)[market, seat],
        **stats,
    )
    return row, seats


def prefer_target(cfg, act):
    """Give zero offset one extra logit in the live window for a greedy diagnostic."""

    def biased(params, states, key, greedy):
        actions, obs, heads, value = act(params, states, key, greedy)
        remaining = states.deadline - states.t[..., None]
        live = states.has_target & (remaining > 0) & (remaining <= cfg.relative_window)
        anchor = ppo.action_anchor(cfg, states)
        scores = heads[0] + jax.nn.one_hot(anchor, cfg.target_bins)
        choice = jax.numpy.where(live, scores.argmax(-1), actions[..., 0])
        return actions.at[..., 0].set(choice), obs, heads, value

    return biased


def endpoints(out, seeds, root, like, replay, cfg, preferred):
    """Cross final policies with final market batches and probe the matched diagonal."""
    with (out / "endpoints.csv").open("w", newline="", encoding="utf-8") as stream:
        fields = "policy_seed market_seed force liquid prefer".split()
        metrics = (
            "completion floor_passes cost overshot exact seats taker_lots_per_seat aimed".split()
        )
        writer = csv.DictWriter(stream, fieldnames=fields + metrics, lineterminator="\n")
        writer.writeheader()
        for i in seeds:
            model = stage2._load_ckpt(str(root / f"seed_{i}" / "ckpt"), like.params, like.opt_state)
            for j in seeds:
                key = jax.random.fold_in(jax.random.PRNGKey(j), model["iteration"])
                settings = [(False, False, False)]
                if i == j:
                    settings.extend(
                        [
                            (True, False, False),
                            (False, True, False),
                            (True, True, False),
                            (False, False, True),
                        ]
                    )
                for force, liquid, prefer in settings:
                    run = preferred if prefer else replay
                    result = run(model["params"], key, force, liquid, False)
                    row, _ = measure(*result, cfg)
                    writer.writerow(
                        dict(
                            policy_seed=i,
                            market_seed=j,
                            force=force,
                            liquid=liquid,
                            prefer=prefer,
                            **{k: row[k] for k in metrics},
                        )
                    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plan", type=Path, required=True)
    parser.add_argument("--runs", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument(
        "--endpoints", action="store_true", help="Run the F cross and fill probes only"
    )
    args = parser.parse_args()
    raw = args.plan.read_bytes()
    plan = json.loads(raw)
    cur = plan["curriculum"]
    cfg = stage2.phase_config(cur["phases"][0])
    init, _, act = ppo.make(cfg, config.load_ppo(**plan["ppo_overrides"]))
    like = init(jax.random.PRNGKey(0))
    replay = diagnostic.make_replay(
        cfg, act, cur["eval_episodes"], cfg.gap_quote_window, detailed=True
    )
    roots = {p: args.runs / f"stage2-option-{p}" / "out" for p in ("e", "f")}
    for root in roots.values():
        summary = json.loads((root / "summary.json").read_text())
        assert summary["plan_sha256"] == hashlib.sha256(raw).hexdigest()
    args.out.mkdir(parents=True, exist_ok=True)
    if args.endpoints:
        preferred = diagnostic.make_replay(
            cfg, prefer_target(cfg, act), cur["eval_episodes"], cfg.gap_quote_window, detailed=True
        )
        return endpoints(args.out, plan["seeds"], roots["f"], like, replay, cfg, preferred)
    with (args.out / "matched.csv").open("w", newline="", encoding="utf-8") as stream:
        writer = None
        for seed in sorted(plan["seeds"], key=lambda i: i not in (0, 3)):
            checks = {
                p: stage2._load_ckpt(
                    str(root / f"seed_{seed}" / "ckpt"), like.params, like.opt_state
                )
                for p, root in roots.items()
            }
            for ck in checks.values():
                assert ck["phase"] == 0 and ck["iteration"] == cur["max_early_phase_iterations"]
            keys = [[h["iteration"] for h in ck["history"]] for ck in checks.values()]
            assert (
                keys[0]
                == keys[1]
                == list(range(cur["eval_every"], ck["iteration"] + 1, cur["eval_every"]))
            )
            for iteration in reversed(keys[0]):
                key = jax.random.fold_in(jax.random.PRNGKey(seed), iteration)
                pair = {}
                for policy, model in checks.items():
                    state, trace = replay(model["params"], key, False, False, False)
                    row, seats = measure(state, trace, cfg)
                    if writer is None:
                        writer = csv.DictWriter(
                            stream,
                            fieldnames=["seed", "iteration", "policy", *row],
                            lineterminator="\n",
                        )
                        writer.writeheader()
                    writer.writerow(dict(seed=seed, iteration=iteration, policy=policy, **row))
                    pair.update({policy + "_" + k: v for k, v in seats.items()})
                    if iteration == model["iteration"]:
                        np.savez_compressed(args.out / f"trace_{seed}_{policy}.npz", trace=trace)
                        print(seed, policy, row["completion"], row["cost"], flush=True)
                for k in ("market", "seat", "target", "deadline", "quality", "risk"):
                    np.testing.assert_array_equal(pair["e_" + k], pair["f_" + k])
                np.savez_compressed(args.out / f"{seed}_{iteration}.npz", **pair)
                stream.flush()


if __name__ == "__main__":
    main()
