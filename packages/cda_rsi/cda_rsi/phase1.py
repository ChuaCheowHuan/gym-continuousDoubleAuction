"""Phase 1's gate (plan §7 P1): does the book now say something about a value nobody sees?

gym-CDA's `exogenous` key (gym-CDA docs/31) adds a hidden fundamental, settlement at it, and
background traders that do not learn. The plan's gate for Phase 1 has three parts, each
measured here on seeded episodes:

1. **The book predicts the fundamental.** A linear probe reads the book's own state (the mid,
   touch and depth imbalance) and predicts the fundamental, in ticks from the episode's anchor,
   on held-out seeds. The control is the same market with no informed traders, where the book
   carries no information about the fundamental. It is measured with both seats passive (the
   market an agent enters) and with both trading at random (uninformed flow the informed must
   outweigh). A second, ridge probe asks whether the agent's own 233-float observation predicts
   what the price has not yet absorbed, the mispricing (fundamental minus mid).
2. **A scripted informed trader profits.** An agent seat runs a script that reads the
   fundamental (which only a script can: it is in `info`, not in the observation) and trades on
   its expected settlement value. Its return at settlement is compared, seed for seed, with a
   random seat and a passive one. The background informed trader's P&L is reported too.
3. **NAV conservation still holds**: `sum(NAV) + fees == starting cash` on every step of every
   episode, background traders included.

It also runs replay mode on the bundled Hyperliquid BTC sample (`cda_rsi.market`), to show the
pipeline works end to end with real data.

    python -m cda_rsi.phase1 --seeds 16 --steps 512 --out docs/results/phase1

The frozen evaluator is not used and not changed: scoring candidates in the exogenous market is
a change to the evaluator's panel, which waits for a person's review (CLAUDE.md rule 1).
"""

from __future__ import annotations

import argparse
import json
import os
import tempfile
import time
from decimal import Decimal
from typing import Any, Callable, Dict, List, Optional, Sequence

import numpy as np

from cda_rsi.evaluator import stats

#: The env every measurement plays: small, like the evaluator's protocol (4 seats, 512 steps).
BASE: Dict[str, Any] = {
    "num_of_agents": 2,
    "terminal_valuation": "settlement",
    "initial_price_min": 50,
    "initial_price_max": 100,
}


def _env(steps: int, exogenous: Optional[dict] = None, **extra):
    from gym_continuousDoubleAuction.envs.continuousDoubleAuction_env import (
        continuousDoubleAuctionEnv,
    )
    from gym_continuousDoubleAuction.envs.settings import EnvSettings

    if "exogenous" not in EnvSettings.keys():
        raise RuntimeError(
            "Phase 1 needs a gym-CDA with the `exogenous` key (gym-CDA PR #383, docs/31)."
        )
    cfg = {**BASE, "max_step": steps, **extra}
    cfg["exogenous"] = {"enabled": True, **(exogenous or {})}
    return continuousDoubleAuctionEnv(cfg)


def _act(category: int, size: float = 0.0) -> Dict[str, Any]:
    return {
        "category": np.int64(category),
        "order_slot": np.int64(0),
        "price": np.int64(0),
        "price_offset": np.int64(1),
        "size": np.array([size], dtype=np.float32),
    }


PASS = _act(0)
BUY, SELL = 1, 5  # market orders (gym-CDA docs/06)


# --------------------------------------------------------------------------- seat policies


def passive(env, agent, info, rng) -> Dict[str, Any]:
    return PASS


def random_seat(env, agent, info, rng) -> Dict[str, Any]:
    space = env.action_spaces[agent]
    space.seed(int(rng.integers(2**31)))
    return space.sample()


def informed_seat(env, agent, info, rng, size: float = 0.05, edge_ticks: float = 1.0):
    """Buy (sell) at market when the expected settlement value beats the ask (bid).

    Reads the fundamental from the previous step's info, so it trades on a value one step old,
    with the expectation the background informed traders use. Size is a fraction of the
    market-order ceiling.
    """
    if info is None or "fundamental" not in info:
        return PASS
    value = env.exogenous.expected_settlement(env, info["fundamental"])
    tick = float(env.min_tick)
    bid, ask = env.LOB.get_best_bid(), env.LOB.get_best_ask()
    if ask is not None and value - float(ask) >= edge_ticks * tick:
        return _act(BUY, size)
    if bid is not None and float(bid) - value >= edge_ticks * tick:
        return _act(SELL, size)
    return PASS


