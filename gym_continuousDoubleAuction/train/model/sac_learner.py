"""Hybrid-action SAC: the module and Learner for `algorithm: "sac"` (docs/32 section 6).

RLlib's SAC takes one `Box` or one `Discrete` action space. gym-CDA's action is a
`Dict` of four `Discrete` heads (`category`, `price`, `price_offset`,
`order_slot`) and one `Box` (`size`), so neither of RLlib's two SAC losses
applies. This is the parameterised-action SAC of Delalleau et al. (2019,
"Discrete and Continuous Action Representation for Practical RL in Video
Games") on RLlib's SAC algorithm (replay buffer, target networks, learned
temperature):

* **Policy.** One MLP trunk, one linear head whose output is the flat
  `ACTION_DIST_INPUTS` of the `Dict`: the logits of every `Discrete` head and a
  mean and log-std for `size`. The env runners sample it as categoricals and a
  tanh-squashed Gaussian on [-1, 1], which RLlib's action normalisation maps
  onto `size`'s bounds, as it does for PPO's Gaussian. The category logits are
  masked by the observation's action mask (`action_mask.masked_logits`), on
  every pass.
* **Critics.** Twin Q-networks over the observation and the whole action: each
  `Discrete` head one-hot, `size` as its normalised value.
* **The actor's gradient.** `size` is reparameterised; each `Discrete` head is a
  straight-through Gumbel-softmax sample, so the critic's gradient reaches its
  logits through the one-hot it was fed.
* **Entropy.** Each `Discrete` head's exact entropy, plus `size`'s sampled
  log-probability with the tanh correction: one temperature over the sum. The
  "auto" target is half the largest discrete entropy minus one nat per
  continuous dimension (`target_entropy_for`).

With those, RLlib's continuous SAC loss (`_compute_loss_for_module_continuous`)
applies unchanged: it reads only Q predictions, the target's next-state value
and the log-probabilities this module computes. The module refuses a recurrent
or custom encoder (TrainConfig refuses it first); it builds its own MLPs from
`fcnet_hiddens` and `fcnet_activation`.
"""

from __future__ import annotations

from typing import Any, Dict, List, Tuple

import gymnasium as gym
import numpy as np
import torch
import torch.nn as nn
import torch.nn.functional as F
from ray.rllib.algorithms.sac import SACConfig
from ray.rllib.algorithms.sac.sac_learner import QF_PREDS, QF_TWIN_PREDS
from ray.rllib.algorithms.sac.torch.sac_torch_learner import SACTorchLearner
from ray.rllib.core.columns import Columns
from ray.rllib.core.distribution.torch.torch_distribution import (
    TorchCategorical,
    TorchMultiDistribution,
    TorchSquashedGaussian,
)
from ray.rllib.core.learner.utils import make_target_network
from ray.rllib.core.rl_module.apis import InferenceOnlyAPI, QNetAPI, TargetNetworkAPI
from ray.rllib.core.rl_module.multi_rl_module import MultiRLModuleSpec
from ray.rllib.core.rl_module.rl_module import RLModule, RLModuleSpec
from ray.rllib.core.rl_module.torch.torch_rl_module import TorchRLModule
from ray.rllib.utils.annotations import override

from gym_continuousDoubleAuction.train.model.action_mask import masked_logits, slices_for

#: Bounds on `size`'s log-std, as RLlib's SAC and most SAC implementations use.
LOG_STD_MIN, LOG_STD_MAX = -20.0, 2.0
#: Keeps the tanh correction's log finite at the edges.
_TANH_EPS = 1e-6

_ACTIVATIONS = {"tanh": nn.Tanh, "relu": nn.ReLU, "swish": nn.SiLU, "silu": nn.SiLU, "elu": nn.ELU}


