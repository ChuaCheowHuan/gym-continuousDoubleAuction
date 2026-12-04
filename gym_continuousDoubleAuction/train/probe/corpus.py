"""The observation stream a probe is scored on.

A probe needs `(observation, future)` pairs and nothing else - no rewards, no
actions, no policy. This module produces them from either of the two places
this repository already has observations:

  rollouts   Step the real env with uniformly-random agents, exactly as
             `CDA_rand` does, and keep the observation stream. Self-contained:
             it needs no prior training run, so a probe can be scored on a
             fresh clone.
  Parquet    Read what `episode_record` wrote during a real training run. The
             `obs` column is already there, one row per (episode, step, agent).

The two answer different questions and are not interchangeable. A book made by
uniformly-random agents does not look like a book made by a trained league -
different spreads, different depth, different arrival intensity - so an encoder
scored on random-agent data is being asked how well it represents a market it
will never see. Rollouts are the *default* because they always work; Parquet is
the one to use once a run exists.

One row per step, not one per agent
-----------------------------------
Both readers keep **one agent per (episode, step)**, and what that means changed
under them.

It used to be lossless: S1-2 meant every agent received the byte-identical
public book vector, so the other N-1 rows were exact duplicates and dropping
them removed nothing. That is no longer true - an observation now ends with a
per-agent private block, so the rows differ.

Keeping one is still the right default, for a reason that outlived the original
one. Every target these corpora are scored on is a **public book** quantity, so
N agents at the same step carry N identical targets over a shared book prefix.
Stacking them multiplies the apparent corpus by the agent count without adding
an independent observation of anything the targets measure, and puts N
near-identical rows across the probe's held-out split - which is the leak the
split exists to prevent.

What it costs is that only one agent's private state is represented. For the
probe that is free: private state is an input, never a target. For pretraining
it is a real if modest loss of variety, since the private block is part of what
the JEPA objective encodes - `per_agent=True` keeps every row for that case.

Episode boundaries
------------------
A target at `t+k` read across an episode boundary is the next episode's book,
which has an unrelated random price anchor. `episode_index` marks which episode
each row belongs to so `targets.horizon_mask` can drop those rows rather than
teaching the probe to predict a reset.
"""

from __future__ import annotations

import glob
import os
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Sequence

import numpy as np

from gym_continuousDoubleAuction.config_loader import cli_default
from gym_continuousDoubleAuction.logging_setup import get_logger
from gym_continuousDoubleAuction.train.model.encoders.obs_layout import ObsLayout

logger = get_logger(__name__)


def _cli(key):
    """A default for the probe CLI, from `config/cli_defaults.json`."""
    return cli_default("cda_probe", key)


@dataclass(frozen=True)
class ProbeCorpus:
    """An observation stream, plus which episode each row came from."""

    #: `(N, layout.flat_dim)` float32. Row `i` is the observation after `i`
    #: steps of its episode, oldest first, episodes concatenated.
    obs: np.ndarray

    #: `(N,)` int32. Rows sharing a value are one episode, in order.
    episode_index: np.ndarray

    #: How to read a row of `obs` as a (time, level, field) grid.
    layout: ObsLayout

    #: True when every agent's row was kept, so a step is several rows. Targets shift by rows,
    #: which is a step only with one row per step, so such a corpus is refused for scoring
    #: (`report.run`, #188).
    per_agent: bool = False

    def __post_init__(self):
        if self.obs.ndim != 2:
            raise ValueError(f"obs must be 2-D (N, flat_dim); got {self.obs.shape}.")
        if self.obs.shape[1] != self.layout.flat_dim:
            raise ValueError(
                f"obs is {self.obs.shape[1]} floats wide but the layout says "
                f"{self.layout.flat_dim}. The corpus and the encoder would "
                "disagree about what a row is."
            )
        if len(self.episode_index) != len(self.obs):
            raise ValueError(
                f"episode_index has {len(self.episode_index)} entries for "
                f"{len(self.obs)} observations."
            )

    def __len__(self) -> int:
        return len(self.obs)

    @property
    def num_episodes(self) -> int:
        return len(np.unique(self.episode_index)) if len(self) else 0

    @property
    def snapshots(self) -> np.ndarray:
        """`(N, snapshot_dim)` - the *newest* book frame of each observation.

        The stack is oldest-first, so row `i` here is the book as of step `i`.
        Every target is built from this, never from the older frames, which are
        earlier rows of this same array.

        Sliced against `book_flat_dim`, **not** off the end of the observation.
        An observation ends with the per-agent private block, so `[-snapshot_dim:]`
        would return the private tail plus a truncated final snapshot - every
        target then silently reading misaligned fields. That is the same failure
        mode as the `[-40:]` slicing [05](../../../docs/05_observation_space.md) §1
        records, which returned 38 book values and 2 scalars and still passed
        several assertions.
        """
        end = self.layout.book_flat_dim
        return self.obs[:, end - self.layout.snapshot_dim : end]

    def describe(self) -> str:
        return (
            f"{len(self)} observations over {self.num_episodes} episode(s), "
            f"{self.layout.n_hist}x{self.layout.snapshot_dim} book floats "
            f"+ {self.layout.private_dim} private = {self.layout.flat_dim} each"
        )


