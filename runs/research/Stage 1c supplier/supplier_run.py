"""Paired scripted Stage 1c signal experiment. No optimizer or policy model."""

import hashlib
import json
import sys
from pathlib import Path
from unittest.mock import patch

import jax
import jax.numpy as j
import numpy as np

D = Path(__file__).resolve().parent
parent = D.parent / "Stage 1c"
sys.path.insert(0, str(parent))
from stage1c import P, T, L, cfg, mk, turn, benefit, close_cost

F = json.loads((D / "plan.json").read_text())
stamp = hashlib.sha256(
    b"".join(
        p.read_bytes()
        for p in (
            parent / "stage1c.py",
            parent / "plan.json",
            D / "Protocol.md",
            D / "plan.json",
            D / "supplier_run.py",
        )
    )
).hexdigest()
root = Path("../../../runs/stage1c-supplier") / stamp[:12]


def update(mean, var, x, sd):
    gain = var / (var + sd**2)
    return mean + gain * (x - mean), (
        1 - gain
    ) * var + cfg.value_step_sd**2 + cfg.jump_prob * cfg.jump_sd**2


def reversals(q):
    index = jax.lax.associative_scan(j.maximum, j.where(q != 0, j.arange(len(q)), 0))
    signs = j.sign(q[index])
    return (signs[1:] * signs[:-1] < 0).sum()


def markout(q, cash, path):
    return (
        cash
        + q * path[j.minimum(j.arange(len(path)) + F["mark_steps"] - 1, len(path) - 1)]
    ).sum()


from stage1c import jb

assert (cfg.maker_fee_bps, cfg.taker_fee_bps, cfg.fee_tier_spread) == (40, 80, 0)


def center(ref, width, pos, skew, impulse, bid, ask):
    offset = impulse - j.rint(F["skew"] * pos).astype(j.int32) * skew
    safe = j.clip(ref + offset, bid - width + 1, ask + width - 1)
    return j.where((width > 0) & (skew | (impulse != 0)), safe, ref)


def supplier_turn(cfg, ep, c, seat, action, ref, probe, rule):
    width = action[0].astype(j.int32)
    bid, ask = jb.best(c[0])
    px = center(
        ref, width, c[2][seat], action[-2] > 0, action[-1].astype(j.int32), bid, ask
    )
    return turn(cfg, ep, c, seat, action[:-2], px, probe, rule)


