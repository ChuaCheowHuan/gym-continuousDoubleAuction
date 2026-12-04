"""The `rsi_mispricing` gym-CDA extension: an auxiliary head that predicts the mispricing.

Priority 5, option B of the priorities plan. In the simulator the label exists: the expected
settlement value given the hidden fundamental, minus the mid, in ticks (the same target as the
Priority 1 dataset). A supervised head on the actor's embedding, trained beside PPO's loss,
pushes the shared trunk toward what predicts the mispricing, which the agent's observation
reads at R² -0.56 today (docs/phase1.md). The head is never acted on and is not built on
env-runner (inference-only) modules; the policy still sees only its observation. JEPA, which
needs no label, is kept for real books, where no fundamental exists.

Pieces:

- `MispricingEnv` (env wrapper): writes the label into each agent's `info` after every
  `reset` and `step` (`LABEL`, and `VALID` = 0 where the market has no fundamental). It
  changes no space.
- `MispricingModule` (module mixin): `rsi_mispricing_head`, a linear map from the actor's
  embedding (the input of `pi`) to one number, written to `fwd_out[PRED]` on the train pass.
- `MispricingLabels` (Learner connector piece): the label of each row, read from the
  episode's infos, added to the batch beside the observations.
- `MispricingLearner` (Learner mixin): adds the piece to the Learner's connector, and
  `cost * mean((pred - label)^2)` over valid, unmasked rows to the policy loss.

Settings: `cost` (the loss weight) and `clip_ticks` (labels clipped to +-clip, so a jump does
not dominate a batch). PPO only, and a stateless encoder (the head reads one row's embedding).
"""

from __future__ import annotations

from typing import Any, Dict

import numpy as np

NAME = "rsi_mispricing"
VERSION = "0.1.0"

DEFAULTS: Dict[str, Any] = {
    # Weight of the auxiliary loss beside PPO's.
    "cost": 0.1,
    # Labels are clipped to +-clip_ticks before the squared error.
    "clip_ticks": 20.0,
}

#: Info keys the wrapper writes, and batch / fwd_out columns.
LABEL = "rsi_mispricing_ticks"
VALID = "rsi_mispricing_valid"
PRED = "rsi_mispricing_pred"
LOSS_KEY = "rsi_mispricing_loss"


def validate(settings: Dict[str, Any], train_config) -> None:
    if float(settings["cost"]) < 0:
        raise ValueError(f"{NAME}: cost must be >= 0")
    if float(settings["clip_ticks"]) <= 0:
        raise ValueError(f"{NAME}: clip_ticks must be > 0")
    enc = getattr(train_config, "encoder_type", "mlp")
    if enc == "lstm":
        raise ValueError(f"{NAME}: needs a stateless encoder (the head reads one row)")


def label(env) -> Dict[str, float]:
    """The mispricing now, in ticks, and whether the market has a fundamental at all."""
    from cda_rsi.baseline.public import mid_of

    exo = getattr(env, "exogenous", None)
    if exo is None:
        return {LABEL: 0.0, VALID: 0.0}
    value = exo.expected_settlement(env, exo.value)
    return {LABEL: float((value - mid_of(env)) / float(env.min_tick)), VALID: 1.0}


def _base_class():
    from ray.rllib.env.multi_agent_env import MultiAgentEnv

    return MultiAgentEnv


class MispricingEnv(_base_class()):  # type: ignore[misc]
    """Adds the label to every agent's info; see the module docstring."""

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

    def _tag(self, obs, infos):
        lab = label(self.env)
        infos = dict(infos)
        for agent in obs:
            infos[agent] = {**dict(infos.get(agent) or {}), **lab}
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
    return MispricingEnv(env, settings)


