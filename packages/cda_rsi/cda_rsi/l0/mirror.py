"""The `rsi_mirror` gym-CDA extension: buying and selling taught as mirror images (roadmap
Phase A, item 2, "mirrored buy/sell data").

Why (design review §9.2 step 2). A market seen upside down is still a market: if the book, the
tape and the seat's position are reflected about the reference price, the right action is the
reflected one (buy becomes sell). The collapsed L0 runs showed lopsided heads (S2 bought about
four times as often as it sold before it stopped trading), so half of what each one learned
about one side never reached the other. Doubling the data with reflected copies is the classic
fix; this extension does the same through a loss, which needs no change to PPO's batch: for
every row it runs the module on the reflected observation and adds

    coeff * 0.5 * (KL(p_swapped || q) + KL(q || p_swapped))

to PPO's loss, where `p` is the category distribution on the observation with buy and sell
entries swapped and `q` the distribution on the reflected observation, both over the categories
open in both. Only the category head is tied; the size head should be the same on both sides
and is not touched. The term is logged as `rsi_mirror_kl`.

The reflection (`mirror`) is exact for the book and the tape in gym-CDA's `grid` book mode (the
protocol's): cell `c` of the grid is the price `R + (c - k) * tick`, so reflecting about `R`
maps cell `c` to `2k - c` and bids to asks. In each frame's six scalars the log mid, the mid's
return, the signed volume and the last trade's direction change sign; in the tape each print's
signed size and distance from mid do. In the private block the position, its value and
`vwap_vs_mid` change sign, own bid and ask sizes and counts swap, and the action mask's bid and
ask entries swap. Cash is left as it is (a short holds more cash than the long it mirrors), so
the symmetry is approximate there; the loss is a soft pull, not a constraint.

Settings: `coeff`, `prints` (must equal the env's `trade_history`).
"""

from __future__ import annotations

from typing import Any, Dict

import numpy as np

NAME = "rsi_mirror"
VERSION = "0.1.0"

DEFAULTS: Dict[str, Any] = {
    "coeff": 0.1,
    "prints": 16,
}

#: Category permutation that swaps the bid and ask actions (gym-CDA `_CATEGORY_MAP`).
SWAP = (0, 5, 6, 7, 8, 1, 2, 3, 4)
#: Frame scalars (gym-CDA `EXTRA_FIELDS`) that change sign: log mid, mid return, signed volume,
#: trade direction.
FLIP_EXTRAS = (0, 2, 3, 5)
#: Private fields (gym-CDA `BASE_PRIVATE_FIELDS`) that change sign: position, position value,
#: vwap vs mid.
FLIP_PRIVATE = (0, 1, 6)
#: A logit below this is a closed category.
CLOSED = -1.0e8

METRIC = "rsi_mirror_kl"


def validate(settings: Dict[str, Any], train_config) -> None:
    if not float(settings["coeff"]) >= 0:
        raise ValueError(f"{NAME}: coeff must be >= 0")
    prints = settings["prints"]
    if int(prints) != prints or int(prints) < 0:
        raise ValueError(f"{NAME}: prints must be a whole number >= 0")
    env = getattr(train_config, "env_config", None) or {}
    if isinstance(env, dict):
        tape = env.get("trade_history")
        if tape is not None and int(tape) != int(prints):
            raise ValueError(f"{NAME}: prints {prints} != the env's trade_history {tape}")
        mode = env.get("book_mode")
        if mode is not None and mode != "grid":
            raise ValueError(
                f"{NAME}: the reflection is written for book_mode 'grid'; got {mode!r}"
            )
    if getattr(train_config, "encoder_type", "mlp") == "lstm":
        raise ValueError(f"{NAME}: needs a stateless encoder")


