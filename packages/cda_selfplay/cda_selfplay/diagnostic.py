"""Replay frozen phase-a policies. Run python -m cda_selfplay.diagnostic --help."""

import argparse
import dataclasses
import hashlib
import json
from pathlib import Path

import jax
import jax.numpy as jnp
import numpy as np

from . import config, instruments, market as mk, ppo, stage2


def earlier_config(cfg, window):
    if not 0 < cfg.urgency_window < window <= cfg.episode_len:
        raise ValueError("Earlier urgency requires a longer window and an existing urgency input")
    return dataclasses.replace(cfg, urgency_window=window)


def backstop(cash, pos, seat, request, fill, enabled, ref):
    """External counterparty for residual market quantity, off tape, zero fees."""
    extra = jnp.where(enabled, request - fill, 0)
    return cash.at[seat].add(-ref * extra), pos.at[seat].add(extra)


def gap_quote_rule(s, window):
    """Only shrink proposed quotes. Use the position at submission, after earlier fills."""
    remaining = s.deadline - s.t
    live = s.has_target & (remaining > 0) & (remaining <= window)

    def limit(seat, pos, qty, direction):
        room = direction * (s.target[seat] - pos)
        return jnp.where(live[seat], jnp.clip(room, 0, qty), qty)

    return limit


