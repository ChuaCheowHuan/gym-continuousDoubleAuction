"""The `rsi_flow` gym-CDA extension: order-flow features with a 16-step memory, inside the module.

Arm D8 (2026-12-08, Huan's choice: "module with memory", no observation or evaluator change).
The panel's `predictor` rule earns +0.10% to +0.13% in the dial markets from hand-built public
features, and its largest weights are on signed order flow over the last 16 steps (`flow_16`,
3.1, against 1.4 for `flow_4`, in the size-tell check). The RL arms could not see that signal:
the observation holds 4 book frames and the last 16 prints, about 5 steps of a busy dial market,
and the MLP has no memory. This extension gives the module that memory.

Each step the module reads the newest book frame of its own observation (gym-CDA `grid` mode):
its `signed_volume` (buyer- minus seller-initiated contracts since the last frame, over
`limit_max_size`), its `log_mid`, and its bid and ask size rows. It keeps the last `window`
steps' signed volume, their running total since the episode began, and the episode's first
`log_mid` as recurrent state (`get_initial_state`), so RLlib carries it between steps like an
LSTM's, and the evaluator's `Module` seat, which keeps a stateful module's state, scores it
unchanged. Nothing in the state is learned.

Features, per step (`NAMES`; flows as sign x log1p|x|, in units of `limit_max_size` contracts):

- `flow_1`, `flow_4`, `flow_16`: signed volume over the last 1, 4 and `window` steps;
- `flow_cum`: signed volume since the episode began;
- `touch_imbalance`: (bid - ask) / (bid + ask) of the contracts at the best bid and best ask in
  the grid window; `depth_imbalance`: the same over the whole window;
- `mid_move`: 100 x (log_mid - the episode's first log_mid).

Left out on purpose: the predictor's large-print features, which read the simulator's size tell
(every print over 10 lots is the informed trader), and spread and time left, which the
observation already carries as numbers.

`FlowModule` (module mixin) projects the features with two zero-initialised linear maps and adds
them to the inputs of `pi` and `vf`, so a fresh D8 module acts exactly as D6-noaux's would until
PPO moves those weights. Settings: `window` (steps of memory), `frames` (the env's `n_hist`).
"""

from __future__ import annotations

from typing import Any, Dict, Tuple

import numpy as np

NAME = "rsi_flow"
VERSION = "0.1.0"

DEFAULTS: Dict[str, Any] = {
    # Steps of signed volume the module remembers (the predictor's longest window).
    "window": 16,
    # Book frames in the observation (gym-CDA `n_hist`; the panel's protocol uses 4).
    "frames": 4,
}

NAMES: Tuple[str, ...] = (
    "flow_1",
    "flow_4",
    "flow_16",
    "flow_cum",
    "touch_imbalance",
    "depth_imbalance",
    "mid_move",
)
#: Features per step.
K = len(NAMES)

#: The state keys: RLlib's PPO module hands a separate critic encoder `STATE_IN["critic"]`, so
#: the same state is kept under both.
ACTOR, CRITIC = "actor", "critic"


def validate(settings: Dict[str, Any], train_config) -> None:
    window, frames = settings["window"], settings["frames"]
    if int(window) != window or int(window) < 4:
        raise ValueError(f"{NAME}: window must be a whole number of steps >= 4")
    if int(frames) != frames or int(frames) < 1:
        raise ValueError(f"{NAME}: frames must be a whole number >= 1")
    env = getattr(train_config, "env_config", None) or {}
    if isinstance(env, dict):
        if env.get("n_hist") is not None and int(env["n_hist"]) != int(frames):
            raise ValueError(f"{NAME}: frames {frames} != the env's n_hist {env['n_hist']}")
        if env.get("book_mode", "grid") != "grid":
            raise ValueError(f"{NAME}: reads the grid book layout (book_mode 'grid')")
    if getattr(train_config, "encoder_type", "mlp") != "mlp":
        raise ValueError(f"{NAME}: needs encoder_type 'mlp' (it carries its own state)")


def layout() -> Dict[str, int]:
    """Where the newest frame's fields sit within one snapshot (gym-CDA's grid layout)."""
    from gym_continuousDoubleAuction.envs.exchg import state_helper as sh

    cells = sh.obs_book_cells("grid", sh.K_ROWS)
    extras = 2 * cells
    return {
        "snapshot": 2 * cells + len(sh.EXTRA_FIELDS),
        "cells": cells,
        "log_mid": extras + sh.EXTRA_FIELDS.index("log_mid"),
        "signed_volume": extras + sh.EXTRA_FIELDS.index("signed_volume"),
    }


def state_dim(window: int) -> int:
    """`window` signed volumes, their running total, the first log_mid and a started flag."""
    return int(window) + 3


def _signed_log(x):
    import torch

    return torch.sign(x) * torch.log1p(x.abs())


def _imbalance(a, b):
    import torch

    total = a + b
    return torch.where(total > 0, (a - b) / total.clamp_min(1e-9), torch.zeros_like(total))


