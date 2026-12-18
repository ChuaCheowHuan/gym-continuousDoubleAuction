"""The core market in JAX (Stage 1b, decision 25).

What the design's section 3 calls the core, as one fixed-size, `jit`-able step:

* **Seats.** Up to `learning_seats` PPO seats, then up to `random_seats` random agents.
  At each reset the number of each kind taking part is drawn from its configured
  range, which seats sit out is drawn too, and a seat that sits out sends no orders
  and gets no reward that episode. With each range's minimum equal to its maximum
  (the default) every seat takes part.
* **Information.** A scripted hidden value (a random walk with jumps, in ticks, with
  optional calm and volatile regimes). Each learning seat draws a signal quality per
  episode (none, low, high) and sees the value plus fresh noise of that quality.
* **Need.** Per-seat traits held in the seat's own reward: a quadratic inventory
  penalty, and for some seats a target position by a deadline.
* **Capital.** Each seat's starting capital, as a multiple of `start_cash`, sets its
  budget: its position cap is `round(position_cap x multiple)`, at least 1, and its
  target positions scale with it.
* **Fees.** Retail-like, maker and taker, in basis points of notional, optionally
  scaled per seat (fee tiers).
* **Action.** Per learning seat, three categorical choices: a target position, a
  bid offset and an ask offset (0 = no quote). Each turn a seat cancels its quotes,
  sends a market order toward its target (at most `max_market_order`), then quotes.
  No order may take a seat past its position cap. Prices sit on a `tick_size` grid.
* **Matching.** FIFO, or pro-rata in an episode drawn to use it.
* **Random seats.** Each step, with a probability drawn per episode, a random seat
  replaces its order with a random limit or market order.
* **Settlement.** At the end the hidden value settles every position. A seat's
  episode P&L is its cash plus its position at the value; cash moves only between
  seats and to fees, so P&L plus fees sums to zero (judge.md section 1).

Every setting with an entry in `episode_ranges` can vary per episode: it is drawn
at reset into `State.ep` and read from there. With no range set (the default) each
takes its base value, so the market is the same in every episode.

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


class EpisodeParams(NamedTuple):
    """The settings of one episode, drawn at reset (base values unless a range is set)."""

    value_step_sd: jax.Array
    jump_prob: jax.Array
    jump_sd: jax.Array
    regime_switch_prob: jax.Array
    regime_high_mult: jax.Array
    signal_probs: jax.Array  # f32 [3]
    signal_sd_low: jax.Array
    signal_sd_high: jax.Array
    maker_fee_bps: jax.Array
    taker_fee_bps: jax.Array
    tick_size: jax.Array  # i32
    quote_size: jax.Array  # i32
    max_market_order: jax.Array  # i32
    episode_len: jax.Array  # i32
    random_order_prob_max: jax.Array
    random_max_size: jax.Array  # i32
    random_max_offset: jax.Array  # i32
    risk_max: jax.Array
    target_prob: jax.Array
    target_max: jax.Array  # i32
    target_penalty: jax.Array
    deadline_min_frac: jax.Array
    pro_rata: jax.Array  # i32, 1 = pro-rata matching this episode
    capital: jax.Array  # f32 [S], starting capital as a multiple of start_cash
    cap: jax.Array  # i32 [S], position cap from capital
    fee_mult: jax.Array  # f32 [S], fee tier


class State(NamedTuple):
    book: jb.Book
    cash: jax.Array  # f32 [S], relative to start
    pos: jax.Array  # i32 [S]
    fees_paid: jax.Array  # f32 [S]
    value: jax.Array  # f32
    regime: jax.Array  # bool, volatile state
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
    ep: EpisodeParams
    t: jax.Array  # i32
    key: jax.Array


def obs_dim(cfg: MarketConfig) -> int:
    return 2 * cfg.depth_levels + 4 + 3 * cfg.tape_len + 17


def action_dims(cfg: MarketConfig):
    return (cfg.target_bins, len(cfg.quote_offsets), len(cfg.quote_offsets))


def _draw(cfg: MarketConfig, key, name, base, is_int=False):
    rng = cfg.range_of(name)
    if rng is None:
        return jnp.asarray(base, jnp.int32 if is_int else jnp.float32)
    lo, hi = rng
    if is_int:
        return jax.random.randint(key, (), int(lo), int(hi) + 1).astype(jnp.int32)
    return jax.random.uniform(key, (), minval=lo, maxval=hi)


def draw_episode(cfg: MarketConfig, key) -> EpisodeParams:
    """Draw one episode's settings from the configured ranges (base values if none)."""
    S = cfg.n_seats
    names = [
        "value_step_sd", "jump_prob", "jump_sd", "regime_switch_prob", "regime_high_mult",
        "signal_p_none", "signal_p_high", "signal_sd_low", "signal_sd_high",
        "maker_fee_bps", "taker_fee_bps", "fee_tier_spread", "tick_size", "position_cap",
        "quote_size", "max_market_order", "episode_len", "random_order_prob_max",
        "random_max_size", "random_max_offset", "risk_max", "target_prob", "target_max",
        "target_penalty", "deadline_min_frac", "pro_rata_prob", "capital_mult",
    ]  # fmt: skip
    ks = dict(zip(names, jax.random.split(key, len(names) + 3)))
    k_extra = jax.random.split(jax.random.fold_in(key, 7), 3)
    d = functools.partial(_draw, cfg)
    p_none = d(ks["signal_p_none"], "signal_p_none", cfg.signal_probs[0])
    p_high = d(ks["signal_p_high"], "signal_p_high", cfg.signal_probs[2])
    p_low = jnp.maximum(1.0 - p_none - p_high, 0.0)
    probs = jnp.stack([p_none, p_low, p_high])
    probs = probs / jnp.maximum(probs.sum(), 1e-9)
    # Capital and fee tiers are per seat: a range draws each seat's own value.
    rng = cfg.range_of("capital_mult")
    capital = (
        jnp.full((S,), cfg.capital_mult, jnp.float32)
        if rng is None
        else jax.random.uniform(k_extra[0], (S,), minval=rng[0], maxval=rng[1])
    )
    cap_ep = d(ks["position_cap"], "position_cap", cfg.position_cap, True)
    cap = jnp.maximum(jnp.round(cap_ep * capital), 1).astype(jnp.int32)
    spread = d(ks["fee_tier_spread"], "fee_tier_spread", cfg.fee_tier_spread)
    fee_mult = 1.0 + jax.random.uniform(k_extra[1], (S,), minval=-1.0, maxval=1.0) * spread
    pro_p = d(ks["pro_rata_prob"], "pro_rata_prob", cfg.pro_rata_prob)
    return EpisodeParams(
        value_step_sd=d(ks["value_step_sd"], "value_step_sd", cfg.value_step_sd),
        jump_prob=d(ks["jump_prob"], "jump_prob", cfg.jump_prob),
        jump_sd=d(ks["jump_sd"], "jump_sd", cfg.jump_sd),
        regime_switch_prob=d(
            ks["regime_switch_prob"], "regime_switch_prob", cfg.regime_switch_prob
        ),
        regime_high_mult=d(ks["regime_high_mult"], "regime_high_mult", cfg.regime_high_mult),
        signal_probs=probs,
        signal_sd_low=d(ks["signal_sd_low"], "signal_sd_low", cfg.signal_sd_low),
        signal_sd_high=d(ks["signal_sd_high"], "signal_sd_high", cfg.signal_sd_high),
        maker_fee_bps=d(ks["maker_fee_bps"], "maker_fee_bps", cfg.maker_fee_bps),
        taker_fee_bps=d(ks["taker_fee_bps"], "taker_fee_bps", cfg.taker_fee_bps),
        tick_size=d(ks["tick_size"], "tick_size", cfg.tick_size, True),
        quote_size=d(ks["quote_size"], "quote_size", cfg.quote_size, True),
        max_market_order=d(ks["max_market_order"], "max_market_order", cfg.max_market_order, True),
        episode_len=d(ks["episode_len"], "episode_len", cfg.episode_len, True),
        random_order_prob_max=d(
            ks["random_order_prob_max"], "random_order_prob_max", cfg.random_order_prob_max
        ),
        random_max_size=d(ks["random_max_size"], "random_max_size", cfg.random_max_size, True),
        random_max_offset=d(
            ks["random_max_offset"], "random_max_offset", cfg.random_max_offset, True
        ),
        risk_max=d(ks["risk_max"], "risk_max", cfg.risk_max),
        target_prob=d(ks["target_prob"], "target_prob", cfg.target_prob),
        target_max=d(ks["target_max"], "target_max", cfg.target_max, True),
        target_penalty=d(ks["target_penalty"], "target_penalty", cfg.target_penalty),
        deadline_min_frac=d(ks["deadline_min_frac"], "deadline_min_frac", cfg.deadline_min_frac),
        pro_rata=(jax.random.uniform(k_extra[2]) < pro_p).astype(jnp.int32),
        capital=capital,
        cap=cap,
        fee_mult=fee_mult,
    )


