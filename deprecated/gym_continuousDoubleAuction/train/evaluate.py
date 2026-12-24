"""Use a trained checkpoint: roll episodes with its policies, no learning.

    python -m gym_continuousDoubleAuction.train.evaluate \\
        --checkpoint results/chkpt/iter_00016 --episodes 4 --out eval.json

docs/29 S4-12: the repository could train a policy and could not *use* one.
Every consumer of a checkpoint was another training run (`--restore`) or the
probe harness, which reads latents. This rolls episodes the way the training
sampler does - the checkpoint's own `policy_mapping_fn` assigns modules to
agents, so the league's random baselines and champions play their parts - and
reports, per module, the return, the NAV change and the three activity
fractions, as the mean over episodes.

Two things it deliberately is not. It is not `Algorithm.evaluate()`: that spins
up RLlib's evaluation env runners with their own connectors and config, which
is the right tool for a metric inside a training loop and the wrong one for
"what does this policy do", where a plain env loop that the reader can step
through matters more. And it is not a benchmark: one checkpoint's numbers mean
something only against another checkpoint's on the same seeds, which is what
`--seed` pins.

Actions come from `forward_inference`: a module that emits `Columns.ACTIONS`
directly (the random baselines) is taken as is; one that emits distribution
inputs is sampled, or made deterministic with `--deterministic`, through the
module's own inference distribution class - the same path the env runner takes.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
import zlib
from collections import defaultdict
from typing import Any, Dict, List, Optional

import numpy as np

from gym_continuousDoubleAuction.config_loader import cli_default
from gym_continuousDoubleAuction.logging_setup import configure as configure_logging
from gym_continuousDoubleAuction.logging_setup import get_logger, merge_runtime_env

logger = get_logger("gym_continuousDoubleAuction.train.evaluate")

#: The per-agent activity counters summed over an episode.
ACTIVITY_FIELDS = (
    "is_pass_action",
    "num_rejected_step",
    "num_unmatched_step",
    "num_trades_step",
    "num_passive_fills_step",
)


def _cli(key):
    return cli_default("cda_evaluate", key)


def _unbatch(value):
    """First (only) row of a batched action, as plain Python / numpy."""
    if isinstance(value, dict):
        return {k: _unbatch(v) for k, v in value.items()}
    if hasattr(value, "detach"):
        value = value.detach().cpu().numpy()
    value = np.asarray(value)
    row = value[0] if value.ndim > 0 else value
    # Discrete components come back as 0-d ints; Box components keep their shape.
    return int(row) if row.ndim == 0 and np.issubdtype(row.dtype, np.integer) else row


def _step_batch(module, obs: np.ndarray, memory: Optional[dict]):
    """The one-step forward batch, and whether it carries a time rank.

    A stateful module (the `lstm` encoder) is trained on `(B, T, obs)` with a
    `STATE_IN` tree, which RLlib's connectors add and thread through. Here that
    is `(1, 1, obs)`, and the state lives in `memory["state"]`: the caller owns
    `memory`, keeps one per agent, and starts each episode with an empty one
    (issue #401). A stateless module takes `(1, obs)` and leaves `memory` alone.
    """
    import torch
    import tree
    from ray.rllib.core.columns import Columns

    x = torch.as_tensor(obs, dtype=torch.float32)
    if not module.is_stateful():
        return {Columns.OBS: x[None, :]}, False
    if memory is None:
        raise ValueError(
            "a stateful module needs `memory`: pass a dict per agent, empty at each episode start"
        )
    if "state" not in memory:
        memory["state"] = module.get_initial_state()
    state_in = tree.map_structure(lambda s: torch.as_tensor(s)[None], memory["state"])
    return {Columns.OBS: x[None, None, :], Columns.STATE_IN: state_in}, True


def act(
    module,
    obs: np.ndarray,
    deterministic: bool,
    normalize: bool,
    clip: bool,
    memory: Optional[dict] = None,
):
    """One agent's action from one module, the env-runner way.

    A PPO module's Box heads are Gaussians over a *normalised* range when the
    config's `normalize_actions` is on (RLlib's default), and the env runner's
    module-to-env connector unsquashes them into the space's bounds before
    `env.step`. Skipping that step hands the env a `size` outside [0, 1] on
    roughly half the samples, which the env clips to an end of the range - so
    the same unsquash (or clip, under `clip_actions`) is applied here. A module that
    emits `Columns.ACTIONS` directly, the random baselines, already samples
    inside the space.

    A stateful module needs `memory` (see `_step_batch`); its time rank of 1 is
    dropped from the outputs, so the rest is the stateless path.
    """
    import torch
    import tree
    from ray.rllib.core.columns import Columns
    from ray.rllib.utils.spaces.space_utils import (
        clip_action,
        get_base_struct_from_space,
        unsquash_action,
    )

    batch, timed = _step_batch(module, obs, memory)
    with torch.no_grad():
        out = module.forward_inference(batch)
    if timed:
        memory["state"] = tree.map_structure(lambda s: s[0], out.pop(Columns.STATE_OUT))
        out = {k: tree.map_structure(lambda v: v[:, 0], v) for k, v in out.items()}
    if Columns.ACTIONS in out:
        return _unbatch(out[Columns.ACTIONS])
    dist_cls = module.get_inference_action_dist_cls()
    dist = dist_cls.from_logits(out[Columns.ACTION_DIST_INPUTS])
    if deterministic:
        dist = dist.to_deterministic()
    action = _unbatch(dist.sample())
    struct = get_base_struct_from_space(module.action_space)
    if normalize:
        action = unsquash_action(action, struct)
    elif clip:
        action = clip_action(action, struct)
    return action


def seed_sampling(modules: Dict[str, Any], seed: int) -> None:
    """Seed everything an action is drawn from, so `--seed` makes sampling repeat.

    `--seed` pinned the env reset and the league's opponent draw, but a module's
    action comes from `dist.sample()` (torch's global RNG) or, for the random
    baselines, from `action_space.sample()` (the space's own generator), and
    neither was seeded: two runs with the same seed on one checkpoint gave
    different returns, so a comparison of two checkpoints could measure sampling
    noise (issue #243). Each module's space gets its own stream, derived from the
    seed and the module id so it does not depend on the order modules are listed.
    """
    import torch

    torch.manual_seed(seed)
    for module_id in sorted(modules):
        space = getattr(modules[module_id], "action_space", None)
        if space is not None:
            space.seed(
                int(
                    np.random.SeedSequence([seed, zlib.crc32(module_id.encode())]).generate_state(
                        1
                    )[0]
                )
            )


def apply_max_step(env_config: Dict[str, Any], max_step: Optional[int]) -> Dict[str, Any]:
    """`env_config` with `max_step` overridden the way the checkpoint's mode reads it.

    In `random` episode-length mode the env draws each episode's horizon from
    `[max_step_min, max_step_max]` and ignores `max_step`, so overriding
    `max_step` alone did nothing, silently (issue #263). Both bounds are set to
    the requested length there, which is what "evaluate for N steps" means.
    """
    config = dict(env_config)
    if not max_step:
        return config
    config["max_step"] = max_step
    if config.get("episode_length_mode") == "random":
        config["max_step_min"] = config["max_step_max"] = max_step
    return config


def _bankrupt(info: Optional[dict]) -> bool:
    """Whether a terminated agent's info says it went bankrupt (NAV at or below zero). An info
    with no NAV counts, as every termination did before the horizon became one (#506)."""
    if not info or "NAV" not in info:
        return True
    return float(info["NAV"]) <= 0


def roll_episode(
    algo, env, mapping_fn, episode_index: int, seed: Optional[int], deterministic: bool
) -> Dict[str, Any]:
    """Play one episode to termination or truncation; return its per-agent record."""
    obs, _ = env.reset(seed=None if seed is None else seed + episode_index)
    normalize = bool(getattr(algo.config, "normalize_actions", True))
    clip = bool(getattr(algo.config, "clip_actions", False))

    class _Episode:
        """What the mapping fn reads: an id. The league fn seeds its draw from it."""

        id_ = f"eval-{seed}-{episode_index}"

    assignment = {agent: str(mapping_fn(agent, _Episode())) for agent in env.possible_agents}
    modules = {mid: algo.get_module(mid) for mid in set(assignment.values())}
    if seed is not None:
        seed_sampling(modules, seed + episode_index)

    totals: Dict[str, Dict[str, float]] = {
        agent: {"return": 0.0, **{f: 0 for f in ACTIVITY_FIELDS}} for agent in env.possible_agents
    }
    last_info: Dict[str, dict] = {}
    steps = 0
    # Per agent, because an agent that terminates leaves the env: it is absent
    # from every later step's `terminateds`, so reading the last one reported a
    # mid-episode bankruptcy as "not terminated", and dividing its activity by
    # the whole episode's length understated every fraction.
    agent_steps = {agent: 0 for agent in env.possible_agents}
    terminated = set()
    # One recurrent state per agent, fresh each episode (issue #401).
    memory: Dict[str, dict] = {agent: {} for agent in env.possible_agents}
    while True:
        actions = {
            agent: act(
                modules[assignment[agent]],
                obs[agent],
                deterministic,
                normalize,
                clip,
                memory=memory[agent],
            )
            for agent in env.agents
        }
        obs, rewards, terminateds, truncateds, infos = env.step(actions)
        steps += 1
        for agent in actions:
            agent_steps[agent] += 1
        # A bankruptcy, not the horizon: since #506 the horizon terminates every agent still in
        # the episode, so only one whose NAV reached zero (the env's rule) counts as terminated.
        terminated.update(
            a
            for a, done in terminateds.items()
            if done and a != "__all__" and _bankrupt(infos.get(a))
        )
        for agent, reward in rewards.items():
            totals[agent]["return"] += float(reward)
        for agent, info in infos.items():
            last_info[agent] = info
            for field in ACTIVITY_FIELDS:
                totals[agent][field] += (
                    int(bool(info.get(field, 0)))
                    if field == "is_pass_action"
                    else int(info.get(field, 0) or 0)
                )
        if terminateds.get("__all__") or truncateds.get("__all__"):
            break

    agents = []
    for agent in env.possible_agents:
        info = last_info.get(agent, {})
        nav = float(info["NAV"]) if "NAV" in info else None
        played = agent_steps[agent] or 1
        agents.append(
            {
                "agent": agent,
                "module": assignment[agent],
                "return": totals[agent]["return"],
                "final_nav": nav,
                "nav_change_frac": (
                    None if nav is None else (nav - float(env.init_cash)) / float(env.init_cash)
                ),
                "num_trades": int(info.get("num_trades", 0) or 0),
                "pass_fraction": totals[agent]["is_pass_action"] / played,
                "rejection_fraction": totals[agent]["num_rejected_step"] / played,
                "unmatched_fraction": totals[agent]["num_unmatched_step"] / played,
                "passive_fill_share": (
                    totals[agent]["num_passive_fills_step"] / totals[agent]["num_trades_step"]
                    if totals[agent]["num_trades_step"]
                    else None
                ),
                "terminated": agent in terminated,
            }
        )
    return {"episode": episode_index, "steps": steps, "agents": agents}


def summarise(episodes: List[Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
    """Per module: mean over every (episode, agent) it played, plus the count."""
    by_module: Dict[str, List[dict]] = defaultdict(list)
    for ep in episodes:
        for row in ep["agents"]:
            by_module[row["module"]].append(row)
    out = {}
    for module, rows in sorted(by_module.items()):
        out[module] = {"agent_episodes": len(rows)}
        for key in (
            "return",
            "nav_change_frac",
            "num_trades",
            "pass_fraction",
            "rejection_fraction",
            "unmatched_fraction",
            "passive_fill_share",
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
        "pass",
        "rejected",
        "unmatched",
        "passive share",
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
                    f(s["pass_fraction"]),
                    f(s["rejection_fraction"]),
                    f(s["unmatched_fraction"]),
                    f(s["passive_fill_share"]),
                    str(s["terminated"]),
                ]
            )
            + " |"
        )
    return "\n".join(lines)


def evaluate(
    checkpoint: str,
    episodes: int,
    seed: Optional[int],
    deterministic: bool,
    env_overrides: Optional[dict] = None,
) -> Dict[str, Any]:
    """Restore `checkpoint`, roll `episodes`, return the full record."""
    from ray.rllib.algorithms.algorithm import Algorithm

    from gym_continuousDoubleAuction.envs.continuousDoubleAuction_env import (
        continuousDoubleAuctionEnv,
    )
    from gym_continuousDoubleAuction.envs.layout_version import check_layout_stamp
    from gym_continuousDoubleAuction.train import extensions
    from gym_continuousDoubleAuction.train.checkpoint import check_pickled_classes_load
    from gym_continuousDoubleAuction.train.train import (
        _read_league_state,
        check_python_version,
        register_env,
    )

    # Ray reads a bare relative path as a URI with no scheme and raises (#316).
    path = os.path.abspath(checkpoint)
    # The guards a training resume runs (build.py): a checkpoint from another
    # layout, or trained with an extension or class missing here, is named
    # before RLlib swallows the unpickle error and builds with no config (#336).
    sidecar = _read_league_state(path)
    # Before RLlib unpickles anything, not after: a 3.12 checkpoint under 3.13
    # can fail or crash the process rather than raise (#367).
    check_python_version(sidecar, path)
    check_layout_stamp(sidecar, path)
    extensions.check_installed(sidecar, path)
    check_pickled_classes_load(path)
    register_env(None)
    algo = Algorithm.from_checkpoint(path)
    try:
        env_overrides = dict(env_overrides or {})
        env_config = dict(algo.config.env_config)
        env_config = apply_max_step(env_config, env_overrides.pop("max_step", None))
        env_config.update(env_overrides)
        env_config["is_render"] = False
        env = continuousDoubleAuctionEnv(env_config)
        mapping_fn = algo.config.policy_mapping_fn
        started = time.time()
        records = [
            roll_episode(algo, env, mapping_fn, i, seed, deterministic) for i in range(episodes)
        ]
        summary = summarise(records)
        return {
            "checkpoint": os.path.abspath(checkpoint),
            "iteration": int(getattr(algo, "iteration", 0) or 0),
            "episodes": records,
            "summary": summary,
            "seed": seed,
            "deterministic": deterministic,
            "wall_time_s": time.time() - started,
        }
    finally:
        algo.stop()


def main(argv=None) -> int:
    p = argparse.ArgumentParser(
        description="Roll episodes with a trained checkpoint's policies and report what "
        "they do. See docs/26 section 26.10.",
    )
    p.add_argument(
        "--checkpoint",
        required=True,
        help="One iter_<n> directory. A checkpoint stores pickled code and RLlib "
        "unpickles it, so only load one you produced or trust.",
    )
    p.add_argument("--episodes", type=int, default=_cli("episodes"))
    p.add_argument(
        "--seed",
        type=int,
        default=_cli("seed"),
        help="Episode i is reset with seed + i, and torch and every module's action "
        "space are seeded from it too, so two checkpoints evaluated with the "
        "same seed see the same price anchors and opponent draws, and one "
        "checkpoint's sampled actions repeat.",
    )
    p.add_argument(
        "--deterministic",
        action="store_true",
        help="Take each distribution's mode instead of sampling it.",
    )
    p.add_argument("--max-step", type=int, default=None, help="Override the checkpoint's max_step.")
    p.add_argument(
        "--out", type=str, default=_cli("out"), help="Write the full record here as JSON."
    )
    p.add_argument("--log-level", type=str, default=_cli("log_level"))
    args = p.parse_args(argv)

    configure_logging(args.log_level, force=True)

    import ray

    from gym_continuousDoubleAuction.train.runtime import apply_env_vars

    apply_env_vars()
    ray.init(ignore_reinit_error=True, include_dashboard=False, runtime_env=merge_runtime_env())
    try:
        record = evaluate(
            args.checkpoint,
            args.episodes,
            args.seed,
            args.deterministic,
            env_overrides={"max_step": args.max_step} if args.max_step else None,
        )
    finally:
        ray.shutdown()

    logger.info(
        "evaluation of %s (iteration %s), %s episode(s)\n%s",
        record["checkpoint"],
        record["iteration"],
        args.episodes,
        render(record["summary"]),
    )
    if args.out:
        with open(args.out, "w") as fh:
            json.dump(record, fh, indent=2, default=str)
        logger.info("wrote %s", args.out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
