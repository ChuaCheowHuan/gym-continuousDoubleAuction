"""Play one seeded episode with a policy in each seat, checking the ledger on every step.

This is the evaluator's only contact with the simulator. It builds a plain gym-CDA env (no
RLlib, no connectors), so what it scores is the policy and the market, not a training
pipeline. Scores are NAV changes, never training reward: reward is shaped, and in a zero-sum
league it measures the field (plan §8).
"""

from __future__ import annotations

from typing import Any, Dict, List, Sequence

import numpy as np

from cda_rsi.evaluator.invariants import InvariantLog, check_step
from cda_rsi.evaluator.opponents import Policy

#: Per-agent activity counters summed over an episode (the names gym-CDA's info dict uses).
_COUNTERS = ("num_rejected_step", "num_unmatched_step", "num_trades_step", "num_passive_fills_step")


def liquidation_value(env, index: int, haircut: float) -> float:
    """Signed cash the trader's final position fetches if closed against the final book.

    A long sells into the bids, a short buys from the asks, best price first, skipping the
    trader's own resting orders, paying the taker fee. What the visible book cannot absorb is
    valued at the deepest visible price (the mark when that side is empty) moved against the
    trader by `haircut`: a long's remainder at `(1 - haircut) x` that price, a short's at
    `(1 + haircut) x`. Positive for a long (cash received), negative for a short (cash paid).
    """
    trader = env.traders[index]
    q = int(trader.acc.net_position)
    if q == 0:
        return 0.0
    tree = env.LOB.bids if q > 0 else env.LOB.asks
    prices = list(reversed(tree.prices)) if q > 0 else list(tree.prices)
    fee = float(env.taker_fee_bps) / 1e4
    left, cash, deepest = abs(q), 0.0, None
    for price in prices:
        for order in tree.get_price_list(price):
            if left == 0:
                break
            if order.trade_id == trader.ID:
                continue
            take = min(left, int(order.quantity))
            cash += take * float(price)
            left -= take
            deepest = float(price)
        if left == 0:
            break
    if left:
        ref = deepest if deepest is not None else float(_mark(env))
        cash += left * ref * ((1.0 - haircut) if q > 0 else (1.0 + haircut))
    # The fee is a cost on either side: it comes off a long's proceeds and onto a short's bill.
    return cash * (1.0 - fee) if q > 0 else -cash * (1.0 + fee)


def final_nav(env, index: int, haircut: float) -> float:
    """The trader's NAV with its open position valued the way the episode ends.

    Under gym-CDA's `terminal_valuation: "settlement"` the market is cash-settled: the position
    is paid at the hidden fundamental (`terminal_value.settlement_nav`), no book is consulted
    and no haircut applies. Otherwise the position is closed against the final book
    (`liquidation_value`).
    """
    trader = env.traders[index]
    if getattr(env, "terminal_valuation", None) == "settlement":
        from gym_continuousDoubleAuction.envs.exchg.terminal_value import settlement_nav

        return float(settlement_nav(trader, env.exogenous.value))
    q = int(trader.acc.net_position)
    return float(trader.acc.nav) + liquidation_value(env, index, haircut) - q * _mark(env)


def _mark(env) -> float:
    mark = env.mark_price() if hasattr(env, "mark_price") else None
    return float(mark) if mark is not None else float(env.last_price)


def make_env(env_config: Dict[str, Any]):
    from gym_continuousDoubleAuction.envs.continuousDoubleAuction_env import (
        continuousDoubleAuctionEnv,
    )

    config = dict(env_config)
    config["is_render"] = False
    return continuousDoubleAuctionEnv(config)


def play_episode(
    env_config: Dict[str, Any], seats: Sequence[Policy], seed: int, haircut: float = 0.5
) -> Dict[str, Any]:
    """Play one episode; return per-seat results and the invariant log.

    `seats[i]` plays `agent_i`. Every policy is reset with its own seed derived from `seed`
    and its seat, so the episode repeats exactly.

    Each seat gets two returns. `marked_return` is gym-CDA's NAV, the final position marked at
    the mark price. `nav_return` replaces that mark with what the position would fetch against
    the final book (`liquidation_value`), or pays it at the fundamental in a settled market
    (`final_nav`). The second is the score: in a thin book a trader can pile up a position far
    larger than the book can absorb and push the mark its way, and the marked NAV then counts
    a profit no one could collect.
    """
    config = dict(env_config, num_of_agents=len(seats))
    env = make_env(config)
    obs, _ = env.reset(seed=seed)
    for i, policy in enumerate(seats):
        policy.reset(int(np.random.SeedSequence([seed, i]).generate_state(1)[0]))

    log = InvariantLog()
    played = {a: 0 for a in env.possible_agents}
    passes = {a: 0 for a in env.possible_agents}
    counters = {a: {c: 0 for c in _COUNTERS} for a in env.possible_agents}
    last_info: Dict[str, dict] = {}
    step = 0
    while True:
        actions = {}
        for agent in env.agents:
            i = env.possible_agents.index(agent)
            actions[agent] = seats[i].act(env, i, obs[agent])
        try:
            obs, _rewards, terminateds, truncateds, infos = env.step(actions)
        except Exception as exc:  # noqa: BLE001 - any exception out of the simulator is a finding
            log.record("raised", step, f"{type(exc).__name__}: {exc}")
            break
        step += 1
        check_step(env, step, log)
        for agent in actions:
            played[agent] += 1
        for agent, info in infos.items():
            last_info[agent] = info
            passes[agent] += int(bool(info.get("is_pass_action", 0)))
            for c in _COUNTERS:
                counters[agent][c] += int(info.get(c, 0) or 0)
        if terminateds.get("__all__") or truncateds.get("__all__"):
            break

    init = float(env.init_cash)
    seats_out: List[Dict[str, Any]] = []
    for i, agent in enumerate(env.possible_agents):
        # NAV from the account, not the info dict: an agent that left the episode early has no
        # info on the final step, and its account still holds the right number.
        nav = float(env.traders[i].acc.nav)
        liquid_nav = final_nav(env, i, haircut)
        n = played[agent] or 1
        trades = counters[agent]["num_trades_step"]
        seats_out.append(
            {
                "seat": i,
                "policy": seats[i].kind,
                "nav_return": (liquid_nav - init) / init,
                "marked_return": (nav - init) / init,
                "final_position": int(env.traders[i].acc.net_position),
                "trades": trades,
                "pass_fraction": passes[agent] / n,
                "rejection_fraction": counters[agent]["num_rejected_step"] / n,
                "unmatched_fraction": counters[agent]["num_unmatched_step"] / n,
                "maker_share": (counters[agent]["num_passive_fills_step"] / trades)
                if trades
                else None,
                "steps": played[agent],
            }
        )
    return {
        "seed": seed,
        "steps": step,
        "seats": seats_out,
        "fees_collected": float(env.fees_collected),
        "invariants": log,
    }