def heads_of(action_space: gym.spaces.Dict) -> List[Tuple[str, str, int]]:
    """`(name, "discrete" | "box", size)` per component, in the Dict's order.

    The order is the one RLlib flattens a Dict in and `category_logit_slice`
    reads, so the flat logits line up with both.
    """
    if not isinstance(action_space, gym.spaces.Dict):
        raise TypeError(f"hybrid SAC needs a Dict action space; got {action_space!r}")
    out = []
    for name, space in action_space.spaces.items():
        if isinstance(space, gym.spaces.Discrete):
            out.append((name, "discrete", int(space.n)))
        elif isinstance(space, gym.spaces.Box):
            out.append((name, "box", int(np.prod(space.shape))))
        else:
            raise TypeError(f"action component {name!r}: unsupported space {space!r}")
    return out


def target_entropy_for(action_space: gym.spaces.Dict) -> float:
    """The "auto" target entropy: half the discrete heads' largest entropy, minus
    one nat per continuous dimension (RLlib's rule for a Box)."""
    discrete = sum(np.log(n) for _, kind, n in heads_of(action_space) if kind == "discrete")
    box = sum(n for _, kind, n in heads_of(action_space) if kind == "box")
    return float(0.5 * discrete - box)


def _mlp(in_dim: int, hiddens, activation: str) -> nn.Sequential:
    act = _ACTIVATIONS[activation]
    layers: List[nn.Module] = []
    for h in hiddens:
        layers += [nn.Linear(in_dim, h), act()]
        in_dim = h
    return nn.Sequential(*layers)


