"""Generate the episode-record fixture (Phase 7g-ii) from `cda_selfplay`: the research market's record of finished episodes and what its instruments say of them.

    PYTHONPATH=packages/cda_selfplay python gym_continuousDoubleAuction_jax/test/golden/generate_record.py [out.json]

The episodes are those of `generate_research.SEATS_SETTINGS` (three learning seats, random seats, seats sitting out, ranges), replayed with the same
seeded actions; each case stores the replay inputs (as `generate_research` does) and the final state's record, accounts and instrument outputs.
Run in a process that has not imported `gym_continuousDoubleAuction_jax`.
"""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import generate_research as gr  # noqa: E402
import jax  # noqa: E402
import jax.numpy as jnp  # noqa: E402
import numpy as np  # noqa: E402

from cda_selfplay import config as cfgmod  # noqa: E402
from cda_selfplay import instruments as ins  # noqa: E402
from cda_selfplay import known_truth as kt  # noqa: E402
from cda_selfplay import market as mk  # noqa: E402
from cda_selfplay import stage2 as s2  # noqa: E402

hexf = gr.hexf


def num(x):
    x = float(x)
    return "nan" if np.isnan(x) else ("inf" if np.isinf(x) else x)


def plain(x):
    """A result as JSON: nan as the string "nan"."""
    if isinstance(x, dict):
        return {k: plain(v) for k, v in x.items()}
    if isinstance(x, (bool, int, str)) or x is None:
        return x
    return num(x)


def run_record(setting, seed, steps=40):
    ranges, config = setting
    cfg = cfgmod.load(learning_seats=3, learning_seats_min=config.get("learning_seats_min", 3), random_seats=config["random_seats"],
                      random_seats_min=config["random_seats_min"], episode_len=steps, episode_ranges=ranges,
                      **{k: v for k, v in config.items() if k not in ("random_seats", "random_seats_min", "learning_seats_min")})  # fmt: skip
    key0 = jax.random.PRNGKey(seed)
    state = mk.reset(cfg, key0)
    rng = np.random.default_rng(seed)
    S = cfg.n_seats
    out = {
        "config": config,
        "ranges": ranges,
        "seed": seed,
        "reset_key": np.asarray(key0).tolist(),
        "n": cfg.learning_seats,
        "seats": S,
        "steps": [],
    }
    for _ in range(steps):
        acts = np.stack([rng.integers(0, cfg.target_bins, 3), rng.integers(0, len(cfg.quote_offsets), 3),
                         rng.integers(0, len(cfg.quote_offsets), 3)], axis=1)  # fmt: skip
        key_in = np.asarray(state.key).tolist()
        order = jax.random.permutation(jax.random.split(state.key, 8)[1], S)
        state, *_ = mk.step(cfg, state, jnp.asarray(acts, jnp.int32))
        out["steps"].append(
            {"key": key_in, "actions": acts.tolist(), "order": [int(x) for x in np.asarray(order)]}
        )
    rec = state.rec
    out["rec"] = {f: hexf(getattr(rec, f)) for f in rec._fields}
    out["rec_shapes"] = {f: list(np.asarray(getattr(rec, f)).shape) for f in rec._fields}
    out["final"] = {
        "t": int(state.t), "trades": int(state.trades), "pos": [int(x) for x in np.asarray(state.pos)], "cash": hexf(state.cash),
        "fees": hexf(state.fees_paid), "value": float(state.value).hex(), "cap": [int(c) for c in np.asarray(state.ep.cap)],
        "active": [bool(x) for x in np.asarray(state.active)], "has_target": [bool(x) for x in np.asarray(state.has_target)],
        "target": [int(x) for x in np.asarray(state.target)],
    }  # fmt: skip
    att = ins.attribution(state)
    cen = ins.census(state, cfg)
    rate, ok = ins.trade_floor(state, cfg)
    out["instruments"] = {
        "residual": float(ins.accounting_residual(state)),
        "attribution": {f: hexf(getattr(att, f)) for f in att._fields},
        "census": {f: [num(v) for v in np.asarray(getattr(cen, f), float).reshape(-1)] for f in cen._fields},
        "facts": {k: num(v) for k, v in ins.market_facts(state).items()},
        "trade_floor": [num(rate), bool(ok)],
        "rule_alarm": [bool(ins.rule_pnl_alarm(att, i)) for i in range(S)],
    }  # fmt: skip
    # Stage 2's measures of the episode: the strict census cells, the target metrics, the share of markets (here one) with each cell, and the inputs they use
    cells = s2.strict_cells(state, cfg, cen)
    one = jax.tree.map(lambda x: np.asarray(x)[None], state)
    pres = s2.presence(one, cfg, cells[None])
    comp, cost = s2._target_metrics(state, cfg)
    fee = (
        cfg.start_price
        * np.asarray(state.ep.maker_fee_bps)[..., None]
        * np.asarray(state.ep.fee_mult)
        / 1e4
    )
    out["stage2"] = {
        "cells": [int(c) for c in np.asarray(cells)], "completion": num(comp), "cost": num(cost), "presence": {k: num(v) for k, v in pres.items()},
        "quality": [int(q) for q in np.asarray(state.quality)], "maker_fee": hexf(fee),
    }  # fmt: skip
    # `final_eval` on this one episode (as a batch of one): the evaluation is replaced by the recorded final state
    real_evaluate = s2.ppo.evaluate
    s2.ppo.evaluate = lambda *a, **k: one
    try:
        out["stage2"]["final"] = plain(s2.final_eval(cfg, None, None, jax.random.PRNGKey(0), 1))
    finally:
        s2.ppo.evaluate = real_evaluate
    return out