def from_rollouts(
    num_episodes: Optional[int] = None,
    max_step: Optional[int] = None,
    num_agents: Optional[int] = None,
    init_cash: Optional[int] = None,
    seed: Optional[int] = None,
    env_config: Optional[Dict[str, Any]] = None,
) -> ProbeCorpus:
    """Collect an observation stream by stepping the env with random agents.

    Any argument left as None is read from `config/cli_defaults.json` ->
    `cda_probe`.

    Args:
        num_episodes: How many episodes to run.
        max_step: Steps per episode, before truncation.
        num_agents: Traders in the market. Affects the book that gets made, not
            the corpus width: one agent's row is kept per step. The others
            differ only in their private tail, and every target is a public book
            quantity - see the module docstring.
        init_cash: Starting cash per trader. None leaves the key unset so
            `env_defaults.json` decides, which is the right layering - the
            probe does not own how much cash a trader starts with, and a
            fourth copy of that number could disagree with the other three.
            At 0 no order is ever approved and the book stays empty for the
            whole episode (S1-4), so a corpus collected at 0 is 100% empty
            books.
        seed: Base seed. Episode `e` uses `seed + e`, so episodes differ in
            their price anchor and action draw while the whole corpus stays
            reproducible. None means unseeded.
        env_config: The env settings to collect under, normally a training
            run's `TrainConfig.env_config`. A corpus is only valid input for
            modules trained on the same observation layout (`book_mode`,
            `n_hist`, ...), so a caller probing a run must pass that run's
            config. None leaves every setting to `env_defaults.json`. The
            explicit arguments above win over the same keys in it. The dict is
            copied, never modified.

    Returns:
        A `ProbeCorpus` of `num_episodes * (max_step + 1)` rows at most - the
        `+ 1` is the reset observation, which is a real book state and a valid
        probe input. Fewer if an episode terminates early.
    """
    # Imported here rather than at module scope: this is the only function in
    # the package that needs the env, and importing it at module scope would
    # make `--parquet`, `--help` and a target listing all pay for it.
    from gym_continuousDoubleAuction.envs.continuousDoubleAuction_env import (
        continuousDoubleAuctionEnv,
    )

    if num_episodes is None:
        num_episodes = _cli("num_episodes")
    if max_step is None:
        max_step = _cli("max_step")
    if num_agents is None:
        num_agents = _cli("num_agents")

    run_config = dict(env_config or {})
    run_config.update(
        {
            "num_of_agents": num_agents,
            "max_step": max_step,
            "is_render": False,
        }
    )
    if init_cash is not None:
        run_config["init_cash"] = init_cash
    env = continuousDoubleAuctionEnv(run_config)
    layout = ObsLayout.from_obs_space(
        env.get_observation_space(env.agents[0]), book_mode=env.book_mode, tape_dim=env.tape_dim
    )

    rows: List[np.ndarray] = []
    episodes: List[int] = []

    for episode in range(num_episodes):
        episode_seed = None if seed is None else int(seed) + episode
        observations, _ = env.reset(seed=episode_seed)
        if episode_seed is not None:
            for agent_id in env.agents:
                env.action_spaces[agent_id].seed(episode_seed)

        # One agent's stream. The others share its book prefix and differ only
        # in the private tail; see the module docstring on why that is the
        # default rather than a loss.
        keep = env.agents[0]
        rows.append(np.asarray(observations[keep], dtype=np.float32))
        episodes.append(episode)

        for _ in range(max_step):
            actions = {agent_id: env.action_spaces[agent_id].sample() for agent_id in env.agents}
            observations, _r, terminateds, truncateds, _i = env.step(actions)

            # A terminated agent drops out of the observation dict, so read
            # whichever agent is still present rather than assuming `keep` is.
            present = next(iter(observations), None)
            if present is not None:
                rows.append(np.asarray(observations[present], dtype=np.float32))
                episodes.append(episode)

            if terminateds.get("__all__", False) or truncateds.get("__all__", False):
                break

    corpus = ProbeCorpus(
        obs=np.stack(rows).astype(np.float32),
        episode_index=np.asarray(episodes, dtype=np.int32),
        layout=layout,
    )
    logger.info("rollout corpus: %s", corpus.describe())
    return corpus


