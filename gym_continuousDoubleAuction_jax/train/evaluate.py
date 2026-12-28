"""Play a trained league and report how each module did: the counterpart of gym-CDA's `train/evaluate.py`.

`roll_episode` plays one episode with every seat's module fixed (a trainable module, a frozen champion or
the random baseline) and returns one row per seat: its return, the change in NAV, trades, rejected and
unmatched actions, and whether it terminated. `summarise` averages rows per module and `render` prints the
table gym-CDA's does. With a recorder, every step of the episode is written to the episode record, which
is how the JAX run produces that data (a training rollout does not keep the info; register entry 53).
The restore of a checkpoint, the sampling-seed handling of RLlib modules and the `max_step` override of a
config are the driver's (`train.restore`, `RunConfig`).
"""

from collections import defaultdict
from typing import Any, Dict, List

import jax
import jax.numpy as jnp
import numpy as np

from ..envs.account import money
from . import rollout


def roll_episode(
    env,
    mcfg,
    params_stack,
    module_row,
    key,
    recorder=None,
    episode_id=None,
    module_name=None,
    iteration=None,
) -> Dict[str, Any]:
    """One episode with seat `i` played by `module_row[i]` (an index into `params_stack`, or
    `rollout.RANDOM`). Returns `{"steps": n, "agents": [row per seat]}`. `module_name(code, seat)`
    names a module for the report (`activity.module_ids`)."""
    n = env.cfg.n_agents
    a = env.cfg.action
    module = jnp.asarray(module_row, jnp.int32)[None, :]
    k_reset, key = jax.random.split(key)
    state, obs, _ = env.reset(k_reset)
    step = jax.jit(env.step)
    act = jax.jit(
        lambda o, k: rollout.act(mcfg, params_stack, o[None], module, k, a.size_low, a.size_high)
    )
    ret = np.zeros(n)
    counts = np.zeros((n, 3))
    nav0 = np.full(n, float(env.cfg.init_cash) / money.UNIT)
    terminated = np.zeros(n, bool)
    steps = 0
    last_nav = None
    for steps in range(1, 1_000_000):
        key, k_act, k_step = jax.random.split(key, 3)
        actions, _, _, _ = act(obs, k_act)
        sent = rollout.env_actions(a, mcfg.heads, actions, module)
        action = env.action_from({h: v[0] for h, v in sent.items()})
        state, out = step(state, action, k_step)
        reported = np.asarray(out.reported)
        ret += np.where(reported, np.asarray(out.reward), 0.0)
        info = out.info
        counts += np.where(
            reported[:, None],
            np.stack(
                [
                    np.asarray(x)[:n]
                    for x in (info.num_trades_step, info.num_rejected_step, info.num_unmatched_step)
                ],
                axis=1,
            ),
            0,
        )
        nav = np.asarray(info.nav)[:n]
        # a bankruptcy, not the horizon, which terminates every seat still in the episode (#506)
        terminated |= np.asarray(out.terminated) & (nav <= 0)
        last_nav = np.asarray(out.end_nav) / money.UNIT  # what the last step pays, not the mark
        if recorder is not None:
            from .episode_record import info_dicts  # noqa: PLC0415

            names = (
                None
                if module_name is None
                else {f"agent_{i}": module_name(int(module_row[i]), i) for i in range(n)}
            )
            recorder.record_step(
                episode_id if episode_id is not None else "eval",
                steps - 1,
                info_dicts(info, n),
                {f"agent_{i}": np.asarray(obs[i]) for i in range(n)},
                {f"agent_{i}": [actions[h][0][i] for h in actions] for i in range(n)},
                {f"agent_{i}": float(out.reward[i]) for i in range(n)},
                names,
                iteration,
            )
        obs = out.obs
        if bool(out.all_terminated) or bool(out.all_truncated):
            break
    if recorder is not None:
        recorder.finish_episode(episode_id if episode_id is not None else "eval")
    assert last_nav is not None  # the loop took at least one step
    rows = []
    for i in range(n):
        code = int(module_row[i])
        rows.append(
            {
                "agent": f"agent_{i}",
                "module": module_name(code, i) if module_name else str(code),
                "return": float(ret[i]),
                "nav_change_frac": float((last_nav[i] - nav0[i]) / nav0[i]) if nav0[i] else None,
                "num_trades": float(counts[i, 0]),
                "rejection_fraction": float(counts[i, 1] / steps),
                "unmatched_fraction": float(counts[i, 2] / steps),
                "terminated": bool(terminated[i]),
            }
        )
    return {"steps": steps, "agents": rows}


def summarise(episodes: List[Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
    """Per module: mean over every (episode, agent) it played, plus the count."""
    by_module: Dict[str, List[dict]] = defaultdict(list)
    for ep in episodes:
        for row in ep["agents"]:
            by_module[row["module"]].append(row)
    out: Dict[str, Dict[str, Any]] = {}
    for module, rows in sorted(by_module.items()):
        out[module] = {"agent_episodes": len(rows)}
        for key in (
            "return",
            "nav_change_frac",
            "num_trades",
            "rejection_fraction",
            "unmatched_fraction",
        ):
            values = [r[key] for r in rows if r[key] is not None]
            out[module][key] = float(np.mean(values)) if values else None
        out[module]["terminated"] = sum(1 for r in rows if r["terminated"])
    return out


def render(summary: Dict[str, Dict[str, Any]]) -> str:
    headers = [
        "module",
        "agent-eps",
        "return",
        "nav change",
        "trades",
        "rejected",
        "unmatched",
        "bankrupt",
    ]
    lines = ["| " + " | ".join(headers) + " |", "|" + "---|" * len(headers)]

    def f(v, spec=".3g"):
        return "-" if v is None else format(v, spec)

    for module, s in summary.items():
        lines.append(
            "| "
            + " | ".join(
                [
                    module,
                    str(s["agent_episodes"]),
                    f(s["return"]),
                    f(s["nav_change_frac"], ".2%"),
                    f(s["num_trades"], ".1f"),
                    f(s["rejection_fraction"]),
                    f(s["unmatched_fraction"]),
                    str(s["terminated"]),
                ]
            )
            + " |"
        )
    return "\n".join(lines)


def evaluate(
    env,
    mcfg,
    params_stack,
    module_row,
    n_episodes: int,
    key,
    recorder=None,
    module_name=None,
    iteration=None,
) -> Dict[str, Dict[str, Any]]:
    """Play `n_episodes` and summarise per module."""
    keys = jax.random.split(key, n_episodes)
    episodes = [
        roll_episode(
            env,
            mcfg,
            params_stack,
            module_row,
            keys[i],
            recorder,
            f"eval-{i}",
            module_name,
            iteration,
        )
        for i in range(n_episodes)
    ]
    return summarise(episodes)
