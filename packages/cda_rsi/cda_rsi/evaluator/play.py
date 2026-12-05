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


def liquidation_values(env, haircut: float) -> List[float]:
    """Signed cash each seat's final position fetches if every seat closes against the final book.

    A long sells into the bids, a short buys from the asks, best price first, paying the taker
    fee. Holders on one side share the book pro rata (gym-CDA #394, `liquidation_sharing:
    "pro_rata"`): every resting order is split between the seats on that side still closing,
    in proportion to what each has left, leaving out the order's owner, as one closing auction
    sells every position into the same book. With one holder that is the plain walk, skipping
    its own resting orders. What the visible book cannot absorb is valued at the deepest price
    the seat reached (the mark when it reached none) moved against it by `haircut`: a long's
    remainder at `(1 - haircut) x` that price, a short's at `(1 + haircut) x`. Positive for a
    long (cash received), negative for a short (cash paid). Background traders are not closed.
    """
    seats = list(getattr(env, "agent_traders", env.traders))
    fee = float(env.taker_fee_bps) / 1e4
    out = [0.0] * len(seats)
    for long in (True, False):
        side = {
            i: abs(int(t.acc.net_position))
            for i, t in enumerate(seats)
            if int(t.acc.net_position) != 0 and (int(t.acc.net_position) > 0) == long
        }
        if not side:
            continue
        owner = {i: seats[i].ID for i in side}
        tree = env.LOB.bids if long else env.LOB.asks
        prices = list(reversed(tree.prices)) if long else list(tree.prices)
        left = {i: float(q) for i, q in side.items()}
        cash = dict.fromkeys(side, 0.0)
        deepest = dict.fromkeys(side)
        for price in prices:
            p = float(price)
            for order in tree.get_price_list(price):
                takers = {i: r for i, r in left.items() if r > 0 and owner[i] != order.trade_id}
                wanted = sum(takers.values())
                if wanted <= 0:
                    continue
                qty = float(int(order.quantity))
                for i, r in takers.items():
                    take = r if qty >= wanted else qty * r / wanted
                    cash[i] += take * p
                    left[i] = 0.0 if take == r else left[i] - take
                    deepest[i] = p
            if not any(r > 0 for r in left.values()):
                break
        for i in side:
            value = cash[i]
            if left[i] > 0:
                ref = deepest[i] if deepest[i] is not None else float(_mark(env))
                value += left[i] * ref * ((1.0 - haircut) if long else (1.0 + haircut))
            # The fee is a cost on either side: off a long's proceeds, onto a short's bill.
            out[i] = value * (1.0 - fee) if long else -value * (1.0 + fee)
    return out


def liquidation_value(env, index: int, haircut: float) -> float:
    """Seat `index`'s share of `liquidation_values`: what its final position fetches when every
    seat closes against the final book together."""
    return liquidation_values(env, haircut)[index]


def final_nav(env, index: int, haircut: float) -> float:
    """The trader's NAV with its open position valued the way the episode ends.

    Under gym-CDA's `terminal_valuation: "settlement"` the market is cash-settled: the position
    is paid at the hidden fundamental (`terminal_value.settlement_nav`), no book is consulted
    and no haircut applies. Otherwise the position is closed against the final book, which the
    seats on its side share (`liquidation_value`).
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
    the final book, shared with the other seats on its side (`liquidation_values`), or pays it at the fundamental in a settled market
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
