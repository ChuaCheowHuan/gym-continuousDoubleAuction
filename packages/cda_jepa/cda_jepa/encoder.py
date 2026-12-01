"""Joint-Embedding Predictive Architecture over the order-book grid.

A transformer encoder that, *in addition* to producing the policy's latent,
trains itself on a self-supervised objective: mask part of the book, predict the
masked part's representation from the visible part, and score the prediction
against a slowly-updated copy of the encoder itself. Nothing reconstructs the
input.

Why this objective for this observation
---------------------------------------
The obvious alternative - a masked autoencoder reconstructing the hidden
*input* - fails here for a measured reason. The per-channel standard deviations
of a `both` token `[bid_price, bid_size, ask_price, ask_size]` over 40 real
steps are `[1.27, 8.17, 0.046, 9.52]`: the size channels are `sqrt(volume)` and
run some 200x the ask-price channel. A squared-error loss in input space is
dominated by queue-size jitter, which is the least predictable and least
economically meaningful quantity in the observation.

Predicting in *representation* space removes that by construction. The target is
produced by an encoder that is itself being trained, so anything genuinely
unpredictable is free to be dropped from the representation and the loss stops
paying attention to it. See docs/jepa.md section 2.2.

What is masked
--------------
The observation is a grid, so the masks are structural rather than random
patches, and each asks a microstructure question:

    "level"  hide a contiguous block of book levels, predict them from the rest
             - what shape of depth is consistent with this touch?
    "time"   hide whole snapshots, predict them from the others
             - where is the book heading?
    "random" hide scattered tokens; the ablation baseline that uses no structure

One mask is drawn per forward pass and shared across the batch. Per-sample masks
would make the context sequence ragged, and the gain - decorrelating the mask
from the batch - is not worth a variable-length path here, where a batch is a
few hundred rows and the mask is redrawn every step anyway.

The cost, stated plainly
------------------------
The policy latent is computed from the **unmasked** observation. It has to be:
the agent must act on everything it was given, not on a random subset. So a
training step runs the trunk twice - once unmasked for the policy, once masked
for the objective - plus the target encoder. Inference runs it once, exactly
like `transformer`.

Isolation
---------
This module imports the shared primitives and subclasses none of them.
`tokenize`, `positional_index`, `TransformerBlock`, `AttentionPool` and
`PrivateToken` are all reused as they stand, so selecting `mlp`, `transformer`,
`lstm` or `moe_transformer` produces exactly what it produced before this file
existed. The ~15 lines of "project, norm, add positions, attend, pool" that this
duplicates from `transformer` are the deliberate price of that.

What came from I-JEPA's own code
--------------------------------
The authors' code ships unchanged in this package as the top-level `src` (the
`ijepa` submodule), but this module no longer imports it. Its `apply_masks` is a
`torch.gather` over index lists, and importing it meant a user's own top-level
`src/` could shadow the namespace package and break `import cda_jepa.encoder`
(#5); `_gather` below is that gather, written here. Its predictor does not fit:
it places tokens with fixed 2-D sin-cos positions on a square grid, and the book
grid (snapshots x levels) is not square, while this predictor's learned time and
level embeddings are what every checkpoint holds. The EMA step, the layer-normed
target and the smooth-L1 loss are written inline in its `train.py` (the authors'
I-JEPA script) rather than as functions, so they are written here too.
docs/provenance.md lists each piece.
"""

from __future__ import annotations

import copy
import hashlib
from dataclasses import dataclass
from typing import Any, Dict, List, Optional

import numpy as np
import torch
import torch.nn as nn
import torch.nn.functional as F
from ray.rllib.core.columns import Columns
from ray.rllib.core.models.base import ENCODER_OUT, Encoder, Model
from ray.rllib.core.models.configs import ModelConfig
from ray.rllib.core.models.torch.base import TorchModel
from ray.rllib.utils.annotations import override

from gym_continuousDoubleAuction.train.model.encoders import (
    ENCODER_REGISTRY,
    encoder_settings,
    register,
)
from gym_continuousDoubleAuction.train.model.encoders.blocks import (
    AttentionPool,
    PrivateToken,
    TransformerBlock,
)
from gym_continuousDoubleAuction.train.model.encoders.obs_layout import (
    ObsLayout,
    split_private,
)
from gym_continuousDoubleAuction.train.model.encoders.tokenize import (
    POOLINGS,
    token_shape,
    tokenize,
)
from gym_continuousDoubleAuction.train.model.encoders.transformer import (
    positional_index,
)


def _gather(x: torch.Tensor, index: torch.Tensor) -> torch.Tensor:
    """`x[:, index]` for one index list shared by the batch.

    This is I-JEPA's `apply_masks` for the one-mask case this encoder uses: the
    same `torch.gather`, written here rather than imported. Importing the fork's
    top-level `src` package made a user's own `src/` able to shadow it and break
    `import cda_jepa.encoder` (#5); the gather is a few lines and carries no
    other dependency.
    """
    gather_index = index.view(1, -1, 1).expand(x.shape[0], index.shape[0], x.shape[-1])
    return torch.gather(x, dim=1, index=gather_index)


