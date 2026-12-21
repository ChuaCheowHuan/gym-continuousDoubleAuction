"""Paired scripted Stage 1c informed participation and demand-flow experiment. No optimizer or policy model."""

import argparse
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
from stage1c import L, P, T, benefit, cfg, choose, close_cost, execute, jb, mk

F = json.loads((D / "plan.json").read_text())
stamp = hashlib.sha256(
    b"".join(
        p.read_bytes()
        for p in (
            parent / "stage1c.py",
            parent / "plan.json",
            D / "Protocol.md",
            D / "plan.json",
            D / "informed_run.py",
        )
    )
).hexdigest()
root = Path("../../../runs/stage1c-informed") / stamp[:12]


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


assert (cfg.maker_fee_bps, cfg.taker_fee_bps, cfg.fee_tier_spread) == (40, 80, 0)


def refresh(anchor, last, traded, two_sided, protect):
    impulse = j.clip(
        j.rint((last - anchor) * F["response"]), -F["limit"], F["limit"]
    ).astype(j.int32)
    updated = j.where(two_sided, anchor + impulse * protect, last)
    return j.where(traded, updated, anchor)


def center(ref, width, pos, skew, impulse, bid, ask):
    offset = impulse - j.rint(F["skew"] * pos).astype(j.int32) * skew
    safe = j.clip(ref + offset, bid - width + 1, ask + width - 1)
    price = j.where((width > 0) & (skew | (impulse != 0)), safe, ref)
    return j.where(width > 0, j.maximum(width + 1, price), ref)


def timing(amount, q, goal, b, legacy, remaining, life, risk, estimate, bid, ask, fee):
    size = P["size"]
    slots = (abs(goal - q) + size - 1) // size
    wait = j.maximum(0, j.where(legacy, life, remaining) - slots)
    direction = j.sign(goal - q)
    step = j.arange(size)
    prev = q + direction * step
    nxt = prev + direction
    delta = (nxt**2 - prev**2) * risk
    saving = ((prev - goal) ** 2 - (nxt - goal) ** 2) * risk

    def value(delay, price):
        willingness = j.where(
            legacy,
            saving * (life - delay)
            + cfg.target_penalty / cfg.reward_scale
            - delta * (remaining - life),
            b - delta * (remaining - delay),
        )
        return willingness - direction * (price - estimate) - fee * price

    now = value(0, j.where(direction > 0, ask, bid))
    later = value(wait, estimate + direction * P["width"])
    prefix = j.cumprod((now >= later).astype(j.int32)).sum()
    return j.where(wait > 0, direction * j.minimum(abs(amount), prefix), amount)


def signal_amount(
    q, remaining, risk, estimate, bid, ask, bids, asks, fee, cap, ref, wait, exit_aware
):
    direction = j.array([1, -1])[:, None]
    order = j.arange(1, P["size"] + 1)[None, :]
    nxt = q + direction * order
    prev = nxt - direction
    delta = (nxt**2 - prev**2) * risk

    def exit_cost(pos):
        price = j.maximum(1.0, estimate - j.sign(pos) * F["exit_width"])
        return abs(pos) * (F["exit_width"] + fee * price)

    exit_delta = (exit_cost(nxt) - exit_cost(prev)) * exit_aware
    price = j.where(direction > 0, ask, bid)
    edge = (
        -delta * remaining - direction * (price - estimate) - fee * price - exit_delta
    )
    steps = j.minimum(F["wait_steps"], j.maximum(0, remaining - 1))
    later = j.maximum(1.0, ref + direction * P["width"])
    future_edge = (
        -delta * (remaining - steps)
        - direction * (later - estimate)
        - fee * later
        - exit_delta
    )
    eligible = (order <= j.where(direction > 0, asks, bids)) & (abs(nxt) <= cap)
    eligible &= j.logical_not(wait) | (steps == 0) | (edge >= future_edge)
    prefix = j.cumprod((eligible & (edge > 0)).astype(j.int32), axis=1)
    side = j.argmax(j.where(eligible[:, 0], edge[:, 0], -j.inf))
    return direction[side, 0] * prefix[side].sum()


