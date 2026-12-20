"""Matched G replays. All changes are confined to evaluation, with no updates."""

import argparse
import csv
import dataclasses
import hashlib
import json
from pathlib import Path

import jax
import jax.numpy as jnp
import numpy as np

from . import config, instruments as ins, market as mk, ppo, stage2


def quote_choices(heads, key, mode, wide_bin):
    """Same marginal quote probabilities with shared or independent Gumbel draws."""
    logits = jnp.stack(heads[1:], axis=-2)
    noise = jax.random.gumbel(key, logits.shape)
    draws = jnp.where(mode == -2, noise[:, :1], noise)
    sample = (logits + draws).argmax(-1)
    greedy = logits.argmax(-1)
    remap = jnp.where(greedy == logits.shape[-1] - 1, wide_bin, greedy)
    return jnp.where(mode == -3, remap, jnp.where(mode == 0, greedy, sample))


def make_run(cfg, act, behavior=False, suppliers=1):
    @jax.jit
    def run(params, states, key, quote):
        # Select the first eligible seats before trading, up to the requested number.
        eligible = ~states.has_target
        override = eligible & (jnp.cumsum(eligible, axis=-1) <= suppliers)

        def step(s, k):
            actions, obs, heads, _ = act(params, s, k, True)
            if behavior:
                forced = quote_choices(heads, k, quote, cfg.quote_offsets.index(16))
            else:
                forced = jnp.where((override & (quote > 0))[..., None], quote, actions[..., 1:])
            actions = actions.at[..., 1:].set(forced)
            end = jax.vmap(lambda x, a: mk.step(cfg, x, a)[0])(s, actions)
            trace = (end.rec.passive, end.value, obs, actions)
            return end._replace(
                rec=end.rec._replace(passive=jnp.zeros_like(end.rec.passive))
            ), trace

        end, (flow, value, obs, actions) = jax.lax.scan(
            step, states, jax.random.split(key, cfg.episode_len)
        )
        return end, flow, value, obs[::16], actions[::16], override

    return run


def measure(cfg, result):
    s, flow, value, obs, actions, override = jax.device_get(result)
    ins.check_accounting(s)
    ins.check_positions(s)
    c = ins.census(s, cfg)
    L = cfg.learning_seats
    cells = stage2.strict_cells(s, cfg, c)
    rate, floor = ins.trade_floor(s, cfg)
    comp, slip = stage2._target_metrics(s, cfg)
    q = s.rec.maker_q[:, :L]
    pos, cash, fees = flow[:, :, :L].astype(float).transpose(3, 0, 1, 2)
    mark = value[np.minimum(np.arange(len(value)) + 4, len(value) - 1)]
    pnl = (cash + pos * mark[..., None] - fees).sum(0)
    fee = fees.sum(0)
    vol = q.sum()
    nav = (s.cash + s.pos * s.value[:, None])[:, :L]
    two = c.two_sided[:, :L]
    captured = s.rec.spread_cap[:, :L]
    both = two >= 0.5
    good = (q > 0) & (captured > fee)
    role = stage2.presence(s, cfg, cells)

    def ratio(total):
        return total / vol if vol else float("nan")

    row = dict(
        completion=comp,
        cost=slip,
        median_rate=np.median(rate),
        floor=floor.sum(),
        two_sided=two.mean(),
        frequent=both.sum(),
        positive=good.sum(),
        frequent_positive=(both & good).sum(),
        fast=(both & good & (c.half_life[:, :L] <= 20)).sum(),
        lots=vol,
        gross=ratio(captured.sum()),
        fee=ratio(fee.sum()),
        net=ratio((captured - fee).sum()),
        mark5=ratio(pnl.sum()),
        nav=nav.mean(),
        selected_nav=nav[override].mean(),
        selected_q=q[override].mean(),
        selected_mark5=pnl[override].mean(),
        **role,
    )
    return row, dict(
        rate=rate,
        quality=s.quality,
        risk=s.risk,
        target=s.target,
        has=s.has_target,
        deadline=s.deadline,
        value=value,
        actions=actions,
        obs=obs,
        nav=nav,
        two=two,
        q=q,
        captured=captured,
        fees=fee,
        pnl=pnl,
        override=override,
        completion=c.completion[:, :L],
    )