#: Defaults for the `jepa` block of `encoder_specs`. The transformer keys mean
#: exactly what they do there; the rest configure the objective.
JEPA_DEFAULTS = {
    "tokenization": "both",
    "d_model": 128,
    "num_heads": 4,
    "num_layers": 2,
    "ff_dim": 256,
    "dropout": 0.0,
    "pool": "attention",
    "mask_axis": "level",
    "mask_ratio": 0.4,
    "predictor_layers": 1,
    "predictor_dim": 64,
    "ema_decay": 0.996,
    "aux_loss_coeff": 0.1,
    "variance_coeff": 1.0,
    "world_model": False,
    "world_model_coeff": 0.1,
}


#: What a mask hides. See the module docstring.
MASK_AXES = ("level", "time", "random")

#: Action components and their sizes, for the world model's action embedding.
#: Matches the env's `Dict` action space; a mismatch raises rather than
#: embedding the wrong thing, since the space is config-derived
#: (`tunable_constants.json` -> action_space) and could change under it.
#: `order_slot` is here because it decides which of the agent's own orders a modify or cancel
#: touches; leaving it out made "cancel my first order" and "cancel my third" embed alike
#: (gym-CDA #186). `test_world_model_actions` holds this list equal to the env's `ACTION_KEYS`.
DISCRETE_ACTIONS = ("category", "order_slot", "price", "price_offset")
BOX_ACTIONS = ("size",)

#: Floor the variance hinge pushes the across-batch standard deviation above.
#: Not a knob. The statistic is taken across observations at each masked
#: position (#4). It reads about 0.006 on a fresh default encoder and about
#: 0.15-0.18 after 60-300 pretraining steps on random-agent books, against the
#: ~0.9 the old position-mixed statistic reported. A target of 1.0 is reachable
#: for layer-normed rows only when the batch mean is zero in every dimension;
#: it made the corrected hinge dominate the objective, so the first 100
#: pretraining steps raised the spread but never reduced the prediction loss.
#: At 0.2 the hinge is fully on at initialisation and still slightly on at
#: those trained readings, so it is a mild, constant pressure rather than a
#: switch that only bites in a collapse. The target stays a research decision
#: (cda_jepa #22); this is the value that keeps #4's statistic trainable.
VARIANCE_TARGET = 0.2


def _num_tokens(layout: ObsLayout, tokenization: str) -> int:
    return token_shape(layout, tokenization)[0]


def sample_mask(
    num_tokens: int,
    layout: ObsLayout,
    tokenization: str,
    mask_axis: str,
    mask_ratio: float,
    generator: Optional[torch.Generator] = None,
) -> torch.Tensor:
    """Indices of the tokens to hide. One mask per forward, shared by the batch.

    Args:
        num_tokens: Length of the token sequence.
        layout: The observation layout, for the grid's stride.
        tokenization: Which tokenisation produced the sequence.
        mask_axis: One of `MASK_AXES`.
        mask_ratio: Fraction of tokens to hide.
        generator: Optional RNG, so a test can pin the draw.

    Returns:
        A 1-D long tensor of masked positions, never empty and never the whole
        sequence - a mask covering everything leaves the context encoder no
        input, and an empty one leaves the objective nothing to predict.

        That guarantee needs `num_tokens >= 2`, which is unsatisfiable at 1 and
        is why `TorchJEPAEncoder.__init__` refuses a one-token sequence rather
        than letting this quietly return a degenerate mask.

    Raises:
        ValueError: on an unknown `mask_axis`.
    """
    if mask_axis not in MASK_AXES:
        raise ValueError(f"Unknown mask_axis {mask_axis!r}. Available: {', '.join(MASK_AXES)}.")

    count = int(round(num_tokens * mask_ratio))
    count = max(1, min(count, num_tokens - 1))

    # Draw on the generator's device. On a GPU run this keeps the index tensor
    # there instead of drawing on the CPU and copying it every forward (#14).
    device = generator.device if generator is not None else torch.device("cpu")

    def draw(n, k):
        if generator is None:
            return torch.randperm(n, device=device)[:k]
        return torch.randperm(n, generator=generator, device=device)[:k]

    if mask_axis == "random":
        return draw(num_tokens, count)

    # A tokenisation only has the axes it has, and only `both` has two of them.
    # `level` tokenisation is one snapshot, so it has no time axis; `time`
    # tokenisation makes a whole snapshot one token, so it has no level axis.
    # Asking for the missing axis degenerates to a random mask rather than
    # raising: the axis is a property of the tokenisation, not a user error,
    # and an ablation sweeping (tokenization x mask_axis) should not have to
    # special-case the combinations that collapse.
    if mask_axis == "level":
        if tokenization not in ("level", "both"):
            return draw(num_tokens, count)
        # `k_rows - 1` leaves at least one level visible.
        levels = max(1, min(int(round(layout.k_rows * mask_ratio)), layout.k_rows - 1))
        start = int(
            torch.randint(
                0,
                layout.k_rows - levels + 1,
                (1,),
                generator=generator,
                device=device,
            ).item()
        )
        band = torch.arange(start, start + levels, device=device)
        if tokenization == "level":
            # `k_rows` level tokens plus one global token, which stays visible.
            return band if len(band) < num_tokens else draw(num_tokens, count)

        # `both`: the same contiguous depth band in every snapshot, so the
        # question is "what depth is consistent with this touch" rather than
        # "what happened at t=2".
        stride = layout.k_rows + 1
        times = torch.arange(layout.n_hist, device=device)
        masked = (times.unsqueeze(1) * stride + band).reshape(-1)
        # `k_rows - 1` leaves at least the global token plus one level per
        # snapshot, so this cannot cover everything - but the check is cheap and
        # the contract this function documents is worth enforcing at its exit.
        return masked if len(masked) < num_tokens else draw(num_tokens, count)

    # mask_axis == "time".
    if tokenization not in ("time", "both"):
        return draw(num_tokens, count)
    if tokenization == "time":
        # One token per snapshot, so a draw of `count` tokens already hides
        # whole snapshots.
        return draw(num_tokens, count)

    # `both` lays tokens out time-major, `k_rows + 1` per snapshot.
    stride = layout.k_rows + 1
    # `n_hist - 1` bounds the SNAPSHOTS, which is not the same as bounding
    # the tokens: at n_hist 1 it clamps to 1 of 1 snapshot, and since a
    # snapshot is `stride` tokens that masks the entire sequence - leaving
    # the context encoder no input at all, silently. `n_hist: 1` is a
    # configuration the lstm block explicitly recommends, so this is
    # reachable rather than theoretical.
    snapshots = max(1, min(int(round(layout.n_hist * mask_ratio)), layout.n_hist - 1))
    chosen = draw(layout.n_hist, snapshots)
    offsets = torch.arange(stride, device=device)
    masked = (chosen.unsqueeze(1) * stride + offsets).reshape(-1)
    if len(masked) >= num_tokens:
        # No whole-snapshot mask can leave context here; fall back to the
        # token-level draw, which `count` already bounds below the total.
        return draw(num_tokens, count)
    return masked