def turn(ep, c, seat, action, px, bid, ask, ref):
    (
        width,
        goal,
        b,
        legacy,
        remaining,
        life,
        risk,
        signal,
        estimate,
        delay,
        released,
        signal_wait,
        exit_aware,
    ) = action
    q = c[2][seat]
    book = c[0]
    depth = j.where(book.price == j.stack([bid, ask])[:, None], book.qty, 0).sum(1)
    fee = ep.taker_fee_bps / 1e4
    goal = goal.astype(j.int32)
    amount = choose(
        q,
        goal,
        b,
        legacy > 0,
        remaining,
        life,
        risk,
        signal > 0,
        estimate,
        bid,
        ask,
        *depth,
        fee,
        ep.cap[seat],
    )
    timed = timing(
        amount, q, goal, b, legacy > 0, remaining, life, risk, estimate, bid, ask, fee
    )
    customer_amount = j.where((delay > 0) & (goal != 0), timed, amount)
    customer_amount = j.sign(customer_amount) * j.minimum(
        abs(customer_amount), j.maximum(0, released.astype(j.int32) - abs(q))
    )
    informed_amount = signal_amount(
        q,
        remaining,
        risk,
        estimate,
        bid,
        ask,
        *depth,
        fee,
        ep.cap[seat],
        ref,
        signal_wait > 0,
        exit_aware > 0,
    )
    amount = j.where(signal > 0, informed_amount, customer_amount)
    return execute(
        ep,
        c,
        seat,
        amount,
        width.astype(j.int32),
        px,
    )


def supplier_turn(cfg, ep, c, seat, action, ref, probe, rule):
    width = action[0].astype(j.int32)
    bid, ask = jb.best(c[0])
    px = center(
        j.where((width > 0) & (action[-2] > 0), action[-3].astype(j.int32), ref),
        width,
        c[2][seat],
        action[-2] > 0,
        action[-1].astype(j.int32),
        bid,
        ask,
    )
    out = turn(ep, c, seat, action[:-3], px, bid, ask, ref)
    # Takers never sweep past the touch. Every execution in this turn has one price.
    filled = out[6] > c[6]
    buy = (width > 0) & (c[2][seat] < P["bound"])
    sell = (width > 0) & (c[2][seat] > -P["bound"])
    lo = j.minimum(j.where(buy, px - width, 2**30), j.where(sell, px + width, 2**30))
    hi = j.maximum(j.where(buy, px - width, 0), j.where(sell, px + width, 0))
    trace = (
        lo,
        hi,
        j.where(filled, out[4], 2**30),
        j.where(filled, out[4], 0),
        j.min(out[3] - c[3]),
        (width > 0) & filled,
    )
    return out, trace


def minimum_targets(target, rank):
    # Enumerate flips by customer rank. Zero requests never count as flips.
    patterns = j.arange(32)[:, None]
    bits = (patterns >> j.maximum(rank - 3, 0)) & 1
    flips = (bits > 0) & (rank >= 3) & (target != 0)
    candidates = j.where(flips, -target, target)
    score = abs(candidates.sum(1)) * 6 + flips.sum(1)
    return candidates[j.argmin(score)]


def trim_targets(chosen):
    residual = chosen.sum()
    largest = j.argmax(j.where(chosen * residual > 0, abs(chosen), 0))
    return chosen.at[largest].add(-residual)


MAX_LOTS = cfg.position_cap
POOL = L * MAX_LOTS


def release_schedule(key, target, deadline, legacy, flow):
    magnitude = abs(target)
    units = j.arange(MAX_LOTS)[None, :]
    valid = units < magnitude[:, None]
    # Each side is indexed independently in physical seat order.
    buy = j.maximum(target, 0)
    sell = j.maximum(-target, 0)
    previous_buy = j.cumsum(buy) - buy
    previous_sell = j.cumsum(sell) - sell
    index = j.where(target > 0, previous_buy, previous_sell)[:, None] + units
    slots = (magnitude + P["size"] - 1) // P["size"]
    latest = j.maximum(0, j.where(legacy, deadline, T) - slots)
    positive_index = j.where(valid & (target[:, None] > 0), index, POOL)
    negative_index = j.where(valid & (target[:, None] < 0), index, POOL)
    positive_end = j.full(POOL + 1, T).at[positive_index].min(latest[:, None])
    negative_end = j.full(POOL + 1, T).at[negative_index].min(latest[:, None])
    limit = j.minimum(positive_end, negative_end)[j.minimum(index, POOL)]
    u = jax.random.uniform(jax.random.fold_in(key, 31), (POOL + 1,))
    v = jax.random.uniform(jax.random.fold_in(key, 32), (POOL + 1,))
    draw = j.where(
        (flow == 3) & (target[:, None] < 0),
        v[j.minimum(index, POOL)],
        u[j.minimum(index, POOL)],
    )
    release = j.floor(draw * (limit + 1)).astype(j.int32)
    return j.where(valid, j.where((flow == 2) | (flow == 3), release, 0), T)