def step(obs, state, window: int, frames: int, lay: Dict[str, int]):
    """One step for a batch: `(features [B, K], new state [B, state_dim])` (torch)."""
    import torch

    snap, cells = lay["snapshot"], lay["cells"]
    newest = obs[..., (frames - 1) * snap : frames * snap]
    v = newest[..., lay["signed_volume"]]
    log_mid = newest[..., lay["log_mid"]]
    # Grid cells hold sqrt(contracts / limit_max_size); squared, they are contracts again.
    bids = newest[..., :cells].clamp_min(0.0) ** 2
    asks = newest[..., cells : 2 * cells].clamp_min(0.0) ** 2

    ring = torch.cat([state[..., 1:window], v[..., None]], dim=-1)
    cum = state[..., window] + v
    started = state[..., window + 2] > 0
    mid0 = torch.where(started, state[..., window + 1], log_mid)
    new_state = torch.cat(
        [ring, cum[..., None], mid0[..., None], torch.ones_like(v)[..., None]], dim=-1
    )

    idx = torch.arange(cells, device=obs.device, dtype=obs.dtype)
    best_bid = torch.where(bids > 0, idx, torch.full_like(bids, -1.0)).amax(-1)
    best_ask = torch.where(asks > 0, idx, torch.full_like(asks, float(cells))).amin(-1)
    touch_bid = (bids * (idx == best_bid[..., None])).sum(-1)
    touch_ask = (asks * (idx == best_ask[..., None])).sum(-1)

    feats = torch.stack(
        [
            _signed_log(v),
            _signed_log(ring[..., -4:].sum(-1)),
            _signed_log(ring.sum(-1)),
            _signed_log(cum),
            _imbalance(touch_bid, touch_ask),
            _imbalance(bids.sum(-1), asks.sum(-1)),
            100.0 * (log_mid - mid0),
        ],
        dim=-1,
    )
    return feats, new_state


def sequence(obs, state, window: int, frames: int, lay: Dict[str, int]):
    """`obs [B, T, D]`, `state [B, S]` -> `(features [B, T, K], state after the last step)`."""
    import torch

    out = []
    for t in range(obs.shape[1]):
        f, state = step(obs[:, t], state, window, frames, lay)
        out.append(f)
    return torch.stack(out, dim=1), state


def features_numpy(observations, window: int = 16, frames: int = 4) -> np.ndarray:
    """One episode's observations `[T, D]` -> features `[T, K]`, from a fresh state."""
    import torch

    obs = torch.as_tensor(np.asarray(observations, dtype=np.float32))[None]
    state = torch.zeros(1, state_dim(window))
    f, _ = sequence(obs, state, int(window), int(frames), layout())
    return f[0].numpy()


class FlowModule:
    """Module mixin: order-flow features with recurrent memory, added to `pi`'s and `vf`'s inputs."""

    def setup(self):
        super().setup()
        from torch import nn

        s = (getattr(self, "extension_settings", None) or {}).get(NAME) or dict(DEFAULTS)
        self._flow_window, self._flow_frames = int(s["window"]), int(s["frames"])
        self._flow_layout = layout()
        self._flow_f = None
        self._flow_out = None

        def proj(head):
            width = next(m for m in head.modules() if isinstance(m, nn.Linear)).in_features
            layer = nn.Linear(K, width)
            nn.init.zeros_(layer.weight)
            nn.init.zeros_(layer.bias)
            return layer

        self.rsi_flow_pi = proj(self.pi)
        self.pi.register_forward_pre_hook(self._flow_pi)
        self._flow_has_vf = getattr(self, "vf", None) is not None
        if self._flow_has_vf:
            self.rsi_flow_vf = proj(self.vf)
            self.vf.register_forward_pre_hook(self._flow_vf)
        self.encoder.register_forward_pre_hook(self._flow_read)
        self.encoder.register_forward_hook(self._flow_emit)
        critic = getattr(self.encoder, "critic_encoder", None)
        if critic is not None:
            critic.register_forward_pre_hook(self._flow_read)

    def get_initial_state(self):
        import torch

        zero = torch.zeros(state_dim(self._flow_window))
        return {ACTOR: zero, CRITIC: zero.clone()}

    def _flow_read(self, _module, args):
        import torch
        from ray.rllib.core.columns import Columns

        batch = args[0]
        if not isinstance(batch, dict) or Columns.OBS not in batch:
            return None
        obs = batch[Columns.OBS].float()
        state = batch.get(Columns.STATE_IN)
        if isinstance(state, dict):
            state = state.get(ACTOR, state.get(CRITIC))
        timed = obs.dim() == 3
        if not timed:
            obs = obs[:, None]
        if state is None:
            state = torch.zeros(obs.shape[0], state_dim(self._flow_window), device=obs.device)
        f, out = sequence(
            obs, state.float(), self._flow_window, self._flow_frames, self._flow_layout
        )
        self._flow_f = f if timed else f[:, 0]
        self._flow_out = out
        return None

    def _flow_emit(self, _module, _args, output):
        from ray.rllib.core.columns import Columns

        if isinstance(output, dict) and self._flow_out is not None:
            output = dict(output)
            output[Columns.STATE_OUT] = {ACTOR: self._flow_out, CRITIC: self._flow_out.clone()}
        return output

    def _flow_add(self, layer, args):
        if self._flow_f is None:
            return None
        x = args[0]
        f = self._flow_f.to(x.device, x.dtype)
        if f.shape[:-1] != x.shape[:-1]:
            return None
        return (x + layer(f),) + tuple(args[1:])

    def _flow_pi(self, _module, args):
        return self._flow_add(self.rsi_flow_pi, args)

    def _flow_vf(self, _module, args):
        return self._flow_add(self.rsi_flow_vf, args)

    def get_non_inference_attributes(self):
        attrs = list(super().get_non_inference_attributes())
        return attrs + (["rsi_flow_vf"] if self._flow_has_vf else [])


def _extension():
    from gym_continuousDoubleAuction.train.extensions import Extension

    return Extension(
        name=NAME,
        version=VERSION,
        defaults=dict(DEFAULTS),
        validate=validate,
        module_mixin=FlowModule,
        structural_keys=("window", "frames"),
    )


EXTENSION = _extension()
