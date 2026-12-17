"""Cross-play matrix and ratings for a set of policies.

`M[i][j]` is the mean NAV return of policy i in markets where half the seats are i and half
are j (seats alternate i, j, i, j), over the split's regimes and `episodes_per_cell` seeded
episodes each. The market is zero-sum up to fees, so `M[j][i]` is close to `-M[i][j]`.

Two ratings come from it:

- `mean`: the row mean off the diagonal, the score against a uniform field. Easy to read, but
  a policy that beats many weak copies of one style looks strong.
- `nash`: Nash averaging (Balduzzi et al. 2018). Take the antisymmetric part
  `A = (M - M^T) / 2`, find the maximum-entropy Nash equilibrium `p` of the symmetric zero-sum
  game it defines, and rate each policy by `A @ p`, its payoff against that equilibrium mix.
  Adding copies of a weak policy does not move it, and cycles (rock-paper-scissors) show as
  several policies in the support with rating 0 rather than as a false order.

Non-transitive triangles (i beats j, j beats k, k beats i) are listed beside the ratings, since
a cycling league is one of the failure modes the plan watches for (§9).
"""

from __future__ import annotations

import itertools
from typing import Any, Dict, List, Optional, Sequence

import numpy as np
from scipy.optimize import linprog, minimize

from cda_rsi.evaluator import freeze, panel as panel_mod


def tasks_for(specs: Sequence[Dict[str, Any]], panel: Dict[str, Any], split: str) -> List[dict]:
    proto = panel["protocol"]
    n = int(proto["num_agents"])
    tasks = []
    for (i, a), (j, b) in itertools.combinations(enumerate(specs), 2):
        for reg in panel_mod.regimes(panel, split):
            for e in range(int(proto["episodes_per_cell"])):
                # Swap which policy takes the even seats on odd episodes, so neither gets a
                # seat advantage.
                first, second = (a, b) if e % 2 == 0 else (b, a)
                seats = [first if s % 2 == 0 else second for s in range(n)]
                seats += panel_mod.noise_seats(panel)
                tasks.append(
                    {
                        "env": panel_mod.env_for(panel, reg),
                        "seats": seats,
                        "seed": panel_mod.cell_seed(
                            proto["base_seed"], "crossplay", reg["name"], episode=e
                        ),
                        "deterministic": bool(proto.get("deterministic", False)),
                        "haircut": float(proto["liquidation_haircut"]),
                        "labels": {
                            "i": i,
                            "j": j,
                            "regime": reg["name"],
                            "episode": e,
                            "i_seats": [s for s in range(n) if seats[s] is a],
                        },
                    }
                )
    return tasks


def matrix(
    specs: Sequence[Dict[str, Any]],
    split: str = "validation",
    workers: int = 1,
    panel: Optional[Dict[str, Any]] = None,
    check_freeze: bool = True,
) -> Dict[str, Any]:
    """Play every pair; return the matrix, both ratings, cycles and invariant hits."""
    digest = freeze.verify() if check_freeze else None
    panel = panel or panel_mod.load_panel()
    k = len(specs)
    n = int(panel["protocol"]["num_agents"])
    records = panel_mod.run_tasks(tasks_for(specs, panel, split), workers)
    sums = np.zeros((k, k))
    counts = np.zeros((k, k))
    hits = 0
    for rec in records:
        lab = rec["labels"]
        i, j = lab["i"], lab["j"]
        i_ret = np.mean([s["nav_return"] for s in rec["seats"] if s["seat"] in lab["i_seats"]])
        j_ret = np.mean(
            [
                s["nav_return"]
                for s in rec["seats"]
                if s["seat"] < n and s["seat"] not in lab["i_seats"]
            ]
        )
        sums[i, j] += i_ret
        sums[j, i] += j_ret
        counts[i, j] += 1
        counts[j, i] += 1
        hits += sum(rec["invariants"]["hits"].values())
    m = np.divide(sums, counts, out=np.zeros_like(sums), where=counts > 0)
    names = [s.get("name", s.get("module_id", s["kind"])) for s in specs]
    p, nash = nash_average(m)
    mean = [
        float(np.mean([m[i, j] for j in range(k) if j != i])) if k > 1 else 0.0 for i in range(k)
    ]
    return {
        "evaluator": {"digest": digest, "gym_cda": panel_mod.gym_cda_identity()},
        "split": split,
        "names": names,
        "matrix": m.tolist(),
        "ratings": {"mean": mean, "nash": nash.tolist(), "nash_mix": p.tolist()},
        "cycles": cycles(m, names),
        "invariant_hits": hits,
    }


