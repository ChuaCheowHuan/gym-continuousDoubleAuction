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


RANGE_SETTINGS = [
    {"value_step_sd": [1.0, 8.0], "jump_prob": [0.0, 0.3], "jump_sd": [5.0, 30.0], "regime_switch_prob": [0.0, 0.4],
     "regime_high_mult": [1.0, 4.0]},
    {"signal_p_none": [0.1, 0.5], "signal_p_high": [0.0, 0.4], "signal_sd_low": [20.0, 60.0], "signal_sd_high": [3.0, 12.0],
     "risk_max": [0.0, 1e-3], "target_prob": [0.3, 1.0], "target_max": [10, 40], "target_penalty": [0.01, 0.5],
     "deadline_min_frac": [0.1, 0.8]},
    {"position_cap": [10, 50], "capital_mult": [0.4, 2.5], "quote_size": [2, 8], "max_market_order": [5, 30]},
    {"value_step_sd": [2.0, 4.0], "signal_sd_low": [30.0, 50.0], "position_cap": [20, 50], "capital_mult": [0.5, 1.5],
     "risk_max": [0.0, 5e-4], "target_max": [10, 30], "quote_size": [3, 5]},
    {"maker_fee_bps": [10.0, 60.0], "taker_fee_bps": [20.0, 100.0], "fee_tier_spread": [0.1, 0.6]},
    {"pro_rata_prob": [0.4, 0.9], "maker_fee_bps": [5.0, 30.0]},
    {"taker_fee_bps": [30.0, 90.0], "fee_tier_spread": [0.2, 0.5]},
]  # fmt: skip
RANGE_STEPS = 20


def run_ranges(ranges, seed, steps=RANGE_STEPS):
    """Three learning seats with per-episode ranges: the drawn settings, the traits, qualities and signals, and at every step the value,
    signals and the observation channels (signals, need, and the episode's market)."""
    cfg = cfgmod.load(learning_seats=3, learning_seats_min=3, random_seats=0, random_seats_min=0, episode_len=steps,
                      episode_ranges=ranges)  # fmt: skip
    key0 = jax.random.PRNGKey(seed)
    state = mk.reset(cfg, key0)
    own = mk.obs_dim(cfg) - 17
    rng = np.random.default_rng(seed)

    def snap(s):
        obs = mk.observe(cfg, s)
        ref = mk.ref_price(s.book, s.last, s.ep.tick_size)
        return {
            "signal": hexf(s.signal),
            "quality": [int(q) for q in np.asarray(s.quality)],
            "ref": float(np.float32(ref)).hex(),
            "signals_block": hexf(obs[:, own + 2 : own + 6]),
            "need_block": hexf(obs[:, own + 6 : own + 10]),
            "episode_block": hexf(obs[:, own + 10 : own + 17]),
        }

    ep = state.ep
    out = {
        "ranges": ranges, "seed": seed, "reset_key": np.asarray(key0).tolist(), "n": cfg.learning_seats,
        "horizon": steps, "start_price": cfg.start_price,
        "drawn": {k: float(getattr(ep, k)).hex() for k in ("value_step_sd", "jump_prob", "jump_sd", "regime_switch_prob",
                  "regime_high_mult", "signal_sd_low", "signal_sd_high", "risk_max", "target_prob", "target_penalty",
                  "deadline_min_frac", "episode_len", "quote_size", "max_market_order", "target_max")},
        "signal_probs": hexf(ep.signal_probs),
        "capital": hexf(ep.capital[:3]), "cap": [int(c) for c in np.asarray(ep.cap[:3])],
        "fee_mult": hexf(ep.fee_mult[:3]), "pro_rata": int(ep.pro_rata),
        "fees": hexf(jnp.stack([ep.maker_fee_bps, ep.taker_fee_bps])),
        "traits": {"risk": hexf(state.risk), "has_target": [bool(x) for x in np.asarray(state.has_target)],
                   "target": [int(x) for x in np.asarray(state.target)], "deadline": [int(x) for x in np.asarray(state.deadline)]},
        "initial": snap(state), "steps": [],
    }  # fmt: skip
    for _ in range(steps):
        actions = jnp.asarray(
            np.stack([rng.integers(0, cfg.target_bins, 3), rng.integers(0, len(cfg.quote_offsets), 3),
                      rng.integers(0, len(cfg.quote_offsets), 3)], axis=1), jnp.int32)  # fmt: skip
        key_in = np.asarray(state.key).tolist()
        state, *_ = mk.step(cfg, state, actions)
        out["steps"].append(
            {"key": key_in, "t": int(state.t), "value": float(state.value).hex(), **snap(state)}
        )
    return out


ACTION_RANGE_SETTINGS = [  # (ranges, the market's own settings)
    ({"maker_fee_bps": [10.0, 60.0], "taker_fee_bps": [20.0, 100.0], "fee_tier_spread": [0.2, 0.6]}, {}),
    ({"pro_rata_prob": [0.99, 1.0]}, {"quote_offsets": [0, 1, 2], "quote_size": 10, "position_cap": 60, "max_market_order": 30}),
    ({"pro_rata_prob": [0.5, 0.9], "capital_mult": [0.5, 1.5], "position_cap": [20, 50], "maker_fee_bps": [0.0, 50.0],
      "taker_fee_bps": [10.0, 80.0]}, {}),
]  # fmt: skip