def run_one(key, legacy, level, filtered, skew, protect):
    s = mk.reset(cfg, key)
    rank = (j.arange(L) - jax.random.randint(jax.random.fold_in(key, 11), (), 0, L)) % L
    i = j.argmax(rank == 2)
    mask = (rank >= 3) & s.has_target
    t = j.where(mask, s.target, 0)
    b = jax.random.choice(jax.random.fold_in(key, 12), j.array(P["values"]), (L,))
    qual = j.where(rank < 2, mk.NONE, s.quality).at[i].set(level)
    obs = mk._signal(s.ep, jax.random.split(key, 11)[6], s.value, qual)
    s = s._replace(has_target=mask, target=t, quality=qual, signal=obs)
    risk = s.risk / cfg.reward_scale
    sd = j.where(level == mk.HIGH, s.ep.signal_sd_high, s.ep.signal_sd_low)

    def step(carry, _):
        st, mean, var, traded = carry
        mean, var = update(mean, var, st.signal[i], sd)
        ref = mk.ref_price(st.book, st.last)
        prices = j.where(qual == mk.NONE, ref, st.signal)
        estimate = j.where(filtered, mean, prices[i])
        a = j.stack(
            [
                j.where(rank < 2, P["width"], 0),
                t,
                b,
                j.full_like(t, legacy),
                j.full_like(t, T - st.t),
                j.maximum(st.deadline - st.t, 0),
                risk,
                (rank == 2) & (qual != mk.NONE),
                prices.at[i].set(estimate),
                j.full_like(t, skew),
                j.full_like(
                    t,
                    j.where(
                        protect & traded,
                        j.clip(
                            j.rint((st.last - ref) * F["response"]),
                            -F["limit"],
                            F["limit"],
                        ),
                        0,
                    ),
                ),
            ],
            axis=1,
        )
        (end, reward, done, wealth), _ = mk._step(cfg, st, a, None)
        pos = end.pos[:L]
        err = abs(wealth.sum() + end.fees_paid.sum())
        bad = (
            (end.pos.sum() != 0)
            | (err > P["tolerance"])
            | j.any(abs(end.pos) > s.ep.cap)
            | (end.book.overflow != 0)
            | (end.rec.taker_q.sum() != end.rec.maker_q.sum())
            | j.any((rank < 2) & (abs(pos) > P["bound"]))
            | (done != (end.t == T))
            | j.any(~j.isfinite(wealth))
        )
        posted = (
            (end.book.owner[:, :, None] == j.arange(L)) & (end.book.qty[:, :, None] > 0)
        ).any(1)
        return (end, mean, var, end.trades > st.trades), (
            pos,
            end.cash[:L] - st.cash[:L],
            ref,
            posted,
            end.value,
            st.signal,
            estimate,
            st.value,
            bad,
            reward,
        )

    (end, _, _, _), (pos, cash, refs, posted, path, signals, est, true, bad, reward) = (
        jax.lax.scan(
            step, (s, j.float32(cfg.start_price), j.float32(0), j.bool_(False)), None, T
        )
    )
    deadline = s.deadline
    oldrisk = (
        risk * j.where(mask & (j.arange(T)[:, None] < deadline), pos - t, pos) ** 2
    ).sum(0)
    miss = abs(end.rec.deadline_pos - t) * cfg.target_penalty / cfg.reward_scale
    idle = risk * t**2 * deadline + abs(t) * cfg.target_penalty / cfg.reward_scale
    charge = j.where(legacy, oldrisk, risk * (pos**2).sum(0))
    private = j.where(legacy, idle - miss, benefit(pos[-1], t, b))
    nav = mk.nav(end)[:L]
    q = j.diff(pos[:, i], prepend=j.int32(0))
    invalid = (
        bad.any()
        | (abs(q).sum() != end.rec.taker_q[i])
        | j.any(abs(reward.sum(0) / cfg.reward_scale - (nav - oldrisk - miss)) > 0.5)
    )
    return dict(
        rank=rank,
        target=t,
        b=b,
        quality=qual,
        risk=risk,
        deadline=deadline,
        pos=pos[-1],
        nav=nav,
        charge=charge,
        private=private,
        u=nav + private - charge,
        fees=end.fees_paid[:L],
        volume=end.rec.taker_q[:L],
        passive=end.rec.maker_q[:L],
        path=path,
        bad=invalid,
        owner=end.book.owner,
        price=end.book.price,
        qty=end.book.qty,
        abspos=abs(pos).mean(0),
        observations=signals[:, i],
        customer_signals=j.where(rank >= 3, signals, 0),
        flips=reversals(q),
        hits=(q != 0).sum(),
        mark=markout(q, cash[:, i], path),
        marks=jax.vmap(markout, (1, 1, None))(
            j.diff(pos, axis=0, prepend=j.zeros_like(pos[:1])), cash, path
        ),
        spread=-end.cash[:L]
        - end.fees_paid[:L]
        - (j.diff(pos, axis=0, prepend=j.zeros_like(pos[:1])) * refs[:, None]).sum(0),
        bound=(abs(pos) == P["bound"]).mean(0),
        coverage=j.stack([part.mean(0) for part in j.array_split(posted.all(1), 3)]),
        bookcover=j.stack(
            [part.mean() for part in j.array_split(posted.any(2).all(1), 3)]
        ),
        rmse=j.sqrt(((est - true) ** 2).mean()),
        fills=q,
    )


def run():
    root.mkdir(exist_ok=True, parents=True)
    print(stamp, jax.devices(), flush=True)
    batch = jax.jit(jax.vmap(run_one, in_axes=(0, None, None, None, None, None)))
    for split, seed in F["splits"].items():
        for block in range(F["blocks"]):
            keys = jax.random.split(jax.random.PRNGKey(seed + block), F["markets"])
            for arm in F["contracts"]:
                for option, flags in F["options"].items():
                    for condition, (level, flt) in F["conditions"].items():
                        f = root / f"{split}_{block}_{arm}_{option}_{condition}.npz"
                        if f.exists():
                            continue
                        with patch.object(mk, "_learner_turn", supplier_turn):
                            d = jax.device_get(
                                batch(keys, arm == "legacy", level, flt, *flags)
                            )
                        assert not d["bad"].any(), f
                        d["customer_digest"] = hashlib.sha256(
                            d.pop("customer_signals").tobytes()
                        ).hexdigest()
                        tmp = f.with_suffix(".tmp.npz")
                        np.savez_compressed(tmp, **d)
                        tmp.replace(f)
            print(split, block, flush=True)


def liquidation(d, dist):
    cost = np.zeros_like(d["nav"])
    for i, seat in zip(*np.nonzero(d["pos"])):
        q = d["pos"][i, seat]
        levels = zip(*(d[k][i, int(q < 0)] for k in ("owner", "price", "qty")))
        cost[i, seat] = close_cost(
            q,
            seat,
            float(d["path"][i, -1]),
            list(levels),
            cfg.taker_fee_bps / 10000,
            dist,
        )
    return cost


if __name__ == "__main__":
    run()
