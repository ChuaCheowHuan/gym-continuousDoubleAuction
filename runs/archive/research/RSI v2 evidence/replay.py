"""Read-only replay of G/H. Run from the Stage 2 package directory. No optimizer steps."""

import argparse
import hashlib
import json
import sys
from pathlib import Path
from unittest.mock import patch

import jax
import jax.numpy as jnp
import numpy as np

checkout = Path(__file__).resolve().parents[4] / ".worktree/wt-option-b/packages/cda_selfplay"
sys.path.insert(0, str(checkout))
from cda_selfplay import config, instruments as ins, market as mk, ppo, stage2

# A fourth action code is local to the probe. No changes to checkpoint or package.
original = mk._learner_turn


def suppress(code, pos, desired):
    # 1 suppress every market request, 2 only small off-grid corrections.
    return (code == 3) | (code == 1) | ((code == 2) & (pos % 10 != 0) & (abs(desired - pos) <= 5))


def gated(cfg, ep, c, seat, action, ref, probe, rule):
    pos = c[2][seat]
    desired = mk.targets(cfg, ep.cap[seat])[action[0]]
    stop = suppress(action[3], pos, desired)
    local = ep._replace(max_market_order=jnp.where(stop, 0, ep.max_market_order))

    def bounded(i, p, qty, direction):
        q = rule(i, p, qty, direction) if rule is not None else qty
        room = jnp.maximum(5 - direction * p, 0)
        return jnp.where(action[3] == 3, jnp.minimum(q, room), q)

    return original(cfg, local, c, seat, action[:3], ref, probe, bounded)


def probe(c, seat, ref, pos, request):
    return c, jnp.stack((pos, request, c[2][seat] - pos))


def make_run(cfg, act):
    L = cfg.learning_seats

    def step(s, actions):
        (end, rew, _, _), (order, (trace, _)) = mk._step(cfg, s, actions, probe)
        return end, (
            trace[jnp.argsort(order)[:L]],
            rew,
            end.pos[:L],
            end.value,
            end.rec.passive[:L] - s.rec.passive[:L],
        )

    @jax.jit
    def run(params, base, key, count, code, bid, ask, mode):
        # Assign seats before trading. No private information is fed to a script.
        eligible = (~base.has_target) & (base.quality == mk.NONE)
        mask = eligible & (jnp.cumsum(eligible, axis=1) <= count)
        mask = jnp.where(mode == 1, jnp.ones_like(mask), mask)
        mask = jnp.where(mode == 2, base.has_target, mask)

        def one(s, k):
            a = act(params, s, k, True)[0]
            replace = (mask & (bid >= 0))[..., None]
            quotes = jnp.where(replace, jnp.stack([bid, ask]), a[..., 1:])
            extra = jnp.where(mask, code, 0)
            actions = jnp.concatenate([a[..., :1], quotes, extra[..., None]], -1)
            return jax.vmap(step)(s, actions)

        return jax.lax.scan(one, base, jax.random.split(key, cfg.episode_len))

    return run


def measure(cfg, result):
    s, (trace, reward, pos, value, passive) = jax.device_get(result)
    ins.check_accounting(s)
    ins.check_positions(s)
    L = cfg.learning_seats
    start, req, fill = trace.transpose(3, 0, 1, 2)
    off = start % 10 != 0
    small = off & (abs(req) <= 5) & (req != 0)
    rate, floor = ins.trade_floor(s, cfg)
    cen = ins.census(s, cfg)
    cells = stage2.strict_cells(s, cfg, cen)[:, :L]
    nav = s.cash[:, :L] + s.pos[:, :L] * s.value[:, None]
    dq, cash, fees = passive.astype(float).transpose(3, 0, 1, 2)
    nextval = value[np.minimum(np.arange(len(value)) + 4, len(value) - 1)]
    mark = (cash + dq * nextval[..., None] - fees).sum(0)
    q = s.rec.maker_q[:, :L]
    t = s.rec.taker_q[:, :L]
    assert np.allclose(s.rec.maker_q.sum(-1), s.rec.taker_q.sum(-1))
    assert np.all(t >= abs(fill).sum(0))
    # All other seats are silent. Reconcile the entire ledger, including maker fees.
    np.testing.assert_allclose(q.sum(1), t.sum(1))
    passive_net = s.rec.spread_cap[:, :L] - fees.sum(0)
    active_net = -s.rec.slip[:, :L] - (s.fees_paid[:, :L] - fees.sum(0))
    np.testing.assert_allclose((passive_net + active_net + s.fees_paid[:, :L]).sum(1), 0, atol=0.1)
    mask = s.has_target
    need = s.risk * s.target**2 * s.deadline + cfg.target_penalty * abs(s.target)
    utility = reward.astype(float).sum(0) / cfg.reward_scale
    delta = utility + np.where(mask, need / cfg.reward_scale, 0)
    roles = (~mask & (s.quality == mk.NONE)).cumsum(1) * (~mask & (s.quality == mk.NONE))
    record = dict(
        market=np.broadcast_to(np.arange(len(nav))[:, None], nav.shape),
        seat=np.broadcast_to(np.arange(L), nav.shape),
        eligible_rank=roles,
        target=mask.astype(int),
        lots=s.target,
        quality=s.quality,
        deadline=s.deadline,
        risk=s.risk,
        nav=nav,
        utility=utility,
        vs_idle=delta,
        completion=cen.completion[:, :L],
        exact=(s.rec.deadline_pos == s.target).astype(int),
        gap=abs(s.rec.deadline_pos - s.target),
        maker=(cells == ins.MAKER).astype(int),
        two=cen.two_sided[:, :L],
        passive=q,
        taker=t,
        passive_net=passive_net,
        aggressive_net=active_net,
        mark5=mark,
        fees=s.fees_paid[:, :L],
        slip=s.rec.slip[:, :L],
        off=off.sum(0),
        small=small.sum(0),
        small_lots=np.where(small, abs(fill), 0).sum(0),
        small_hits=(small & (fill != 0)).sum(0),
        market_lots=abs(fill).sum(0),
        abs_pos=abs(pos).mean(0),
        end_pos=pos[-1],
        cap_steps=(abs(pos) == cfg.position_cap).sum(0),
        rate=np.broadcast_to(rate[:, None], nav.shape),
        floor=np.broadcast_to(floor[:, None], nav.shape),
    )
    return record, value


