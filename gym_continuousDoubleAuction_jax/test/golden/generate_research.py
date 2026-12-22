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


def build():
    return {
        "value": [run(s, 100 + i) for i, s in enumerate(SETTINGS)],
        "signals": [run_signals(s, 200 + i) for i, s in enumerate(SIGNAL_SETTINGS)],
    }


if __name__ == "__main__":
    text = json.dumps(build(), indent=1)
    if len(sys.argv) > 1:
        Path(sys.argv[1]).write_text(text + "\n")
    else:
        print(text)