def main():
    p = argparse.ArgumentParser(description=__doc__)
    group = p.add_mutually_exclusive_group()
    group.add_argument("--wide", action="store_true", help="Probe wider offsets for one seat only")
    group.add_argument("--two", action="store_true", help="Repeat with up to two quote suppliers")
    group.add_argument(
        "--behavior", action="store_true", help="Compare quote sampling and remapping"
    )
    for name in ("plan", "run", "out"):
        p.add_argument("--" + name, required=True, type=Path)
    args = p.parse_args()
    raw = args.plan.read_bytes()
    plan = json.loads(raw)
    summary = json.loads((args.run / "summary.json").read_text())
    assert summary["plan_sha256"] == hashlib.sha256(raw).hexdigest()
    cur = plan["curriculum"]
    a, b, c = map(stage2.phase_config, cur["phases"])
    init, _, act = ppo.make(c, config.load_ppo(**plan["ppo_overrides"]))
    like = init(jax.random.PRNGKey(0))
    extra = (8, 12, 16, 24, 32)
    # The original action heads still select only the original offsets.
    book_cfg = (
        dataclasses.replace(c, quote_offsets=c.quote_offsets + extra)
        if args.wide or args.behavior or args.two
        else c
    )
    run = make_run(book_cfg, act, args.behavior, 2 if args.two else 1)
    args.out.mkdir(parents=True, exist_ok=True)
    scenarios = [
        (b.maker_fee_bps, b.taker_fee_bps),
        (0.0, 0.0),
        (0.0, b.taker_fee_bps),
        (b.maker_fee_bps, 0.0),
        (c.maker_fee_bps, c.taker_fee_bps),
    ]
    filename = "behavior.csv" if args.behavior else "wide.csv" if args.wide else "panel.csv"
    if args.two:
        filename = "two.csv"
    with (args.out / filename).open("w", newline="") as f:
        writer = None
        for record in sorted(summary["seeds"], key=lambda r: r["phase_reached"], reverse=True):
            i = record["seed"]
            stage = record["phase_reached"]
            ck = stage2._load_ckpt(
                str(args.run / f"seed_{i}" / "ckpt"), like.params, like.opt_state
            )
            assert ck["iteration"] == record["iterations"]
            k0, k1 = jax.random.split(jax.random.PRNGKey(1_000_000 + i))
            keys = jax.random.split(k0, plan["final_eval_episodes"])
            ref = None
            for mix, cfg in [("real", c), ("strong", a)]:
                base = jax.vmap(lambda k, cfg=cfg: mk.reset(cfg, k))(keys)
                for maker, taker in scenarios:
                    for random in (0, 1):
                        ep = base.ep._replace(
                            maker_fee_bps=jnp.full_like(base.ep.maker_fee_bps, maker),
                            taker_fee_bps=jnp.full_like(base.ep.taker_fee_bps, taker),
                        )
                        states = base._replace(
                            ep=ep,
                            rand_p=base.rand_p * random,
                            rec=base.rec._replace(passive=jnp.zeros((*base.pos.shape, 3))),
                        )
                        native = mix == "real" and (
                            (stage == "b" and maker == 20 and taker == 40)
                            or (stage == "c" and maker == 40 and taker == 80)
                        )
                        if filename != "panel.csv" and not native:
                            continue
                        if args.two and random:
                            continue
                        offsets = [0, 3, 5] if native else [0]
                        if args.wide:
                            offsets = (0, *extra)
                        if args.behavior:
                            offsets = (0, -1, -2, -3)
                        if args.two:
                            offsets = (0, 5, 12, 16)
                        for offset in offsets:
                            code = offset if args.behavior else book_cfg.quote_offsets.index(offset)
                            row, detail = measure(c, run(ck["params"], states, k1, code))
                            if ref is None:
                                ref = detail
                            for field in ("target", "has", "deadline", "risk", "value", "override"):
                                np.testing.assert_array_equal(ref[field], detail[field])
                            tag = dict(
                                seed=i,
                                phase=stage,
                                mix=mix,
                                maker_bps=maker,
                                taker_bps=taker,
                                random=random,
                                offset=offset,
                            )
                            if writer is None:
                                writer = csv.DictWriter(
                                    f, fieldnames=[*tag, *row], lineterminator="\n"
                                )
                                writer.writeheader()
                            writer.writerow({**tag, **row})
                            f.flush()
                            if native and (filename == "panel.csv" or offset):
                                prefix = "two_" if args.two else ""
                                np.savez_compressed(
                                    args.out / f"{prefix}{i}_{random}_{offset}.npz", **detail
                                )
                            if native and not offset:
                                print(tag, row["completion"], row["floor"], row["net"], flush=True)


if __name__ == "__main__":
    main()
