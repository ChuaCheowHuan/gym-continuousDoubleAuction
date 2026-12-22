"""Generate the research-layer fixtures from `cda_selfplay`, the oracle of Phase 7.

    PYTHONPATH=packages/cda_selfplay python gym_continuousDoubleAuction_jax/test/golden/generate_research.py [out.json]

Run in a process that has NOT imported `gym_continuousDoubleAuction_jax` (which turns 64-bit mode on:
the research market's draws are 32-bit). Prints the fixture, or writes it to a file. Regenerated only on
purpose, with the reason in the commit message.
"""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "packages" / "cda_selfplay"))

import jax  # noqa: E402
import jax.numpy as jnp  # noqa: E402
import numpy as np  # noqa: E402

from cda_selfplay import config as cfgmod  # noqa: E402
from cda_selfplay import market as mk  # noqa: E402

SETTINGS = [
    {},
    {"value_step_sd": 2.0, "jump_prob": 0.2, "jump_sd": 15.0},
    {"regime_switch_prob": 0.3, "regime_high_mult": 4.0, "jump_prob": 0.1},
    {"value_step_sd": 0.0, "jump_prob": 0.0},
]


def hexf(x):
    return [float(v).hex() for v in np.asarray(x, np.float32).reshape(-1)]


def run(settings, seed, steps=40):
    cfg = cfgmod.load(learning_seats=2, learning_seats_min=2, random_seats=1, random_seats_min=1,
                      episode_len=steps, **settings)  # fmt: skip
    state = mk.reset(cfg, jax.random.PRNGKey(seed))
    actions = jnp.zeros((cfg.learning_seats, 3), jnp.int32)
    rows = []
    for _ in range(steps):
        key_in = np.asarray(state.key).tolist()
        value_in, regime_in = float(state.value), bool(state.regime)
        state, *_ = mk.step(cfg, state, actions)
        rows.append(
            {
                "key": key_in,
                "value_in": float(value_in).hex(),
                "regime_in": regime_in,
                "value": float(state.value).hex(),
                "regime": bool(state.regime),
            }
        )
    return {
        "settings": settings,
        "seed": seed,
        "start_price": cfg.start_price,
        "steps": rows,
    }


SIGNAL_SETTINGS = [
    {},
    {"signal_probs": [0.1, 0.3, 0.6], "signal_sd_low": 20.0, "signal_sd_high": 5.0},
    {"signal_probs": [1.0, 0.0, 0.0]},
    {"signal_probs": [0.0, 0.0, 1.0], "regime_switch_prob": 0.2, "regime_high_mult": 3.0},
]


def snap(cfg, state, own):
    """The signals, qualities, reference price and observation channels of every learning seat."""
    obs = mk.observe(cfg, state)
    ref = mk.ref_price(state.book, state.last, state.ep.tick_size)
    return {
        "signal": hexf(state.signal),
        "quality": [int(q) for q in np.asarray(state.quality)],
        "ref": float(np.float32(ref)).hex(),
        "block": hexf(obs[:, own : own + 4]),
    }


def run_signals(settings, seed, steps=30):
    cfg = cfgmod.load(learning_seats=3, learning_seats_min=3, random_seats=1, random_seats_min=1,
                      episode_len=steps, **settings)  # fmt: skip
    key0 = jax.random.PRNGKey(seed)
    state = mk.reset(cfg, key0)
    own = mk.obs_dim(cfg) - 17 + 2  # the signal channel in a seat's own block
    rng = np.random.default_rng(seed)
    out = {
        "settings": settings,
        "seed": seed,
        "reset_key": np.asarray(key0).tolist(),
        "n": cfg.learning_seats,
        "start_price": cfg.start_price,
        "signal_sd_low": cfg.signal_sd_low,
        "initial": snap(cfg, state, own),
        "steps": [],
    }
    for _ in range(steps):
        actions = jnp.asarray(
            np.stack([rng.integers(0, cfg.target_bins, 3), rng.integers(0, len(cfg.quote_offsets), 3),
                      rng.integers(0, len(cfg.quote_offsets), 3)], axis=1), jnp.int32)  # fmt: skip
        key_in = np.asarray(state.key).tolist()
        state, *_ = mk.step(cfg, state, actions)
        out["steps"].append(
            {"key": key_in, "value": float(state.value).hex(), **snap(cfg, state, own)}
        )
    return out


NEED_SETTINGS = [
    {},
    {"risk_max": 1e-3, "target_prob": 1.0, "target_max": 30, "target_penalty": 0.5, "deadline_min_frac": 0.1,
     "position_cap": 40, "target_bins": 9},
    {"target_prob": 0.0, "risk_max": 0.0},
    {"target_prob": 1.0, "target_max": 10, "position_cap": 50, "deadline_min_frac": 0.9, "risk_max": 5e-4},
]  # fmt: skip


#: With this reward scale the profit term is ~1e-28, far below the penalties, so a step's reward is the penalties alone:
#: the profit is computed inside a jitted step (where XLA may fuse `cash + position x value`) and cannot be recomputed
#: outside it to the last place, but the penalties can.
TINY_SCALE = 1e-30


