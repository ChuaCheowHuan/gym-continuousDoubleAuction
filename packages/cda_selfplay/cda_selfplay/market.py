"""The core market in JAX (Stage 1b, decision 25).

What the design's section 3 calls the core, as one fixed-size, `jit`-able step:

* **Seats.** Up to `learning_seats` PPO seats, then up to `random_seats` random agents.
  At each reset the number of each kind taking part is drawn from its configured
  range, which random seats sit out is drawn too, and a seat that sits out sends
  no orders and gets no reward that episode. With each range's minimum equal to its
  maximum (the default) every seat takes part.
* **Information.** A scripted hidden value (a random walk with jumps, in ticks).
  Each learning seat draws a signal quality per episode (none, low, high) and sees
  the value plus fresh noise of that quality every step.
* **Need.** Per-seat traits held in the seat's own reward: a quadratic inventory
  penalty, and for some seats a target position by a deadline.
* **Fees.** Retail-like, maker and taker, in basis points of notional.
* **Action.** Per learning seat, three categorical choices: a target position, a
  bid offset and an ask offset (0 = no quote). Each turn a seat cancels its quotes,
  sends a market order toward its target (at most `max_market_order`), then quotes.
  No order may take a position past `position_cap`.
* **Random seats.** Each step, with a probability drawn per episode, a random seat
  replaces its order with a random limit or market order.
* **Settlement.** At the end the hidden value settles every position. A seat's
  episode P&L is its cash plus its position at the value; cash moves only between
  seats and to fees, so P&L plus fees sums to zero (judge.md section 1).

Money is in ticks x contracts, kept relative to the start, so float32 stays exact
enough for the conservation check. All numbers come from `config/core_market.json`.
"""

from __future__ import annotations

import functools
from typing import NamedTuple

import jax
import jax.numpy as jnp

from . import book as jb
from .config import MarketConfig

NONE, LOW, HIGH = 0, 1, 2


class State(NamedTuple):
    book: jb.Book
    cash: jax.Array  # f32 [S], relative to start
    pos: jax.Array  # i32 [S]
    fees_paid: jax.Array  # f32 [S]
    value: jax.Array  # f32
    last: jax.Array  # i32, last trade price
    quality: jax.Array  # i32 [L]
    risk: jax.Array  # f32 [L]
    has_target: jax.Array  # bool [L]
    target: jax.Array  # i32 [L]
    deadline: jax.Array  # i32 [L]
    rand_p: jax.Array  # f32, random seats' order probability this episode
    tape: jax.Array  # f32 [K, 3]: price, size, aggressor side (+1 buy, -1 sell)
    signal: jax.Array  # f32 [L], this step's signals
    trades: jax.Array  # i32, fills this episode
    active: jax.Array  # bool [S], seats taking part this episode
    t: jax.Array  # i32
    key: jax.Array


def obs_dim(cfg: MarketConfig) -> int:
    return 2 * cfg.depth_levels + 4 + 3 * cfg.tape_len + 13


def targets(cfg: MarketConfig):
    return jnp.round(jnp.linspace(-cfg.position_cap, cfg.position_cap, cfg.target_bins)).astype(
        jnp.int32
    )


def action_dims(cfg: MarketConfig):
    return (cfg.target_bins, len(cfg.quote_offsets), len(cfg.quote_offsets))


def _signal(cfg, key, value, quality):
    sd = jnp.where(quality == HIGH, cfg.signal_sd_high, cfg.signal_sd_low)
    noisy = value + jax.random.normal(key, quality.shape) * sd
    return jnp.where(quality == NONE, 0.0, noisy)


@functools.partial(jax.jit, static_argnums=0)
def reset(cfg: MarketConfig, key) -> State:
    L, S = cfg.learning_seats, cfg.n_seats
    ks = jax.random.split(key, 10)
    quality = jax.random.choice(ks[0], 3, (L,), p=jnp.array(cfg.signal_probs))
    lo = int(cfg.deadline_min_frac * cfg.episode_len)
    value = jnp.float32(cfg.start_price)
    return State(
        book=jb.empty(cfg.book_capacity),
        cash=jnp.zeros((S,), jnp.float32),
        pos=jnp.zeros((S,), jnp.int32),
        fees_paid=jnp.zeros((S,), jnp.float32),
        value=value,
        last=jnp.int32(cfg.start_price),
        quality=quality.astype(jnp.int32),
        risk=jax.random.uniform(ks[1], (L,), maxval=cfg.risk_max),
        has_target=jax.random.uniform(ks[2], (L,)) < cfg.target_prob,
        target=jax.random.randint(ks[3], (L,), -cfg.target_max, cfg.target_max + 1),
        deadline=jax.random.randint(ks[4], (L,), lo, cfg.episode_len + 1),
        rand_p=jax.random.uniform(ks[5], maxval=cfg.random_order_prob_max),
        tape=jnp.zeros((cfg.tape_len, 3), jnp.float32),
        signal=_signal(cfg, ks[6], value, quality),
        trades=jnp.int32(0),
        active=_draw_active(cfg, ks[8]),
        t=jnp.int32(0),
        key=ks[7],
    )


