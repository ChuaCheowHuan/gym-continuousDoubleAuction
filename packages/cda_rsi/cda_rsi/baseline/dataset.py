"""The mispricing dataset and its ridge model (plan P1, option A).

`collect` plays seeded exogenous-market episodes with a passive seat 0 that records, before
every action, its public features (`public.PublicView`) and the target: expected settlement
minus mid, in ticks. Opponents cycle through the panel's validation opponents, with the
protocol's two random noise seats, so the flow looks like what the scored seat meets.

Seeds are split by episode, never by row (rows of one episode are correlated): the first half
trains, the next quarter validates (ridge penalty, the rules' thresholds), the last quarter is
held out. Seeds start at `SEED_BASE`, away from the panel's cell seeds.

`fit` standardises on the training rows, chooses the penalty on validation R², and reports R² on
the held-out rows beside Phase 1's -0.56 (the 233-float observation, docs/phase1.md).
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Sequence

import numpy as np

from cda_rsi.baseline import episodes
from cda_rsi.baseline.public import PublicView

SEED_BASE = 7_000_000
SPLITS = ("train", "validation", "test")
LAMBDAS = (1e-2, 1e-1, 1.0, 10.0, 100.0, 1000.0)


def split_seeds(n: int, base: int = SEED_BASE) -> Dict[str, List[int]]:
    """`n` episode seeds split 1/2, 1/4, 1/4 (the plan's 32/16/16 at n = 64)."""
    seeds = [base + i for i in range(n)]
    a, b = n // 2, n // 2 + n // 4
    return {"train": seeds[:a], "validation": seeds[a:b], "test": seeds[b:]}


def tasks(
    seeds: Sequence[int], steps: Optional[int] = None, regime: Optional[str] = None
) -> List[Dict[str, Any]]:
    regime = regime or episodes.default_regime()
    env = episodes.exo_env(steps, regime)
    opps = episodes.validation_opponents()
    out = []
    for i, seed in enumerate(seeds):
        opp = opps[i % len(opps)]
        out.append(
            {
                "env": env,
                "seats": episodes.panel_seats({"kind": "idle"}, opp),
                "seed": int(seed),
                "record": 0,
                "labels": {"opponent": opp["name"], "regime": regime},
            }
        )
    return out


def collect(
    n_seeds: int, steps: Optional[int] = None, workers: int = 1, base: int = SEED_BASE
) -> Dict[str, Dict[str, Any]]:
    """`{split: {"X", "y", "episode"}}` from `n_seeds` episodes."""
    out: Dict[str, Dict[str, Any]] = {}
    for name, seeds in split_seeds(n_seeds, base).items():
        recs = episodes.run_all(tasks(seeds, steps), workers)
        width = len(PublicView.FEATURES)
        X = [r["X"] for r in recs if len(r["X"])]
        out[name] = {
            "X": np.concatenate(X) if X else np.zeros((0, width)),
            "y": np.concatenate([r["y"] for r in recs]) if recs else np.zeros(0),
            "episode": np.concatenate([np.full(len(r["y"]), r["seed"]) for r in recs])
            if recs
            else np.zeros(0),
            "seeds": list(seeds),
        }
    return out


def _standardise(X: np.ndarray):
    mu, sd = X.mean(0), X.std(0)
    sd = np.where(sd == 0, 1.0, sd)
    return mu, sd


def ridge(
    X: np.ndarray, y: np.ndarray, lam: float, names: Optional[Sequence[str]] = None
) -> Dict[str, Any]:
    """Ridge on standardised features (`X`'s columns are `names`, default every feature);
    the intercept is not penalised."""
    mu, sd = _standardise(X)
    A = (X - mu) / sd
    ym = float(y.mean())
    w = np.linalg.solve(A.T @ A + lam * np.eye(A.shape[1]), A.T @ (y - ym))
    return {
        "features": list(names or PublicView.FEATURES),
        "mu": mu.tolist(),
        "sd": sd.tolist(),
        "w": w.tolist(),
        "intercept": ym,
        "lambda": float(lam),
    }


def predict(model: Dict[str, Any], X: np.ndarray) -> np.ndarray:
    return ((X - np.asarray(model["mu"])) / np.asarray(model["sd"])) @ np.asarray(
        model["w"]
    ) + float(model["intercept"])


def r2(y: np.ndarray, pred: np.ndarray) -> Optional[float]:
    ss = float(((y - y.mean()) ** 2).sum())
    if ss <= 0:
        return None
    return float(1.0 - ((y - pred) ** 2).sum() / ss)


def columns(data: Dict[str, Dict[str, Any]], names: Sequence[str]) -> Dict[str, Dict[str, Any]]:
    """`data` with only the feature columns `names`, in that order."""
    idx = [PublicView.FEATURES.index(n) for n in names]
    return {k: dict(v, X=np.asarray(v["X"])[:, idx]) for k, v in data.items()}


def fit(
    data: Dict[str, Dict[str, Any]],
    lambdas: Sequence[float] = LAMBDAS,
    features: Optional[Sequence[str]] = None,
) -> Dict[str, Any]:
    """The penalty with the best validation R²; the model refitted on train, scored on test.
    `features` picks a subset of `PublicView.FEATURES` (default all); the model names them."""
    names = list(features or PublicView.FEATURES)
    if features is not None:
        data = columns(data, names)
    tr, va, te = data["train"], data["validation"], data["test"]
    if len(tr["y"]) < 2:
        raise ValueError("the training split has no rows (no exogenous episodes?)")
    trials = []
    for lam in lambdas:
        m = ridge(tr["X"], tr["y"], lam, names)
        trials.append({"lambda": float(lam), "validation_r2": r2(va["y"], predict(m, va["X"]))})
    best = max(trials, key=lambda t: -np.inf if t["validation_r2"] is None else t["validation_r2"])
    model = ridge(tr["X"], tr["y"], best["lambda"], names)
    model["report"] = {
        "trials": trials,
        "train_r2": r2(tr["y"], predict(model, tr["X"])),
        "validation_r2": best["validation_r2"],
        "test_r2": r2(te["y"], predict(model, te["X"])),
        "rows": {k: int(len(data[k]["y"])) for k in SPLITS},
        "target_sd_ticks": float(np.concatenate([data[k]["y"] for k in SPLITS]).std()),
        "phase1_obs_r2": -0.56,
        "weights": dict(zip(names, model["w"])),
    }
    return model


def save(data: Dict[str, Dict[str, Any]], path: str) -> None:
    arrays = {}
    for k in SPLITS:
        for field in ("X", "y", "episode"):
            arrays[f"{k}_{field}"] = data[k][field]
    np.savez_compressed(path, features=np.array(PublicView.FEATURES), **arrays)


def load(path: str) -> Dict[str, Dict[str, Any]]:
    z = np.load(path)
    if list(z["features"]) != list(PublicView.FEATURES):
        raise ValueError(f"{path}: written with other features than PublicView.FEATURES")
    return {
        k: {f: z[f"{k}_{f}"] for f in ("X", "y", "episode")}
        | {"seeds": sorted(set(z[f"{k}_episode"].astype(int).tolist()))}
        for k in SPLITS
    }
