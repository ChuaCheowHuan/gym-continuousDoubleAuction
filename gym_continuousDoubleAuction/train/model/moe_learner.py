"""Carrying the MoE load-balancing loss from the encoder to the optimiser.

Two pieces, because nothing between them can see both ends:

  CDAPPOTorchRLModule - takes the stats the MoE encoder left behind and puts
                        them in `fwd_out`, which is the only channel from a
                        module's forward pass to the Learner's loss.
  CDAPPOTorchLearner  - adds `aux_loss_coeff * aux` to PPO's total loss, and
                        logs the per-expert routing fractions.

Why the module has to be involved at all: `ActorCriticEncoder._forward` returns
only `{ENCODER_OUT: {ACTOR, CRITIC}}` and discards every other key its inner
encoders produced, so an auxiliary term cannot simply be returned from the
encoder. See `TorchTransformerEncoder.take_moe_stats`.

Both are inert for every non-MoE encoder: `take_moe_stats` returns `None`, no
key is written, and the Learner adds nothing. So they can be wired
unconditionally rather than only for `moe_transformer`, which keeps one code
path instead of two.
"""

from __future__ import annotations

from typing import Any, Dict

import torch
from ray.rllib.algorithms.ppo.torch.ppo_torch_learner import PPOTorchLearner
from ray.rllib.algorithms.ppo.torch.default_ppo_torch_rl_module import (
    DefaultPPOTorchRLModule,
)
from ray.rllib.core.columns import Columns
from ray.rllib.utils.annotations import override

from gym_continuousDoubleAuction.train.model.action_dist import time_rank_safe
from gym_continuousDoubleAuction.train.model.action_mask import (
    masked_logits,
    slices_for,
)

#: `fwd_out` key holding the summed load-balancing loss.
MOE_AUX_LOSS = "moe_aux_loss"

#: `fwd_out` key holding per-expert routing fractions, averaged over blocks.
MOE_EXPERT_FRACTIONS = "moe_expert_fractions"

#: Metric names, logged per module by the Learner.
MOE_AUX_LOSS_KEY = "moe_aux_loss"
MOE_MAX_EXPERT_SHARE_KEY = "moe_max_expert_share"
MOE_MIN_EXPERT_SHARE_KEY = "moe_min_expert_share"


def _collect(encoder) -> Dict[str, Any]:
    """Take the MoE stats from whichever sub-encoders have any.

    The actor and critic are separate encoder instances unless
    `vf_share_layers`, and both route independently, so both contribute.

    Averaged over blocks, not summed, so `aux_loss_coeff` means the same thing
    whatever the stack looks like. Summing - which is what Switch Transformer
    does, and what this did first - makes the term scale with `num_layers` and
    *double* when `vf_share_layers` is false, because the critic's blocks route
    separately and count too. A coefficient tuned at `num_layers: 2` would then
    apply twice the balancing pressure at 4, silently, and comparing two MoE
    configs of different depths would confound depth with how hard the gate was
    being pushed - the same class of confound the per-encoder `lr` override
    exists to remove. The mean's floor is `top_k` regardless.
    """
    candidates = [
        getattr(encoder, name, None) for name in ("encoder", "actor_encoder", "critic_encoder")
    ]

    aux_terms = []
    fraction_terms = []
    for sub in candidates:
        take = getattr(sub, "take_moe_stats", None)
        if take is None:
            continue
        for block_stats in take() or []:
            aux_terms.append(block_stats["aux_loss"])
            fraction_terms.append(block_stats["expert_fractions"])

    if not aux_terms:
        return {}
    return {
        MOE_AUX_LOSS: torch.stack(aux_terms).mean(),
        MOE_EXPERT_FRACTIONS: torch.stack(fraction_terms).mean(dim=0),
    }


def discard_moe_stats(encoder) -> None:
    """Throw away the MoE stats an extra forward pass left on `encoder`'s sub-encoders.

    Part of the extension contract (docs/30 section 4): a Learner that runs a forward
    pass of its own (a target network, a second policy evaluation) calls this after it,
    so that pass's routing stats are not added to the next MoE load-balancing term. A
    no-op for every encoder that produces none. cda-discorl called the private
    `_collect` for this (cda_disco_rl #26).
    """
    _collect(encoder)