SEATS: Dict[str, Callable] = {"passive": passive, "random": random_seat, "informed": informed_seat}


# --------------------------------------------------------------------------- one episode


def play(
    seed: int,
    steps: int,
    seat0: str = "passive",
    seat1: str = "passive",
    exogenous: Optional[dict] = None,
    record_obs: bool = False,
    **extra,
) -> Dict[str, Any]:
    """One seeded episode; agent_0 and agent_1 play the named seat policies.

    Returns each agent's settlement return, each background kind's settlement P&L, the mid and
    fundamental paths, agent_0's observations (if asked) and the conservation check.
    """
    from gym_continuousDoubleAuction.envs.exchg.terminal_value import settlement_nav

    env = _env(steps, exogenous, **extra)
    obs, infos = env.reset(seed=seed)
    rng = np.random.default_rng(seed + 1_000_003)
    start = sum(Decimal(env.start_cash.get(t.ID, env.init_cash)) for t in env.traders)
    policies = {"agent_0": SEATS[seat0], "agent_1": SEATS[seat1]}
    mids, values, X, book = [], [], [], []
    violations = 0
    for _ in range(steps):
        if record_obs:
            X.append(np.asarray(obs["agent_0"], dtype=np.float64))
        acts = {a: policies[a](env, a, infos.get(a), rng) for a in env.agents}
        obs, _r, term, trunc, infos = env.step(acts)
        total = sum(Decimal(t.acc.nav) for t in env.traders) + env.fees_collected
        violations += int(total != start)
        mids.append(float(env.mark_price()))
        values.append(float(infos["agent_0"]["fundamental"]))
        book.append(_book_features(env))
        if term["__all__"] or trunc["__all__"]:
            break
    value = env.exogenous.value
    agents = {
        f"agent_{t.ID}": float(settlement_nav(t, value) / Decimal(env.init_cash) - 1)
        for t in env.agent_traders
    }
    background: Dict[str, float] = {}
    for seat in env.exogenous.seats:
        pnl = float(settlement_nav(seat.trader, value) - Decimal(env.start_cash[seat.trader.ID]))
        background[seat.kind] = background.get(seat.kind, 0.0) + pnl
    return {
        "agents": agents,
        "background": background,
        "mid": mids,
        "fundamental": values,
        "obs": X,
        "book": book,
        "anchor": float(env.exogenous.anchor),
        "tick": float(env.min_tick),
        "violations": violations,
        "steps": len(mids),
    }


# --------------------------------------------------------------------------- the probe


def _book_features(env, depth: int = 5) -> List[float]:
    """Mid, touch imbalance and depth imbalance over `depth` levels, from the book itself."""

    def vols(tree, prices):
        return [float(tree.get_price_list(p).volume) for p in prices[:depth]]

    bids = vols(env.LOB.bids, list(reversed(env.LOB.bids.prices)))
    asks = vols(env.LOB.asks, list(env.LOB.asks.prices))

    def imb(a, b):
        return (a - b) / (a + b) if a + b > 0 else 0.0

    touch = imb(bids[0] if bids else 0.0, asks[0] if asks else 0.0)
    return [float(env.mark_price()), touch, imb(sum(bids), sum(asks))]


def ridge_r2(
    X_train: np.ndarray, y_train: np.ndarray, X_test: np.ndarray, y_test: np.ndarray, lam: float
) -> float:
    """Out-of-sample R^2 of a ridge regression, features standardised on the training set."""
    mu, sd = X_train.mean(0), X_train.std(0)
    sd[sd == 0] = 1.0
    A, B = (X_train - mu) / sd, (X_test - mu) / sd
    ym = y_train.mean()
    w = np.linalg.solve(A.T @ A + lam * np.eye(A.shape[1]), A.T @ (y_train - ym))
    resid = y_test - (B @ w + ym)
    return float(1 - (resid @ resid) / ((y_test - y_test.mean()) @ (y_test - y_test.mean())))


