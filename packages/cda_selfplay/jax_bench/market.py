"""A small JAX market for the speed benchmark, sized like gym-CDA's default run.

Benchmark code, not the core market of the Stage 0 specification. It does the
same kinds of work per step as gym-CDA's env, so its speed can be compared:

* `N_AGENTS` agents, each sending orders through the JAX book (`book.py`) in a
  random order every step: it cancels its quotes, posts a bid and an ask, and
  sends a market order toward its target position;
* accounts (cash and position) updated from every fill, with taker and maker fees;
* a hidden value (a random walk with jumps) that each agent sees through a noisy
  signal, and a reward that is the change in each agent's NAV marked at that value;
* an observation of `OBS_DIM` floats, gym-CDA's default size: a history of
  `N_HIST` book snapshots plus a private block.

Everything is fixed-size, so `step` can be `jit`-ed and `vmap`-ed over many markets.
"""

from __future__ import annotations

from typing import NamedTuple

import jax
import jax.numpy as jnp

from cda_selfplay import book as jb

N_AGENTS = 8
EPISODE_LEN = 4096
CAPACITY = 64  # resting slots per side
LEVELS = 20  # depth levels per side in a snapshot
N_HIST = 4
SNAP_DIM = 2 * LEVELS + 8  # 48, as gym-CDA's grid snapshot
PRIV_DIM = 41  # as gym-CDA's private block
OBS_DIM = N_HIST * SNAP_DIM + PRIV_DIM  # 233, gym-CDA's default observation size

TARGETS = jnp.arange(-50, 51, 10, dtype=jnp.int32)  # 11 target positions
OFFSETS = jnp.array([0, 1, 2, 3, 5], dtype=jnp.int32)  # 0 = no quote on that side
QUOTE_SIZE = 5
MAX_MARKET = 20
ACTION_DIMS = (TARGETS.shape[0], OFFSETS.shape[0], OFFSETS.shape[0])

TAKER_FEE = 0.0008
MAKER_FEE = 0.0004
START_PRICE = 1000
START_CASH = 1_000_000.0


class State(NamedTuple):
    book: jb.Book
    cash: jax.Array  # f32 [N]
    pos: jax.Array  # i32 [N]
    value: jax.Array  # f32, hidden value in ticks
    last: jax.Array  # i32, last trade price
    signal_sd: jax.Array  # f32 [N], each agent's signal noise
    hist: jax.Array  # f32 [N_HIST, SNAP_DIM]
    t: jax.Array  # i32
    key: jax.Array


def _nav(cash, pos, value):
    return cash + pos.astype(jnp.float32) * value


def reset(key) -> State:
    k1, k2 = jax.random.split(key)
    return State(
        book=jb.empty(CAPACITY),
        cash=jnp.full((N_AGENTS,), START_CASH, jnp.float32),
        pos=jnp.zeros((N_AGENTS,), jnp.int32),
        value=jnp.float32(START_PRICE),
        last=jnp.int32(START_PRICE),
        signal_sd=jax.random.uniform(k1, (N_AGENTS,), minval=0.5, maxval=8.0),
        hist=jnp.zeros((N_HIST, SNAP_DIM), jnp.float32),
        t=jnp.int32(0),
        key=k2,
    )