def targets(cfg: MarketConfig, cap):
    """The target positions of each bin, scaled to a seat's cap: int32 [..., bins]."""
    frac = jnp.linspace(-1.0, 1.0, cfg.target_bins)
    return jnp.round(frac * jnp.asarray(cap)[..., None]).astype(jnp.int32)


def _signal(ep: EpisodeParams, key, value, quality):
    sd = jnp.where(quality == HIGH, ep.signal_sd_high, ep.signal_sd_low)
    noisy = value + jax.random.normal(key, quality.shape) * sd
    return jnp.where(quality == NONE, 0.0, noisy)


def _draw_active(cfg: MarketConfig, key):
    """Which seats take part this episode: a count drawn per kind, the seats chosen at random."""
    L, R = cfg.learning_seats, cfg.random_seats
    k1, k2, k3, k4 = jax.random.split(key, 4)
    n_l = jax.random.randint(k1, (), cfg.learning_seats_min, L + 1)
    n_r = jax.random.randint(k2, (), cfg.random_seats_min, R + 1)
    rank_l = jnp.argsort(jax.random.uniform(k3, (L,)))
    rank_r = jnp.argsort(jax.random.uniform(k4, (R,)))
    return jnp.concatenate([rank_l < n_l, rank_r < n_r])


@functools.partial(jax.jit, static_argnums=0)
def reset(cfg: MarketConfig, key) -> State:
    L, S = cfg.learning_seats, cfg.n_seats
    ks = jax.random.split(key, 11)
    ep = draw_episode(cfg, ks[9])
    quality = jax.random.choice(ks[0], 3, (L,), p=ep.signal_probs).astype(jnp.int32)
    T = ep.episode_len
    lo = jnp.floor(ep.deadline_min_frac * T).astype(jnp.int32)
    tmax = jnp.minimum(ep.target_max, ep.cap[:L])
    u = jax.random.uniform(ks[3], (L,), minval=-1.0, maxval=1.0)
    value = jnp.float32(cfg.start_price)
    return State(
        book=jb.empty(cfg.book_capacity),
        cash=jnp.zeros((S,), jnp.float32),
        pos=jnp.zeros((S,), jnp.int32),
        fees_paid=jnp.zeros((S,), jnp.float32),
        value=value,
        regime=jnp.bool_(False),
        last=jnp.int32(cfg.start_price),
        quality=quality,
        risk=jax.random.uniform(ks[1], (L,)) * ep.risk_max,
        has_target=jax.random.uniform(ks[2], (L,)) < ep.target_prob,
        target=jnp.round(u * tmax).astype(jnp.int32),
        deadline=lo + jnp.floor(jax.random.uniform(ks[4], (L,)) * (T - lo + 1)).astype(jnp.int32),
        rand_p=jax.random.uniform(ks[5]) * ep.random_order_prob_max,
        tape=jnp.zeros((cfg.tape_len, 3), jnp.float32),
        signal=_signal(ep, ks[6], value, quality),
        trades=jnp.int32(0),
        active=_draw_active(cfg, ks[8]),
        ep=ep,
        t=jnp.int32(0),
        key=ks[7],
    )