class CDASACTorchRLModule(TorchRLModule, InferenceOnlyAPI, TargetNetworkAPI, QNetAPI):
    """Policy and twin critics for hybrid-action SAC; see the module docstring.

    The attribute names (`pi_encoder`, `pi`, `qf_encoder`, `qf`, `qf_twin_*`)
    are the ones RLlib's `SACTorchLearner` builds its optimisers from.
    """

    _mask_slices = None

    @override(RLModule)
    def setup(self):
        cfg = dict(self.model_config or {})
        if "fcnet_hiddens" not in cfg or "fcnet_activation" not in cfg:
            # A module RLlib builds from its default spec (a champion on restore)
            # gets the run's configured network, from the `ppo` group.
            from gym_continuousDoubleAuction.train.model.model_handler import default_model_config

            defaults = default_model_config()
            cfg.setdefault("fcnet_hiddens", defaults.fcnet_hiddens)
            cfg.setdefault("fcnet_activation", defaults.fcnet_activation)
        hiddens = list(cfg["fcnet_hiddens"])
        activation = cfg["fcnet_activation"]
        self.twin_q = bool(cfg.get("twin_q", True))
        self._heads = heads_of(self.action_space)
        self._widths = [n if kind == "discrete" else 2 * n for _, kind, n in self._heads]
        obs_dim = int(np.prod(self.observation_space.shape))
        act_dim = sum(n for _, _, n in self._heads)

        self.pi_encoder = _mlp(obs_dim, hiddens, activation)
        self.pi = nn.Linear(hiddens[-1], sum(self._widths))
        if not self.inference_only:
            self.qf_encoder = _mlp(obs_dim + act_dim, hiddens, activation)
            self.qf = nn.Linear(hiddens[-1], 1)
            if self.twin_q:
                self.qf_twin_encoder = _mlp(obs_dim + act_dim, hiddens, activation)
                self.qf_twin = nn.Linear(hiddens[-1], 1)

    # ------------------------------------------------------------------ RLlib APIs

    @override(TargetNetworkAPI)
    def make_target_networks(self):
        self.target_qf_encoder = make_target_network(self.qf_encoder)
        self.target_qf = make_target_network(self.qf)
        if self.twin_q:
            self.target_qf_twin_encoder = make_target_network(self.qf_twin_encoder)
            self.target_qf_twin = make_target_network(self.qf_twin)

    @override(TargetNetworkAPI)
    def get_target_network_pairs(self):
        pairs = [(self.qf_encoder, self.target_qf_encoder), (self.qf, self.target_qf)]
        if self.twin_q:
            pairs += [
                (self.qf_twin_encoder, self.target_qf_twin_encoder),
                (self.qf_twin, self.target_qf_twin),
            ]
        return pairs

    @override(InferenceOnlyAPI)
    def get_non_inference_attributes(self) -> List[str]:
        out = ["qf_encoder", "qf", "target_qf_encoder", "target_qf"]
        if self.twin_q:
            out += ["qf_twin_encoder", "qf_twin", "target_qf_twin_encoder", "target_qf_twin"]
        return out

    @override(RLModule)
    def get_initial_state(self) -> dict:
        return {}

    def _dist_cls(self):
        children = {
            name: (TorchCategorical if kind == "discrete" else TorchSquashedGaussian)
            for name, kind, _ in self._heads
        }
        return TorchMultiDistribution.get_partial_dist_cls(
            space=self.action_space,
            child_distribution_cls_struct=children,
            input_lens=list(self._widths),
        )

    @override(RLModule)
    def get_inference_action_dist_cls(self):
        return self._dist_cls()

    @override(RLModule)
    def get_exploration_action_dist_cls(self):
        return self._dist_cls()

    @override(RLModule)
    def get_train_action_dist_cls(self):
        return self._dist_cls()

    # ------------------------------------------------------------------ forward passes

    def _logits(self, obs: torch.Tensor) -> torch.Tensor:
        """The flat, masked `ACTION_DIST_INPUTS` for `obs`."""
        out = self.pi(self.pi_encoder(obs))
        if self._mask_slices is None:
            self._mask_slices = slices_for(self.observation_space, self.action_space)
        obs_mask, cat = self._mask_slices
        if obs_mask is not None:
            out = masked_logits(out, obs, obs_mask, cat)
        return out

    @override(RLModule)
    def _forward_inference(self, batch: Dict[str, Any], **kwargs) -> Dict[str, Any]:
        return {Columns.ACTION_DIST_INPUTS: self._logits(batch[Columns.OBS])}

    @override(RLModule)
    def _forward_exploration(self, batch: Dict[str, Any], **kwargs) -> Dict[str, Any]:
        return self._forward_inference(batch)

    def encode_actions(self, actions: Dict[str, torch.Tensor]) -> torch.Tensor:
        """A replayed action as the critics read it: one-hots and `size` in [-1, 1]."""
        parts = []
        for name, kind, n in self._heads:
            a = actions[name]
            if kind == "discrete":
                parts.append(F.one_hot(a.long().reshape(-1), n).to(torch.float32))
            else:
                parts.append(a.to(torch.float32).reshape(-1, n).clamp(-1.0, 1.0))
        return torch.cat(parts, dim=-1)

    def sample_with_entropy(self, logits: torch.Tensor) -> Tuple[torch.Tensor, torch.Tensor]:
        """`(encoded action, log-probability)` with gradients for the actor.

        Each discrete head: a straight-through Gumbel-softmax one-hot, and its
        exact negative entropy as the log-probability term. `size`: a
        reparameterised tanh-Gaussian sample and its log-density.
        """
        parts, logp = [], torch.zeros(logits.shape[0], device=logits.device)
        for (_, kind, _n), chunk in zip(self._heads, torch.split(logits, self._widths, dim=-1)):
            if kind == "discrete":
                log_p = F.log_softmax(chunk, dim=-1)
                parts.append(F.gumbel_softmax(chunk, tau=1.0, hard=True))
                logp = logp + (log_p.exp() * log_p).sum(-1)
            else:
                mean, log_std = torch.chunk(chunk, 2, dim=-1)
                std = log_std.clamp(LOG_STD_MIN, LOG_STD_MAX).exp()
                normal = torch.distributions.Normal(mean, std)
                u = normal.rsample()
                a = torch.tanh(u)
                parts.append(a)
                logp = logp + (normal.log_prob(u) - torch.log(1.0 - a.pow(2) + _TANH_EPS)).sum(-1)
        return torch.cat(parts, dim=-1), logp

    def _q(self, obs, action_enc, encoder, head) -> torch.Tensor:
        return head(encoder(torch.cat([obs, action_enc], dim=-1))).squeeze(-1)

    @override(QNetAPI)
    def compute_q_values(self, batch: Dict[str, Any]) -> torch.Tensor:
        obs, enc = batch[Columns.OBS], batch["action_enc"]
        q = self._q(obs, enc, self.qf_encoder, self.qf)
        if self.twin_q:
            q = torch.min(q, self._q(obs, enc, self.qf_twin_encoder, self.qf_twin))
        return q

    @override(TargetNetworkAPI)
    def forward_target(self, batch: Dict[str, Any]) -> torch.Tensor:
        obs, enc = batch[Columns.OBS], batch["action_enc"]
        q = self._q(obs, enc, self.target_qf_encoder, self.target_qf)
        if self.twin_q:
            q = torch.min(q, self._q(obs, enc, self.target_qf_twin_encoder, self.target_qf_twin))
        return q

    @override(RLModule)
    def _forward_train(self, batch: Dict[str, Any], **kwargs) -> Dict[str, Any]:
        """The keys RLlib's continuous SAC loss reads, for the hybrid action."""
        obs, next_obs = batch[Columns.OBS], batch[Columns.NEXT_OBS]
        out: Dict[str, Any] = {}

        replayed = self.encode_actions(batch[Columns.ACTIONS])
        out[QF_PREDS] = self._q(obs, replayed, self.qf_encoder, self.qf)
        if self.twin_q:
            out[QF_TWIN_PREDS] = self._q(obs, replayed, self.qf_twin_encoder, self.qf_twin)

        logits = self._logits(obs)
        out[Columns.ACTION_DIST_INPUTS] = logits
        enc, logp = self.sample_with_entropy(logits)
        out["logp_resampled"] = logp

        # The actor's critic value: gradients reach the policy only, as in RLlib's
        # own continuous SAC module.
        critics = [self.qf_encoder, self.qf] + (
            [self.qf_twin_encoder, self.qf_twin] if self.twin_q else []
        )
        params = [p for m in critics for p in m.parameters()]
        for p in params:
            p.requires_grad_(False)
        out["q_curr"] = self.compute_q_values({Columns.OBS: obs, "action_enc": enc})
        for p in params:
            p.requires_grad_(True)

        with torch.no_grad():
            enc_next, logp_next = self.sample_with_entropy(self._logits(next_obs))
            out["logp_next_resampled"] = logp_next
            out["q_target_next"] = self.forward_target(
                {Columns.OBS: next_obs, "action_enc": enc_next}
            )
        return out