def run_one(key, legacy, level, filtered, flow, signal_wait, exit_aware, customer_d):
    skew, protect = True, True
    s = mk.reset(cfg, key)
    rank = (j.arange(L) - jax.random.randint(jax.random.fold_in(key, 11), (), 0, L)) % L
    i = j.argmax(rank == 2)
    mask = (rank >= 3) & s.has_target
    original = j.where(mask, s.target, 0)
    minimum = minimum_targets(original, rank)
    t = j.where(flow == 0, original, j.where(flow == 4, trim_targets(minimum), minimum))
    releases = release_schedule(key, t, s.deadline, legacy, flow)
    available = j.cumsum(
        j.zeros((T + 1, L), j.int32)
        .at[releases, j.arange(L)[:, None]]
        .add((releases < T).astype(j.int32)),
        axis=0,
    )
    mask = t != 0
    b = jax.random.choice(jax.random.fold_in(key, 12), j.array(P["values"]), (L,))
    qual = j.where(rank < 2, mk.NONE, s.quality).at[i].set(level)
    obs = mk._signal(s.ep, jax.random.split(key, 11)[6], s.value, qual)
    s = s._replace(has_target=mask, target=t, quality=qual, signal=obs)
    risk = s.risk / cfg.reward_scale
    sd = j.where(qual == mk.HIGH, s.ep.signal_sd_high, s.ep.signal_sd_low)

    def step(carry, _):
        st, mean, var, traded, anchor = carry
        anchor = refresh(
            anchor, st.last, traded, (st.book.qty > 0).any(1).all(), protect
        )
        mean, var = update(mean, var, st.signal, sd)
        ref = mk.ref_price(st.book, st.last)
        prices = j.where(qual == mk.NONE, ref, st.signal)
        estimate = j.where(filtered, mean[i], prices[i])
        prices = j.where(mask & (qual != mk.NONE) & customer_d, mean, prices)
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
                j.full_like(t, customer_d),
                available[st.t],
                j.full_like(t, signal_wait),
                j.full_like(t, exit_aware),
                j.full_like(t, anchor),
                j.full_like(t, skew),
                j.full_like(
                    t,
                    j.where(
                        protect & traded & ~j.asarray(skew),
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
        (end, reward, done, wealth), (order, trace) = mk._step(cfg, st, a, None)
        active = (order < L) & st.active[order]
        lo, hi, low, high, fee, cross = trace

        def minimum(x):
            return j.where(active, x, 2**30).min()

        def maximum(x):
            return j.where(active, x, 0).max()

        stats = (minimum(lo), maximum(hi), minimum(low), maximum(high), minimum(fee))
        pos = end.pos[:L]
        err = abs(wealth.sum() + end.fees_paid.sum())
        bad = (
            (end.pos.sum() != 0)
            | (stats[0] <= 0)
            | (stats[2] <= 0)
            | (stats[4] < 0)
            | (active & cross).any()
            | (err > P["tolerance"])
            | j.any(abs(end.pos) > s.ep.cap)
            | (end.book.overflow != 0)
            | (end.rec.taker_q.sum() != end.rec.maker_q.sum())
            | j.any((rank < 2) & (abs(pos) > P["bound"]))
            | (done != (end.t == T))
            | j.any(~j.isfinite(wealth))
            | j.any(mask & (abs(pos) > available[st.t]))
        )
        posted = (
            (end.book.owner[:, :, None] == j.arange(L)) & (end.book.qty[:, :, None] > 0)
        ).any(1)
        return (end, mean, var, end.trades > st.trades, anchor), (
            stats,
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

    (
        (end, _, _, _, _),
        (stats, pos, cash, refs, posted, path, signals, est, true, bad, reward),
    ) = jax.lax.scan(
        step,
        (
            s,
            j.full((L,), cfg.start_price, j.float32),
            j.zeros(L, j.float32),
            j.bool_(False),
            j.int32(cfg.start_price),
        ),
        None,
        T,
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
    fills_by_step = abs(j.diff(pos, axis=0, prepend=j.zeros_like(pos[:1])))
    return {
        "fill_steps": (fills_by_step * j.arange(1, T + 1)[:, None]).sum(0),
        "last_tenth": fills_by_step[-(T // 10) :].sum(0),
        "first": j.where(fills_by_step > 0, j.arange(1, T + 1)[:, None], T + 1).min(0),
        "quote_min": stats[0].min(),
        "quote_max": stats[1].max(),
        "trade_min": j.where(stats[3].max() > 0, stats[2].min(), 0),
        "trade_max": stats[3].max(),
        "fee_min": stats[4].min(),
        "revalue": (pos * (path - true)[:, None]).sum(0),
        "execution": -end.cash[:L]
        - end.fees_paid[:L]
        - (j.diff(pos, axis=0, prepend=j.zeros_like(pos[:1])) * true[:, None]).sum(0),
        "rank": rank,
        "target": t,
        "natural_target": original,
        "release_steps": releases,
        "b": b,
        "quality": qual,
        "risk": risk,
        "deadline": deadline,
        "pos": pos[-1],
        "nav": nav,
        "charge": charge,
        "private": private,
        "u": nav + private - charge,
        "fees": end.fees_paid[:L],
        "volume": end.rec.taker_q[:L],
        "passive": end.rec.maker_q[:L],
        "path": path,
        "bad": invalid,
        "owner": end.book.owner,
        "price": end.book.price,
        "qty": end.book.qty,
        "abspos": abs(pos).mean(0),
        "observations": signals[:, i],
        "customer_signals": j.where(rank >= 3, signals, 0),
        "flips": reversals(q),
        "hits": (q != 0).sum(),
        "mark": markout(q, cash[:, i], path),
        "marks": jax.vmap(markout, (1, 1, None))(
            j.diff(pos, axis=0, prepend=j.zeros_like(pos[:1])), cash, path
        ),
        "spread": -end.cash[:L]
        - end.fees_paid[:L]
        - (j.diff(pos, axis=0, prepend=j.zeros_like(pos[:1])) * refs[:, None]).sum(0),
        "bound": (abs(pos) == P["bound"]).mean(0),
        "coverage": j.stack([part.mean(0) for part in j.array_split(posted.all(1), 3)]),
        "bookcover": j.stack(
            [part.mean() for part in j.array_split(posted.any(2).all(1), 3)]
        ),
        "rmse": j.sqrt(((est - true) ** 2).mean()),
        "fills": q,
    }


def run(group=4):
    root.mkdir(exist_ok=True, parents=True)
    print(stamp, jax.devices(), flush=True)
    batch = jax.jit(jax.vmap(run_one))
    markets = F["markets"]
    for split, seed in F["splits"].items():
        for block in range(F["blocks"]):
            keys = jax.random.split(jax.random.PRNGKey(seed + block), markets)
            for arm in F["contracts"]:
                jobs = []
                for option, meta in F["options"].items():
                    for condition in meta["cases"]:
                        level, flt = F["conditions"][condition]
                        f = root / f"{split}_{block}_{arm}_{option}_{condition}.npz"
                        if not f.exists():
                            jobs.append(
                                (f, (arm == "legacy", level, flt, *meta["flags"]))
                            )
                for start in range(0, len(jobs), group):
                    chunk = jobs[start : start + group]
                    args = [
                        j.repeat(j.array(col), markets)
                        for col in zip(*(job[1] for job in chunk))
                    ]
                    with patch.object(mk, "_learner_turn", supplier_turn):
                        results = jax.device_get(
                            batch(j.tile(keys, (len(chunk), 1)), *args)
                        )
                    for idx, (f, _) in enumerate(chunk):
                        d = {
                            k: v[idx * markets : (idx + 1) * markets]
                            for k, v in results.items()
                        }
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
    parser = argparse.ArgumentParser()
    parser.add_argument("--group", type=int, default=4)
    run(parser.parse_args().group)