def _ref(book, last):
    bid, ask = jb.best(book)
    both = (bid > 0) & (ask < 2**29)
    return jnp.where(both, (bid + ask) // 2, last)


def _snapshot(s: State):
    ref = _ref(s.book, s.last)
    bid_d, ask_d = jb.depth(s.book, LEVELS, ref)
    bid, ask = jb.best(s.book)
    extra = jnp.array(
        [
            jnp.where(bid > 0, ref - bid, 0),
            jnp.where(ask < 2**29, ask - ref, 0),
            s.last - ref,
            ref - START_PRICE,
            jnp.sum(s.book.qty[jb.BID]),
            jnp.sum(s.book.qty[jb.ASK]),
            s.t,
            0,
        ],
        jnp.float32,
    )
    return jnp.concatenate([bid_d.astype(jnp.float32), ask_d.astype(jnp.float32), extra]) / 10.0


def observe(s: State, key):
    """[N, OBS_DIM] observations; each agent's private block carries its own signal."""
    noise = jax.random.normal(key, (N_AGENTS,)) * s.signal_sd
    ref = _ref(s.book, s.last).astype(jnp.float32)
    priv = jnp.zeros((N_AGENTS, PRIV_DIM), jnp.float32)
    priv = priv.at[:, 0].set(s.pos / 50.0)
    priv = priv.at[:, 1].set((s.cash - START_CASH) / 1e5)
    priv = priv.at[:, 2].set((s.value + noise - ref) / 10.0)
    priv = priv.at[:, 3].set(s.t / EPISODE_LEN)
    priv = priv.at[:, 4].set(s.signal_sd / 8.0)
    shared = s.hist.reshape(-1)
    return jnp.concatenate([jnp.broadcast_to(shared, (N_AGENTS, shared.shape[0])), priv], axis=1)


def _settle(cash, pos, fills, aggressor, side, fee_rate_taker, fee_rate_maker):
    """Apply one order's fills to every account."""
    q = fills.qty
    notional = (q * fills.price).astype(jnp.float32)
    sgn = jnp.where(side == jb.BID, 1, -1)
    # Resting owners take the opposite side of each fill.
    pos = pos.at[fills.owner].add(-sgn * q)
    cash = cash.at[fills.owner].add(sgn * notional - notional * fee_rate_maker)
    total_q = q.sum()
    total_n = notional.sum()
    pos = pos.at[aggressor].add(sgn * total_q)
    cash = cash.at[aggressor].add(-sgn * total_n - total_n * fee_rate_taker)
    return cash, pos


def step(s: State, actions):
    """One market step. `actions` is int32 [N, 3]: target bin, bid offset bin, ask offset bin."""
    key, k_perm, k_val, k_jump = jax.random.split(s.key, 4)
    nav_before = _nav(s.cash, s.pos, s.value)
    order = jax.random.permutation(k_perm, N_AGENTS)
    ref = _ref(s.book, s.last)

    def agent_turn(carry, i):
        book, cash, pos, last = carry
        a = actions[i]
        book = jb.cancel_owner(book, i)
        off_b = OFFSETS[a[1]]
        off_a = OFFSETS[a[2]]

        def post(c, side, off):
            book, cash, pos, last = c
            px = jnp.where(side == jb.BID, ref - off, ref + off)
            nb, fills, _, _ = jb.submit(book, side, jb.LIMIT, px, QUOTE_SIZE, i)
            cash, pos = _settle(cash, pos, fills, i, side, TAKER_FEE, MAKER_FEE)
            traded = fills.qty.sum() > 0
            last = jnp.where(traded, jnp.max(jnp.where(fills.qty > 0, fills.price, 0)), last)
            keep = off > 0
            return (
                jax.tree.map(lambda x, y: jnp.where(keep, x, y), nb, book),
                jnp.where(keep, cash, c[1]),
                jnp.where(keep, pos, c[2]),
                jnp.where(keep, last, c[3]),
            )

        c = post((book, cash, pos, last), jb.BID, off_b)
        c = post(c, jb.ASK, off_a)
        book, cash, pos, last = c
        delta = jnp.clip(TARGETS[a[0]] - pos[i], -MAX_MARKET, MAX_MARKET)
        side = jnp.where(delta > 0, jb.BID, jb.ASK)
        nb, fills, _, _ = jb.submit(book, side, jb.MARKET, 0, jnp.abs(delta), i)
        ncash, npos = _settle(cash, pos, fills, i, side, TAKER_FEE, MAKER_FEE)
        go = delta != 0
        traded = fills.qty.sum() > 0
        nlast = jnp.where(traded, jnp.max(jnp.where(fills.qty > 0, fills.price, 0)), last)
        book = jax.tree.map(lambda x, y: jnp.where(go, x, y), nb, book)
        cash = jnp.where(go, ncash, cash)
        pos = jnp.where(go, npos, pos)
        last = jnp.where(go, nlast, last)
        return (book, cash, pos, last), None

    (book, cash, pos, last), _ = jax.lax.scan(agent_turn, (s.book, s.cash, s.pos, s.last), order)
    jump = jnp.where(jax.random.uniform(k_jump) < 0.002, jax.random.normal(k_jump) * 20.0, 0.0)
    value = s.value + jax.random.normal(k_val) * 0.5 + jump
    t = s.t + 1
    s2 = s._replace(book=book, cash=cash, pos=pos, last=last, value=value, t=t, key=key)
    s2 = s2._replace(hist=jnp.roll(s.hist, -1, axis=0).at[-1].set(_snapshot(s2)))
    reward = (_nav(cash, pos, value) - nav_before) / 1000.0
    done = t >= EPISODE_LEN
    return s2, reward, done


def step_autoreset(s: State, actions):
    s2, reward, done = step(s, actions)
    fresh = reset(s2.key)
    s3 = jax.tree.map(lambda a, b: jnp.where(done, a, b), fresh, s2)
    return s3, reward, done
