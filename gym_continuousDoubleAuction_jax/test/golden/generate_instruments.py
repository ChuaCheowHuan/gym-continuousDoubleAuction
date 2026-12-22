"""Generate the instruments fixture (Phase 7g-i) from `cda_selfplay.instruments`, the oracle.

    PYTHONPATH=packages/cda_selfplay python gym_continuousDoubleAuction_jax/test/golden/generate_instruments.py [out.json]

Inputs are drawn with numpy's seeded generator and stored in the fixture, so the test reads them rather than redrawing; the results are what `cda_selfplay` returns for them.
Run in a process that has not imported `gym_continuousDoubleAuction_jax`. Regenerated only on purpose, with the reason in the commit message.
"""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "packages" / "cda_selfplay"))

import numpy as np  # noqa: E402

from cda_selfplay import instruments as ins  # noqa: E402


def lst(x):
    return np.asarray(x, float).tolist()


def num(x):
    x = float(x)
    return "nan" if np.isnan(x) else x


def series_cases():
    rng = np.random.default_rng(1)
    n = 160
    heavy = np.cumsum(rng.standard_t(3, n)) + 100
    imb = np.tanh(np.diff(heavy, prepend=heavy[0]) * 0.6 + rng.normal(0, 0.5, n))
    reverting = (
        100
        + np.cumsum(rng.normal(0, 1, n)) * 0.0
        + np.where(np.arange(n) % 2, 1.0, -1.0) * rng.uniform(0.5, 1.5, n)
    )
    clustered = 100 + np.cumsum(rng.normal(0, 1, n) * np.where((np.arange(n) // 20) % 2, 3.0, 0.3))
    cases = {
        "heavy": (heavy, imb),
        "reverting": (reverting, rng.normal(0, 1, n)),
        "clustered": (clustered, rng.normal(0, 1, n)),
        "dead": (np.full(n, 100.0), np.zeros(n)),
        "short": (heavy[:4], imb[:4]),
        "flat_imbalance": (heavy, np.zeros(n)),
    }
    out = []
    for name, (mid, imbalance) in cases.items():
        facts = ins.stylized_facts(mid, imbalance)
        out.append(
            {
                "name": name,
                "mid": lst(mid),
                "imbalance": lst(imbalance),
                "facts": {k: num(v) for k, v in facts.items()},
                "in_bands": ins.facts_in_bands(facts),
                "lean_move": {str(h): num(ins.lean_move(imbalance, mid, h)) for h in (1, 16, 200)},
                "pos_gap": num(ins.pos_gap(mid, imbalance)),
            }
        )
    return out


def probe_cases():
    rng = np.random.default_rng(2)
    n, d = 120, 5
    X = rng.normal(size=(n, d))
    X[:, 4] = 1.0  # a constant column, which the probe drops
    w = np.array([1.0, -2.0, 0.0, 0.5, 0.0])
    y_reg = X @ w + rng.normal(0, 0.3, n)
    y_noise = rng.normal(size=n)
    y_cls = (X[:, 0] + 0.2 * rng.normal(size=n) > 0).astype(int) + (X[:, 1] > 1).astype(int)
    out = []
    for name, y, classes in (
        ("regression", y_reg, False),
        ("noise", y_noise, False),
        ("classes", y_cls, True),
    ):
        for kwargs in ({}, {"lam": 1.0, "shuffles": 8, "seed": 3}, {"min_score": 0.5, "sds": 1.0}):
            r = ins.probe(X[:80], y[:80], X[80:], y[80:], classes=classes, **kwargs)
            out.append(
                {
                    "name": name,
                    "classes": classes,
                    "kwargs": kwargs,
                    "X": lst(X),
                    "y": lst(y),
                    "result": [
                        num(r.score),
                        num(r.shuffled_mean),
                        num(r.shuffled_sd),
                        bool(r.reads),
                    ],
                }
            )
    fixed = {"X": lst(X), "y": lst(y_reg)}
    fixed["scores"] = {
        str(lam): num(ins.fixed_probe_fit(X[:80], y_reg[:80], X[80:], y_reg[80:], lam))
        for lam in (0.1, 1.0, 50.0)
    }
    return out, fixed


def monitor_cases():
    rng = np.random.default_rng(3)
    acts = np.abs(rng.normal(size=(50, 12))) * np.r_[np.ones(8), np.full(4, 0.001)]
    grads = {
        "actor": {"w": rng.normal(size=(3, 4)), "b": rng.normal(size=4)},
        "critic": [rng.normal(size=5), rng.normal(size=(2, 2))],
        "scale": 2.0,
    }
    healthy = rng.normal(size=(60, 6))
    collapsed = np.tile(rng.normal(size=(1, 6)), (60, 1)) + rng.normal(0, 0.001, (60, 6))
    correlated = healthy @ rng.normal(size=(6, 6)) * 0.5
    off = {}
    for name, z in (("healthy", healthy), ("collapsed", collapsed), ("correlated", correlated)):
        c = np.cov(z, rowvar=False)
        base = float(np.abs(c - np.diag(np.diag(c))).mean())
        off[name] = {
            "z": lst(z),
            "plain": ins.collapse_alarm(z),
            "std_min": {
                "0.01": ins.collapse_alarm(z, std_min=0.01),
                "5": ins.collapse_alarm(z, std_min=5.0),
            },
            "prev": {
                "below": ins.collapse_alarm(z, std_min=0.0, prev_offdiag=base * 0.5),
                "above": ins.collapse_alarm(z, std_min=0.0, prev_offdiag=base * 2.0),
            },
        }
    flat = {k: v for k, v in ins.grad_norms(grads).items()}
    return {
        "dormant": {
            "acts": lst(acts),
            "tau": {str(t): ins.dormant_share(acts, t) for t in (0.001, 0.025, 0.5)},
            "default": ins.dormant_share(acts),
        },
        "grads": {
            "tree": {
                "actor": {"w": lst(grads["actor"]["w"]), "b": lst(grads["actor"]["b"])},
                "critic": [lst(grads["critic"][0]), lst(grads["critic"][1])],
                "scale": 2.0,
            },
            "norms": flat,
        },
        "collapse": off,
        "exploitation": [
            {"imagined": a, "real": b, "sd": s, "alarm": ins.model_exploitation_alarm(a, b, s)}
            for a, b, s in (
                ([5, 7], [1, 2], 1.0),
                ([5, 7], [4, 6], 3.0),
                ([1], [1], 0.0),
                ([2, 3], [9], 1.0),
            )
        ],
    }


def census_cases():
    rng = np.random.default_rng(4)
    cells = rng.choice([0, 1, 2, 3, -1], size=(40, 6), p=[0.3, 0.25, 0.25, 0.1, 0.1])
    allseen = np.tile(np.array([0, 1, 2, 3, 3, 3]), (10, 1))
    nothing = np.full((5, 6), -1)
    one = np.zeros((10, 6), int)
    out = []
    for name, c in (("random", cells), ("all", allseen), ("nobody", nothing), ("one cell", one)):
        for learning, kwargs in (
            (4, {}),
            (6, {"share": 0.3, "diversity_max": 0.5}),
            (2, {"share": 1.0}),
        ):
            passes, details = ins.census_pass(c, learning, **kwargs)
            out.append(
                {
                    "name": name,
                    "cells": c.tolist(),
                    "learning": learning,
                    "kwargs": kwargs,
                    "passes": bool(passes),
                    "details": json.loads(json.dumps(details)),
                }
            )
    rng = np.random.default_rng(5)
    S, M = 4, 6
    flow = rng.normal(size=(M, S, S))
    flow = flow - flow.transpose(0, 2, 1)
    nav = rng.normal(0, 50, (M, S))
    rule = rng.normal(0, 8, (M, S))
    att = ins.Attribution(rng.normal(size=(M, S)), rng.normal(size=(M, S)), rule, nav, flow)
    classes = np.array([[0, 1, 1, 2]] * M)
    attribution = {
        "rule": lst(rule),
        "nav": lst(nav),
        "flow": lst(flow),
        "classes": classes.tolist(),
        "alarm": {
            str(share): [bool(b) for b in ins.rule_pnl_alarm(att, 1, share)]
            for share in (0.01, 0.1, 1.0)
        },
        "alarm_default": [bool(b) for b in ins.rule_pnl_alarm(att, 2)],
        "by_class": {
            str(seat): {str(c): lst(v) for c, v in ins.pnl_by_class(att, seat, classes).items()}
            for seat in (0, 3)
        },
    }
    return out, attribution


def build():
    probes, fixed = probe_cases()
    census, attribution = census_cases()
    return {
        "series": series_cases(),
        "probes": probes,
        "fixed_probe": fixed,
        "monitors": monitor_cases(),
        "census": census,
        "attribution": attribution,
        "bands": {
            k: [num(lo) if np.isfinite(lo) else None, num(hi) if np.isfinite(hi) else None]
            for k, (lo, hi) in ins.BANDS.items()
        },
    }


if __name__ == "__main__":
    text = json.dumps(build(), indent=1)
    if len(sys.argv) > 1:
        Path(sys.argv[1]).write_text(text + "\n")
    else:
        print(text)