class CDASACTorchLearner(SACTorchLearner):
    """RLlib's SAC Learner, with the hybrid action's loss and target entropy."""

    @override(SACTorchLearner)
    def compute_loss_for_module(self, *, module_id, config, batch, fwd_out):
        # The module puts the hybrid action's terms under the continuous loss's keys.
        return self._compute_loss_for_module_continuous(
            module_id=module_id, config=config, batch=batch, fwd_out=fwd_out
        )

    def _get_target_entropy(self, module_id):
        target = self.config.get_config_for_module(module_id).target_entropy
        if target is None or target == "auto":
            return target_entropy_for(self._module_spec.module_specs[module_id].action_space)
        return target


class CDASACConfig(SACConfig):
    """RLlib's SACConfig, whose default module is the hybrid one.

    RLlib fills in the default module for any module ID the config's spec does not
    name, which is what a restore does for the league's champions (added with
    `add_module` after the config was built). RLlib's own SAC module refuses the
    `Dict` action space, so the default here is `CDASACTorchRLModule` with a
    trainable module's network settings.
    """

    @override(SACConfig)
    def get_default_rl_module_spec(self):
        spec = self._rl_module_spec
        if isinstance(spec, MultiRLModuleSpec):
            for module_spec in spec.rl_module_specs.values():
                if module_spec.module_class is CDASACTorchRLModule:
                    return RLModuleSpec(
                        module_class=CDASACTorchRLModule, model_config=module_spec.model_config
                    )
        return RLModuleSpec(module_class=CDASACTorchRLModule)