class _Trunk(nn.Module):
    """Project tokens, add positions, attend. The part that is EMA-copied.

    Kept as its own module for exactly that reason: the target encoder is a
    frozen copy of this and nothing else, so `copy.deepcopy(self.trunk)` is the
    whole of it. Folding these layers into the encoder would make the copy
    recursive.
    """

    def __init__(
        self, config: "JEPAEncoderConfig", token_dim: int, time_size: int, level_size: int
    ) -> None:
        super().__init__()
        self.project = nn.Linear(token_dim, config.d_model)
        # Not a knob, for the reason in the module docstring: the size channels
        # run ~200x the price channels and share a token with them.
        self.norm_in = nn.LayerNorm(config.d_model)
        self.time_embedding = nn.Embedding(time_size, config.d_model)
        self.level_embedding = nn.Embedding(level_size, config.d_model)
        self.blocks = nn.ModuleList(
            TransformerBlock(
                d_model=config.d_model,
                num_heads=config.num_heads,
                ff_dim=config.ff_dim,
                dropout=config.dropout,
            )
            for _ in range(config.num_layers)
        )
        self.norm_out = nn.LayerNorm(config.d_model)

    def embed(
        self, tokens: torch.Tensor, time_idx: torch.Tensor, level_idx: torch.Tensor
    ) -> torch.Tensor:
        """Tokens plus their positions, before any attention."""
        x = self.norm_in(self.project(tokens))
        return x + self.time_embedding(time_idx) + self.level_embedding(level_idx)

    def forward(
        self,
        tokens: torch.Tensor,
        time_idx: torch.Tensor,
        level_idx: torch.Tensor,
        extra: Optional[torch.Tensor] = None,
    ) -> torch.Tensor:
        """`(B, T, token_dim)` -> `(B, T [+ extra], d_model)`.

        `extra` is appended after the positional embeddings and before the
        blocks - it is the private token, which belongs to no time and no book
        level and so must not receive either embedding.
        """
        x = self.embed(tokens, time_idx, level_idx)
        if extra is not None:
            x = torch.cat([x, extra], dim=-2)
        for block in self.blocks:
            x = block(x)
        return self.norm_out(x)


class _Predictor(nn.Module):
    """Predict masked-position latents from the visible ones.

    Narrower than the trunk by default (`predictor_dim` < `d_model`). That
    asymmetry is deliberate and is part of what discourages collapse: a
    predictor powerful enough to invert any encoding would let the trunk emit
    anything at all, including a constant.
    """

    def __init__(self, config: "JEPAEncoderConfig", time_size: int, level_size: int) -> None:
        super().__init__()
        self.enter = nn.Linear(config.d_model, config.predictor_dim)
        #: Stands in for a hidden token; its position says which one.
        self.mask_token = nn.Parameter(torch.zeros(1, 1, config.predictor_dim))
        nn.init.normal_(self.mask_token, std=0.02)
        self.time_embedding = nn.Embedding(time_size, config.predictor_dim)
        self.level_embedding = nn.Embedding(level_size, config.predictor_dim)
        self.blocks = nn.ModuleList(
            TransformerBlock(
                d_model=config.predictor_dim,
                num_heads=config.num_heads,
                ff_dim=config.predictor_dim * 2,
                dropout=config.dropout,
            )
            for _ in range(config.predictor_layers)
        )
        self.norm = nn.LayerNorm(config.predictor_dim)
        self.leave = nn.Linear(config.predictor_dim, config.d_model)

    def forward(
        self, context: torch.Tensor, masked_time: torch.Tensor, masked_level: torch.Tensor
    ) -> torch.Tensor:
        """`(B, C, d_model)` context -> `(B, M, d_model)` at the masked slots."""
        batch, num_masked = context.shape[0], masked_time.shape[0]

        x = self.enter(context)
        slots = self.mask_token.expand(batch, num_masked, -1)
        slots = slots + self.time_embedding(masked_time) + self.level_embedding(masked_level)

        x = torch.cat([x, slots], dim=-2)
        for block in self.blocks:
            x = block(x)
        return self.leave(self.norm(x[:, -num_masked:]))