def probe(
    seeds: Sequence[int], steps: int, exogenous: Optional[dict], lam: float, seats: str = "passive"
) -> dict:
    """Probe the fundamental from the book, and the mispricing from the observation.

    Train on the first half of the seeds, score R^2 on the second. Targets are in ticks from
    the episode's anchor, so episodes with different price levels pool:

    - `book_r2`: the fundamental from the book's own state (mid, touch and depth imbalance),
      a linear probe. This is the gate: how much of the hidden value the price reveals.
    - `obs_r2`: the mispricing (fundamental minus mid) from agent_0's 233-float observation,
      ridge with penalty `lam`: whether what an agent sees holds more than the price.
    """
    B, v, X, m, corr = [], [], [], [], []
    for s in seeds:
        ep = play(s, steps, seats, seats, exogenous, record_obs=True)
        tick, anchor = ep["tick"], ep["anchor"]
        mid, val = np.array(ep["mid"]), np.array(ep["fundamental"])
        feats = np.array(ep["book"])
        feats[:, 0] = (feats[:, 0] - anchor) / tick
        B.append(feats)
        v.append((val - anchor) / tick)
        # The observation agent_0 acted on at step t was taken before step t.
        X.append(np.array(ep["obs"]))
        m.append((val - mid) / tick)
        corr.append(float(np.corrcoef(mid, val)[0, 1]))
    half = len(seeds) // 2

    def split(parts):
        return np.concatenate(parts[:half]), np.concatenate(parts[half:])

    (Btr, Bte), (vtr, vte) = split(B), split(v)
    (Xtr, Xte), (mtr, mte) = split(X), split(m)
    return {
        "book_r2": ridge_r2(Btr, vtr, Bte, vte, 1e-6),
        "book_r2_mid_only": ridge_r2(Btr[:, :1], vtr, Bte[:, :1], vte, 1e-6),
        "obs_r2": ridge_r2(Xtr, mtr, Xte, mte, lam),
        "fundamental_sd_ticks": float(np.concatenate(v).std()),
        "corr_mid_fundamental": stats.summary(corr),
        "train_rows": int(len(vtr)),
        "test_rows": int(len(vte)),
    }


# --------------------------------------------------------------------------- the gate


def gate(seeds: int, steps: int, lam: float = 1e4) -> dict:
    t0 = time.time()
    S = list(range(seeds))
    out: Dict[str, Any] = {"seeds": seeds, "steps": steps, "env": BASE}

    # 1. The probe, with and without informed traders.
    out["probe"] = probe(S, steps, None, lam)
    out["probe_no_informed"] = probe(S, steps, {"informed_traders": {"count": 0}}, lam)
    # The same with both seats trading at random: uninformed flow the informed must outweigh.
    out["probe_random_seats"] = probe(S, steps, None, lam, "random")

    # 2. Seat returns, paired by seed: informed vs random vs passive on seat 0, seat 1 random.
    returns: Dict[str, List[float]] = {k: [] for k in SEATS}
    background: Dict[str, List[float]] = {}
    violations = 0
    checked = 0
    for s in S:
        for name in SEATS:
            ep = play(s, steps, name, "random")
            returns[name].append(ep["agents"]["agent_0"])
            violations += ep["violations"]
            checked += ep["steps"]
            if name == "passive":
                for kind, pnl in ep["background"].items():
                    background.setdefault(kind, []).append(pnl)
    diff = np.subtract(returns["informed"], returns["random"])
    out["seat_returns"] = {k: stats.summary(v) for k, v in returns.items()}
    out["informed_minus_random"] = {
        **stats.summary(diff.tolist()),
        "paired_t": float(diff.mean() / (diff.std(ddof=1) / np.sqrt(len(diff)))),
        "informed_wins": int((diff > 0).sum()),
    }
    out["informed_vs_random_welch"] = stats.welch(returns["informed"], returns["random"])
    out["background_pnl"] = {k: stats.summary(v) for k, v in background.items()}

    # 3. Conservation, over every step of every seat episode above.
    out["conservation"] = {"steps_checked": checked, "violations": violations}

    # 4. Replay on the bundled sample.
    out["replay"] = replay_check()
    out["seconds"] = round(time.time() - t0, 1)
    return out