TOLD_SETTINGS = [  # (ranges, config): K1's told-value market with random seats; the third has a range on fees and capital
    ({}, {"random_seats": 2, "random_seats_min": 2}),
    ({}, {"random_seats": 2, "random_seats_min": 1, "learning_seats_min": 1}),
    ({"taker_fee_bps": [10.0, 90.0], "capital_mult": [0.5, 1.5], "position_cap": [20, 50]}, {"random_seats": 3, "random_seats_min": 2}),
]  # fmt: skip


def run_told(setting, seed, steps=40):
    """K1's scripted told seat (seat 0) with the other learning seats acting at random: the actions the research market's script chose and, after each step,
    every seat's position, so the exchange can be asked for the same actions from the same states."""
    ranges, config = setting
    cfg = cfgmod.load(learning_seats=3, learning_seats_min=config.get("learning_seats_min", 3), random_seats=config["random_seats"],
                      random_seats_min=config["random_seats_min"], episode_len=steps, episode_ranges=ranges)  # fmt: skip
    key0 = jax.random.PRNGKey(seed)
    state = kt.reset_told(cfg, key0)
    keys = jax.random.split(jax.random.PRNGKey(seed + 1), steps)
    out = {"config": config, "ranges": ranges, "seed": seed, "reset_key": np.asarray(key0).tolist(), "start_price": cfg.start_price,
           "n": cfg.learning_seats, "seats": cfg.n_seats, "active": [bool(x) for x in np.asarray(state.active)], "steps": []}  # fmt: skip
    for k in keys:
        acts = kt.told_actions(cfg, state, k)
        key_in = np.asarray(state.key).tolist()
        order = jax.random.permutation(jax.random.split(state.key, 8)[1], cfg.n_seats)
        state, *_ = mk.step(cfg, state, acts)
        out["steps"].append({"key": key_in, "actions": np.asarray(acts).tolist(), "order": [int(x) for x in np.asarray(order)], "pos": [int(x) for x in np.asarray(state.pos)]})  # fmt: skip
    out["nav"] = hexf(mk.nav(state))
    out["value"] = float(state.value).hex()
    return out


def build():
    return {
        "episodes": [run_record(s, 800 + i) for i, s in enumerate(gr.SEATS_SETTINGS)],
        "told": [run_told(s, 900 + i) for i, s in enumerate(TOLD_SETTINGS)],
    }


if __name__ == "__main__":
    text = json.dumps(build(), indent=1)
    if len(sys.argv) > 1:
        Path(sys.argv[1]).write_text(text + "\n")
    else:
        print(text)