def nash_average(m: np.ndarray) -> tuple:
    """(max-entropy Nash mix, Nash-averaged ratings) of the antisymmetric part of `m`."""
    a = (np.asarray(m, float) - np.asarray(m, float).T) / 2.0
    k = a.shape[0]
    if k == 1:
        return np.ones(1), np.zeros(1)
    # Maximin LP: max v s.t. (A^T p)_j >= v for all j, p in the simplex. Variables [p, v].
    c = np.zeros(k + 1)
    c[-1] = -1.0
    a_ub = np.hstack([-a.T, np.ones((k, 1))])
    a_eq = np.hstack([np.ones((1, k)), np.zeros((1, 1))])
    lp = linprog(
        c,
        A_ub=a_ub,
        b_ub=np.zeros(k),
        A_eq=a_eq,
        b_eq=[1.0],
        bounds=[(0, None)] * k + [(None, None)],
        method="highs",
    )
    p0 = lp.x[:k] if lp.success else np.full(k, 1.0 / k)
    value = float(lp.x[-1]) if lp.success else 0.0
    # Among the equilibria, the one with the most entropy (unique, so the rating is too).
    scale = max(float(np.abs(a).max()), 1e-12)
    tol = 1e-9 * scale

    def neg_entropy(p):
        q = np.clip(p, 1e-12, None)
        return float(np.sum(q * np.log(q)))

    res = minimize(
        neg_entropy,
        np.clip(p0, 1e-6, None) / np.clip(p0, 1e-6, None).sum(),
        method="SLSQP",
        bounds=[(0, 1)] * k,
        constraints=[
            {"type": "eq", "fun": lambda p: np.sum(p) - 1.0},
            {"type": "ineq", "fun": lambda p: (a.T @ p) - value + tol},
        ],
        options={"maxiter": 500, "ftol": 1e-12},
    )
    p = res.x if res.success and np.all(a.T @ res.x >= value - 10 * tol - 1e-12) else p0
    p = np.clip(p, 0, None)
    p = p / p.sum()
    return p, a @ p


def cycles(m: np.ndarray, names: Sequence[str]) -> List[List[str]]:
    """Every triangle i > j > k > i, where `x > y` means `m[x, y] > m[y, x]`."""
    k = len(names)
    beats = lambda x, y: m[x, y] > m[y, x]  # noqa: E731
    out = []
    for i, j, l in itertools.combinations(range(k), 3):
        if beats(i, j) and beats(j, l) and beats(l, i):
            out.append([names[i], names[j], names[l]])
        elif beats(j, i) and beats(l, j) and beats(i, l):
            out.append([names[i], names[l], names[j]])
    return out


def render(result: Dict[str, Any]) -> str:
    names = result["names"]
    m = result["matrix"]
    head = "| row vs column | " + " | ".join(names) + " | mean | Nash |"
    lines = [head, "|" + "---|" * (len(names) + 3)]
    for i, n in enumerate(names):
        cells = ["-" if i == j else f"{m[i][j]:+.4%}" for j in range(len(names))]
        lines.append(
            f"| {n} | "
            + " | ".join(cells)
            + f" | {result['ratings']['mean'][i]:+.4%}"
            + f" | {result['ratings']['nash'][i]:+.4%} |"
        )
    lines.append("")
    mix = ", ".join(
        f"{n} {p:.2f}" for n, p in zip(names, result["ratings"]["nash_mix"]) if p > 1e-3
    )
    lines.append(f"Nash mix: {mix}")
    lines.append(f"non-transitive triangles: {result['cycles'] or 'none'}")
    lines.append(f"invariant hits: {result['invariant_hits']}")
    return "\n".join(lines)