def run_action_ranges(setting, seed, steps=60):
    """`run_action` with per-episode ranges: the reset key, the episode's fee draw and matching, and, after each step, the market's state."""
    ranges, config = setting
    cfg = cfgmod.load(learning_seats=3, learning_seats_min=3, random_seats=0, random_seats_min=0, episode_len=steps,
                      episode_ranges=ranges, **config)  # fmt: skip
    key0 = jax.random.PRNGKey(seed)
    state = mk.reset(cfg, key0)
    ep = state.ep
    rng = np.random.default_rng(seed)
    out = {"config": config, "settings": ranges, "seed": seed, "start_price": cfg.start_price, "n": cfg.learning_seats, "ranges": ranges, "reset_key": np.asarray(key0).tolist(), "pro_rata": int(ep.pro_rata),
           "fee_mult": hexf(ep.fee_mult[:3]), "fees_bps": hexf(jnp.stack([ep.maker_fee_bps, ep.taker_fee_bps])),
           "cap": [int(c) for c in np.asarray(ep.cap[:3])], "steps": []}  # fmt: skip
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


SEATS_SETTINGS = [  # (ranges, the market's own settings): three learning seats, random seats, seats sitting out
    ({}, {"random_seats": 2, "random_seats_min": 2}),
    ({}, {"random_seats": 3, "random_seats_min": 1, "learning_seats_min": 2, "random_order_prob_max": 0.6}),
    ({"random_order_prob_max": [0.3, 1.0], "random_max_size": [3, 12], "random_max_offset": [2, 6], "capital_mult": [0.5, 1.5]},
     {"random_seats": 2, "random_seats_min": 1, "learning_seats_min": 2}),
    ({}, {"random_seats": 4, "random_seats_min": 1, "learning_seats_min": 1}),
    ({"random_max_size": [20, 40], "capital_mult": [0.2, 2.0]}, {"random_seats": 4, "random_seats_min": 2, "random_order_prob_max": 1.0}),
    ({"position_cap": [10, 40], "maker_fee_bps": [0.0, 60.0], "fee_tier_spread": [0.1, 0.4]}, {"random_seats": 2, "random_seats_min": 2}),
]  # fmt: skip


def run_seats(setting, seed, steps=40):
    """Three learning seats and random seats: the draw of who takes part and the random seats' rate, the caps and tiers, and after each step the positions, cash
    and fees of every seat, the last price and the book. Also the step key the research market used (the random seats' draws come from it)."""
    ranges, config = setting
    cfg = cfgmod.load(learning_seats=3, learning_seats_min=config.get("learning_seats_min", 3), random_seats=config["random_seats"],
                      random_seats_min=config["random_seats_min"], episode_len=steps, episode_ranges=ranges,
                      **{k: v for k, v in config.items() if k not in ("random_seats", "random_seats_min", "learning_seats_min")})  # fmt: skip
    key0 = jax.random.PRNGKey(seed)
    state = mk.reset(cfg, key0)
    ep = state.ep
    rng = np.random.default_rng(seed)
    S = cfg.n_seats
    out = {
        "config": config, "ranges": ranges, "seed": seed, "reset_key": np.asarray(key0).tolist(), "start_price": cfg.start_price,
        "n": cfg.learning_seats, "seats": S, "active": [bool(x) for x in np.asarray(state.active)], "rate": float(state.rand_p).hex(),
        "cap": [int(c) for c in np.asarray(ep.cap)], "capital": hexf(ep.capital), "fee_mult": hexf(ep.fee_mult),
        "random_max_size": int(ep.random_max_size), "random_max_offset": int(ep.random_max_offset), "steps": [],
    }  # fmt: skip
    for _ in range(steps):
        acts = np.stack([rng.integers(0, cfg.target_bins, 3), rng.integers(0, len(cfg.quote_offsets), 3),
                         rng.integers(0, len(cfg.quote_offsets), 3)], axis=1)  # fmt: skip
        key_in = np.asarray(state.key).tolist()
        order = jax.random.permutation(jax.random.split(state.key, 8)[1], S)
        state, *_ = mk.step(cfg, state, jnp.asarray(acts, jnp.int32))
        out["steps"].append(
            {
                "key": key_in, "actions": acts.tolist(), "order": [int(x) for x in np.asarray(order)],
                "pos": [int(x) for x in np.asarray(state.pos)], "cash": hexf(state.cash), "fees": hexf(state.fees_paid),
                "last": int(state.last), "bid": side_rows(state.book, 0), "ask": side_rows(state.book, 1),
            }
        )  # fmt: skip
    return out


def build():
    return {
        "value": [run(s, 100 + i) for i, s in enumerate(SETTINGS)],
        "signals": [run_signals(s, 200 + i) for i, s in enumerate(SIGNAL_SETTINGS)],
        "need": [run_need(s, 300 + i) for i, s in enumerate(NEED_SETTINGS)],
        "action": [run_action(s, 400 + i) for i, s in enumerate(ACTION_SETTINGS)],
        "ranges": [run_ranges(r, 500 + i) for i, r in enumerate(RANGE_SETTINGS)],
        "action_ranges": [
            run_action_ranges(r, 600 + i) for i, r in enumerate(ACTION_RANGE_SETTINGS)
        ],
        "seats": [run_seats(s, 700 + i) for i, s in enumerate(SEATS_SETTINGS)],
    }


if __name__ == "__main__":
    text = json.dumps(build(), indent=1)
    if len(sys.argv) > 1:
        Path(sys.argv[1]).write_text(text + "\n")
    else:
        print(text)