class _ActionEmbed(nn.Module):
    """Embed one `Dict` action into `d_model`.

    The discrete components (`DISCRETE_ACTIONS`) get embedding tables and the `Box`
    ones (`BOX_ACTIONS`) a linear layer; the results are summed, so the module is indifferent to the
    order the space happens to enumerate them in.
    """

    def __init__(self, action_space, d_model: int) -> None:
        super().__init__()
        missing = [
            name for name in DISCRETE_ACTIONS + BOX_ACTIONS if name not in action_space.spaces
        ]
        if missing:
            raise ValueError(
                f"The action space is missing {missing}, so the world model "
                "cannot embed an action. DISCRETE_ACTIONS/BOX_ACTIONS in "
                "`jepa` must match the space `Action_Helper.act_space` builds."
            )

        self.discrete = nn.ModuleDict(
            {name: nn.Embedding(int(action_space[name].n), d_model) for name in DISCRETE_ACTIONS}
        )
        box_width = sum(int(np.prod(action_space[name].shape)) for name in BOX_ACTIONS)
        self.box = nn.Linear(box_width, d_model)
        self.norm = nn.LayerNorm(d_model)

    def forward(self, actions: Dict[str, torch.Tensor]) -> torch.Tensor:
        embedded = None
        for name, table in self.discrete.items():
            part = table(actions[name].long().reshape(actions[name].shape[0]))
            embedded = part if embedded is None else embedded + part

        box = torch.cat(
            [actions[name].float().reshape(actions[name].shape[0], -1) for name in BOX_ACTIONS],
            dim=-1,
        )
        return self.norm(embedded + self.box(box))


class _WorldModel(nn.Module):
    """Predict the next observation's latent from this one's, plus the action.

    `z_hat_{t+1} = P(z_t, a_t)`, scored against the EMA target encoder's view of
    `o_{t+1}`. What it learns is the **latent market impact of an order** - how
    the book responds to a market order versus a passive quote versus a cancel -
    which is a first-class microstructure quantity this environment generates
    endogenously.

    The honest bound on it: `z_{t+1}` depends on all `num_agents` actions and
    this conditions on one of them, so the predictor is fitting a conditional
    expectation over the opponents. That is interesting in itself - it is an
    opponent model - but it means the loss has a non-zero floor which is not
    underfitting and should not be tuned away.
    """

    def __init__(self, action_space, d_model: int, hidden: int, dropout: float) -> None:
        super().__init__()
        self.action_embed = _ActionEmbed(action_space, d_model)
        self.predict = nn.Sequential(
            nn.Linear(d_model * 2, hidden),
            nn.GELU(),
            nn.Dropout(dropout),
            nn.Linear(hidden, d_model),
        )

    def forward(self, latent: torch.Tensor, actions: Dict[str, torch.Tensor]) -> torch.Tensor:
        action = self.action_embed(actions)
        return self.predict(torch.cat([latent, action], dim=-1))


@dataclass
class JEPAEncoderConfig(ModelConfig):
    """Config for `TorchJEPAEncoder`."""

    layout: ObsLayout = None
    tokenization: str = JEPA_DEFAULTS["tokenization"]
    d_model: int = JEPA_DEFAULTS["d_model"]
    num_heads: int = JEPA_DEFAULTS["num_heads"]
    num_layers: int = JEPA_DEFAULTS["num_layers"]
    ff_dim: int = JEPA_DEFAULTS["ff_dim"]
    dropout: float = JEPA_DEFAULTS["dropout"]
    pool: str = JEPA_DEFAULTS["pool"]
    mask_axis: str = JEPA_DEFAULTS["mask_axis"]
    mask_ratio: float = JEPA_DEFAULTS["mask_ratio"]
    predictor_layers: int = JEPA_DEFAULTS["predictor_layers"]
    predictor_dim: int = JEPA_DEFAULTS["predictor_dim"]
    ema_decay: float = JEPA_DEFAULTS["ema_decay"]
    #: Weight on the latent-prediction loss. Read by the Learner, not here.
    aux_loss_coeff: float = JEPA_DEFAULTS["aux_loss_coeff"]
    #: Weight on the variance hinge that guards against collapse.
    variance_coeff: float = JEPA_DEFAULTS["variance_coeff"]

    #: Whether to also train the action-conditioned world model. Off by
    #: default: it needs `Columns.NEXT_OBS` in the train batch, which PPO does
    #: not add, so turning it on without the learner connector would train
    #: nothing and say nothing.
    world_model: bool = JEPA_DEFAULTS["world_model"]
    #: Weight on the world-model term. Read by the Learner, not here.
    world_model_coeff: float = JEPA_DEFAULTS["world_model_coeff"]

    #: The env's action space, needed to size the action embedding. Set by
    #: `build_encoder_config`, not by the spec block - it is not a
    #: hyperparameter and must stay out of the encoder fingerprint.
    action_space: Any = None

    #: A `cda_jepa.pretrain` checkpoint to initialise from, or None. Set by
    #: `build_encoder_config`, never by the spec block - it is not a
    #: hyperparameter and must stay out of `encoder_spec`, which is what the
    #: encoder fingerprint hashes.
    pretrained_path: Optional[str] = None

    @property
    def output_dims(self):
        """Becomes `Catalog.latent_dims`, which sizes the pi and vf heads."""
        return (self.d_model,)

    def build(self, framework: str = "torch") -> Encoder:
        if framework != "torch":
            raise ValueError(f"{type(self).__name__} is torch-only; got framework={framework!r}.")
        return TorchJEPAEncoder(self)