def layout(width: int, prints: int) -> Dict[str, int]:
    """Sizes of each block of a flat observation `width` floats wide."""
    from gym_continuousDoubleAuction.envs.exchg import state_helper as sh

    k = int(sh.K_ROWS)
    cells = 2 * k + 1
    snap = 2 * cells + len(sh.EXTRA_FIELDS)
    private = int(sh.PRIVATE_DIM)
    book = width - private - 3 * int(prints)
    if book <= 0 or book % snap:
        raise ValueError(
            f"{NAME}: an observation of {width} floats is not frames of {snap} plus a "
            f"{prints}-print tape plus a {private}-float private block"
        )
    return {"k": k, "cells": cells, "snap": snap, "frames": book // snap, "private": private}


def permutation(width: int, prints: int):
    """`(index, sign)`: the reflected observation is `obs[..., index] * sign`."""
    lay = layout(width, prints)
    k, cells, snap, private = lay["k"], lay["cells"], lay["snap"], lay["private"]
    index = np.arange(width)
    sign = np.ones(width, dtype=np.float32)
    for f in range(lay["frames"]):
        base = f * snap
        bid = base + np.arange(cells)
        ask = base + cells + np.arange(cells)
        index[bid] = ask[::-1]
        index[ask] = bid[::-1]
        for e in FLIP_EXTRAS:
            sign[base + 2 * cells + e] = -1.0
    tape = lay["frames"] * snap
    for p in range(int(prints)):
        sign[tape + 3 * p] = -1.0  # signed size
        sign[tape + 3 * p + 1] = -1.0  # distance from mid
    start = width - private
    for e in FLIP_PRIVATE:
        sign[start + e] = -1.0
    own_bid = start + 9 + np.arange(k)
    own_ask = start + 9 + k + np.arange(k)
    index[own_bid], index[own_ask] = own_ask, own_bid
    counts = start + 9 + 2 * k
    index[counts], index[counts + 1] = counts + 1, counts
    mask = start + private - len(SWAP)
    for i, j in enumerate(SWAP):
        index[mask + i] = mask + j
    return index, sign


def mirror(obs, prints: int = 16):
    """The observation reflected about the reference price (numpy or torch, any leading dims)."""
    index, sign = permutation(obs.shape[-1], prints)
    if isinstance(obs, np.ndarray):
        return obs[..., index] * sign.astype(obs.dtype)
    import torch

    idx = torch.as_tensor(index, device=obs.device)
    sgn = torch.as_tensor(sign, device=obs.device, dtype=obs.dtype)
    return obs.index_select(-1, idx) * sgn


def symmetric_kl(logits_a, logits_b):
    """Per-row `0.5 * (KL(a||b) + KL(b||a))` over the categories open in both."""
    import torch

    live = (logits_a > CLOSED) & (logits_b > CLOSED)
    neg = torch.full_like(logits_a, -1.0e4)
    a = torch.where(live, logits_a, neg).log_softmax(-1)
    b = torch.where(live, logits_b, neg).log_softmax(-1)
    pa, pb = a.exp() * live, b.exp() * live
    return 0.5 * ((pa * (a - b)).sum(-1) + (pb * (b - a)).sum(-1))


class MirrorLearner:
    """Learner mixin: the symmetry term beside PPO's loss."""

    _mirror = None

    def build(self) -> None:
        super().build()
        from gym_continuousDoubleAuction.train.extensions import settings_for

        s = settings_for(self.config.learner_config_dict, NAME)
        if s:
            self._mirror = (float(s["coeff"]), int(s["prints"]))
            self._mirror_cat = {}

    def _policy_value_loss(self, *, module_id, config, batch, fwd_out):
        loss = super()._policy_value_loss(
            module_id=module_id, config=config, batch=batch, fwd_out=fwd_out
        )
        if self._mirror is None or self._mirror[0] == 0.0:
            return loss
        from ray.rllib.core.columns import Columns

        from gym_continuousDoubleAuction.train.model.action_mask import category_logit_slice

        if Columns.OBS not in batch or Columns.ACTION_DIST_INPUTS not in fwd_out:
            return loss
        module = self.module[module_id].unwrapped()
        cat = self._mirror_cat.get(module_id)
        if cat is None:
            cat = self._mirror_cat[module_id] = category_logit_slice(module.action_space)
        obs = batch[Columns.OBS].float()
        reflected = module.forward_train({Columns.OBS: mirror(obs, self._mirror[1])})
        swap = list(SWAP)
        a = fwd_out[Columns.ACTION_DIST_INPUTS][..., cat][..., swap]
        b = reflected[Columns.ACTION_DIST_INPUTS][..., cat]
        kl = symmetric_kl(a, b)
        if Columns.LOSS_MASK in batch:
            m = batch[Columns.LOSS_MASK].float()
            term = (kl * m).sum() / m.sum().clamp_min(1.0)
        else:
            term = kl.mean()
        self.metrics.log_value((module_id, METRIC), float(term.detach()), window=1)
        return loss + self._mirror[0] * term


def _extension():
    from gym_continuousDoubleAuction.train.extensions import Extension

    return Extension(
        name=NAME,
        version=VERSION,
        defaults=DEFAULTS,
        validate=validate,
        learner_mixin=MirrorLearner,
    )


EXTENSION = _extension()
