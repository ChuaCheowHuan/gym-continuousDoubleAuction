"""The `rsi_anchor` gym-CDA extension: a KL penalty that keeps PPO near the cloned rule.

Why (docs/l0.md, the D arms of 2026-12-06): the module cloned from the dial-market predictor
earned +0.081% on the panel's edge cells before any PPO update, and every D1 and D2 module after
1M steps of fine-tuning earned less (D1 +0.0045%, D2 +0.024%). The warm start carried the edge,
and fine-tuning gave most of it away. This term charges the policy for moving away from the clone:

    loss += coeff * mean over rows of KL(pi_clone(.|obs) || pi(.|obs))

summed over the action heads (RLlib's `TorchMultiDistribution.kl`), on the rows PPO itself trains
on (its loss mask). The reference is the warm-start module loaded once from its directory
(`module`), frozen, on the Learner's device. PPO can still move where the advantage pays for it;
it pays the KL for every step away from the clone, as in KL-regularised fine-tuning of a
pretrained policy.

Pieces: `AnchorLearner` (Learner mixin) loads the reference in `build` and adds the term in
`_policy_value_loss`, so the MoE and other extensions' terms stay. It logs `rsi_anchor_kl` per
module. No module mixin and no env wrapper.

`edge_only` (arm D4, 2026-12-06): D3 kept the clone's edge (+0.098% on the edge cells) and also
its losses in the markets with no information (-0.07% to -0.10% on every checkpoint, against a
0.01% margin): the anchor held the policy to the clone's trading everywhere. With `edge_only`
the KL counts only on rows from markets that have a hidden fundamental, read from the
`rsi_curriculum` wrapper's `rsi_regime_fundamental` info (`AnchorRows`, a Learner connector
piece, puts it in the batch), so PPO is free to learn to sit out where the predictor has no
edge. It logs `rsi_anchor_rows`, the share of trained rows the KL counted on. A row without the
info counts, as without `edge_only`.

Settings: `module` (the cloned module's directory, required), `coeff` (the weight), `edge_only`.
PPO only, a stateless encoder (the reference is run on single rows).
"""

from __future__ import annotations

import os
from typing import Any, Dict

NAME = "rsi_anchor"
VERSION = "0.2.0"

DEFAULTS: Dict[str, Any] = {
    # The cloned module's directory (warmstart's `clone/module`). Required.
    "module": "",
    # Weight of the mean KL(clone || policy) beside PPO's loss.
    "coeff": 0.2,
    # Count the KL only on rows from markets with a hidden fundamental (needs rsi_curriculum).
    "edge_only": False,
}

KL_KEY = "rsi_anchor_kl"
ROWS_KEY = "rsi_anchor_rows"
#: Batch column `AnchorRows` adds: 1.0 where the KL counts. Read from the curriculum's info key.
EDGE = "rsi_anchor_edge"


def validate(settings: Dict[str, Any], train_config) -> None:
    if float(settings["coeff"]) < 0:
        raise ValueError(f"{NAME}: coeff must be >= 0")
    path = str(settings["module"])
    if not path or not os.path.isdir(path):
        raise ValueError(f"{NAME}: module must be the cloned module's directory (got {path!r})")
    if not isinstance(settings["edge_only"], bool):
        raise ValueError(f"{NAME}: edge_only must be true or false")
    if getattr(train_config, "encoder_type", "mlp") == "lstm":
        raise ValueError(f"{NAME}: needs a stateless encoder (the reference runs on single rows)")