class CDAPPOTorchRLModule(DefaultPPOTorchRLModule):
    """The stock PPO module, plus the action mask and MoE stats.

    Two additions to its base. The observation's action mask (docs/06 section
    6) is applied to the category logits on every forward pass - inference,
    exploration and training alike, so the distribution the sampler draws from
    and the one the loss is computed on are the same masked distribution. And
    the MoE statistics are forwarded to the Learner; identical to the base for
    every encoder that produces none, which is all of them except
    `moe_transformer`.
    """

    _mask_slices = None

    @override(DefaultPPOTorchRLModule)
    def get_inference_action_dist_cls(self):
        # The exploration and train classes both delegate here. RLlib's
        # `logp` mis-shapes a stateful module's log-probability when two agents
        # share it in one step; see `action_dist`.
        return time_rank_safe(super().get_inference_action_dist_cls())

    def _apply_mask(self, batch, out):
        if self._mask_slices is None:
            self._mask_slices = slices_for(self.observation_space, self.action_space)
        obs_mask, cat = self._mask_slices
        if obs_mask is not None and Columns.OBS in batch:
            out[Columns.ACTION_DIST_INPUTS] = masked_logits(
                out[Columns.ACTION_DIST_INPUTS], batch[Columns.OBS], obs_mask, cat
            )
        return out

    @override(DefaultPPOTorchRLModule)
    def _forward(self, batch: Dict[str, Any], **kwargs) -> Dict[str, Any]:
        return self._apply_mask(batch, super()._forward(batch, **kwargs))

    @override(DefaultPPOTorchRLModule)
    def _forward_train(self, batch: Dict[str, Any], **kwargs) -> Dict[str, Any]:
        out = self._apply_mask(batch, super()._forward_train(batch, **kwargs))
        # Immediately after the encoder ran, so the stats are this batch's.
        out.update(_collect(self.encoder))
        return out


class CDALossMixin:
    """An algorithm's own loss plus the MoE load-balancing term.

    A mixin rather than a PPO subclass so that every algorithm in the
    `algorithm` menu (`train/algorithms.py`) carries the same term and the same
    `_policy_value_loss` seam: it sits ahead of the algorithm's torch Learner in
    the MRO, and `super()` reaches that Learner's loss.
    """

    def compute_loss_for_module(self, *, module_id, config, batch, fwd_out):
        total_loss = self._policy_value_loss(
            module_id=module_id, config=config, batch=batch, fwd_out=fwd_out
        )

        aux_loss = fwd_out.get(MOE_AUX_LOSS)
        if aux_loss is None:
            return total_loss

        coeff = self._aux_loss_coeff(module_id)
        fractions = fwd_out[MOE_EXPERT_FRACTIONS]
        self.metrics.log_dict(
            {
                MOE_AUX_LOSS_KEY: aux_loss,
                # A healthy mixture keeps these near top_k/num_experts -
                # 0.5 at the shipped top_k 2, num_experts 4, NOT 0.25.
                # `expert_fractions` scatters top_k ones per token, so it sums
                # to top_k rather than to 1; Switch Transformer's f_i is the
                # fraction of tokens *dispatched* and does sum to 1, which is
                # where the confusion came from. This note and the one in
                # train_config.json both said 1/num_experts, which reads a
                # perfectly healthy mixture as collapsed. Max drifting
                # towards 1 and min towards 0 is expert collapse, which is
                # otherwise invisible: a collapsed MoE and a working one have
                # identical losses and identical throughput.
                MOE_MAX_EXPERT_SHARE_KEY: fractions.max(),
                MOE_MIN_EXPERT_SHARE_KEY: fractions.min(),
            },
            key=module_id,
            window=1,
        )
        return total_loss + coeff * aux_loss

    def _policy_value_loss(self, *, module_id, config, batch, fwd_out):
        """The algorithm's own policy, value and entropy loss, before any auxiliary term.

        The seam an extension that *replaces* PPO's loss overrides (docs/30
        section 4). Overriding `compute_loss_for_module` instead would drop the
        MoE term added above and, because `CDAJEPALearner` reaches this class
        through `super()`, the JEPA term too.
        """
        return super().compute_loss_for_module(
            module_id=module_id, config=config, batch=batch, fwd_out=fwd_out
        )

    def _aux_loss_coeff(self, module_id) -> float:
        """The module's own `aux_loss_coeff`, read from its encoder config.

        Off the module rather than the algorithm config because it is an
        encoder-level knob, and because in a league different modules could in
        principle carry different encoders.
        """
        encoder = getattr(self.module[module_id], "encoder", None)
        for name in ("encoder", "actor_encoder", "critic_encoder"):
            sub = getattr(encoder, name, None)
            coeff = getattr(getattr(sub, "config", None), "aux_loss_coeff", None)
            if coeff is not None:
                return coeff
        raise ValueError(
            f"Module {module_id!r} produced an MoE auxiliary loss but no "
            "encoder config carrying `aux_loss_coeff`. The loss term would be "
            "silently unweighted."
        )


class CDAPPOTorchLearner(CDALossMixin, PPOTorchLearner):
    """PPO's loss plus the MoE load-balancing term (`CDALossMixin`)."""