def make_replay(
    cfg, act, n, window, record_decision=False, detailed=False, guard_window=False, gap_quotes=False
):
    size = cfg.learning_seats

    def step(s, a, force, liquid, protect):
        remaining = s.deadline - s.t
        live = s.has_target & s.active[:size] & (remaining > 0) & (remaining <= window)
        grid = mk.targets(cfg, s.ep.cap[:size])
        idx = jnp.argmin(jnp.abs(grid - s.target[:, None]), axis=1)
        a = a.at[:, 0].set(jnp.where(live & force, idx, a[:, 0]))
        # Suppress the adverse quote on the last step or throughout the diagnostic window.
        guard = live & protect & (guard_window | (remaining == 1)) & (not gap_quotes)
        a = a.at[:, 1].set(jnp.where(guard & (s.target < 0), 0, a[:, 1]))
        a = a.at[:, 2].set(jnp.where(guard & (s.target > 0), 0, a[:, 2]))

        def probe(c, seat, ref, pos, request):
            fill = c[2][seat] - pos
            enabled = (seat < size) & live[seat] & liquid
            cash, inventory = backstop(c[1], c[2], seat, request, fill, enabled, ref)
            return (c[0], cash, inventory) + c[3:], jnp.stack([pos, request, fill])

        rule = gap_quote_rule(s, window) if gap_quotes else None

        def limit(seat, pos, qty, direction):
            return jnp.where(protect, rule(seat, pos, qty, direction), qty)

        (new, *_), (order, (trace, after_quotes)) = mk._step(
            cfg, s, a, probe, limit if gap_quotes else None
        )
        index = jnp.argsort(order)[:size]
        trace = trace[index]
        if record_decision or detailed:
            desired = jnp.take_along_axis(grid, a[:, :1], axis=1)
            trace = jnp.concatenate([trace, s.pos[:size, None], desired], axis=1)
        if detailed:
            trace = jnp.concatenate([trace, after_quotes[index, None]], axis=1)
        if gap_quotes:
            return new, (trace, new.book.qty.sum(-1))
        return new, trace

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
    parser.add_argument("--seeds", type=int, nargs="+", help="Optional subset of the plan seeds")
    parser.add_argument("--window", type=int, required=True)
    parser.add_argument("--urgency-window", type=int, help="Training window for D checkpoints")
    parser.add_argument("--relative-window", type=int, help="Training window for E checkpoints")
    parser.add_argument("--earlier", type=int, help="Also replay with a longer urgency window")
    parser.add_argument(
        "--gap-quotes", action="store_true", help="Compare E with gap-limited quotes"
    )
    parser.add_argument(
        "--guard-window",
        action="store_true",
        help="Compare full-window quote protection with control",
    )
    parser.add_argument(
        "--decisions", action="store_true", help="Control only with decision inventory"
    )
    args = parser.parse_args()
    raw = args.plan.read_bytes()
    plan = json.loads(raw)
    summary = json.loads((args.run / "summary.json").read_text())
    assert hashlib.sha256(raw).hexdigest() == summary["plan_sha256"]
    cur = plan["curriculum"]
    cfg = stage2.phase_config(
        cur["phases"][0],
        urgency_window=args.urgency_window or 0,
        relative_window=args.relative_window or 0,
    )
    assert cfg.maker_fee_bps == cfg.taker_fee_bps == 0 and args.window > 0
    pcfg = config.load_ppo(**plan["ppo_overrides"])
    init, _, act = ppo.make(cfg, pcfg)
    like = init(jax.random.PRNGKey(0))
    replay = make_replay(
        cfg,
        act,
        cur["eval_episodes"],
        args.window,
        detailed=True,
        guard_window=args.guard_window,
        gap_quotes=args.gap_quotes,
    )
    modes = [
        ("base", False, False, False),
        ("liquid", False, True, False),
        ("direct", True, False, False),
        ("both", True, True, False),
        ("guard", False, False, True),
        ("protected", True, False, True),
    ]
    if args.gap_quotes:
        modes = [modes[0], ("gap", False, False, True), ("directgap", True, False, True)]
    elif args.guard_window:
        modes = [modes[0], ("window", False, False, True)]
    elif args.decisions:
        modes = modes[:1]
    elif args.earlier is not None:
        early = earlier_config(cfg, args.earlier)
        early_act = ppo.make(early, pcfg)[2]
        earlier = make_replay(cfg, early_act, cur["eval_episodes"], args.window)
        modes.append(("earlier", False, False, False))
    args.out.mkdir(parents=True, exist_ok=True)
    seeds = args.seeds or plan["seeds"]
    if not set(seeds).issubset(plan["seeds"]):
        parser.error("Seeds must belong to the supplied plan")
    for seed in seeds:
        path = args.run / f"seed_{seed}" / "ckpt"
        ck = stage2._load_ckpt(str(path), like.params, like.opt_state)
        assert ck["phase"] == 0 and ck["iteration"] == cur["max_early_phase_iterations"]
        key = jax.random.fold_in(jax.random.PRNGKey(seed), ck["iteration"])
        for mode, force, liquid, protect in modes:
            run = earlier if mode == "earlier" else replay
            s, trace = run(ck["params"], key, force, liquid, protect)
            liquidity = {}
            if args.gap_quotes:
                trace, depth = trace
                rate, floor = instruments.trade_floor(s, cfg)
                liquidity = dict(depth=depth, rate=rate, floor=floor, quoted=s.rec.quoted_q)
            completion, cost = stage2._target_metrics(s, cfg)
            # Capturing the trace can change numerical decisions in compiled rollouts.
            # Verify the reference and the timing comparison without instrumentation.
            official = {}
            if mode in ("base", "earlier"):
                official = stage2.quick_eval(
                    cfg,
                    early_act if mode == "earlier" else act,
                    stage2._to_jnp(ck["params"]),
                    key,
                    cur["eval_episodes"],
                )
            if mode == "base":
                last = ck["history"][-1]
                for metric in ("completion", "cost", "floor_ok"):
                    np.testing.assert_allclose(official[metric], last[metric])
            np.testing.assert_array_equal(s.rec.taker_q.sum(-1), s.rec.maker_q.sum(-1))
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
                cost=cost,
                taker_q=s.rec.taker_q[:, : cfg.learning_seats],
                slip=s.rec.slip[:, : cfg.learning_seats],
                official_completion=official.get("completion", np.nan),
                official_cost=official.get("cost", np.nan),
                urgency_window=args.earlier if mode == "earlier" else cfg.urgency_window,
                **liquidity,
            )
            print(seed, mode, completion, flush=True)


if __name__ == "__main__":
    main()