def from_parquet(
    path: str,
    max_rows: Optional[int] = None,
    obs_column: str = "obs",
    per_agent: bool = False,
    book_mode: Optional[str] = None,
) -> ProbeCorpus:
    """Read an observation stream from `episode_record`'s Parquet output.

    Args:
        path: A `.parquet` file, or a directory searched recursively for them.
        max_rows: Stop after this many observations. None reads everything.
        obs_column: Column holding the flat observation.
        per_agent: Keep every agent's row rather than one per step. Off by
            default - see the module docstring: the rows differ only in their
            private tail, while every target is a public book quantity, so
            keeping all of them multiplies the corpus without adding an
            independent observation of anything scored and puts near-identical
            rows across the held-out split. Worth turning on for pretraining,
            where the private block is part of what the objective encodes.

    Returns:
        A `ProbeCorpus` in `(episode_id, step)` order.

    Raises:
        FileNotFoundError: if `path` matches no Parquet file.
        ValueError: if the files carry no usable observation.
    """
    import pyarrow.parquet as pq

    files = _parquet_files(path)
    if not files:
        raise FileNotFoundError(f"No .parquet file at or under {path!r}.")

    columns = [obs_column, "episode_id", "step", "agent_id"]
    seen = set()
    rows: List[np.ndarray] = []
    keys: List[str] = []
    steps: List[int] = []

    for file in files:
        table = pq.read_table(file, columns=columns)
        obs_col = table.column(obs_column).to_pylist()
        episode_col = table.column("episode_id").to_pylist()
        step_col = table.column("step").to_pylist()
        agent_col = table.column("agent_id").to_pylist()

        for obs, episode_id, step, agent_id in zip(obs_col, episode_col, step_col, agent_col):
            # `episode_record` writes an empty list when the observation was
            # not available for that row; those rows carry no probe input.
            if not obs:
                continue
            key = (episode_id, step, agent_id) if per_agent else (episode_id, step)
            if key in seen:
                continue
            seen.add(key)
            rows.append(np.asarray(obs, dtype=np.float32))
            keys.append(episode_id)
            steps.append(step)
            if max_rows is not None and len(rows) >= max_rows:
                break
        if max_rows is not None and len(rows) >= max_rows:
            break

    if not rows:
        raise ValueError(
            f"No usable observation in {len(files)} Parquet file(s) under "
            f"{path!r}. Was `episode_record` enabled for the run that wrote "
            "them?"
        )

    obs = np.stack(rows).astype(np.float32)
    layout = _layout_for_width(obs.shape[1], book_mode)

    # Group by episode, ordered by step within one. `episode_id` is a string,
    # so episodes are numbered by first appearance rather than sorted.
    episode_numbers = {}
    for episode_id in keys:
        episode_numbers.setdefault(episode_id, len(episode_numbers))
    episode_index = np.asarray([episode_numbers[k] for k in keys], dtype=np.int32)

    # Sorted by step within episode. With `per_agent` the agents at one step
    # keep whatever order the file had, which is fine - they share a step, so
    # nothing downstream distinguishes them by position.
    order = np.lexsort((np.asarray(steps), episode_index))
    corpus = ProbeCorpus(
        obs=obs[order],
        episode_index=episode_index[order],
        layout=layout,
        per_agent=per_agent,
    )
    logger.info("parquet corpus from %s file(s): %s", len(files), corpus.describe())
    return corpus


def _parquet_files(path: str) -> Sequence[str]:
    if os.path.isfile(path):
        return [path]
    return sorted(glob.glob(os.path.join(path, "**", "*.parquet"), recursive=True))


def _layout_for_width(flat_dim: int, book_mode: Optional[str] = None) -> ObsLayout:
    """`ObsLayout` for a bare width, with no observation space to ask.

    A Parquet file records the observation but not the space it came from, so
    the layout is rebuilt from the width against the current
    `tunable_constants.json`. A file written under a different `n_hist` still
    reads correctly; one written under a different `k_rows` raises, which is
    the right answer - its rows are not this encoder's inputs. A width that fits
    two book modes raises `AmbiguousObsLayout` unless `book_mode` names the one the
    run used (#187): the file does not say.
    """
    import gymnasium as gym

    return ObsLayout.from_obs_space(
        gym.spaces.Box(-np.inf, np.inf, shape=(flat_dim,), dtype=np.float32),
        book_mode=book_mode,
    )
