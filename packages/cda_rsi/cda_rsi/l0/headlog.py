"""The `rsi_headlog` gym-CDA extension: what the trade head is doing, logged every iteration
(roadmap Phase A, item 2, "per-head logging").

Why (design review §4, §11). The L0 runs were judged on episode return, which is mostly noise,
and the collapse to passing showed up only when a checkpoint was scored. These numbers show it
within an iteration or two, and they are what stage 1's pass rule and stop rule read:

- `rsi_headlog_entropy`: entropy of the category head, in nats, over the open categories.
- `rsi_headlog_p_pass`, `_p_buy`, `_p_sell`: mean probability of passing, of a buy (bid market
  or limit) and of a sell.
- `rsi_headlog_lean_move`: correlation, over the batch, of the policy's lean (P(buy) - P(sell))
  with the mid's move over the next `horizon` steps. Above 0 means it leans the way the market
  then goes: the logit-to-move correlation of the roadmap.
- `rsi_headlog_lean_gap`: the lean's correlation with the gap (expected settlement - mid). Read
  from the hidden fundamental, as a diagnostic only; the policy never sees it.
- `rsi_headlog_pos_gap`: correlation of the seat's position with the gap: does it hold what the
  mispricing says to hold.

The mid, the gap and the position come from `rsi_fundreward`'s info (`fundreward.INFO`), so that
extension must be on. Nothing here changes training.

Settings: `horizon` (steps ahead for the move).
"""

from __future__ import annotations

from typing import Any, Dict, Sequence

import numpy as np

NAME = "rsi_headlog"
VERSION = "0.1.0"

DEFAULTS: Dict[str, Any] = {"horizon": 16}

MOVE = "rsi_headlog_move"
VALID = "rsi_headlog_valid"
GAP = "rsi_headlog_gap"
POS = "rsi_headlog_pos"

#: Buy and sell categories (gym-CDA `_CATEGORY_MAP`: bid market, bid limit; ask market, ask limit).
BUY: Sequence[int] = (1, 2)
SELL: Sequence[int] = (5, 6)
#: A logit below this is a closed category.
CLOSED = -1.0e8


def validate(settings: Dict[str, Any], train_config) -> None:
    h = settings["horizon"]
    if int(h) != h or int(h) < 1:
        raise ValueError(f"{NAME}: horizon must be a whole number of steps >= 1")
    enabled = list(getattr(train_config, "extensions_enabled", None) or [])
    if enabled and "rsi_fundreward" not in enabled:
        raise ValueError(f"{NAME}: reads rsi_fundreward's info; enable rsi_fundreward")


def columns(infos, horizon: int):
    """`(move, valid, gap, pos)` per step of one episode fragment, from its infos."""
    from cda_rsi.l0.fundreward import INFO

    rows = [(i or {}).get(INFO) for i in infos]
    n = len(rows)
    mid = np.array([r[0] if r else np.nan for r in rows], dtype=np.float32)
    gap = np.array([r[1] if r else 0.0 for r in rows], dtype=np.float32)
    pos = np.array([r[2] if r else 0.0 for r in rows], dtype=np.float32)
    move = np.zeros(n, dtype=np.float32)
    valid = np.zeros(n, dtype=np.float32)
    if n > horizon:
        ahead = mid[horizon:] - mid[:-horizon]
        ok = np.isfinite(ahead)
        move[: n - horizon] = np.where(ok, ahead, 0.0)
        valid[: n - horizon] = ok.astype(np.float32)
    return move, valid, gap, pos


def weighted_corr(x, y, w):
    """Weighted Pearson correlation (torch), 0 when either side has no spread."""
    import torch

    w = w.float()
    total = w.sum().clamp_min(1e-9)
    mx, my = (w * x).sum() / total, (w * y).sum() / total
    dx, dy = x - mx, y - my
    cov = (w * dx * dy).sum() / total
    vx, vy = (w * dx * dx).sum() / total, (w * dy * dy).sum() / total
    denom = torch.sqrt(vx * vy)
    return torch.where(denom > 1e-12, cov / denom.clamp_min(1e-12), torch.zeros_like(cov))


