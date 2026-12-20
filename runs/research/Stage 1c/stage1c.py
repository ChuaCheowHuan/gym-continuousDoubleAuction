"""Stage 1c diagnostic only. Run from packages/cda_selfplay with PYTHONPATH=."""

import hashlib
import json
from pathlib import Path
from unittest.mock import patch
import jax
import jax.numpy as j
import numpy as np
from cda_selfplay import config, market as mk, book as jb

D = Path(__file__).resolve().parent
P = json.loads((D / 'plan.json').read_text())
cfg = config.load(random_order_prob_max=0.0, gap_quote_window=0)
L = cfg.learning_seats
T = cfg.episode_len
assert L == 8 and T == P['steps'] and cfg.progress_coefficient == 0 and cfg.target_penalty == 0.05


def capacity(d, c):
    return max(abs(d) - c, 0)


def benefit(pos, target, b):
    return b * j.clip(pos * j.sign(target), 0, abs(target))


def close_cost(pos, seat, value, levels, fee, stress):
    direction = int(np.sign(pos))
    left = abs(int(pos))
    total = 0.0
    worst = stress
    for owner, price, qty in sorted(levels, key=lambda r: -direction * r[1]):
        if owner == seat or qty <= 0 or not left:
            continue
        fill = min(left, int(qty))
        loss = direction * (value - price)
        total += fill * (loss + price * fee)
        worst = max(worst, loss)
        left -= fill
    return total + left * (worst + (value - direction * worst) * fee)


def choose(
    q, goal, b, legacy, remaining, life, risk, signal, estimate, bid, ask, bids, asks, fee, cap
):
    d = j.array([1, -1])[:, None]
    i = j.arange(1, P['size'] + 1)[None, :]
    nxt = q + d * i
    prev = nxt - d
    delta = (nxt**2 - prev**2) * risk
    avoided = (
        risk * ((prev - goal) ** 2 - (nxt - goal) ** 2) * life
        + cfg.target_penalty / cfg.reward_scale
    )
    private = benefit(nxt, goal, b) - benefit(prev, goal, b)
    willingness = j.where(legacy, avoided - delta * (remaining - life), private - delta * remaining)
    px = j.where(d > 0, ask, bid)
    edge = j.where(signal, -delta * remaining, willingness) - d * (px - estimate) - fee * px
    ok = (i <= j.where(d > 0, asks, bids)) & (abs(nxt) <= cap)
    ok &= signal | ((d * (goal - q) >= i) & ((life > 0) | j.logical_not(legacy)))
    positive = j.cumprod((ok & (edge > 0)).astype(j.int32), axis=1)
    side = j.argmax(j.where(ok[:, 0], edge[:, 0], -j.inf))
    return d[side, 0] * positive[side].sum()


def execute(ep, c, seat, amount, width, ref):
    c = (jb.cancel_owner(c[0], seat),) + c[1:]
    supplier = width > 0
    bound = P['bound']
    size = P['size']
    buy = j.clip(bound - c[2][seat], 0, size)
    side = j.where(supplier | (amount > 0), jb.BID, jb.ASK)
    kind = j.where(supplier, jb.LIMIT, jb.MARKET)
    c = mk._apply(ep, c, side, kind, ref - width, j.where(supplier, buy, abs(amount)), seat, ref)
    sell = j.clip(bound + c[2][seat], 0, size)
    return mk._apply(ep, c, jb.ASK, jb.LIMIT, ref + width, j.where(supplier, sell, 0), seat, ref)


def turn(_cfg, ep, c, seat, a, ref, probe, rule):
    width, goal, b, legacy, remaining, life, risk, signal, estimate = a
    book = c[0]
    bid, ask = jb.best(book)
    depth = j.where(book.price == j.stack([bid, ask])[:, None], book.qty, 0).sum(1)
    amount = choose(
        c[2][seat],
        goal.astype(j.int32),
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
        ep.taker_fee_bps / 1e4,
        ep.cap[seat],
    )
    return execute(ep, c, seat, amount, width.astype(j.int32), ref), None


