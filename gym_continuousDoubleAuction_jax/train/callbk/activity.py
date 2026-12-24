"""Per-episode statistics of a rollout: the counterpart of gym-CDA's `callbk/activity.py` and of the
per-module episode returns RLlib reports (`module_episode_returns_mean`).

gym-CDA fills these in `on_episode_step` / `on_episode_end` callbacks; here a trajectory is a set of
arrays, so the same sums are one `lax.scan` over it. A tally carries a running return and activity
count per (environment, seat) across iterations (an episode spans iterations, as in RLlib), and the
scan emits, at the step an episode ends, that episode's totals. `module_stats` then groups them by
the module that played the seat.

What is counted: the return (the sum of the rewards of the steps the seat was live), trades, orders
the exchange rejected, and modify/cancel actions that found no order (gym-CDA's `module_trades_per_
episode`, and the rejection and unmatched counters of its activity log). The reward-term variance
share, the markout metrics and the passive-fill share are not ported (register entry 53).
"""

from typing import Dict, List, NamedTuple, Optional

import jax
import jax.numpy as jnp
import numpy as np

from ..policy.policy_handler import policy_id
from ..rollout import RANDOM
from .league import MODULE_TRADES_METRIC  # noqa: F401  (gym-CDA's name for the trades metric)

ACTIVITY_NAMES = ("trades", "rejected", "unmatched")


class Tally(NamedTuple):
    """The running totals of the episode each (environment, seat) is in."""

    ret: jax.Array  # float64 [envs, seats]
    activity: jax.Array  # int64 [envs, seats, 3]
    whole: jax.Array  # bool [envs]: the tally has seen this episode from its start (issue #503)


class Ended(NamedTuple):
    """Totals of the episodes that ended, `[T, envs, seats]` (`ended` False elsewhere)."""

    ended: jax.Array  # bool [T, envs, seats]
    ret: jax.Array
    activity: jax.Array  # int64 [T, envs, seats, 3]
    module: jax.Array  # int32 [T, envs, seats]: who played the seat


def new_tally(n_envs: int, n_seats: int, whole=None) -> Tally:
    """Zero totals. `whole` says which environments are at the start of an episode (all, by
    default); the episode an environment is in when it is not is not reported when it ends."""
    whole = jnp.ones(n_envs, bool) if whole is None else jnp.asarray(whole, bool)
    return Tally(
        jnp.zeros((n_envs, n_seats), jnp.float64), jnp.zeros((n_envs, n_seats, 3), jnp.int64), whole
    )


@jax.jit
def finish(tally: Tally, traj):
    """Advance `tally` through `traj`; returns (tally, `Ended`)."""

    def body(carry, row):
        ret, act, whole = carry
        reward, reported, done, activity, module = row
        ret = ret + jnp.where(reported, reward, 0.0)
        act = act + jnp.where(reported[..., None], activity, 0).astype(jnp.int64)
        d = done[:, None]
        out = (jnp.broadcast_to(d & whole[:, None], ret.shape), ret, act, module)
        carry = (jnp.where(d, 0.0, ret), jnp.where(d[..., None], 0, act), whole | done)
        return carry, out

    rows = (traj.reward, traj.reported, traj.done, traj.activity, traj.module)
    init = (tally.ret, tally.activity, tally.whole)
    (ret, act, whole), (ended, e_ret, e_act, e_mod) = jax.lax.scan(body, init, rows)
    return Tally(ret, act, whole), Ended(ended, e_ret, e_act, e_mod)


def module_ids(n_trained: int, n_seats: int, store_slots: List[Optional[str]]):
    """`code -> module id` as a function of (code, seat): a trainable module is `policy_<code>`, a
    random seat is the baseline module of its seat (`policy_<seat>`), a champion slot is the id the
    store holds in it (None for a free slot)."""

    def name(code: int, seat: int) -> Optional[str]:
        if code == RANDOM:
            return policy_id(seat)
        if code < n_trained:
            return policy_id(code)
        return store_slots[code - n_trained]

    return name


def module_stats(ended: Ended, name) -> Dict[str, Dict[str, float]]:
    """Mean per episode, by module: `{module_id: {"return": ..., "trades": ..., "rejected": ...,
    "unmatched": ..., "episodes": n}}`. A module that finished no episode is absent."""
    mask = np.asarray(ended.ended)
    ret = np.asarray(ended.ret)[mask]
    act = np.asarray(ended.activity)[mask]
    mod = np.asarray(ended.module)[mask]
    seat = np.broadcast_to(np.arange(mask.shape[2]), mask.shape)[mask]
    groups: Dict[str, List[int]] = {}
    for i, (m, s) in enumerate(zip(mod, seat)):
        module_id = name(int(m), int(s))
        if module_id is not None:
            groups.setdefault(module_id, []).append(i)
    out = {}
    for module_id, idx in groups.items():
        idx = np.asarray(idx)
        row = {"return": float(ret[idx].mean()), "episodes": int(len(idx))}
        for k, label in enumerate(ACTIVITY_NAMES):
            row[label] = float(act[idx, k].mean())
        out[module_id] = row
    return out


def league_inputs(stats: Dict[str, Dict[str, float]], module_id_list):
    """What `League.assess` takes: `policy_returns` (a module that played no episode maps to None,
    so it is reported idle) and the env-runner results holding the trades per episode."""
    returns = {m: (stats[m]["return"] if m in stats else None) for m in module_id_list}
    trades = {m: stats[m]["trades"] for m in stats}
    return returns, {MODULE_TRADES_METRIC: trades}
