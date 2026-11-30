"""How much an agent still has to learn in a market: regret against an informed oracle.

PAIRED (Dennis et al., 2020) scores an environment by the regret of the learner, the gap to what
a better policy earns there. Here the better policy is a script that sees the hidden fundamental
(Phase 1's informed seat, `cda_rsi.phase1.informed_seat`): it is the edge the market offers to
anyone who reads the book well. In each market, seat 0 plays the agent, then the oracle, on the
same seeds against the same random opponents, and:

- `oracle` is the oracle's mean settlement return: if it is not above `min_edge`, the market has
  no edge to learn (too hard or uninformative) and is refused;
- `regret` is oracle minus agent: if it is not above `min_regret`, the agent already takes what
  there is (solved) and the market is refused.

What is left is POET's minimal criterion, neither solved nor impossible, and the curriculum
ranks it by regret (MAESTRO and PLR rank by the same kind of score).
"""

from __future__ import annotations

from typing import Any, Dict, List, Mapping, Optional, Sequence

import numpy as np

from cda_rsi.curriculum import regimes as regimes_mod
from cda_rsi.evaluator import opponents
from cda_rsi.evaluator.play import play_episode


class Oracle(opponents.Policy):
    """Trades at market when the expected settlement value beats the touch (Phase 1's script).

    It reads the fundamental off the env, which no agent can: a benchmark, not a candidate.
    """

    kind = "oracle"

    def __init__(self, size: float = 0.05, edge_ticks: float = 1.0):
        self.size = float(size)
        self.edge_ticks = float(edge_ticks)

    def act(self, env, index, obs):
        exo = getattr(env, "exogenous", None)
        if exo is None or getattr(exo, "value", None) is None:
            return opponents.action(opponents.PASS)
        value = float(exo.expected_settlement(env, exo.value))
        tick = float(env.min_tick)
        bid, ask = env.LOB.get_best_bid(), env.LOB.get_best_ask()
        if ask is not None and value - float(ask) >= self.edge_ticks * tick:
            return opponents.action(opponents.BUY_MARKET, size=self.size)
        if bid is not None and float(bid) - value >= self.edge_ticks * tick:
            return opponents.action(opponents.SELL_MARKET, size=self.size)
        return opponents.action(opponents.PASS)


def env_config(protocol_env: Mapping[str, Any], regime: Mapping[str, Any], steps: int) -> dict:
    cfg = regimes_mod.merge(protocol_env, regimes_mod.env_overrides(regime))
    cfg["max_step"] = int(steps)
    cfg["episode_length_mode"] = "fixed"
    return cfg


def seat_returns(
    env: Mapping[str, Any], seat0: opponents.Policy, seeds: Sequence[int], num_agents: int
) -> Dict[str, Any]:
    """Seat 0's settlement return on each seed, other seats random; invariant hits summed."""
    out: List[float] = []
    hits = 0
    for seed in seeds:
        seats = [seat0] + [opponents.Random() for _ in range(num_agents - 1)]
        rec = play_episode(dict(env), seats, int(seed))
        out.append(float(rec["seats"][0]["nav_return"]))
        hits += sum(rec["invariants"].to_dict()["hits"].values())
    return {"returns": out, "invariant_hits": hits}


def measure(
    regime: Mapping[str, Any],
    agent: opponents.Policy,
    protocol_env: Mapping[str, Any],
    seeds: Sequence[int],
    steps: int,
    num_agents: int,
    oracle: Optional[opponents.Policy] = None,
) -> Dict[str, Any]:
    """Agent and oracle in one market, paired by seed."""
    env = env_config(protocol_env, regime, steps)
    a = seat_returns(env, agent, seeds, num_agents)
    o = seat_returns(env, oracle or Oracle(), seeds, num_agents)
    agent_mean = float(np.mean(a["returns"]))
    oracle_mean = float(np.mean(o["returns"]))
    return {
        "regime": regime["name"],
        "agent": agent_mean,
        "oracle": oracle_mean,
        "regret": oracle_mean - agent_mean,
        "agent_returns": a["returns"],
        "oracle_returns": o["returns"],
        "invariant_hits": a["invariant_hits"] + o["invariant_hits"],
    }


def admissible(m: Mapping[str, Any], min_edge: float, min_regret: float) -> bool:
    """Neither impossible (the oracle has an edge) nor solved (the agent leaves some of it)."""
    return m["invariant_hits"] == 0 and m["oracle"] > min_edge and m["regret"] > min_regret