class MispricingModule:
    """Module mixin: the head, on the train pass only."""

    #: The head reads the actor embedding, so Continual Backprop resets its input weights with
    #: that trunk's units (gym-CDA `layout.trunk_outputs`).
    extra_trunk_heads = {
        "encoder": ("rsi_mispricing_head",),
        "actor_encoder": ("rsi_mispricing_head",),
    }

    _mp_on = False

    def setup(self):
        super().setup()
        if self.inference_only:
            return
        from torch import nn

        embed = next(m for m in self.pi.modules() if isinstance(m, nn.Linear)).in_features
        self.rsi_mispricing_head = nn.Linear(embed, 1)
        self._mp_emb = None
        self.pi.register_forward_pre_hook(self._mp_capture)
        self._mp_on = True

    def _mp_capture(self, _module, args):
        self._mp_emb = args[0]

    def get_non_inference_attributes(self):
        attrs = list(super().get_non_inference_attributes())
        return attrs + (["rsi_mispricing_head"] if self._mp_on else [])

    def _forward_train(self, batch, **kwargs):
        out = super()._forward_train(batch, **kwargs)
        if self._mp_on and self._mp_emb is not None:
            out[PRED] = self.rsi_mispricing_head(self._mp_emb).squeeze(-1)
            self._mp_emb = None
        return out


def _connector_base():
    from ray.rllib.connectors.connector_v2 import ConnectorV2

    return ConnectorV2


class MispricingLabels(_connector_base()):  # type: ignore[misc]
    """Adds each row's label and validity from the episode's infos (one per observation)."""

    def __call__(self, *, rl_module, batch, episodes, **kwargs):
        for sa_episode in self.single_agent_episode_iterator(
            episodes, agents_that_stepped_only=False
        ):
            n = len(sa_episode)
            infos = sa_episode.get_infos(slice(0, n))
            lab = [float((i or {}).get(LABEL, 0.0)) for i in infos]
            ok = [float((i or {}).get(VALID, 0.0)) for i in infos]
            self.add_n_batch_items(batch, LABEL, np.asarray(lab, np.float32), n, sa_episode)
            self.add_n_batch_items(batch, VALID, np.asarray(ok, np.float32), n, sa_episode)
        return batch


class MispricingLearner:
    """Learner mixin: labels in the batch, the auxiliary loss beside PPO's."""

    _mp_cost = None

    def build(self) -> None:
        super().build()
        from gym_continuousDoubleAuction.train.extensions import settings_for
        from ray.rllib.connectors.common import AddObservationsFromEpisodesToBatch

        s = settings_for(self.config.learner_config_dict, NAME)
        if not s:
            return
        self._mp_cost = float(s["cost"])
        self._mp_clip = float(s["clip_ticks"])
        # Right after the observations, so the labels are batched the way they are.
        self._learner_connector.insert_after(AddObservationsFromEpisodesToBatch, MispricingLabels())

    def _policy_value_loss(self, *, module_id, config, batch, fwd_out):
        loss = super()._policy_value_loss(
            module_id=module_id, config=config, batch=batch, fwd_out=fwd_out
        )
        if self._mp_cost is None or PRED not in fwd_out or LABEL not in batch:
            return loss
        import torch
        from ray.rllib.core.columns import Columns

        target = batch[LABEL].float().clamp(-self._mp_clip, self._mp_clip)
        weight = batch[VALID].float()
        if Columns.LOSS_MASK in batch:
            weight = weight * batch[Columns.LOSS_MASK].float()
        err = (fwd_out[PRED] - target) ** 2
        denom = weight.sum().clamp_min(1.0)
        mse = (err * weight).sum() / denom
        with torch.no_grad():
            var = (((target - (target * weight).sum() / denom) ** 2) * weight).sum() / denom
            r2 = 1.0 - mse / var.clamp_min(1e-8)
        self.metrics.log_value((module_id, LOSS_KEY), mse, window=1)
        self.metrics.log_value((module_id, "rsi_mispricing_r2"), r2, window=1)
        return loss + self._mp_cost * mse


def _extension():
    from gym_continuousDoubleAuction.train.extensions import Extension

    return Extension(
        name=NAME,
        version=VERSION,
        defaults=dict(DEFAULTS),
        validate=validate,
        learner_mixin=MispricingLearner,
        module_mixin=MispricingModule,
        env_wrapper=wrap,
    )


EXTENSION = _extension()