class TorchJEPAEncoder(TorchModel, Encoder):
    """Tokenise, attend, pool - and, while training, predict masked latents."""

    def __init__(self, config: JEPAEncoderConfig) -> None:
        TorchModel.__init__(self, config)
        Encoder.__init__(self, config)

        if config.pool not in POOLINGS:
            raise ValueError(f"Unknown pool {config.pool!r}. Available: {', '.join(POOLINGS)}.")
        if config.mask_axis not in MASK_AXES:
            raise ValueError(
                f"Unknown mask_axis {config.mask_axis!r}. Available: {', '.join(MASK_AXES)}."
            )
        if config.num_layers < 1:
            raise ValueError(f"num_layers must be >= 1; got {config.num_layers}.")
        if config.predictor_layers < 1:
            raise ValueError(f"predictor_layers must be >= 1; got {config.predictor_layers}.")
        if not 0.0 < config.mask_ratio < 1.0:
            raise ValueError(
                f"mask_ratio must be in (0, 1); got {config.mask_ratio}. "
                "0 leaves the objective nothing to predict and 1 leaves the "
                "context encoder no input."
            )

        self.layout = config.layout
        self.tokenization = config.tokenization
        self.mask_axis = config.mask_axis
        self.mask_ratio = config.mask_ratio
        self.ema_decay = config.ema_decay
        self.variance_coeff = config.variance_coeff

        num_tokens, token_dim = token_shape(self.layout, self.tokenization)
        if num_tokens < 2:
            # The objective needs at least one hidden token and one visible one,
            # so a single-token sequence cannot produce a usable mask - it would
            # leave the context encoder empty, silently. `tokenization: "time"`
            # at `n_hist: 1` is the reachable case, and `n_hist: 1` is a setting
            # the `lstm` block explicitly recommends.
            raise ValueError(
                f"tokenization {self.tokenization!r} gives {num_tokens} token "
                f"at n_hist={self.layout.n_hist}, and the JEPA objective needs "
                "at least two - one to hide and one to predict from. Use "
                "'both' or 'level' tokenisation, or raise n_hist."
            )
        time_idx, level_idx = positional_index(self.layout, self.tokenization)
        self.register_buffer("time_idx", time_idx, persistent=False)
        self.register_buffer("level_idx", level_idx, persistent=False)
        time_size = int(time_idx.max()) + 1
        level_size = int(level_idx.max()) + 1

        self.trunk = _Trunk(config, token_dim, time_size, level_size)
        self.private_token = (
            PrivateToken(self.layout.private_dim, config.d_model)
            if self.layout.private_dim
            else None
        )
        self.pool = (
            AttentionPool(config.d_model, config.num_heads, config.dropout)
            if config.pool == "attention"
            else None
        )

        # --- Training-only from here down ---------------------------------
        # Both are declared non-inference by JEPARLModule, so an inference-only
        # copy and every champion snapshot drop them.
        #
        # The target is a frozen EMA copy of the trunk. Frozen and slow-moving
        # is the whole anti-collapse mechanism: the predictor is chasing a
        # target that keeps moving, which a constant encoder cannot satisfy.
        self.target_trunk = copy.deepcopy(self.trunk)
        for parameter in self.target_trunk.parameters():
            parameter.requires_grad_(False)

        self.predictor = _Predictor(config, time_size, level_size)

        # The action-conditioned world model, when asked for. Off by default:
        # it needs Columns.NEXT_OBS in the train batch, which PPO does not add,
        # so gym-CDA attaches the learner connector that supplies it only
        # when this is on.
        self.world_model = None
        if config.world_model:
            if config.action_space is None:
                raise ValueError(
                    "world_model needs the action space to size its action "
                    "embedding, and none reached the encoder config. It is set "
                    "by `build_encoder_config`, so this means the encoder was "
                    "built by hand."
                )
            self.world_model = _WorldModel(
                config.action_space,
                config.d_model,
                config.predictor_dim * 2,
                config.dropout,
            )
        self.world_model_coeff = config.world_model_coeff

        #: Stats from the most recent training forward, or None. Written by
        #: `_forward`, taken by `take_jepa_stats`.
        self._jepa_stats = None

        #: This encoder's mask stream. `_mask_generator` is the CPU stream that
        #: decides each draw; `_mask_state` is its serialised state, a buffer so
        #: it travels with the model's `state_dict` (#13). `_mask_device_generator`
        #: is created only on a non-CPU device, seeded from the CPU stream, so the
        #: mask is drawn where it is used rather than copied there each forward (#14).
        self._mask_generator: Optional[torch.Generator] = None
        self._mask_device_generator: Optional[torch.Generator] = None
        self.register_buffer("_mask_state", torch.empty(0, dtype=torch.uint8), persistent=True)

        #: Whether this instance runs the objective at all.
        #:
        #: `ActorCriticEncoder` builds two encoders from one config when
        #: `vf_share_layers` is false - the shipped default - and only the
        #: actor's stats are ever collected (`cda_jepa.learner._jepa_sub_encoder`
        #: takes the first, to avoid double-counting the term). The critic's
        #: copy would therefore run a mask pass, a target pass, the predictor
        #: and the world model on every training forward, and have all of it
        #: discarded - while retaining the autograd graph in `_jepa_stats`
        #: until the next forward overwrote it.
        #:
        #: `JEPARLModule.setup` switches this off on the branch whose stats are
        #: not collected. Left on here so an encoder built outside a module -
        #: the pretrainer builds one, tests build several - still trains.
        self.objective_enabled = True
        self._num_tokens = num_tokens

        #: Stable structural identity of this encoder's mask stream. A digest of
        #: this, not a process-wide build counter, seeds `_mask_rng`, so adding
        #: an encoder earlier in the process no longer shifts every later
        #: encoder's masks (#13). Two encoders built from the same settings share
        #: the initial stream; only the actor's copy runs the objective, and
        #: same-settings comparisons should see the same masks.
        self._mask_signature = (
            self.layout,
            self.tokenization,
            config.d_model,
            config.num_layers,
            config.ff_dim,
            self.mask_axis,
            self.mask_ratio,
            self._num_tokens,
        )

        # Pretrained weights are an *initialisation*, so they load last in
        # `__init__` and anything explicit afterwards wins. That ordering is
        # what makes them safe on the two paths that would otherwise be
        # surprising: a champion snapshot constructs the encoder (loading these)
        # and then `set_state`s the trained weights over them, and a restored
        # run does the same with the checkpoint's. Neither ends up running
        # pretrained weights it did not ask for.
        #
        # Loaded here rather than by the caller because every process that
        # builds an encoder needs them - env runners included - and doing it at
        # construction means there is no window in which some worker holds a
        # differently-initialised trunk.
        if config.pretrained_path:
            from gym_continuousDoubleAuction.train.model.encoders.pretrained import load_state

            self.load_state_dict(load_state(config.pretrained_path))

    # --- The auxiliary objective -----------------------------------------

    def take_jepa_stats(self):
        """The stats from the last training forward, clearing them.

        Taking rather than reading, for the reason `moe_transformer` gives for
        its own: a stale auxiliary loss silently added to a later batch's
        gradient would be invisible, while getting `None` because the plumbing
        broke is not.
        """
        stats, self._jepa_stats = self._jepa_stats, None
        return stats

    def _mask_rng(self) -> torch.Generator:
        """This encoder's own CPU generator for mask sampling, made on first use.

        Drawing masks from the global torch RNG meant every forward - including passes that
        train nothing - moved a seeded run's random stream (gym-CDA #185); CBP keeps a generator of
        its own for the same reason. Seeded from the process's initial seed plus a digest of
        this encoder's structural settings, not a process-wide counter, so build order does not
        change the stream and `torch.manual_seed` before building still makes it reproducible
        (#13). Encoders with identical settings share the initial stream; only the actor runs
        the objective, and comparing two same-settings modules should use the same masks.

        Its state lives in the `_mask_state` buffer, so a restored checkpoint continues the
        stream rather than replaying it (#13). The buffer is applied here when a restored
        encoder has not drawn a mask yet; `_load_from_state_dict` applies it to an existing
        generator, and `_draw_mask` writes it back after each draw.
        """
        generator = getattr(self, "_mask_generator", None)
        if generator is None:
            signature = repr(self._mask_signature).encode("utf-8")
            offset = int.from_bytes(hashlib.blake2b(signature, digest_size=8).digest(), "big")
            seed = (torch.initial_seed() + offset) % (2**63 - 1)
            generator = torch.Generator().manual_seed(seed)
            if self._mask_state.numel():
                generator.set_state(self._mask_state.cpu())
            self._mask_generator = generator
        return generator

    def _draw_mask(self, device: torch.device) -> torch.Tensor:
        """One mask on `device`, from this encoder's serialised stream.

        On CPU the stream draws directly. On another device the CPU stream draws
        only a seed and a device generator draws the mask itself, so the index
        tensor is born where it is used (#14). Either way the CPU stream advances
        and its state is written back, which is what a checkpoint restores (#13).
        """
        stream = self._mask_rng()
        if device.type == "cpu":
            masked = sample_mask(
                self._num_tokens,
                self.layout,
                self.tokenization,
                self.mask_axis,
                self.mask_ratio,
                generator=stream,
            )
        else:
            seed = int(torch.randint(0, 2**63 - 1, (1,), generator=stream).item())
            generator = self._mask_device_generator
            if generator is None or generator.device != device:
                generator = torch.Generator(device=device)
                self._mask_device_generator = generator
            generator.manual_seed(seed)
            masked = sample_mask(
                self._num_tokens,
                self.layout,
                self.tokenization,
                self.mask_axis,
                self.mask_ratio,
                generator=generator,
            )
        self._mask_state = stream.get_state().to(self._mask_state.device)
        return masked

    def _load_from_state_dict(
        self,
        state_dict,
        prefix,
        local_metadata,
        strict,
        missing_keys,
        unexpected_keys,
        error_msgs,
    ) -> None:
        """Load `_mask_state`, and keep older checkpoints loadable without it.

        A checkpoint written before #13 has no mask state. Strict loading would
        otherwise report the new buffer missing; an old checkpoint can only start
        its stream unavailable, which is what it did before.
        """
        key = prefix + "_mask_state"
        saved = state_dict.get(key)
        if saved is not None and saved.shape != self._mask_state.shape:
            # The buffer starts empty and takes whatever size the generator's
            # state has on the device that wrote the checkpoint.
            self._mask_state.resize_(saved.shape)
        super()._load_from_state_dict(
            state_dict,
            prefix,
            local_metadata,
            strict,
            missing_keys,
            unexpected_keys,
            error_msgs,
        )
        if key not in state_dict:
            try:
                missing_keys.remove(key)
            except ValueError:
                pass
        elif saved is not None and saved.numel() and self._mask_generator is not None:
            self._mask_generator.set_state(saved.cpu())

    @torch.no_grad()
    def _update_target(self) -> None:
        """One EMA step of the target trunk toward the online one.

        Callers must only invoke this where a gradient step is about to follow;
        `_forward` gates it on `torch.is_grad_enabled()` for that reason. An
        EMA step taken during a `no_grad` evaluation moves the target without
        any corresponding update to the online trunk, which makes the resulting
        weights a function of how often - and on how much data - the evaluation
        happened to run.

        One fused `_foreach_lerp_` rather than a Python loop over the trunk's
        parameters on every minibatch (#14).
        """
        targets = list(self.target_trunk.parameters())
        if targets:
            onlines = [parameter.detach() for parameter in self.trunk.parameters()]
            torch._foreach_lerp_(targets, onlines, 1.0 - self.ema_decay)
        for target, online in zip(self.target_trunk.buffers(), self.trunk.buffers()):
            target.copy_(online)

    def _jepa_loss(self, tokens: torch.Tensor) -> Dict[str, torch.Tensor]:
        """Mask, predict, score. Returns the loss and the collapse metrics."""
        masked = self._draw_mask(tokens.device)

        keep = torch.ones(self._num_tokens, dtype=torch.bool, device=tokens.device)
        keep[masked] = False
        context_idx = torch.nonzero(keep, as_tuple=False).squeeze(-1)

        # Context: the visible tokens only, but carrying their ORIGINAL
        # positions. Re-indexing them 0..C would tell the encoder the masked
        # levels never existed, instead of that they are hidden.
        context = self.trunk(
            _gather(tokens, context_idx),
            self.time_idx[context_idx],
            self.level_idx[context_idx],
        )

        with torch.no_grad():
            target = self.target_trunk(tokens, self.time_idx, self.level_idx)
            target = _gather(target, masked)
            # Normalised per token, as I-JEPA does: without it the trunk can
            # drive the loss down by shrinking the target's scale, which is
            # collapse by a slower route.
            target = F.layer_norm(target, target.shape[-1:])

        predicted = self.predictor(context, self.time_idx[masked], self.level_idx[masked])

        loss = F.smooth_l1_loss(predicted, target)

        # Collapse metrics and the hinge, both computed on the ONLINE side.
        #
        # `predicted` is the online counterpart of `target`: same positions, same
        # count, and gradients reach both the predictor and, through `context`, the
        # trunk. `target` is built under `no_grad` by a frozen trunk, so statistics
        # read off it carry no gradient and the hinge would be a constant added to
        # the loss (gym-CDA's finding S2-9, in its docs/29_fixed_issues.md). VICReg
        # applies its variance term to the embeddings being trained; BYOL stops the
        # gradient on the target branch alone.
        #
        # Layer-normed like the target before the statistics are taken, so the
        # statistic is on the same scale as the target the predictor chases. The
        # normalisation is per token, over the feature dimension, so it does not
        # remove the across-batch variance these terms are about.
        online = F.layer_norm(predicted, predicted.shape[-1:])

        # A collapsed JEPA drives `loss` to ZERO, which reads as success - so
        # the loss alone cannot tell a working encoder from a dead one. `std` is
        # meant to: the mean per-dimension standard deviation ACROSS THE BATCH,
        # at each masked position, then averaged. Taking it over batch x masked
        # positions measured the predictor's positional spread instead, which
        # stays near 0.9 for a blind trunk (cda_jepa #4); this sees a collapse.
        batch = online.shape[0]
        if batch < 2:
            # The spread of one observation is undefined: the unbiased std is
            # NaN, and `relu(1 - nan)` carried it into the aux loss, `total_loss`
            # and every statistic below (gym-CDA #242). Reachable with one
            # observation and one masked token - a final partial pretraining
            # batch. The hinge is skipped, and `latent_std` says "not measured"
            # rather than a 0 that would read as a collapse.
            std = online.new_full((), float("nan"))
            offdiag = online.new_zeros(())
        else:
            std = online.std(dim=0).mean()

            # Dimensional collapse: variance held up while dimensions become
            # redundant. Off-diagonal covariance catches what `std` alone
            # misses. Per masked position, then averaged, for the same reason
            # the std is: position embeddings must not supply the covariance.
            centred = online - online.mean(dim=0, keepdim=True)
            covariance = torch.einsum("bmd,bme->mde", centred, centred) / (batch - 1)
            diagonal = torch.diagonal(covariance, dim1=-2, dim2=-1)
            off_diagonal = covariance - torch.diag_embed(diagonal)
            offdiag = off_diagonal.abs().mean()

        # VICReg-style hinge, the only term actively pushing back once a collapse
        # starts. See `VARIANCE_TARGET` for why it is never fully off.
        variance_penalty = F.relu(VARIANCE_TARGET - std) if batch >= 2 else online.new_zeros(())

        return {
            "aux_loss": loss + self.variance_coeff * variance_penalty,
            "latent_std": std.detach(),
            "offdiag_cov": offdiag.detach(),
            "predict_loss": loss.detach(),
        }

    def forward_objective(self, obs: torch.Tensor) -> Dict[str, torch.Tensor]:
        """Run only the self-supervised objective, skipping the policy pass.

        The pretrainer and its validation loop need the mask-predict loss and
        nothing the policy head produces. `_forward` has to build the policy
        latent too, which on a training step is a full extra trunk pass whose
        output is discarded (#12); this path tokenises the observation and goes
        straight to `_jepa_loss`.

        Returns the same stats dict `_jepa_loss` returns and does not touch
        `_jepa_stats`: the caller owns these numbers.
        """
        tokens = tokenize(obs, self.layout, self.tokenization)
        if torch.is_grad_enabled():
            self._update_target()
        return self._jepa_loss(tokens)

    # --- The encoder itself ------------------------------------------------

    @override(Model)
    def _forward(self, inputs: dict, **kwargs) -> dict:
        obs = inputs[Columns.OBS]
        tokens = tokenize(obs, self.layout, self.tokenization)

        extra = None
        if self.private_token is not None:
            _book, private = split_private(obs, self.layout)
            extra = self.private_token(private)

        # The POLICY latent, always from the unmasked observation. The agent
        # acts on everything it was given; masking exists only for the
        # objective below.
        x = self.trunk(tokens, self.time_idx, self.level_idx, extra=extra)
        latent = self.pool(x) if self.pool is not None else x.mean(dim=-2)

        # `self.training` and not a flag of our own: mask sampling is
        # stochastic, and PPO's ratio compares a log-prob recorded during
        # rollout against one recomputed on the learner. Anything stochastic on
        # the inference path shows up as noise in that ratio rather than as an
        # error, which is what `test_the_rollout_forward_is_deterministic` exists to
        # catch. The objective therefore runs in train mode only, and the
        # latent above is not affected by it either way.
        if self.training and self.objective_enabled:
            # `is_grad_enabled`, not just `self.training`: the objective has to
            # run in train mode to exist at all, so an evaluation of it runs
            # here too - under `no_grad`, and with no optimiser step to follow.
            # EMA-stepping there would make the checkpoint depend on how often
            # validation ran and how many batches it covered. The pretrainer's
            # `_evaluate` is exactly that caller.
            if torch.is_grad_enabled():
                self._update_target()
            stats = self._jepa_loss(tokens)

            # The world-model term, when it is on AND the batch carries what it
            # needs. Both conditions matter: `Columns.NEXT_OBS` is added by a
            # learner connector, so it is present on the training path and
            # absent everywhere else - `compute_values`, a manual forward, a
            # test that built a batch by hand. Reading it defensively is what
            # keeps those paths working rather than raising on a key PPO never
            # promised.
            if (
                self.world_model is not None
                and Columns.NEXT_OBS in inputs
                and Columns.ACTIONS in inputs
            ):
                stats.update(self._world_model_loss(inputs, x))

            self._jepa_stats = stats

        return {ENCODER_OUT: latent}

    def _world_model_loss(self, inputs: dict, encoded: torch.Tensor) -> Dict[str, torch.Tensor]:
        """`z_hat_{t+1} = P(z_t, a_t)` against the target encoder's `o_{t+1}`.

        `encoded` is the online trunk's output for `o_t`, already computed for
        the policy latent - reused rather than recomputed, so the world model
        costs one extra *target* pass rather than two more passes.

        Mean-pooled rather than run through `self.pool`: the pool is trained by
        the policy gradient, and putting it inside the target path would make
        the world model's target move for reasons that have nothing to do with
        the market.
        """
        next_tokens = tokenize(inputs[Columns.NEXT_OBS], self.layout, self.tokenization)

        with torch.no_grad():
            target = self.target_trunk(next_tokens, self.time_idx, self.level_idx).mean(dim=-2)
            target = F.layer_norm(target, target.shape[-1:])

        predicted = self.world_model(encoded.mean(dim=-2), inputs[Columns.ACTIONS])
        return {"world_loss": F.smooth_l1_loss(predicted, target)}


