"""The `rsi_privileged` gym-CDA extension: a value function that sees the hidden fundamental.

Why (docs/l2_search.md, 2026-12-09): the dial edge pays late. Buying 10 lots at 50 when the
hidden value is 52 shows no reward until the mid drifts up or the episode settles, and the
per-episode noise is about three times the edge, so PPO's advantage for that trade is mostly
noise. A market-type check on 9 Dec showed the policy can see which market it is in from its
first observation; what it fails at is credit assignment. An asymmetric actor-critic gives the
critic, and only the critic, information the policy cannot have: here the settlement value it
expects and what the seat's position is worth against it. Better values give better advantages;
the policy still acts from the book and the tape alone (Huan's RL-only rule), and the critic is
not part of the inference module, so the evaluator scores exactly what it would without this.

Pieces:

- `PrivilegedEnv` (env wrapper): writes `K` numbers into each agent's info after every reset and
  step (`FEATURES`). Its name sorts after `rsi_curriculum`, so it sees the market the
  curriculum picked. In a market without a fundamental the first three are 0.
- `PrivilegedFeatures` (Learner connector piece): each row's features from the episode's infos,
  added to the batch beside the observations (before advantages are computed, so GAE's values
  see them).
- `PrivilegedModule` (module mixin): a zero-initialised linear map from the features to the input
  of `vf`, built on learner modules only. A fresh module's values equal the plain critic's until
  PPO moves the map.
- `PrivilegedLearner` (Learner mixin): adds the piece to the Learner's connector.

Features (`FEATURES`), each clipped, in the reward's scale where it has one:

1. `has_fundamental`: 1 in a market with a hidden fundamental, else 0.
2. `gap`: (expected settlement - mid) / tick / 10, clipped to +-2 (20 ticks).
3. `position_value`: net position x (expected settlement - mid) / starting NAV x 1000 (per
   mille of capital), clipped to +-5.
4. `exposure`: |net position| x mid / starting NAV x 100 (percent of capital), clipped to 0..5.
5. `time_left`: steps left / horizon.

PPO only (the critic is PPO's `vf`); a stateless encoder.
"""

from __future__ import annotations

from typing import Any, Dict, List

import numpy as np

NAME = "rsi_privileged"
VERSION = "0.1.0"

DEFAULTS: Dict[str, Any] = {}

FEATURES = ("has_fundamental", "gap", "position_value", "exposure", "time_left")
K = len(FEATURES)
#: Info key the wrapper writes (a list of K floats) and the batch column.
INFO = "rsi_privileged"
COLUMN = "rsi_privileged"


def validate(settings: Dict[str, Any], train_config) -> None:
    algo = getattr(train_config, "algorithm", "ppo") or "ppo"
    if str(algo).lower() != "ppo":
        raise ValueError(f"{NAME}: the privileged critic is PPO's value function; got {algo!r}")
    if getattr(train_config, "encoder_type", "mlp") == "lstm":
        raise ValueError(f"{NAME}: needs a stateless encoder")


def features(env, index: int) -> List[float]:
    """The K privileged numbers of seat `index` in gym-CDA env `env` (the base env)."""
    from cda_rsi.evaluator.baselines import mid_of

    trader = env.traders[index]
    nav0 = float(trader.acc.init_nav) or float(env.init_cash)
    pos = float(trader.acc.net_position)
    mid = float(mid_of(env))
    tick = float(env.min_tick)
    horizon = float(getattr(env, "episode_horizon", 0) or 0)
    t = float(getattr(env, "t_step", 0) or 0)
    left = max(0.0, horizon - t) / horizon if horizon > 0 else 0.0
    exposure = min(5.0, abs(pos) * mid / nav0 * 100.0) if nav0 > 0 else 0.0
    exo = getattr(env, "exogenous", None)
    if exo is None or mid <= 0:
        return [0.0, 0.0, 0.0, exposure, left]
    settle = float(exo.expected_settlement(env, float(exo.value)))
    gap = float(np.clip((settle - mid) / tick / 10.0, -2.0, 2.0))
    value = float(np.clip(pos * (settle - mid) / nav0 * 1000.0, -5.0, 5.0)) if nav0 > 0 else 0.0
    return [1.0, gap, value, exposure, left]


def _base_class():
    from ray.rllib.env.multi_agent_env import MultiAgentEnv

    return MultiAgentEnv