def run_need(settings, seed, steps=30):
    cfg = cfgmod.load(learning_seats=3, learning_seats_min=3, random_seats=1, random_seats_min=1,
                      episode_len=steps, reward_scale=TINY_SCALE, **settings)  # fmt: skip
    key0 = jax.random.PRNGKey(seed)
    state = mk.reset(cfg, key0)
    own = mk.obs_dim(cfg) - 17 + 6  # the first need channel in a seat's own block
    L = cfg.learning_seats
    rng = np.random.default_rng(seed)

    def traits(s):
        return {
            "risk": hexf(s.risk),
            "has_target": [bool(x) for x in np.asarray(s.has_target)],
            "target": [int(x) for x in np.asarray(s.target)],
            "deadline": [int(x) for x in np.asarray(s.deadline)],
        }

    out = {
        "settings": settings,
        "seed": seed,
        "reset_key": np.asarray(key0).tolist(),
        "n": L,
        "horizon": steps,
        "initial": {**traits(state), "block": hexf(mk.observe(cfg, state)[:, own : own + 4])},
        "steps": [],
    }
    for _ in range(steps):
        actions = jnp.asarray(
            np.stack([rng.integers(0, cfg.target_bins, L), rng.integers(0, len(cfg.quote_offsets), L),
                      rng.integers(0, len(cfg.quote_offsets), L)], axis=1), jnp.int32)  # fmt: skip
        state, reward, _done, _after = mk.step(cfg, state, actions)
        out["steps"].append(
            {
                "step": int(state.t),
                "pos": [int(x) for x in np.asarray(state.pos[:L])],
                "reward": hexf(reward),
                "block": hexf(mk.observe(cfg, state)[:, own : own + 4]),
            }
        )
    return out


ACTION_SETTINGS = [
    {},
    {"quote_offsets": [0, 1, 2, 4, 7, 9], "quote_size": 8, "max_market_order": 10, "position_cap": 30,
     "target_bins": 7, "target_max": 20},
    {"maker_fee_bps": 0.0, "taker_fee_bps": 0.0},
    {"position_cap": 12, "quote_size": 12, "max_market_order": 24, "target_bins": 5, "target_max": 12},
]  # fmt: skip


def side_rows(book, side):
    """A side's resting orders in priority order (best price first, then oldest): [price, qty, owner]."""
    price, qty = np.asarray(book.price[side]), np.asarray(book.qty[side])
    owner, time = np.asarray(book.owner[side]), np.asarray(book.time[side])
    live = np.flatnonzero(qty > 0)
    sign = -1 if side == 0 else 1  # bids: highest first
    order = sorted(live, key=lambda i: (sign * int(price[i]), int(time[i])))
    return [[int(price[i]), int(qty[i]), int(owner[i])] for i in order]


def run_action(settings, seed, steps=25):
    """Three learning seats under the three-head action, no random seats: the actions, the arrival order the market drew,
    and, after each step, the positions, cash and fees, the last price and both sides of the book."""
    cfg = cfgmod.load(learning_seats=3, learning_seats_min=3, random_seats=0, random_seats_min=0,
                      episode_len=steps, **settings)  # fmt: skip
    state = mk.reset(cfg, jax.random.PRNGKey(seed))
    rng = np.random.default_rng(seed)
    out = {
        "settings": settings,
        "seed": seed,
        "start_price": cfg.start_price,
        "n": cfg.learning_seats,
        "steps": [],
    }
    for _ in range(steps):
        acts = np.stack([rng.integers(0, cfg.target_bins, 3), rng.integers(0, len(cfg.quote_offsets), 3),
                         rng.integers(0, len(cfg.quote_offsets), 3)], axis=1)  # fmt: skip
        order = jax.random.permutation(jax.random.split(state.key, 8)[1], cfg.n_seats)
        state, *_ = mk.step(cfg, state, jnp.asarray(acts, jnp.int32))
        out["steps"].append(
            {
                "actions": acts.tolist(),
                "order": [int(x) for x in np.asarray(order)],
                "pos": [int(x) for x in np.asarray(state.pos)],
                "cash": hexf(state.cash),
                "fees": hexf(state.fees_paid),
                "last": int(state.last),
                "bid": side_rows(state.book, 0),
                "ask": side_rows(state.book, 1),
            }
        )
    return out


def build():
    return {
        "value": [run(s, 100 + i) for i, s in enumerate(SETTINGS)],
        "signals": [run_signals(s, 200 + i) for i, s in enumerate(SIGNAL_SETTINGS)],
        "need": [run_need(s, 300 + i) for i, s in enumerate(NEED_SETTINGS)],
        "action": [run_action(s, 400 + i) for i, s in enumerate(ACTION_SETTINGS)],
    }


if __name__ == "__main__":
    text = json.dumps(build(), indent=1)
    if len(sys.argv) > 1:
        Path(sys.argv[1]).write_text(text + "\n")
    else:
        print(text)