def _draw_active(cfg: MarketConfig, key):
    """Which seats take part this episode: a count drawn per kind, the seats chosen at random."""
    L, R = cfg.learning_seats, cfg.random_seats
    k1, k2, k3, k4 = jax.random.split(key, 4)
    n_l = jax.random.randint(k1, (), cfg.learning_seats_min, L + 1)
    n_r = jax.random.randint(k2, (), cfg.random_seats_min, R + 1)
    rank_l = jnp.argsort(jax.random.uniform(k3, (L,)))
    rank_r = jnp.argsort(jax.random.uniform(k4, (R,)))
    return jnp.concatenate([rank_l < n_l, rank_r < n_r])


def ref_price(book: jb.Book, last):
    bid, ask = jb.best(book)
    both = (bid > 0) & (ask < 2**29)
    return jnp.where(both, (bid + ask) // 2, last)


def observe(cfg: MarketConfig, s: State):
    """[L, obs_dim] observations: the shared book and tape, then each seat's own block."""
    L = cfg.learning_seats
    ref = ref_price(s.book, s.last)
    bid_d, ask_d = jb.depth(s.book, cfg.depth_levels, ref)
    bid, ask = jb.best(s.book)
    reff = ref.astype(jnp.float32)
    shared = jnp.concatenate(
        [
            bid_d.astype(jnp.float32) / cfg.quote_size,
            ask_d.astype(jnp.float32) / cfg.quote_size,
            jnp.array(
                [
                    jnp.where(bid > 0, ref - bid, 0),
                    jnp.where(ask < 2**29, ask - ref, 0),
                    s.last - ref,
                    ref - cfg.start_price,
                ],
                jnp.float32,
            )
            / 10.0,
            jnp.stack(
                [
                    jnp.where(s.tape[:, 1] > 0, s.tape[:, 0] - reff, 0.0) / 10.0,
                    s.tape[:, 1] / cfg.quote_size,
                    s.tape[:, 2],
                ],
                axis=1,
            ).reshape(-1),
        ]
    )
    T = cfg.episode_len
    own = jnp.stack(
        [
            s.pos[:L] / cfg.position_cap,
            s.cash[:L] / (cfg.start_price * cfg.position_cap),
            jnp.where(s.quality == NONE, 0.0, (s.signal - reff) / cfg.signal_sd_low),
            (s.quality == NONE).astype(jnp.float32),
            (s.quality == LOW).astype(jnp.float32),
            (s.quality == HIGH).astype(jnp.float32),
            s.risk / jnp.maximum(cfg.risk_max, 1e-12),
            s.has_target.astype(jnp.float32),
            jnp.where(s.has_target, s.target / cfg.position_cap, 0.0),
            jnp.where(s.has_target, jnp.clip(s.deadline - s.t, 0, T) / T, 0.0),
            jnp.full((L,), (T - s.t) / T),
            jnp.full((L,), cfg.maker_fee_bps / 100.0),
            jnp.full((L,), cfg.taker_fee_bps / 100.0),
        ],
        axis=1,
    )
    return jnp.concatenate([jnp.broadcast_to(shared, (L, shared.shape[0])), own], axis=1)


def _apply(cfg, c, side, kind, price, qty, seat):
    """Send one order for `seat` if qty > 0; settle its fills. c = (book, cash, pos, fees, last, tape, trades)."""
    book, cash, pos, fees, last, tape, trades = c
    nb, f, _, _ = jb.submit(book, side, kind, price, jnp.maximum(qty, 1), seat)
    go = qty > 0
    q = jnp.where(go, f.qty, 0)
    notional = (q * f.price).astype(jnp.float32)
    sgn = jnp.where(side == jb.BID, 1, -1)
    maker = notional * cfg.maker_fee_bps / 1e4
    taker = notional.sum() * cfg.taker_fee_bps / 1e4
    pos = pos.at[f.owner].add(-sgn * q)
    cash = cash.at[f.owner].add(sgn * notional - maker)
    fees = fees.at[f.owner].add(maker)
    tq = q.sum()
    pos = pos.at[seat].add(sgn * tq)
    cash = cash.at[seat].add(-sgn * notional.sum() - taker)
    fees = fees.at[seat].add(taker)
    traded = tq > 0
    vwap = jnp.where(traded, notional.sum() / jnp.maximum(tq, 1), 0.0)
    last = jnp.where(traded, jnp.round(vwap).astype(jnp.int32), last)
    entry = jnp.array([vwap, tq, sgn], jnp.float32)
    tape = jnp.where(traded, jnp.roll(tape, -1, axis=0).at[-1].set(entry), tape)
    trades = trades + jnp.sum(q > 0)
    book = jax.tree.map(lambda a, b: jnp.where(go, a, b), nb, book)
    return book, cash, pos, fees, last, tape, trades


def _learner_turn(cfg, c, seat, action, ref):
    book = jb.cancel_owner(c[0], seat)
    c = (book,) + c[1:]
    pos = c[2][seat]
    cap = cfg.position_cap
    tgt = targets(cfg)[action[0]]
    delta = jnp.clip(tgt - pos, -cfg.max_market_order, cfg.max_market_order)
    side = jnp.where(delta > 0, jb.BID, jb.ASK)
    c = _apply(cfg, c, side, jb.MARKET, 0, jnp.abs(delta), seat)
    pos = c[2][seat]
    offs = jnp.array(cfg.quote_offsets, jnp.int32)
    ob, oa = offs[action[1]], offs[action[2]]
    bid_qty = jnp.where(ob > 0, jnp.minimum(cfg.quote_size, cap - pos), 0)
    c = _apply(cfg, c, jb.BID, jb.LIMIT, ref - ob, jnp.maximum(bid_qty, 0), seat)
    pos = c[2][seat]
    ask_qty = jnp.where(oa > 0, jnp.minimum(cfg.quote_size, cap + pos), 0)
    return _apply(cfg, c, jb.ASK, jb.LIMIT, ref + oa, jnp.maximum(ask_qty, 0), seat)


def _random_turn(cfg, c, seat, key, rand_p, ref):
    k = jax.random.split(key, 5)
    act = jax.random.uniform(k[0]) < rand_p
    # A random seat that acts replaces its resting order, so it never holds more than one.
    cancelled = jb.cancel_owner(c[0], seat)
    c = (jax.tree.map(lambda a, b: jnp.where(act, a, b), cancelled, c[0]),) + c[1:]
    side = jnp.where(jax.random.uniform(k[1]) < 0.5, jb.BID, jb.ASK)
    kind = jnp.where(jax.random.uniform(k[2]) < 0.5, jb.LIMIT, jb.MARKET)
    off = jax.random.randint(k[3], (), 1, cfg.random_max_offset + 1)
    price = jnp.where(side == jb.BID, ref - off, ref + off)
    size = jax.random.randint(k[4], (), 1, cfg.random_max_size + 1)
    pos = c[2][seat]
    room = jnp.where(side == jb.BID, cfg.position_cap - pos, cfg.position_cap + pos)
    qty = jnp.where(act, jnp.clip(jnp.minimum(size, room), 0, None), 0)
    return _apply(cfg, c, side, kind, price, qty, seat)


def nav(s: State):
    """Each seat's P&L marked at the hidden value (cash is already net of fees)."""
    return s.cash + s.pos.astype(jnp.float32) * s.value


@functools.partial(jax.jit, static_argnums=0)
def step(cfg: MarketConfig, s: State, actions):
    """One step. `actions` int32 [L, 3]. Returns (state, reward [L], done, pnl [S] at the step's end)."""
    L, S = cfg.learning_seats, cfg.n_seats
    key, k_perm, k_val, k_jump, k_jumpsz, k_rand, k_sig = jax.random.split(s.key, 7)
    before = nav(s)[:L]
    ref = ref_price(s.book, s.last)
    order = jax.random.permutation(k_perm, S)
    rkeys = jax.random.split(k_rand, S)

    def turn(c, seat):
        a = actions[jnp.minimum(seat, L - 1)]
        c_learn = _learner_turn(cfg, c, seat, a, ref)
        c_rand = _random_turn(cfg, c, seat, rkeys[seat], s.rand_p, ref)
        is_learner = seat < L
        c_new = jax.tree.map(lambda x, y: jnp.where(is_learner, x, y), c_learn, c_rand)
        # A seat sitting out this episode leaves the market as it found it.
        return jax.tree.map(lambda x, y: jnp.where(s.active[seat], x, y), c_new, c), None

    c0 = (s.book, s.cash, s.pos, s.fees_paid, s.last, s.tape, s.trades)
    (book, cash, pos, fees, last, tape, trades), _ = jax.lax.scan(turn, c0, order)
    jump = jnp.where(
        jax.random.uniform(k_jump) < cfg.jump_prob, jax.random.normal(k_jumpsz) * cfg.jump_sd, 0.0
    )
    value = s.value + jax.random.normal(k_val) * cfg.value_step_sd + jump
    t = s.t + 1
    s2 = s._replace(
        book=book,
        cash=cash,
        pos=pos,
        fees_paid=fees,
        value=value,
        last=last,
        tape=tape,
        signal=_signal(cfg, k_sig, value, s.quality),
        trades=trades,
        t=t,
        key=key,
    )
    after = nav(s2)
    pl = pos[:L].astype(jnp.float32)
    shortfall = jnp.abs(s.target - pos[:L]).astype(jnp.float32)
    at_deadline = s.has_target & (t == s.deadline)
    reward = (
        (after[:L] - before) * cfg.reward_scale
        - s.risk * pl * pl
        - jnp.where(at_deadline, cfg.target_penalty * shortfall, 0.0)
    )
    reward = jnp.where(s.active[:L], reward, 0.0)
    done = t >= cfg.episode_len
    return s2, reward, done, after


@functools.partial(jax.jit, static_argnums=0)
def step_autoreset(cfg: MarketConfig, s: State, actions):
    s2, reward, done, pnl = step(cfg, s, actions)
    fresh = reset(cfg, s2.key)
    s3 = jax.tree.map(lambda a, b: jnp.where(done, a, b), fresh, s2)
    return s3, reward, done, pnl