def anchor_kl(module, reference, batch, fwd_out):
    """Mean KL(reference || module) over the rows PPO trains on, and the per-row values.

    With an `EDGE` column in the batch, only its rows count (`edge_only`)."""
    import torch
    from ray.rllib.core.columns import Columns

    dist_cls = module.get_train_action_dist_cls()
    with torch.no_grad():
        ref_out = reference.forward_train(batch)
    ref = dist_cls.from_logits(ref_out[Columns.ACTION_DIST_INPUTS])
    cur = dist_cls.from_logits(fwd_out[Columns.ACTION_DIST_INPUTS])
    kl = torch.nan_to_num(ref.kl(cur), nan=0.0, posinf=0.0, neginf=0.0)
    mask = torch.ones_like(kl)
    if Columns.LOSS_MASK in batch:
        mask = mask * batch[Columns.LOSS_MASK].float()
    if EDGE in batch:
        mask = mask * batch[EDGE].float()
    return (kl * mask).sum() / mask.sum().clamp_min(1.0), kl


def _connector_base():
    from ray.rllib.connectors.connector_v2 import ConnectorV2

    return ConnectorV2


class AnchorRows(_connector_base()):  # type: ignore[misc]
    """Adds `EDGE` to the batch: each row's market has a fundamental (the curriculum's info)."""

    def __call__(self, *, rl_module, batch, episodes, **kwargs):
        import numpy as np

        from cda_rsi.curriculum.extension import FUNDAMENTAL

        for sa_episode in self.single_agent_episode_iterator(
            episodes, agents_that_stepped_only=False
        ):
            n = len(sa_episode)
            infos = sa_episode.get_infos(slice(0, n))
            edge = [float((i or {}).get(FUNDAMENTAL, 1.0)) for i in infos]
            self.add_n_batch_items(batch, EDGE, np.asarray(edge, np.float32), n, sa_episode)
        return batch


class AnchorLearner:
    """Learner mixin: the frozen clone, and the KL to it beside PPO's loss."""

    _anchor = None

    def build(self) -> None:
        super().build()
        from gym_continuousDoubleAuction.train.extensions import settings_for
        from ray.rllib.core.rl_module.rl_module import RLModule

        s = settings_for(self.config.learner_config_dict, NAME)
        if not s:
            return
        self._anchor_coeff = float(s["coeff"])
        if s.get("edge_only"):
            from ray.rllib.connectors.common import AddObservationsFromEpisodesToBatch

            # Right after the observations, so the column is batched the way they are.
            self._learner_connector.insert_after(AddObservationsFromEpisodesToBatch, AnchorRows())
        reference = RLModule.from_checkpoint(str(s["module"]))
        # The Learner's own device (the GPU when one is used); the league's frozen random
        # baselines are not torch modules, so the trainable modules' parameters are the fallback.
        device = getattr(self, "_device", None)
        if device is None:
            device = next(
                (
                    p.device
                    for mid in self.module.keys()
                    if hasattr(self.module[mid], "parameters")
                    for p in self.module[mid].parameters()
                ),
                None,
            )
        if device is not None:
            reference = reference.to(device)
        reference.eval()
        for p in reference.parameters():
            p.requires_grad_(False)
        self._anchor = reference

    def _policy_value_loss(self, *, module_id, config, batch, fwd_out):
        loss = super()._policy_value_loss(
            module_id=module_id, config=config, batch=batch, fwd_out=fwd_out
        )
        if self._anchor is None:
            return loss
        kl, _ = anchor_kl(self.module[module_id].unwrapped(), self._anchor, batch, fwd_out)
        self.metrics.log_value((module_id, KL_KEY), kl, window=1)
        if EDGE in batch:
            import torch

            from ray.rllib.core.columns import Columns

            with torch.no_grad():
                edge = batch[EDGE].float()
                live = batch[Columns.LOSS_MASK].float() if Columns.LOSS_MASK in batch else None
                share = (
                    edge.mean() if live is None else (edge * live).sum() / live.sum().clamp_min(1)
                )
            self.metrics.log_value((module_id, ROWS_KEY), share, window=1)
        return loss + self._anchor_coeff * kl


def _extension():
    from gym_continuousDoubleAuction.train.extensions import Extension

    return Extension(
        name=NAME,
        version=VERSION,
        defaults=dict(DEFAULTS),
        validate=validate,
        learner_mixin=AnchorLearner,
    )


EXTENSION = _extension()