def replay_check(steps: int = 60) -> dict:
    """Replay the bundled BTC sample with random agents; conservation and settlement."""
    from cda_rsi.market.convert import SAMPLE, from_imbalance_csv, write_replay

    with tempfile.TemporaryDirectory() as d:
        path = os.path.join(d, "btc.csv")
        rows = write_replay(from_imbalance_csv(SAMPLE, 10, price_tick=1.0), path, 10)
        exo = {
            "fundamental": {"process": "replay"},
            "informed_traders": {"count": 0},
            "market_makers": {"count": 0},
            "replay": {"path": path, "price_scale": 0.01, "size_scale": 100},
        }
        eps = [
            play(s, steps, "random", "random", exo, tick_size=0.01, initial_price_min=0.01)
            for s in range(4)
        ]
    return {
        "rows": rows,
        "steps": steps,
        "violations": sum(e["violations"] for e in eps),
        "first_mid": eps[0]["mid"][0],
        "agent_returns": stats.summary([r for e in eps for r in e["agents"].values()]),
    }


def report(res: dict) -> str:
    p, q = res["probe"], res["probe_no_informed"]
    d = res["informed_minus_random"]
    r = res["seat_returns"]

    def pct(x):
        return f"{100 * x:+.3f}%"

    lines = [
        f"# Phase 1 gate ({res['seeds']} seeds, {res['steps']} steps)",
        "",
        "| Check | Result |",
        "|---|---|",
        f"| Fundamental from the book, R² on held-out seeds | {p['book_r2']:.3f} "
        f"(mid alone {p['book_r2_mid_only']:.3f}) |",
        f"| Same, no informed traders (control) | {q['book_r2']:.3f} "
        f"(mid alone {q['book_r2_mid_only']:.3f}) |",
        f"| Mid vs fundamental correlation, per episode | "
        f"{p['corr_mid_fundamental']['mean']:.3f} (control "
        f"{q['corr_mid_fundamental']['mean']:.3f}) |",
        f"| Fundamental from the book, both seats random | "
        f"{res['probe_random_seats']['book_r2']:.3f} |",
        f"| Mispricing from the agent's observation, R² | {p['obs_r2']:.3f} "
        f"(control {q['obs_r2']:.3f}) |",
        f"| Informed seat return | {pct(r['informed']['mean'])} ± {100 * r['informed']['sem']:.3f} |",
        f"| Random seat return | {pct(r['random']['mean'])} ± {100 * r['random']['sem']:.3f} |",
        f"| Passive seat return | {pct(r['passive']['mean'])} ± {100 * r['passive']['sem']:.3f} |",
        f"| Informed − random, paired | {pct(d['mean'])}, t = {d['paired_t']:.1f}, "
        f"informed ahead on {d['informed_wins']}/{d['n']} seeds |",
        f"| NAV conservation | {res['conservation']['violations']} violations in "
        f"{res['conservation']['steps_checked']:,} steps |",
        f"| Replay of the BTC sample | {res['replay']['rows']} rows, "
        f"{res['replay']['violations']} violations |",
    ]
    lines += ["", "Background P&L at settlement, per episode (passive seat 0, random seat 1):", ""]
    for kind, s in res["background_pnl"].items():
        lines.append(f"- {kind}: {s['mean']:+,.0f} ± {s['sem']:,.0f}")
    return "\n".join(lines) + "\n"


def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m cda_rsi.phase1", description=__doc__)
    ap.add_argument("--seeds", type=int, default=16)
    ap.add_argument("--steps", type=int, default=512)
    ap.add_argument("--ridge", type=float, default=1e4, help="the observation probe's penalty")
    ap.add_argument("--out", default=None, help="write gate.json and gate.md here")
    args = ap.parse_args(argv)
    res = gate(args.seeds, args.steps, args.ridge)
    text = report(res)
    print(text)
    if args.out:
        os.makedirs(args.out, exist_ok=True)
        with open(os.path.join(args.out, "gate.json"), "w") as fh:
            json.dump(res, fh, indent=1)
        with open(os.path.join(args.out, "gate.md"), "w") as fh:
            fh.write(text)
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
