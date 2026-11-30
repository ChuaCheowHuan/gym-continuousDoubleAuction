"""The `rsi_learned_rule` gym-CDA extension: PPO with a learned policy objective.

PPO's policy term is one fixed function of the probability ratio `r` and the advantage `A`:
`min(r A, clip(r, 1-eps, 1+eps) A)`. This extension replaces it with a weighted sum of six such
features, the weights (`weights`) being the rule's parameters, meta-trained in this market by
`cda_rsi.learner.meta` (an LPG-style learned objective, Oh et al. 2020, kept linear so a learned
rule can be read):

    phi_1 = r A                         the unclipped surrogate
    phi_2 = clip(r) A                   the clipped surrogate alone
    phi_3 = min(r A, clip(r) A)         PPO's objective
    phi_4 = log(r) A                    the policy-gradient objective
    phi_5 = -(r - 1)^2 |A|              a trust-region penalty scaled by the advantage
    phi_6 = -(log r)^2                  a KL-like penalty

`weights = [0, 0, 1, 0, 0, 0]` (the default) is PPO exactly. The value loss, the entropy bonus,
the KL term, gym-CDA's MoE term and every metric stay PPO's: the extension adds
`mean(phi_3) - mean(w . phi)` to PPO's loss through gym-CDA's `_policy_value_loss` seam, which
cancels PPO's policy term and puts the learned one in its place. PPO only: under APPO or IMPALA
the batch carries no GAE advantages.
"""

from __future__ import annotations

import math
from typing import Any, Dict, List

NAME = "rsi_learned_rule"
VERSION = "0.1.0"

#: Feature names, in the order of `weights`.
FEATURES = ("ratio_adv", "clipped_adv", "ppo", "log_ratio_adv", "trust_region", "log_ratio_sq")

#: PPO's objective.
PPO_WEIGHTS: List[float] = [0.0, 0.0, 1.0, 0.0, 0.0, 0.0]

DEFAULTS: Dict[str, Any] = {
    "weights": list(PPO_WEIGHTS),
    # Which trainable modules use the learned objective; the others train with PPO's.
    "modules": None,
}


def validate(settings: Dict[str, Any], train_config) -> None:
    w = settings.get("weights")
    if not isinstance(w, (list, tuple)) or len(w) != len(FEATURES):
        raise ValueError(f"{NAME}: weights must be a list of {len(FEATURES)} numbers ({FEATURES})")
    if not all(isinstance(x, (int, float)) and math.isfinite(float(x)) for x in w):
        raise ValueError(f"{NAME}: weights must be finite numbers; got {w}")
    mods = settings.get("modules")
    if mods is not None and not isinstance(mods, (list, tuple)):
        raise ValueError(f"{NAME}: modules must be null (all) or a list of module ids")
    if getattr(train_config, "algorithm", "ppo") != "ppo":
        raise ValueError(f"{NAME}: PPO only")


def features(ratio, adv, clip_param: float):
    """The six per-sample features, stacked on the last axis."""
    import torch

    clipped = torch.clamp(ratio, 1.0 - clip_param, 1.0 + clip_param)
    log_r = torch.log(ratio.clamp_min(1e-8))
    return torch.stack(
        [
            ratio * adv,
            clipped * adv,
            torch.minimum(ratio * adv, clipped * adv),
            log_r * adv,
            -((ratio - 1.0) ** 2) * adv.abs(),
            -(log_r**2),
        ],
        dim=-1,
    )


class LearnedRuleLearnerMixin:
    """Swaps PPO's policy term for the learned one, on the selected modules."""

    def _policy_value_loss(self, *, module_id, config, batch, fwd_out):
        import torch
        from gym_continuousDoubleAuction.train.extensions import settings_for
        from ray.rllib.core.columns import Columns
        from ray.rllib.evaluation.postprocessing import Postprocessing

        loss = super()._policy_value_loss(
            module_id=module_id, config=config, batch=batch, fwd_out=fwd_out
        )
        s = settings_for(self.config.learner_config_dict, NAME)
        mods = s.get("modules")
        if mods is not None and module_id not in mods:
            return loss
        module = self.module[module_id].unwrapped()
        dist = module.get_train_action_dist_cls().from_logits(fwd_out[Columns.ACTION_DIST_INPUTS])
        ratio = torch.exp(dist.logp(batch[Columns.ACTIONS]) - batch[Columns.ACTION_LOGP])
        phi = features(ratio, batch[Postprocessing.ADVANTAGES], float(config.clip_param))
        w = torch.as_tensor(s["weights"], dtype=phi.dtype, device=phi.device)
        if Columns.LOSS_MASK in batch:
            mask = batch[Columns.LOSS_MASK]
            phi = phi[mask]
        learned = (phi * w).sum(-1).mean()
        ppo = phi[..., FEATURES.index("ppo")].mean()
        self.metrics.log_value((module_id, "learned_rule_objective"), learned.detach(), window=1)
        return loss + ppo - learned


def _extension():
    from gym_continuousDoubleAuction.train.extensions import Extension

    return Extension(
        name=NAME,
        version=VERSION,
        defaults=dict(DEFAULTS),
        validate=validate,
        learner_mixin=LearnedRuleLearnerMixin,
    )


EXTENSION = _extension()