class PrivilegedEnv(_base_class()):  # type: ignore[misc]
    """Adds the privileged features to every agent's info."""

    def __init__(self, env, settings: Dict[str, Any]):
        super().__init__()
        self.env = env
        self._sync()

    def _sync(self):
        self.possible_agents = list(self.env.possible_agents)
        self.agents = list(getattr(self.env, "agents", self.possible_agents))
        self.observation_spaces = self.env.observation_spaces
        self.action_spaces = self.env.action_spaces
        self.observation_space = getattr(self.env, "observation_space", None)
        self.action_space = getattr(self.env, "action_space", None)

    def get_observation_space(self, agent_id):
        return self.env.get_observation_space(agent_id)

    def get_action_space(self, agent_id):
        return self.env.get_action_space(agent_id)

    def __getattr__(self, name):
        env = self.__dict__.get("env")
        if env is None or name.startswith("__"):
            raise AttributeError(name)
        return getattr(env, name)

    def _base(self):
        env = self.env
        while not hasattr(env, "traders") and hasattr(env, "env"):
            env = env.env
        return env

    def _tag(self, obs, infos):
        base = self._base()
        infos = dict(infos)
        for agent in obs:
            index = self.possible_agents.index(agent)
            infos[agent] = {**dict(infos.get(agent) or {}), INFO: features(base, index)}
        return infos

    def reset(self, *, seed=None, options=None):
        obs, infos = self.env.reset(seed=seed, options=options)
        self._sync()
        return obs, self._tag(obs, infos)

    def step(self, actions):
        obs, rewards, terminateds, truncateds, infos = self.env.step(actions)
        self.agents = list(getattr(self.env, "agents", self.possible_agents))
        return obs, rewards, terminateds, truncateds, self._tag(obs, infos)

    def close(self):
        if hasattr(self.env, "close"):
            self.env.close()


def wrap(env, settings: Dict[str, Any]):
    return PrivilegedEnv(env, settings)


def rows(infos) -> np.ndarray:
    """`(n, K)` features from a fragment's infos; a row without them is all zeros."""
    out = np.zeros((len(infos), K), dtype=np.float32)
    for i, info in enumerate(infos):
        f = (info or {}).get(INFO)
        if f is not None and len(f) == K:
            out[i] = np.asarray(f, dtype=np.float32)
    return out


class PrivilegedModule:
    """Module mixin: the features added to the input of `vf`, on learner modules only."""

    _pv_on = False

    def setup(self):
        super().setup()
        if self.inference_only or getattr(self, "vf", None) is None:
            return
        from torch import nn

        width = next(m for m in self.vf.modules() if isinstance(m, nn.Linear)).in_features
        self.rsi_privileged_vf = nn.Linear(K, width)
        nn.init.zeros_(self.rsi_privileged_vf.weight)
        nn.init.zeros_(self.rsi_privileged_vf.bias)
        self._pv_f = None
        self.vf.register_forward_pre_hook(self._pv_add)
        self.encoder.register_forward_pre_hook(self._pv_read)
        critic = getattr(self.encoder, "critic_encoder", None)
        if critic is not None:
            critic.register_forward_pre_hook(self._pv_read)
        self._pv_on = True

    def _pv_read(self, _module, args):
        batch = args[0]
        if isinstance(batch, dict):
            f = batch.get(COLUMN)
            self._pv_f = f.float() if f is not None else None

    def _pv_add(self, _module, args):
        if self._pv_f is None:
            return None
        x = args[0]
        f = self._pv_f.to(x.device)
        if f.shape[:-1] != x.shape[:-1]:
            return None
        return (x + self.rsi_privileged_vf(f),) + tuple(args[1:])

    def get_non_inference_attributes(self):
        attrs = list(super().get_non_inference_attributes())
        return attrs + (["rsi_privileged_vf"] if self._pv_on else [])


def _connector_base():
    from ray.rllib.connectors.connector_v2 import ConnectorV2

    return ConnectorV2


class PrivilegedFeatures(_connector_base()):  # type: ignore[misc]
    """Adds each row's privileged features, from the episode fragment's infos."""

    def __call__(self, *, rl_module, batch, episodes, **kwargs):
        for sa_episode in self.single_agent_episode_iterator(
            episodes, agents_that_stepped_only=False
        ):
            n = len(sa_episode)
            self.add_n_batch_items(
                batch, COLUMN, rows(sa_episode.get_infos(slice(0, n))), n, sa_episode
            )
        return batch


class PrivilegedLearner:
    """Learner mixin: the features in the batch, right after the observations."""

    def build(self) -> None:
        super().build()
        from ray.rllib.connectors.common import AddObservationsFromEpisodesToBatch

        # gym-CDA composes this mixin only when the extension is enabled.
        self._learner_connector.insert_after(
            AddObservationsFromEpisodesToBatch, PrivilegedFeatures()
        )


def _extension():
    from gym_continuousDoubleAuction.train.extensions import Extension

    return Extension(
        name=NAME,
        version=VERSION,
        defaults=dict(DEFAULTS),
        validate=validate,
        learner_mixin=PrivilegedLearner,
        module_mixin=PrivilegedModule,
        env_wrapper=wrap,
    )


EXTENSION = _extension()
