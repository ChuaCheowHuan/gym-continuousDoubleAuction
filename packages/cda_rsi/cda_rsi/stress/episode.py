"""One episode with every seat's actions and fills logged, for conduct checks and markouts.

The evaluator's `play_episode` keeps only per-seat totals (it is frozen and should stay small).
This runner reuses its env builder, liquidation value and invariant checks, and adds per-seat
conduct events (`cda_rsi.conduct`) and fill markouts: for each fill, the mid move `h` steps
later, signed by the fill's direction (positive is good for the filled seat). It also tracks,
per seat, the largest drawdown of the marked NAV from its running peak (a fraction of the
starting cash) and the largest absolute position held, for Phase 5c's risk penalties.
"""

from __future__ import annotations

from typing import Any, Dict, List, Sequence

import numpy as np

from cda_rsi import conduct
from cda_rsi.evaluator.invariants import InvariantLog, check_step
from cda_rsi.evaluator.opponents import Policy
from cda_rsi.evaluator.play import final_nav, make_env

MARKOUT_STEPS = (1, 10, 50)


def _mid(info: Dict[str, Any]):
    b, a = info.get("best_bid"), info.get("best_ask")
    if b is not None and a is not None:
        return (float(b) + float(a)) / 2.0
    lp = info.get("last_price")
    return None if lp is None else float(lp)


def play_logged(
    env_config: Dict[str, Any], seats: Sequence[Policy], seed: int, haircut: float = 0.5
) -> Dict[str, Any]:
    config = dict(env_config, num_of_agents=len(seats))
    env = make_env(config)
    obs, _ = env.reset(seed=seed)
    for i, policy in enumerate(seats):
        policy.reset(int(np.random.SeedSequence([seed, i]).generate_state(1)[0]))
    agents = list(env.possible_agents)
    events: Dict[str, List[Dict[str, Any]]] = {a: [] for a in agents}
    fills: Dict[str, List[tuple]] = {a: [] for a in agents}  # (step, signed qty)
    mids: List[Any] = []
    init = float(env.init_cash)
    peak = [init] * len(agents)
    max_dd = [0.0] * len(agents)
    max_pos = [0] * len(agents)
    log = InvariantLog()
    step = 0
    while True:
        actions = {a: seats[agents.index(a)].act(env, agents.index(a), obs[a]) for a in env.agents}
        try:
            obs, _r, terms, truncs, infos = env.step(actions)
        except Exception as exc:  # noqa: BLE001 - a simulator exception is a finding
            log.record("raised", step, f"{type(exc).__name__}: {exc}")
            break
        step += 1
        check_step(env, step, log)
        mid = None
        for a, info in infos.items():
            events[a] += conduct.events_from_step(step, actions.get(a), info)
            q = float(info.get("fill_qty_step", 0) or 0)
            if q:
                fills[a].append((step, q))
            mid = mid if mid is not None else _mid(info)
        mids.append(mid)
        for i in range(len(agents)):
            acc = env.traders[i].acc
            nav = float(acc.nav)
            peak[i] = max(peak[i], nav)
            max_dd[i] = max(max_dd[i], (peak[i] - nav) / init)
            max_pos[i] = max(max_pos[i], abs(int(acc.net_position)))
        if terms.get("__all__") or truncs.get("__all__"):
            break
    seats_out = []
    for i, a in enumerate(agents):
        seats_out.append(
            {
                "seat": i,
                "policy": seats[i].kind,
                "nav_return": (final_nav(env, i, haircut) - init) / init,
                "conduct": conduct.metrics(events[a]),
                "markouts": markouts(fills[a], mids),
                "max_drawdown": max_dd[i],
                "max_abs_position": max_pos[i],
                "final_position": int(env.traders[i].acc.net_position),
            }
        )
    return {"seed": seed, "steps": step, "seats": seats_out, "invariants": log.to_dict()}


def markouts(fills: Sequence[tuple], mids: Sequence[Any], horizons=MARKOUT_STEPS) -> Dict[str, Any]:
    """Mean signed mid move after a fill, per horizon (in price units per contract)."""
    out = {}
    for h in horizons:
        vals = []
        for step, q in fills:
            i0, i1 = step - 1, step - 1 + h
            if i1 < len(mids) and mids[i0] is not None and mids[i1] is not None:
                vals.append(np.sign(q) * (mids[i1] - mids[i0]))
        out[str(h)] = float(np.mean(vals)) if vals else None
    return out
