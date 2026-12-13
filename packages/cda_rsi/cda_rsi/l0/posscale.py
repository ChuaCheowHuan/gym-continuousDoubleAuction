"""The `rsi_posscale` gym-CDA extension: the position in lots the policy can feel, and the time
left, as inputs (roadmap Phase A, item 2).

Why (design review §9.2 step 2). The observation carries the position as
`tanh(net_position / position_scale)` with `position_scale` 1500, chosen for random play, whose
positions reach a thousand lots. Under the evaluator's protocol a seat trades 1 to 10 lots an
order and the predictor held at most 200, so a 50-lot position reads as 0.033: next to the
book's inputs it is almost invisible, and a policy that cannot see its position cannot learn to
stop adding to it. This extension recovers the position in lots from the observation
(`position_scale * atanh(x)`), divides it by `lots` (50) and clips it to +-`clip`, and feeds it,
with the observation's own `time_left`, through two zero-initialised linear maps added to the
inputs of `pi` and `vf`, as `rsi_activity` does. A fresh module acts exactly as it would without
the extension until PPO moves those weights, and nothing outside the module changes, so the
evaluator scores it with no re-freeze.

Settings: `position_scale` (must equal the env's), `lots`, `clip`.
"""

from __future__ import annotations

from typing import Any, Dict

import numpy as np

NAME = "rsi_posscale"
VERSION = "0.1.0"

DEFAULTS: Dict[str, Any] = {
    # The env's `position_scale` (gym-CDA's default).
    "position_scale": 1500.0,
    # Lots that read as 1.0.
    "lots": 50.0,
    # Clip on the scaled position.
    "clip": 4.0,
}

#: Features per row: scaled position, time left.
K = 2
#: Where the two fields sit in the private block (gym-CDA `BASE_PRIVATE_FIELDS`).
POSITION, TIME_LEFT = 0, 8


def validate(settings: Dict[str, Any], train_config) -> None:
    for key in ("position_scale", "lots", "clip"):
        if not float(settings[key]) > 0:
            raise ValueError(f"{NAME}: {key} must be > 0")
    env = getattr(train_config, "env_config", None) or {}
    scale = env.get("position_scale") if isinstance(env, dict) else None
    if scale is not None and float(scale) != float(settings["position_scale"]):
        raise ValueError(
            f"{NAME}: position_scale {settings['position_scale']} != the env's {scale}"
        )
    if getattr(train_config, "encoder_type", "mlp") == "lstm":
        raise ValueError(f"{NAME}: needs a stateless encoder")


def private_dim() -> int:
    from gym_continuousDoubleAuction.envs.exchg.state_helper import PRIVATE_DIM

    return int(PRIVATE_DIM)


def features(obs, position_scale: float, lots: float, clip: float, private: int):
    """`[clip(position_lots / lots), time_left]` per row (torch or numpy)."""
    if isinstance(obs, np.ndarray):
        import torch

        out = features(
            torch.as_tensor(obs, dtype=torch.float32), position_scale, lots, clip, private
        )
        return out.numpy()
    import torch

    start = obs.shape[-1] - private
    x = obs[..., start + POSITION].clamp(-0.999999, 0.999999)
    lots_held = float(position_scale) * torch.atanh(x)
    scaled = (lots_held / float(lots)).clamp(-float(clip), float(clip))
    left = obs[..., start + TIME_LEFT]
    return torch.stack([scaled, left], dim=-1)


class PosScaleModule:
    """Module mixin: the scaled position and the time left, added to the inputs of `pi` and `vf`."""

    def setup(self):
        super().setup()
        from torch import nn

        s = (getattr(self, "extension_settings", None) or {}).get(NAME) or dict(DEFAULTS)
        self._ps = (float(s["position_scale"]), float(s["lots"]), float(s["clip"]))
        self._ps_private = private_dim()
        self._ps_f = None

        def proj(head):
            width = next(m for m in head.modules() if isinstance(m, nn.Linear)).in_features
            layer = nn.Linear(K, width)
            nn.init.zeros_(layer.weight)
            nn.init.zeros_(layer.bias)
            return layer

        self.rsi_posscale_pi = proj(self.pi)
        self.pi.register_forward_pre_hook(self._ps_pi)
        self._ps_has_vf = getattr(self, "vf", None) is not None
        if self._ps_has_vf:
            self.rsi_posscale_vf = proj(self.vf)
            self.vf.register_forward_pre_hook(self._ps_vf)
        self.encoder.register_forward_pre_hook(self._ps_read)
        critic = getattr(self.encoder, "critic_encoder", None)
        if critic is not None:
            critic.register_forward_pre_hook(self._ps_read)

    def _ps_read(self, _module, args):
        from ray.rllib.core.columns import Columns

        batch = args[0]
        if isinstance(batch, dict) and Columns.OBS in batch:
            self._ps_f = features(batch[Columns.OBS].float(), *self._ps, self._ps_private)

    def _ps_add(self, layer, args):
        if self._ps_f is None:
            return None
        x = args[0]
        f = self._ps_f.to(x.device)
        if f.shape[:-1] != x.shape[:-1]:
            return None
        return (x + layer(f),) + tuple(args[1:])

    def _ps_pi(self, _module, args):
        return self._ps_add(self.rsi_posscale_pi, args)

    def _ps_vf(self, _module, args):
        return self._ps_add(self.rsi_posscale_vf, args)

    def get_non_inference_attributes(self):
        attrs = list(super().get_non_inference_attributes())
        return attrs + (["rsi_posscale_vf"] if self._ps_has_vf else [])


def _extension():
    from gym_continuousDoubleAuction.train.extensions import Extension

    return Extension(
        name=NAME,
        version=VERSION,
        defaults=DEFAULTS,
        validate=validate,
        module_mixin=PosScaleModule,
    )


EXTENSION = _extension()
