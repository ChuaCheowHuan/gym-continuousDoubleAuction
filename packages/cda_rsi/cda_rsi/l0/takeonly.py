"""The `rsi_takeonly` gym-CDA extension: the policy chooses only pass, buy at market or sell at
market (roadmap Phase A, item 2: the stand-in for a target-position action).

Why (design review §9.2 step 2). gym-CDA's category head has nine actions, four of them on a
side with no resting order to act on (modify, cancel), and limit orders whose reward only comes
if someone trades against them. Early in training almost every draw is noise, and the policies
learned that passing is the safe answer. The roadmap asked for a target-position action ("hold
+n lots"), which would remove that noise. Changing the env's action space would change what the
evaluator scores, a re-freeze, so this extension gets most of the effect inside the module: it
masks every category but `pass` (0), `bid market` (1) and `ask market` (5), with the same
large negative logit gym-CDA's own action mask adds (`action_mask.MASK_LOGIT`). The policy then
moves its position up or down by the size head's amount, or holds. Limit orders come back in
Phase D, when quoting is the point.

The mask is applied on every forward pass, in the env runners, the Learner and the evaluator
alike (the module class carries it), so what is trained is what is scored. The size, price and
slot heads are untouched; for a market order only `size` matters.
"""

from __future__ import annotations

from typing import Any, Dict, Sequence

NAME = "rsi_takeonly"
VERSION = "0.1.0"

#: Categories left open: pass, bid market, ask market (gym-CDA `_CATEGORY_MAP`).
ALLOWED: Sequence[int] = (0, 1, 5)

DEFAULTS: Dict[str, Any] = {}


def validate(settings: Dict[str, Any], train_config) -> None:
    algo = str(getattr(train_config, "algorithm", "ppo") or "ppo").lower()
    if algo != "ppo":
        raise ValueError(f"{NAME}: written for gym-CDA's PPO module; got {algo!r}")


def restrict(logits, cat: slice, allowed: Sequence[int] = ALLOWED):
    """`logits` with `MASK_LOGIT` added to every category outside `allowed` (out of place)."""
    import torch

    from gym_continuousDoubleAuction.train.model.action_mask import MASK_LOGIT

    width = cat.stop - cat.start
    keep = torch.zeros(width, dtype=logits.dtype, device=logits.device)
    keep[list(allowed)] = 1.0
    out = logits.clone()
    out[..., cat] = out[..., cat] + (1.0 - keep) * MASK_LOGIT
    return out


class TakeOnlyModule:
    """Module mixin: after gym-CDA's own mask, close every category but pass and the two
    market orders."""

    _takeonly_cat = None

    def _apply_mask(self, batch, out):
        from ray.rllib.core.columns import Columns

        from gym_continuousDoubleAuction.train.model.action_mask import category_logit_slice

        out = super()._apply_mask(batch, out)
        if self._takeonly_cat is None:
            self._takeonly_cat = category_logit_slice(self.action_space)
        if Columns.ACTION_DIST_INPUTS in out:
            out[Columns.ACTION_DIST_INPUTS] = restrict(
                out[Columns.ACTION_DIST_INPUTS], self._takeonly_cat
            )
        return out


def _extension():
    from gym_continuousDoubleAuction.train.extensions import Extension

    return Extension(
        name=NAME,
        version=VERSION,
        defaults=DEFAULTS,
        validate=validate,
        module_mixin=TakeOnlyModule,
    )


EXTENSION = _extension()