def head_stats(cat_logits, weight, move=None, valid=None, gap=None, pos=None) -> Dict[str, float]:
    """The logged numbers from the category logits of a batch (torch)."""
    import torch

    live = cat_logits > CLOSED
    logp = torch.where(live, cat_logits, torch.full_like(cat_logits, -1.0e4)).log_softmax(-1)
    p = logp.exp() * live
    w = weight.float()
    total = w.sum().clamp_min(1.0)
    entropy = -(p * torch.where(live, logp, torch.zeros_like(logp))).sum(-1)
    buy = p[..., list(BUY)].sum(-1)
    sell = p[..., list(SELL)].sum(-1)
    lean = buy - sell
    out = {
        "rsi_headlog_entropy": float((entropy * w).sum() / total),
        "rsi_headlog_p_pass": float((p[..., 0] * w).sum() / total),
        "rsi_headlog_p_buy": float((buy * w).sum() / total),
        "rsi_headlog_p_sell": float((sell * w).sum() / total),
    }
    if move is not None and valid is not None:
        out["rsi_headlog_lean_move"] = float(weighted_corr(lean, move.float(), w * valid.float()))
    if gap is not None:
        out["rsi_headlog_lean_gap"] = float(weighted_corr(lean, gap.float(), w))
        if pos is not None:
            out["rsi_headlog_pos_gap"] = float(weighted_corr(pos.float(), gap.float(), w))
    return out


def _connector_base():
    from ray.rllib.connectors.connector_v2 import ConnectorV2

    return ConnectorV2


class HeadLogColumns(_connector_base()):  # type: ignore[misc]
    """Adds each row's future move, its validity, the gap and the position to the batch."""

    def __init__(self, horizon: int, **kwargs):
        super().__init__(**kwargs)
        self._h = int(horizon)

    def __call__(self, *, rl_module, batch, episodes, **kwargs):
        for sa_episode in self.single_agent_episode_iterator(
            episodes, agents_that_stepped_only=False
        ):
            n = len(sa_episode)
            move, valid, gap, pos = columns(sa_episode.get_infos(slice(0, n)), self._h)
            self.add_n_batch_items(batch, MOVE, move, n, sa_episode)
            self.add_n_batch_items(batch, VALID, valid, n, sa_episode)
            self.add_n_batch_items(batch, GAP, gap, n, sa_episode)
            self.add_n_batch_items(batch, POS, pos, n, sa_episode)
        return batch


class HeadLogLearner:
    """Learner mixin: the head's numbers, logged beside PPO's."""

    _headlog = False

    def build(self) -> None:
        super().build()
        from gym_continuousDoubleAuction.train.extensions import settings_for
        from ray.rllib.connectors.common import AddObservationsFromEpisodesToBatch

        s = settings_for(self.config.learner_config_dict, NAME)
        if not s:
            return
        self._headlog = True
        self._headlog_cat = {}
        self._learner_connector.insert_after(
            AddObservationsFromEpisodesToBatch, HeadLogColumns(int(s["horizon"]))
        )

    def _policy_value_loss(self, *, module_id, config, batch, fwd_out):
        loss = super()._policy_value_loss(
            module_id=module_id, config=config, batch=batch, fwd_out=fwd_out
        )
        if not self._headlog:
            return loss
        import torch
        from ray.rllib.core.columns import Columns

        from gym_continuousDoubleAuction.train.model.action_mask import category_logit_slice

        if Columns.ACTION_DIST_INPUTS not in fwd_out:
            return loss
        cat = self._headlog_cat.get(module_id)
        if cat is None:
            module = self.module[module_id].unwrapped()
            cat = self._headlog_cat[module_id] = category_logit_slice(module.action_space)
        with torch.no_grad():
            logits = fwd_out[Columns.ACTION_DIST_INPUTS][..., cat].detach()
            if Columns.LOSS_MASK in batch:
                weight = batch[Columns.LOSS_MASK].float()
            else:
                weight = torch.ones(logits.shape[:-1], device=logits.device)
            stats = head_stats(
                logits,
                weight,
                batch[MOVE] if MOVE in batch else None,
                batch[VALID] if VALID in batch else None,
                batch[GAP] if GAP in batch else None,
                batch[POS] if POS in batch else None,
            )
        for key, value in stats.items():
            self.metrics.log_value((module_id, key), value, window=1)
        return loss


def _extension():
    from gym_continuousDoubleAuction.train.extensions import Extension

    return Extension(
        name=NAME,
        version=VERSION,
        defaults=DEFAULTS,
        validate=validate,
        learner_mixin=HeadLogLearner,
    )


EXTENSION = _extension()
