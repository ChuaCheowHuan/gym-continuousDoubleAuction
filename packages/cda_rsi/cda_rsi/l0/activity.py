"""The `rsi_activity` gym-CDA extension: how busy the market is, read from the tape the policy sees.

Arm D7 (2026-12-07, Huan's choice: pure RL with a market-activity input, every signal from the
book). D3 to D5 lost 0.03-0.12% in the panel's no-information markets, where only the panel's
seats trade, and earned nothing there at the mark: they could not tell those markets from the
dial markets. A public rule that sat out while other traders' orders per step stayed below
about one passed the sanity gate (`/mnt/project-files/rsi/sitout_20261207/`). This extension
gives the policy that reading as input, without changing the observation: it is computed inside
the module from the observation's own recent-trade block (gym-CDA `trade_history`, newest
first, each print `[signed size, price, log1p(age)]`, an empty slot all zeros), so the
evaluator scores the module unchanged and needs no re-freeze.

Features, per row, from the `prints` tape slots that sit just before the private block:

- `rate`: prints per step over the last `window` steps. Prints younger than `window` steps,
  divided by the steps the block covers (`1 + the oldest print's age` when every slot is filled
  by prints younger than `window`, else `window`). Fed as `log1p(rate)`.
- the share of slots holding a print younger than 8 steps, and the share holding any print.

Measured with a passive seat against the panel's validation opponents (steps 16-48, 8 episodes
per market): `rate` 2.2-3.6 in the dial markets and 0.3-1.7 in the no-information ones.

`ActivityModule` (module mixin) projects the features with two zero-initialised linear maps and
adds them to the inputs of `pi` and `vf`, so a fresh D7 module acts exactly as D6's would until
PPO moves those weights. The maps are part of the inference module (the env runners and the
evaluator use them). Settings: `prints` (must equal the env's `trade_history`) and `window`.
"""

from __future__ import annotations

from typing import Any, Dict

import numpy as np

NAME = "rsi_activity"
VERSION = "0.1.0"

DEFAULTS: Dict[str, Any] = {
    # Tape slots in the observation (gym-CDA `trade_history`; the panel's protocol uses 16).
    "prints": 16,
    # Steps the rate looks back over.
    "window": 32,
}

#: Features per row.
K = 3
#: Age below which a print counts as just now.
RECENT = 8


def validate(settings: Dict[str, Any], train_config) -> None:
    prints, window = settings["prints"], settings["window"]
    if int(prints) != prints or int(prints) < 1:
        raise ValueError(f"{NAME}: prints must be a whole number >= 1")
    if int(window) != window or int(window) < 1:
        raise ValueError(f"{NAME}: window must be a whole number of steps >= 1")
    env = getattr(train_config, "env_config", None) or {}
    tape = env.get("trade_history") if isinstance(env, dict) else None
    if tape is not None and int(tape) != int(prints):
        raise ValueError(f"{NAME}: prints {prints} != the env's trade_history {tape}")
    if getattr(train_config, "encoder_type", "mlp") == "lstm":
        raise ValueError(f"{NAME}: needs a stateless encoder (it reads one row's tape)")


def private_dim() -> int:
    from gym_continuousDoubleAuction.envs.exchg.state_helper import PRIVATE_DIM

    return int(PRIVATE_DIM)


def features(obs, prints: int, window: int, private: int):
    """`[log1p(rate), share of recent prints, share of filled slots]` per row (torch or numpy)."""
    if isinstance(obs, np.ndarray):
        import torch

        return features(torch.as_tensor(obs, dtype=torch.float32), prints, window, private).numpy()
    import torch

    end = obs.shape[-1] - private
    tape = obs[..., end - 3 * prints : end].reshape(*obs.shape[:-1], prints, 3)
    valid = tape[..., 0] != 0
    age = torch.expm1(tape[..., 2].clamp_min(0.0))
    young = valid & (age < window)
    count = young.float().sum(-1)
    oldest = torch.where(valid, age, torch.zeros_like(age)).amax(-1)
    full = young.all(-1)
    span = torch.where(full, 1.0 + oldest, torch.full_like(oldest, float(window)))
    rate = count / span
    recent = (valid & (age < RECENT)).float().mean(-1)
    filled = valid.float().mean(-1)
    return torch.stack([torch.log1p(rate), recent, filled], dim=-1)


def rate(obs, prints: int = 16, window: int = 32, private: int | None = None) -> float:
    """One observation's prints per step (numpy), as `features` reads it."""
    f = features(np.asarray(obs, dtype=np.float32)[None], prints, window, private or private_dim())
    return float(np.expm1(f[0, 0]))


class ActivityModule:
    """Module mixin: the activity features, added to the inputs of `pi` and `vf`."""

    def setup(self):
        super().setup()
        from torch import nn

        s = (getattr(self, "extension_settings", None) or {}).get(NAME) or dict(DEFAULTS)
        self._act_prints, self._act_window = int(s["prints"]), int(s["window"])
        self._act_private = private_dim()
        self._act_f = None

        def proj(head):
            width = next(m for m in head.modules() if isinstance(m, nn.Linear)).in_features
            layer = nn.Linear(K, width)
            nn.init.zeros_(layer.weight)
            nn.init.zeros_(layer.bias)
            return layer

        self.rsi_activity_pi = proj(self.pi)
        self.pi.register_forward_pre_hook(self._act_pi)
        self._act_has_vf = getattr(self, "vf", None) is not None
        if self._act_has_vf:
            self.rsi_activity_vf = proj(self.vf)
            self.vf.register_forward_pre_hook(self._act_vf)
        self.encoder.register_forward_pre_hook(self._act_read)
        critic = getattr(self.encoder, "critic_encoder", None)
        if critic is not None:
            critic.register_forward_pre_hook(self._act_read)

    def _act_read(self, _module, args):
        from ray.rllib.core.columns import Columns

        batch = args[0]
        if isinstance(batch, dict) and Columns.OBS in batch:
            obs = batch[Columns.OBS].float()
            self._act_f = features(obs, self._act_prints, self._act_window, self._act_private)

    def _act_add(self, layer, args):
        if self._act_f is None:
            return None
        x = args[0]
        f = self._act_f.to(x.device)
        if f.shape[:-1] != x.shape[:-1]:
            return None
        return (x + layer(f),) + tuple(args[1:])

    def _act_pi(self, _module, args):
        return self._act_add(self.rsi_activity_pi, args)

    def _act_vf(self, _module, args):
        return self._act_add(self.rsi_activity_vf, args)

    def get_non_inference_attributes(self):
        attrs = list(super().get_non_inference_attributes())
        return attrs + (["rsi_activity_vf"] if self._act_has_vf else [])


def _extension():
    from gym_continuousDoubleAuction.train.extensions import Extension

    return Extension(
        name=NAME,
        version=VERSION,
        defaults=dict(DEFAULTS),
        validate=validate,
        module_mixin=ActivityModule,
        structural_keys=("prints", "window"),
    )


EXTENSION = _extension()
