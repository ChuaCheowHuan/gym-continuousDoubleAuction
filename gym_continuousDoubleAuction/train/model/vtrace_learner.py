"""The IMPALA and APPO Learners and the APPO module, for the `algorithm` menu (docs/32).

PPO's pieces live in `moe_learner`; these are the same additions on RLlib's
V-trace algorithms, so a run that switches `algorithm` keeps the action mask, the
MoE load-balancing term and the `_policy_value_loss` seam extensions override:

  CDAIMPALATorchLearner  IMPALA's loss + `CDALossMixin`. IMPALA needs only the
                         value function, so it trains `CDAPPOTorchRLModule`.
  CDAAPPOTorchLearner    APPO's loss + `CDALossMixin`.
  CDAAPPOTorchRLModule   `CDAPPOTorchRLModule` plus APPO's target networks. The
                         target network's logits are masked like the live ones:
                         APPO feeds their log-probabilities into V-trace, and an
                         unmasked target would put probability on actions the
                         sampler could never take, so every ratio would be off.
"""

from __future__ import annotations

from typing import Any, Dict

from ray.rllib.algorithms.appo.default_appo_rl_module import DefaultAPPORLModule
from ray.rllib.algorithms.appo.torch.appo_torch_learner import APPOTorchLearner
from ray.rllib.algorithms.appo.torch.default_appo_torch_rl_module import (
    DefaultAPPOTorchRLModule,
)
from ray.rllib.algorithms.impala.torch.impala_torch_learner import IMPALATorchLearner
from ray.rllib.core.rl_module.apis.target_network_api import TARGET_NETWORK_ACTION_DIST_INPUTS
from ray.rllib.core.columns import Columns
from ray.rllib.utils.annotations import override

from gym_continuousDoubleAuction.train.model.action_mask import masked_logits, slices_for
from gym_continuousDoubleAuction.train.model.moe_learner import (
    CDALossMixin,
    CDAPPOTorchRLModule,
)


class CDAIMPALATorchLearner(CDALossMixin, IMPALATorchLearner):
    """IMPALA's V-trace loss plus the MoE load-balancing term."""


class CDAAPPOTorchLearner(CDALossMixin, APPOTorchLearner):
    """APPO's clipped V-trace loss plus the MoE load-balancing term."""


class CDAAPPOTorchRLModule(CDAPPOTorchRLModule, DefaultAPPOTorchRLModule):
    """The mask-aware module with APPO's target networks.

    The MRO is CDAPPOTorchRLModule -> DefaultAPPOTorchRLModule ->
    DefaultPPOTorchRLModule, so `_forward` and `_forward_train` mask as they do
    under PPO and the target-network API comes from APPO's own module.
    """

    @override(DefaultAPPORLModule)
    def forward_target(self, batch: Dict[str, Any]) -> Dict[str, Any]:
        out = super().forward_target(batch)
        if self._mask_slices is None:
            self._mask_slices = slices_for(self.observation_space, self.action_space)
        obs_mask, cat = self._mask_slices
        if obs_mask is not None and Columns.OBS in batch:
            out[TARGET_NETWORK_ACTION_DIST_INPUTS] = masked_logits(
                out[TARGET_NETWORK_ACTION_DIST_INPUTS], batch[Columns.OBS], obs_mask, cat
            )
        return out