#: The `encoder_type` this package provides, and the extension a run enables for it.
ENCODER_TYPE = "jepa"
EXTENSION_NAME = "jepa"

#: Where `JEPARLModule` and `CDAJEPALearner` live, for `@register`'s class paths.
_LEARNER_MODULE = "cda_jepa.learner"


def register_encoder(name: str, extension: Optional[str] = EXTENSION_NAME) -> None:
    """Register this encoder with gym-CDA under `name`.

    A function rather than a decorator at import, because gym-CDA before 2.3 still
    registers its own `jepa`: there the package registers nothing under that name
    (see the bottom of this module), and its tests register it under a fixture
    name, which `register` accepts beside the built-in one, to compare the two.
    """

    def build(layout: ObsLayout, spec: Dict[str, Any], input_dims: List[int]):
        settings = encoder_settings(name, spec)
        return JEPAEncoderConfig(input_dims=input_dims, layout=layout, **settings)

    register(
        name,
        defaults=JEPA_DEFAULTS,
        module_class_path=(_LEARNER_MODULE, "JEPARLModule"),
        learner_class_path=(_LEARNER_MODULE, "CDAJEPALearner"),
        extension=extension,
        # The world model predicts the next observation, which PPO's train batch
        # does not carry; gym-CDA attaches the connector that adds it.
        needs_next_obs=lambda settings: bool(settings["world_model"]),
    )(build)


# gym-CDA imports this module the first time a run looks up `jepa` (the
# `gym_cda.encoders` entry point). A gym-CDA that still ships its own `jepa`
# has registered it already, and never imports this module for that name.
if ENCODER_TYPE not in ENCODER_REGISTRY:
    register_encoder(ENCODER_TYPE)
