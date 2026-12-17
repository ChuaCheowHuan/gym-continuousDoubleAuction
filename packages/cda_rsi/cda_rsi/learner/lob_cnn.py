"""`lob_cnn`: a DeepLOB-style convolutional encoder over the order book (plan §7.1.1, P3b).

gym-CDA's registry has an MLP, a transformer, an LSTM, an MoE transformer and (from cda_jepa)
JEPA, but nothing built for the book's grid. This module adds one as a gym-CDA encoder plugin
(`gym_cda.encoders` entry point), provided by the `rsi_lob_cnn` extension, so the architecture
search can size it beside the others.

The design follows DeepLOB (Zhang, Zohren and Roberts 2019) in miniature:

1. Each (snapshot, level) cell of the book is read as gym-CDA's `both` tokenisation gives it (the
   book fields at that level, plus this agent's own resting size at the newest snapshot), then
   projected to `channels` and layer-normalised. The book's channels differ by two orders of
   magnitude (gym-CDA's `tokenize` notes), the same reason its transformer normalises.
2. `num_layers` convolutions along the level axis (kernel `level_kernel`), each mixing
   neighbouring depths: the "spatial" filters DeepLOB applies across price levels.
3. One convolution along the time axis (kernel `time_kernel`, over the `n_hist` snapshots).
4. The feature map is flattened (it keeps every level's position, which a pooled encoder would
   lose), joined with the market-level scalars and the private block, and projected to
   `out_dim`, the latent the pi and vf heads read.

It has no recurrent state and no auxiliary loss, so it runs under any algorithm whose module the
default catalog builds.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, List

import torch
import torch.nn as nn
from ray.rllib.core.columns import Columns
from ray.rllib.core.models.base import ENCODER_OUT, Encoder, Model
from ray.rllib.core.models.configs import ModelConfig
from ray.rllib.core.models.torch.base import TorchModel
from ray.rllib.utils.annotations import override

from gym_continuousDoubleAuction.train.model.encoders import encoder_settings, register
from gym_continuousDoubleAuction.train.model.encoders.obs_layout import ObsLayout, split_private
from gym_continuousDoubleAuction.train.model.encoders.tokenize import tokenize, token_width

NAME = "lob_cnn"
EXTENSION_NAME = "rsi_lob_cnn"
VERSION = "0.1.0"

#: Every key the `lob_cnn` block of `encoder_specs` takes, with its default.
DEFAULTS: Dict[str, Any] = {
    "channels": 32,
    "num_layers": 2,
    "level_kernel": 3,
    "time_kernel": 2,
    "out_dim": 128,
}

#: The algorithms it runs under: the ones whose module the default catalog builds.
ALGORITHMS = ("ppo", "appo", "impala")


def check(settings: Dict[str, Any]) -> None:
    for key in ("channels", "num_layers", "level_kernel", "time_kernel", "out_dim"):
        v = settings[key]
        if not isinstance(v, int) or isinstance(v, bool) or v < 1:
            raise ValueError(f"{NAME}: {key} must be a positive integer; got {v!r}")


@dataclass
class LobCnnEncoderConfig(ModelConfig):
    layout: ObsLayout = None
    channels: int = DEFAULTS["channels"]
    num_layers: int = DEFAULTS["num_layers"]
    level_kernel: int = DEFAULTS["level_kernel"]
    time_kernel: int = DEFAULTS["time_kernel"]
    out_dim: int = DEFAULTS["out_dim"]

    @property
    def output_dims(self):
        return (self.out_dim,)

    def build(self, framework: str = "torch") -> Encoder:
        if framework != "torch":
            raise ValueError(f"{NAME} is torch-only; got framework={framework!r}.")
        return TorchLobCnnEncoder(self)


class TorchLobCnnEncoder(TorchModel, Encoder):
    def __init__(self, config: LobCnnEncoderConfig) -> None:
        TorchModel.__init__(self, config)
        Encoder.__init__(self, config)
        check(
            {
                k: getattr(config, k)
                for k in ("channels", "num_layers", "level_kernel", "time_kernel", "out_dim")
            }
        )
        self.layout = L = config.layout
        c = config.channels
        width = token_width(L)
        self.project = nn.Linear(width, c)
        self.norm_in = nn.LayerNorm(c)
        # "same" padding along levels keeps every level's position in the flattened map.
        self.level_convs = nn.ModuleList(
            nn.Conv2d(c, c, kernel_size=(1, config.level_kernel), padding="same")
            for _ in range(config.num_layers)
        )
        t_kernel = min(config.time_kernel, L.n_hist)
        self.time_conv = nn.Conv2d(c, c, kernel_size=(t_kernel, 1))
        self.act = nn.LeakyReLU(0.01)
        n_time = L.n_hist - t_kernel + 1
        flat = c * n_time * L.k_rows + L.n_hist * L.extra_dim + L.private_dim
        self.head = nn.Sequential(nn.Linear(flat, config.out_dim), nn.Tanh())

    @override(Model)
    def _forward(self, inputs: dict, **kwargs) -> dict:
        obs = inputs[Columns.OBS]
        L = self.layout
        b = obs.shape[0]
        tokens = tokenize(obs, L, "both").reshape(b, L.n_hist, L.k_rows + 1, -1)
        cells = tokens[:, :, : L.k_rows, :]  # (B, T, K, W): the book's levels
        scalars = tokens[:, :, L.k_rows, : L.extra_dim]  # (B, T, extra): the global token
        x = self.norm_in(self.project(cells)).permute(0, 3, 1, 2)  # (B, C, T, K)
        for conv in self.level_convs:
            x = self.act(conv(x))
        x = self.act(self.time_conv(x))
        _book, private = split_private(obs, L)
        z = torch.cat([x.flatten(1), scalars.flatten(1), private], dim=-1)
        return {ENCODER_OUT: self.head(z)}


@register(NAME, defaults=DEFAULTS, extension=EXTENSION_NAME)
def build_lob_cnn_config(
    layout: ObsLayout, spec: Dict[str, Any], input_dims: List[int]
) -> LobCnnEncoderConfig:
    settings = encoder_settings(NAME, spec)
    check(settings)
    return LobCnnEncoderConfig(input_dims=input_dims, layout=layout, **settings)


def _validate(settings: Dict[str, Any], train_config) -> None:
    algorithm = getattr(train_config, "algorithm", "ppo")
    if algorithm not in ALGORITHMS:
        raise ValueError(f"{EXTENSION_NAME}: {NAME} runs under {ALGORITHMS}, not {algorithm!r}")


def _extension():
    from gym_continuousDoubleAuction.train.extensions import Extension

    return Extension(
        name=EXTENSION_NAME,
        version=VERSION,
        defaults={},
        validate=_validate,
        algorithms=ALGORITHMS,
    )


EXTENSION = _extension()
