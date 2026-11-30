"""PSRO's meta-game: payoffs between population members, and the Nash mixture over them.

PSRO (Lanctot et al., 2017) grows a population by adding a best response to a mixture of the
existing members, the mixture being an equilibrium of the empirical game between them. Here a
generation's training run is the (approximate) best response: it trains against opponent seats
drawn from the mixture. After it, its trainable modules join the population, the new rows of the
payoff matrix are played, and the mixture is solved again.

A pair is played the way the evaluator's cross-play plays one (`cda_rsi.evaluator.crossplay`):
the two members alternate seats, swap sides on odd episodes, and the protocol's noise seats are
added; the entry is the mean settlement return of a member's seats. The mixture is the evaluator's
max-entropy Nash of the antisymmetric part (`crossplay.nash_average`), so a member that only beats
its own lineage gets no weight unless it also holds up against the rest.

`league` stands for gym-CDA's own opponent pool and is played as a uniformly random trader, the
pool's baseline module.
"""

from __future__ import annotations

from typing import Any, Dict, List, Mapping, Sequence

import numpy as np

from cda_rsi.curriculum import regimes as regimes_mod
from cda_rsi.curriculum import state as state_mod
from cda_rsi.evaluator import crossplay
from cda_rsi.evaluator import panel as panel_mod

LEAGUE_SPEC = {"name": state_mod.LEAGUE, "kind": "random"}


def spec_of(state: Mapping[str, Any], name: str) -> Dict[str, Any]:
    """The evaluator policy spec of a member: a module, or a scripted policy (`kind`)."""
    if name == state_mod.LEAGUE:
        return dict(LEAGUE_SPEC)
    m = state_mod.member(state, name)
    spec = {k: v for k, v in m.items() if k not in ("generation",)}
    spec.setdefault("kind", "module")
    return spec


def pair_tasks(
    a: Dict[str, Any],
    b: Dict[str, Any],
    env: Dict[str, Any],
    num_agents: int,
    noise: List[Dict[str, Any]],
    episodes: int,
    base_seed: int,
    labels: Dict[str, Any],
) -> List[dict]:
    tasks = []
    for e in range(episodes):
        first, second = (a, b) if e % 2 == 0 else (b, a)
        seats = [first if s % 2 == 0 else second for s in range(num_agents)] + list(noise)
        tasks.append(
            {
                "env": env,
                "seats": seats,
                "seed": panel_mod.cell_seed(base_seed, "psro", a["name"], b["name"], episode=e),
                "deterministic": False,
                "haircut": 0.5,
                "labels": dict(labels, a_seats=[s for s in range(num_agents) if seats[s] is a]),
            }
        )
    return tasks


def extend_payoffs(
    state: Dict[str, Any],
    new_members: Sequence[str],
    protocol: Mapping[str, Any],
    steps: int,
    episodes: int,
    workers: int,
    base_seed: int,
) -> Dict[str, Any]:
    """The payoff matrix with `new_members` added: only pairs involving a new member are played.

    Pairs are played in the base market, the regime every arm shares, so the matrix compares
    policies and not the markets they were drawn in.
    """
    old = state["payoffs"]
    names = list(old["names"]) + [n for n in new_members if n not in old["names"]]
    k = len(names)
    m = np.zeros((k, k))
    k_old = len(old["names"])
    m[:k_old, :k_old] = np.asarray(old["matrix"], float)
    env = regimes_mod.merge(protocol["env"], regimes_mod.env_overrides(regimes_mod.base()))
    env["max_step"] = int(steps)
    env["episode_length_mode"] = "fixed"
    n = int(protocol["num_agents"])
    noise = [
        {"name": "noise", "kind": "random"} for _ in range(int(protocol.get("noise_seats", 0)))
    ]
    tasks = []
    for i in range(k):
        for j in range(max(i + 1, k_old), k):
            tasks += pair_tasks(
                spec_of(state, names[i]),
                spec_of(state, names[j]),
                env,
                n,
                noise,
                episodes,
                base_seed,
                {"i": i, "j": j},
            )
    sums = np.zeros((k, k))
    counts = np.zeros((k, k))
    hits = 0
    for rec in panel_mod.run_tasks(tasks, workers):
        lab = rec["labels"]
        i, j = lab["i"], lab["j"]
        a_ret = np.mean([s["nav_return"] for s in rec["seats"] if s["seat"] in lab["a_seats"]])
        b_ret = np.mean(
            [
                s["nav_return"]
                for s in rec["seats"]
                if s["seat"] < n and s["seat"] not in lab["a_seats"]
            ]
        )
        sums[i, j] += a_ret
        sums[j, i] += b_ret
        counts[i, j] += 1
        counts[j, i] += 1
        hits += sum(rec["invariants"]["hits"].values())
    played = counts > 0
    m[played] = sums[played] / counts[played]
    return {"names": names, "matrix": m.tolist(), "invariant_hits": int(hits)}


def solve(payoffs: Mapping[str, Any]) -> List[Dict[str, Any]]:
    """The opponent mixture: max-entropy Nash of the payoff matrix, one weight per member."""
    p, _ = crossplay.nash_average(np.asarray(payoffs["matrix"], float))
    return [{"member": n, "weight": float(w)} for n, w in zip(payoffs["names"], p)]


def blend(mix: List[Dict[str, Any]], uniform: float) -> List[Dict[str, Any]]:
    """`(1 - uniform) x mix + uniform x uniform-over-members`."""
    k = len(mix)
    return [
        {"member": e["member"], "weight": (1.0 - uniform) * float(e["weight"]) + uniform / k}
        for e in mix
    ]


def prune(state: Dict[str, Any], keep: int, nash: List[Dict[str, Any]]) -> List[str]:
    """Drop the oldest members with no weight in `nash` once the population exceeds `keep`.

    `nash` is the solved mix before `blend`. Members with Nash weight are kept even past the
    cap: dropping one would change the equilibrium. Returns the names dropped.
    """
    weight = {e["member"]: e["weight"] for e in nash}
    members = [m["name"] for m in state["population"]]
    dropped = []
    for name in members:
        if len(members) - len(dropped) <= keep:
            break
        if weight.get(name, 0.0) <= 1e-9:
            dropped.append(name)
    if dropped:
        state["population"] = [m for m in state["population"] if m["name"] not in dropped]
        idx = [i for i, n in enumerate(state["payoffs"]["names"]) if n not in dropped]
        mat = np.asarray(state["payoffs"]["matrix"], float)[np.ix_(idx, idx)]
        state["payoffs"] = {
            "names": [state["payoffs"]["names"][i] for i in idx],
            "matrix": mat.tolist(),
        }
        state["opponent_mix"] = [e for e in state["opponent_mix"] if e["member"] not in dropped]
    return dropped