def cases(arm, phase):
    yield "base", (1, 0, -1, -1, 0)
    yield "hold_one", (1, 1, -1, -1, 0)
    yield "small_all", (1, 2, -1, -1, 1)
    if phase != "c":
        return
    yield "idle", (1, 1, 0, 0, 0)
    yield "idle_targets", (1, 1, 0, 0, 2)
    yield "hold_all", (1, 1, -1, -1, 1)
    yield "five", (1, 1, 4, 4, 0)
    # G's extended quote ladder is used only by the scripted diagnostic seats.
    ask = 0 if arm == "h" else 5
    for n in (1, 2):
        yield f"bounded{n}", (n, 3, 5, ask, 0)
        yield f"wide{n}", (n, 1, 5, ask, 0)
        yield f"wide_take{n}", (n, 0, 5, ask, 0)


def main():
    import dataclasses

    p = argparse.ArgumentParser()
    p.add_argument("--runs", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    a = p.parse_args()
    a.out.mkdir(exist_ok=True, parents=True)
    raw = (checkout / "docs/stage2_plan.json").read_bytes()
    plan = json.loads(raw)
    phases = plan["curriculum"]["phases"]
    for arm in ("h", "g"):
        root = a.runs / f"stage2-option-{arm}" / "out"
        summary = json.loads((root / "summary.json").read_text())
        assert summary["plan_sha256"] == hashlib.sha256(raw).hexdigest()
        paired = summary.get("paired_offset", 0)
        assert paired == (16 if arm == "h" else 0)
        cfg = stage2.phase_config(phases[2], paired_offset=paired)
        assert (
            cfg.position_cap == 50
            and cfg.target_bins == 11
            and cfg.quote_offsets == (0, 1, 2, 3, 5)
        )
        init, _, act = ppo.make(cfg, config.load_ppo(**plan["ppo_overrides"]))
        like = init(jax.random.PRNGKey(0))
        book_cfg = (
            cfg if paired else dataclasses.replace(cfg, quote_offsets=(*cfg.quote_offsets, 16))
        )
        run = make_run(book_cfg, act)
        for idx in [2, 1, 0] if paired else [2]:
            phase = phases[idx]
            settings = stage2.phase_config(phase, paired_offset=paired, random_order_prob_max=0.0)
            for rec in summary["seeds"]:
                seed = rec["seed"]
                if idx == 2 and rec["stalled"]:
                    continue
                prefix = root / f"seed_{seed}" / (f"exit_{idx}" if paired else "ckpt")
                ck = stage2._load_ckpt(str(prefix), like.params, like.opt_state)
                key, policy_key = jax.random.split(jax.random.PRNGKey(1000000 + seed))
                keys = jax.random.split(key, plan["final_eval_episodes"])
                base = jax.vmap(lambda k, cfg=settings: mk.reset(cfg, k))(keys)
                base = base._replace(rec=base.rec._replace(passive=jnp.zeros((*base.pos.shape, 3))))
                for case, args in cases(arm, phase["name"]):
                    stem = f"{arm}_{phase['name']}_{seed}_{case}"
                    dest = a.out / (stem + ".npz")
                    if dest.exists():
                        if case == "base":
                            reference = np.load(dest)["value"]
                        continue
                    with patch.object(mk, "_learner_turn", gated):
                        result = run(ck["params"], base, policy_key, *args)
                    data, val = measure(cfg, result)
                    if case == "base":
                        reference = val
                        if idx == 2:
                            final = rec["final"]
                            print(
                                stem,
                                np.nanmean(data["completion"]),
                                final["completion"],
                                flush=True,
                            )
                    np.testing.assert_array_equal(reference, val)
                    if case == "idle_targets":
                        np.testing.assert_allclose(
                            data["vs_idle"][data["target"] > 0], 0, atol=0.02
                        )
                    if case == "idle":
                        assert np.all(data["nav"][data["eligible_rank"] == 1] == 0)
                    if case.startswith("bounded"):
                        assert np.all(
                            data["abs_pos"][
                                (data["eligible_rank"] > 0)
                                & (data["eligible_rank"] <= int(case[-1]))
                            ]
                            <= 5
                        )
                    tmp = dest.with_suffix(".tmp.npz")
                    np.savez_compressed(tmp, value=val, **data)
                    tmp.replace(dest)
                print("done", arm, idx, seed, flush=True)


if __name__ == "__main__":
    main()