def simulate(key, legacy, width, num, no_signal, no_need, balanced, fee, low, flat):
    s = mk.reset(cfg, key)
    rank = (j.arange(L) - jax.random.randint(jax.random.fold_in(key, 11), (), 0, L)) % L
    mask = (rank >= 3) & s.has_target
    partner = j.where((rank == 4) | (rank == 6), (j.arange(L) - 1) % L, j.arange(L))
    t = j.where(balanced, j.where(partner != j.arange(L), -1, 1) * s.target[partner], s.target)
    mask = j.where(balanced, mask[partner] & (rank != 7), mask) & ~no_need
    t = j.where(mask, t, 0)
    vals = j.where(low, j.array(P['lower']), j.array(P['values']))
    b = jax.random.choice(jax.random.fold_in(key, 12), vals, (L,))
    quality = j.where(no_signal | (rank < 2), mk.NONE, s.quality)
    ep = s.ep._replace(
        maker_fee_bps=cfg.maker_fee_bps * fee,
        taker_fee_bps=cfg.taker_fee_bps * fee,
        value_step_sd=j.where(flat, 0.0, s.ep.value_step_sd),
        jump_prob=j.where(flat, 0.0, s.ep.jump_prob),
    )
    s = s._replace(
        ep=ep,
        has_target=mask,
        target=t,
        quality=quality,
        signal=j.where(quality == mk.NONE, 0, s.signal),
    )
    risk = s.risk / cfg.reward_scale

    def step(st, _):
        ref = mk.ref_price(st.book, st.last)
        a = j.stack(
            [
                j.where(rank < num, width, 0),
                t,
                b,
                j.full_like(t, legacy),
                j.full_like(t, T - st.t),
                j.maximum(st.deadline - st.t, 0),
                risk,
                (rank == 2) & (quality != mk.NONE),
                j.where(quality == mk.NONE, ref, st.signal),
            ],
            axis=1,
        )
        (end, reward, done, wealth), _ = mk._step(cfg, st, a, None)
        pos = end.pos[:L]
        cost = risk * j.where(mask & (end.t <= st.deadline), pos - t, pos) ** 2
        cost += j.where(
            mask & (end.t == st.deadline), abs(pos - t) * cfg.target_penalty / cfg.reward_scale, 0.0
        )
        expected = wealth[:L] - mk.nav(st)[:L] - cost
        err = j.max(abs(expected - reward / cfg.reward_scale))
        invalid = (
            (end.pos.sum() != 0)
            | (abs(wealth.sum() + end.fees_paid.sum()) > P['tolerance'])
            | j.any(abs(end.pos) > ep.cap)
            | (end.book.overflow != 0)
            | (end.rec.taker_q.sum() != end.rec.maker_q.sum())
            | j.any((rank < 2) & (abs(pos) > P['bound']))
            | (err > 0.05)
            | (done != (end.t == T))
            | j.any(~j.isfinite(wealth))
        )
        return end, (
            pos,
            invalid,
            end.value,
            end.trades - st.trades,
            benefit(pos, t, b) - benefit(st.pos[:L], t, b),
        )

    end, (pos, bad, path, trades, db) = jax.lax.scan(step, s, None, T)
    deadline = s.deadline
    oldrisk = (risk * j.where(mask & (j.arange(T)[:, None] < deadline), pos - t, pos) ** 2).sum(0)
    miss = abs(end.rec.deadline_pos - t) * cfg.target_penalty / cfg.reward_scale
    idle = risk * t**2 * deadline + abs(t) * cfg.target_penalty / cfg.reward_scale
    charge = j.where(legacy, oldrisk, risk * (pos**2).sum(0))
    private = j.where(legacy, idle - miss, benefit(pos[-1], t, b))
    nav = mk.nav(end)[:L]
    return dict(
        rank=rank,
        target=t,
        b=b,
        quality=quality,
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
        bad=bad.any() | j.any(db.sum(0) != benefit(pos[-1], t, b)),
        trades=trades,
        owner=end.book.owner,
        price=end.book.price,
        qty=end.book.qty,
        abspos=abs(pos).mean(0),
        capsteps=(abs(pos) == P['bound']).sum(0),
    )


def settings(contract, case):
    return (
        contract == 'legacy',
        P['narrow' if case == 'narrow' else 'width'],
        1 if case == 'one' else 2,
        case == 'no_signal',
        case == 'no_need',
        case == 'balanced',
        {'free': 0.0, 'half': 0.5}.get(case, 1.0),
        case == 'lower',
        case == 'flat',
    )


def run():
    stamp = hashlib.sha256(
        b''.join((D / f).read_bytes() for f in ('plan.json', 'Protocol.md', 'stage1c.py'))
    ).hexdigest()
    root = Path('../../../runs/stage1c') / stamp[:12]
    root.mkdir(exist_ok=True, parents=True)
    print(stamp, jax.__version__, jax.devices(), flush=True)
    batch = jax.jit(jax.vmap(simulate, in_axes=(0,) + (None,) * 9))
    for split, seed in P['keys'].items():
        for case in P['cases'] if split == 'development' else ['primary']:
            for arm in P['contracts']:
                for block in range(P['blocks']):
                    f = root / f'{split}_{case}_{arm}_{block}.npz'
                    if f.exists():
                        continue
                    keys = jax.random.split(jax.random.PRNGKey(seed + block), P['markets'])
                    with patch.object(mk, '_learner_turn', turn):
                        data = jax.device_get(batch(keys, *settings(arm, case)))
                    assert not data['bad'].any(), f
                    tmp = f.with_suffix('.tmp.npz')
                    np.savez_compressed(tmp, **data)
                    tmp.replace(f)
                print(split, case, arm, flush=True)


if __name__ == '__main__':
    run()