def ref_price(book: jb.Book, last, tick=1):
    """The mid (or the last trade with a side empty), snapped to the tick grid."""
    bid, ask = jb.best(book)
    both = (bid > 0) & (ask < 2**29)
    ref = jnp.where(both, (bid + ask) // 2, last)
    return (jnp.round(ref / tick) * tick).astype(jnp.int32)


def observe(cfg: MarketConfig, s: State):
    """[L, obs_dim] observations: the shared book and tape, then each seat's own block."""
    L = cfg.learning_seats
    ep = s.ep
    ref = ref_price(s.book, s.last, ep.tick_size)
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
    T = ep.episode_len.astype(jnp.float32)
    cap = ep.cap[:L].astype(jnp.float32)
    own = jnp.stack(
        [
            s.pos[:L] / cap,
            s.cash[:L] / (cfg.start_price * cfg.position_cap),
            jnp.where(s.quality == NONE, 0.0, (s.signal - reff) / cfg.signal_sd_low),
            (s.quality == NONE).astype(jnp.float32),
            (s.quality == LOW).astype(jnp.float32),
            (s.quality == HIGH).astype(jnp.float32),
            s.risk / jnp.maximum(cfg.risk_max, 1e-12),
            s.has_target.astype(jnp.float32),
            jnp.where(s.has_target, s.target / cap, 0.0),
            jnp.where(s.has_target, jnp.clip(s.deadline - s.t, 0, T) / T, 0.0),
            jnp.full((L,), (T - s.t) / T),
            ep.maker_fee_bps * ep.fee_mult[:L] / 100.0,
            ep.taker_fee_bps * ep.fee_mult[:L] / 100.0,
            ep.capital[:L],
            cap / cfg.position_cap,
            jnp.full((L,), ep.tick_size.astype(jnp.float32)),
            jnp.full((L,), ep.pro_rata.astype(jnp.float32)),
        ],
        axis=1,
    )
    return jnp.concatenate([jnp.broadcast_to(shared, (L, shared.shape[0])), own], axis=1)


def _apply(ep: EpisodeParams, c, side, kind, price, qty, seat):
    """Send one order for `seat` if qty > 0; settle its fills.

    c = (book, cash, pos, fees, last, tape, trades).
    """
    book, cash, pos, fees, last, tape, trades = c
    nb, f, _, _ = jb.submit(book, side, kind, price, jnp.maximum(qty, 1), seat, ep.pro_rata)
    go = qty > 0
    q = jnp.where(go, f.qty, 0)
    notional = (q * f.price).astype(jnp.float32)
    sgn = jnp.where(side == jb.BID, 1, -1)
    maker = notional * ep.maker_fee_bps * ep.fee_mult[f.owner] / 1e4
    taker = notional.sum() * ep.taker_fee_bps * ep.fee_mult[seat] / 1e4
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


def _learner_turn(cfg, ep, c, seat, action, ref):
    book = jb.cancel_owner(c[0], seat)
    c = (book,) + c[1:]
    pos = c[2][seat]
    cap = ep.cap[seat]
    tgt = targets(cfg, cap)[action[0]]
    delta = jnp.clip(tgt - pos, -ep.max_market_order, ep.max_market_order)
    side = jnp.where(delta > 0, jb.BID, jb.ASK)
    c = _apply(ep, c, side, jb.MARKET, 0, jnp.abs(delta), seat)
    pos = c[2][seat]
    offs = jnp.array(cfg.quote_offsets, jnp.int32) * ep.tick_size
    ob, oa = offs[action[1]], offs[action[2]]
    bid_qty = jnp.where(ob > 0, jnp.minimum(ep.quote_size, cap - pos), 0)
    c = _apply(ep, c, jb.BID, jb.LIMIT, ref - ob, jnp.maximum(bid_qty, 0), seat)
    pos = c[2][seat]
    ask_qty = jnp.where(oa > 0, jnp.minimum(ep.quote_size, cap + pos), 0)
    return _apply(ep, c, jb.ASK, jb.LIMIT, ref + oa, jnp.maximum(ask_qty, 0), seat)


def _random_turn(ep, c, seat, key, rand_p, ref):
    k = jax.random.split(key, 5)
    act = jax.random.uniform(k[0]) < rand_p
    # A random seat that acts replaces its resting order, so it never holds more than one.
    cancelled = jb.cancel_owner(c[0], seat)
    c = (jax.tree.map(lambda a, b: jnp.where(act, a, b), cancelled, c[0]),) + c[1:]
    side = jnp.where(jax.random.uniform(k[1]) < 0.5, jb.BID, jb.ASK)
    kind = jnp.where(jax.random.uniform(k[2]) < 0.5, jb.LIMIT, jb.MARKET)
    off = jax.random.randint(k[3], (), 1, ep.random_max_offset + 1) * ep.tick_size
    price = jnp.where(side == jb.BID, ref - off, ref + off)
    size = jax.random.randint(k[4], (), 1, ep.random_max_size + 1)
    pos = c[2][seat]
    cap = ep.cap[seat]
    room = jnp.where(side == jb.BID, cap - pos, cap + pos)
    qty = jnp.where(act, jnp.clip(jnp.minimum(size, room), 0, None), 0)
    return _apply(ep, c, side, kind, price, qty, seat)


def nav(s: State):
    """Each seat's P&L marked at the hidden value (cash is already net of fees)."""
    return s.cash + s.pos.astype(jnp.float32) * s.value


@functools.partial(jax.jit, static_argnums=0)
def step(cfg: MarketConfig, s: State, actions):
    """One step. `actions` int32 [L, 3]. Returns (state, reward [L], done, pnl [S] at the step's end)."""
    L, S = cfg.learning_seats, cfg.n_seats
    ep = s.ep
    key, k_perm, k_val, k_jump, k_jumpsz, k_rand, k_sig, k_reg = jax.random.split(s.key, 8)
    before = nav(s)[:L]
    ref = ref_price(s.book, s.last, ep.tick_size)
    order = jax.random.permutation(k_perm, S)
    rkeys = jax.random.split(k_rand, S)

    def turn(c, seat):
        a = actions[jnp.minimum(seat, L - 1)]
        c_learn = _learner_turn(cfg, ep, c, seat, a, ref)
        c_rand = _random_turn(ep, c, seat, rkeys[seat], s.rand_p, ref)
        is_learner = seat < L
        c_new = jax.tree.map(lambda x, y: jnp.where(is_learner, x, y), c_learn, c_rand)
        # A seat sitting out this episode leaves the market as it found it.
        return jax.tree.map(lambda x, y: jnp.where(s.active[seat], x, y), c_new, c), None

    c0 = (s.book, s.cash, s.pos, s.fees_paid, s.last, s.tape, s.trades)
    (book, cash, pos, fees, last, tape, trades), _ = jax.lax.scan(turn, c0, order)
    regime = jnp.where(jax.random.uniform(k_reg) < ep.regime_switch_prob, ~s.regime, s.regime)
    vol = jnp.where(regime, ep.regime_high_mult, 1.0)
    jump = jnp.where(
        jax.random.uniform(k_jump) < ep.jump_prob,
        jax.random.normal(k_jumpsz) * ep.jump_sd * vol,
        0.0,
    )
    value = s.value + jax.random.normal(k_val) * ep.value_step_sd * vol + jump
    t = s.t + 1
    s2 = s._replace(
        book=book,
        cash=cash,
        pos=pos,
        fees_paid=fees,
        value=value,
        regime=regime,
        last=last,
        tape=tape,
        signal=_signal(ep, k_sig, value, s.quality),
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
        - jnp.where(at_deadline, ep.target_penalty * shortfall, 0.0)
    )
    reward = jnp.where(s.active[:L], reward, 0.0)
    done = t >= ep.episode_len
    return s2, reward, done, after


@functools.partial(jax.jit, static_argnums=0)
def step_autoreset(cfg: MarketConfig, s: State, actions):
    s2, reward, done, pnl = step(cfg, s, actions)
    fresh = reset(cfg, s2.key)
    s3 = jax.tree.map(lambda a, b: jnp.where(done, a, b), fresh, s2)
    return s3, reward, done, pnl
