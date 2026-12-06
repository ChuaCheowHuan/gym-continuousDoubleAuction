"""Continual Backprop: the algorithm, with no RLlib in it.

What this implements
--------------------
Continual Backprop (CBP) is backprop plus a *generate-and-test* process that
continually reinitialises low-utility hidden units. It is not an architecture
and not a loss term - it is a modification to the update rule, applied after
the optimiser step. See `docs/continual_backprop.md` §2.5 for why it belongs on
the Learner rather than in gym-CDA's encoder registry.

Two papers define it and they do not agree in every detail. Where they differ,
the choice is a config knob rather than a decision taken here:

  Nature 2024   Dohare, Hernandez-Garcia, Lan, Rahman, Mahmood & Sutton,
                "Loss of plasticity in deep continual learning". Algorithm 1
                uses the *contribution* utility alone.
  arXiv 2108.06325v3
                Dohare, Sutton & Mahmood, "Continual Backprop: SGD with
                Persistent Randomness". Algorithm 2 adds the Adam-specific
                state resets; Appendix C ablates the utility measures and finds
                the full *overall* utility best, including on the RL task.

`utility: "overall"` is the default because that ablation is the one run on a
reinforcement-learning problem, which is what this project is.

Why this module imports no RLlib
--------------------------------
Everything here is plain torch, so the formulas can be tested against
hand-computed values without building an `Algorithm`. The RLlib wiring - where
the hooks are registered, when the step fires, how the state is checkpointed -
lives in `learner.py`. That split mirrors gym-CDA's `encoders/` (architecture)
versus `moe_learner.py` (wiring).

The unit of time is one optimiser step
--------------------------------------
`replacement_rate` and `maturity_threshold` are both counted in **optimiser
steps**, not environment steps or training iterations (under `fire_on:
"iteration"` the step fires once per iteration, so they count iterations). This matters more here
than in the papers: at this repo's defaults a training iteration performs 4
Adam steps (4 epochs over one full batch, `minibatch_size: null`) against the
320 of the papers' Continual PPO, so a maturity threshold transplanted from
the paper would never be reached. See `docs/settings.md` (Cadence) and
`docs/continual_backprop.md` §3.6.
"""

from __future__ import annotations

import logging
import math
import numbers
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Union

import torch
import torch.nn as nn
from lop.algos.cbp_linear import get_layer_bound

from gym_continuousDoubleAuction.train.model.layout import TrunkOutput, trunk_outputs
from gym_continuousDoubleAuction.train.probe.rank import effective_rank as probe_effective_rank

logger = logging.getLogger(__name__)

#: Utility measures, in the order Appendix C ablates them.
#:
#: `contribution`   - Nature eq. 1: |h| * sum|w_out|.
#: `mean_corrected` - arXiv eq. 4: |h - f_hat| * sum|w_out|. Subtracting the
#:                    running mean activation matters because when a unit is
#:                    removed, gradient descent transfers the *mean* part of its
#:                    contribution to the consumer's bias over time - so that
#:                    part was never really this unit's to be credited with.
#: `overall`        - arXiv eq. 5: the above divided by sum|w_in|. The divisor
#:                    is the "adaptation utility": a unit with small incoming
#:                    weights can change its function faster under Adam, whose
#:                    per-step weight change is bounded by the step size, so it
#:                    is worth more than its contribution alone suggests.
UTILITY_MEASURES = ("contribution", "mean_corrected", "overall")

#: Where replaceable units are looked for. A config knob rather than a constant
#: so that widening the scope is a config change with a name, not a silent
#: behavioural change.
#:
#: `feedforward` - hidden units of a two-Linear feed-forward block, plus the
#:                 trunk-to-head join described in `find_replaceable_layers`.
#:                 Attention projections and embeddings are deliberately
#:                 excluded: a unit there has no single well-defined outgoing
#:                 weight matrix, and zeroing the outgoing weights is the whole
#:                 reason a replacement does not disturb the function.
#: `recurrent`   - everything in `feedforward`, plus the hidden units of the top
#:                 layer of an `nn.LSTM` core (gym-CDA docs/29 S3-32, docs/continual_backprop.md §3.4).
#:                 The `lstm` encoder has nothing replaceable under
#:                 `feedforward`, which is why this exists. See `RecurrentLayer`
#:                 for what a unit is and what is zeroed.
SCOPES = ("feedforward", "recurrent")

#: When the generate-and-test step fires.
#:
#: `adam_step` - after every optimiser step, which is what arXiv Algorithm 3
#:               (Continual PPO) specifies: "Update the weights of both networks
#:               using Adam; Update the weights of both networks using
#:               generate-and-test", inside the minibatch loop.
#: `iteration` - once per training iteration. PPO's ratio
#:               `exp(logp_new - logp_old)` compares a rollout log-prob against
#:               one recomputed on the learner, and a replacement between
#:               minibatches moves the network underneath a `logp_old` recorded
#:               before it. The papers do it per Adam step anyway and it worked
#:               over 100M steps, so `adam_step` is the default - but the
#:               conservative placement stays available.
FIRE_ON = ("adam_step", "iteration")

#: The optimiser a replacing run trains with.
#:
#: `adam_gnt`   - the authors' `AdamGnT` (`lop.utils.AdamGnT`, imported, never
#:                copied). It keeps Adam's timestep per weight, so a
#:                replacement can reset it for exactly the replaced weights,
#:                as arXiv Algorithm 2 specifies. The default for a new run.
#: `torch_adam` - `torch.optim.Adam`, which keeps one timestep per tensor: the
#:                moments are reset, the timestep cannot be. What every run
#:                did before this setting existed, so a settings block without
#:                it (a checkpoint's own recorded settings) means this.
OPTIMIZERS = ("adam_gnt", "torch_adam")

#: How many mature units a step replaces. Each carries a fractional counter `c`
#: that grows every step on which some unit is eligible; they differ in what it
#: grows by and in what a full counter buys.
#:
#: `arxiv`  - arXiv 2108.06325v3 Algorithms 1 and 2: "n_l * rho of eligible
#:            features". `c += n_l * rho`, with `n_l` the layer's width, and
#:            every whole unit the counter holds is replaced (`floor(c)`, never
#:            more than are eligible). The default for a new run.
#: `lop`    - the authors' GnT (`lop.algos.gnt`, `accumulate=True`):
#:            `c += |eligible| * rho`, then `floor(c)` as `arxiv`. Slower than
#:            the paper while units are still maturing. What `arxiv` meant
#:            before cda-cbp issue #2; kept so lop's own runs can be matched.
#: `nature` - the Nature paper's Algorithm 1: `c += |eligible| * rho`, and
#:            `if c > 1` at most one unit per layer per step. What every run
#:            did before this setting existed, so a settings block without it
#:            means this.
#:            The counter is capped at one pending unit after each step, since
#:            no more can be spent (#26).
#:
#: Under `arxiv` and `lop` a counter above the eligible count is kept and spent
#: in a burst as units mature, as both papers' counters do; the owner chose
#: (2026-12-06, #26) to keep that and cap only `nature`.
#:
#: At this project's rate (1e-4 over 256 units, 0.026 per step once every unit
#: is mature) the three differ only while units mature, when a step lands the
#: counter on exactly 1, or when it carries the counter past 2.
COUNT_RULES = ("arxiv", "lop", "nature")

#: Modules allowed between a layer's two Linears. Anything else means the pair
#: is not a plain feed-forward block and is left alone.
_PASSTHROUGH = (
    nn.ReLU,
    nn.GELU,
    nn.Tanh,
    nn.ELU,
    nn.SiLU,
    nn.Sigmoid,
    nn.LeakyReLU,
    nn.Dropout,
    nn.Identity,
)

#: Modules that *are* the hidden nonlinearity, i.e. whose output is `h`.
_ACTIVATIONS = (nn.ReLU, nn.GELU, nn.Tanh, nn.ELU, nn.SiLU, nn.Sigmoid, nn.LeakyReLU)

#: The bounded activations, and the |h| past which their local gradient vanishes.
#: Only these can be saturated in the arXiv Appendix G sense; GELU and the other
#: unbounded activations keep a gradient near 1 for large inputs.
_SATURATION_CUTOFFS = {nn.Tanh: 0.9, nn.Sigmoid: 0.9}


@dataclass(frozen=True)
class CBPConfig:
    """One run's Continual Backprop settings.

    Built from the `cbp` extension's settings (`config.to_cbp_config`, every key
    in `docs/settings.md`), or from a legacy checkpoint's `continual_backprop`
    group (`from_dict`), and carried to the Learner through RLlib's
    `learner_config_dict`.
    """

    enabled: bool = False
    #: Compute and log the utility and the plasticity correlates, but never
    #: replace anything. This is docs/continual_backprop.md §4.1 (Proposal A): it cannot change a run's
    #: trajectory, and it answers whether this system loses plasticity at all -
    #: which is the question the mechanism is only worth enabling *after*.
    metrics_only: bool = False
    replacement_rate: float = 1e-4
    maturity_threshold: int = 100
    utility_decay: float = 0.99
    utility: str = "overall"
    scope: str = "feedforward"
    fire_on: str = "adam_step"
    reset_optimizer_state: bool = True
    #: `torch_adam` here, not the `adam_gnt` of a new run's defaults: a
    #: checkpoint is rebuilt from its own recorded settings, and one written
    #: before this key existed trained with torch Adam. See `OPTIMIZERS`.
    optimizer: str = "torch_adam"
    #: `nature` here for the same reason; a new run's default is `arxiv`. See `COUNT_RULES`.
    count_rule: str = "nature"
    #: Move a replaced unit's mean contribution into the next layer's bias before its
    #: outgoing weights are zeroed, so the output does not jump (gym-CDA docs/29 R-13, #183). Off by
    #: default: the papers' rule zeroes and leaves the bias alone, and gym-CDA's `docs/16` §16.13
    #: measured CBP that way.
    compensate_mean: bool = False
    #: Mean |activation| below which a unit counts as dead, for the metric only.
    dead_unit_threshold: float = 0.01
    #: The effective-rank metric runs an SVD, so it is not worth doing on every
    #: minibatch. Also gates keeping an activation matrix in the forward hook.
    metrics_every_n_updates: int = 10

    def __post_init__(self) -> None:
        # Types first: a string such as "false" is truthy, and a string rate would
        # raise a bare TypeError from the range check below. Both were accepted
        # silently enough to run the wrong experiment (#12).
        for name in ("enabled", "metrics_only", "reset_optimizer_state", "compensate_mean"):
            if not isinstance(getattr(self, name), bool):
                raise ValueError(f"{name} must be a bool, got {getattr(self, name)!r}.")
        for name in ("replacement_rate", "utility_decay", "dead_unit_threshold"):
            value = getattr(self, name)
            if isinstance(value, bool) or not isinstance(value, numbers.Real):
                raise ValueError(f"{name} must be a real number, got {value!r}.")
        for name in ("maturity_threshold", "metrics_every_n_updates"):
            value = getattr(self, name)
            if isinstance(value, bool) or not isinstance(value, numbers.Integral):
                raise ValueError(f"{name} must be an integer, got {value!r}.")

        if self.utility not in UTILITY_MEASURES:
            raise ValueError(
                f"Unknown utility {self.utility!r}. Available: {', '.join(UTILITY_MEASURES)}."
            )
        if self.scope not in SCOPES:
            raise ValueError(f"Unknown scope {self.scope!r}. Available: {', '.join(SCOPES)}.")
        if self.optimizer not in OPTIMIZERS:
            raise ValueError(
                f"Unknown optimizer {self.optimizer!r}. Available: {', '.join(OPTIMIZERS)}."
            )
        if self.count_rule not in COUNT_RULES:
            raise ValueError(
                f"Unknown count_rule {self.count_rule!r}. Available: {', '.join(COUNT_RULES)}."
            )
        if self.fire_on not in FIRE_ON:
            raise ValueError(f"Unknown fire_on {self.fire_on!r}. Available: {', '.join(FIRE_ON)}.")
        if not 0.0 <= self.utility_decay < 1.0:
            raise ValueError(
                f"utility_decay must be in [0, 1), got {self.utility_decay}. "
                "It is the decay of a running average; 1.0 would never update."
            )
        if self.replacement_rate < 0.0:
            raise ValueError(f"replacement_rate must be >= 0, got {self.replacement_rate}.")
        if self.maturity_threshold < 0:
            raise ValueError(f"maturity_threshold must be >= 0, got {self.maturity_threshold}.")
        if self.metrics_every_n_updates < 1:
            raise ValueError(
                f"metrics_every_n_updates must be >= 1, got {self.metrics_every_n_updates}."
            )
        if self.dead_unit_threshold < 0.0:
            raise ValueError(f"dead_unit_threshold must be >= 0, got {self.dead_unit_threshold}.")
        if self.compensate_mean and self.scope == "recurrent":
            logger.warning(
                "compensate_mean is set with scope='recurrent': an LSTM layer has no "
                "single consumer bias to compensate, so the setting applies only to "
                "the feed-forward layers."
            )

    @classmethod
    def from_dict(cls, values: Optional[Dict[str, Any]]) -> "CBPConfig":
        """Build from a legacy `continual_backprop` group, whose keys carry a `cbp_` prefix.

        That group is what a checkpoint written while CBP was part of gym-CDA
        carries (`learner._as_config`). It predates `optimizer` and
        `count_rule`, so they are not read here and take the legacy defaults.
        """
        values = values or {}
        fields = {
            key: values[f"cbp_{key}"]
            for key in (
                "enabled",
                "metrics_only",
                "replacement_rate",
                "maturity_threshold",
                "utility_decay",
                "utility",
                "scope",
                "fire_on",
                "reset_optimizer_state",
                "compensate_mean",
                "dead_unit_threshold",
                "metrics_every_n_updates",
            )
            if f"cbp_{key}" in values
        }
        return cls(**fields)

    @property
    def active(self) -> bool:
        """Whether anything at all should happen. Off means a no-op learner."""
        return self.enabled or self.metrics_only

    @property
    def replaces(self) -> bool:
        """Whether units are actually replaced, as opposed to only measured."""
        return self.enabled and not self.metrics_only


@dataclass
class ReplaceableLayer:
    """One layer of hidden units with a clean incoming/outgoing split.

    `incoming.weight` is `(n_units, fan_in)`, so unit `i`'s incoming weights are
    row `i`. Each outgoing `weight` is `(fan_out, n_units)`, so unit `i`'s
    outgoing weights are column `i`.

    `outgoing` is a *list* because a shared trunk feeds both the policy and the
    value head. The utility sums over all of them and a replacement zeroes all
    of them, which is the same rule as for a single consumer.
    """

    name: str
    incoming: nn.Linear
    outgoing: List[nn.Linear]
    #: The module whose output is `h`. None for a linear-only block, in which
    #: case the incoming Linear's own output is the hidden representation.
    activation: Optional[nn.Module] = None

    @property
    def num_units(self) -> int:
        return self.incoming.out_features

    @property
    def hook_target(self) -> nn.Module:
        """The module to hang the forward hook on to observe `h`."""
        return self.activation if self.activation is not None else self.incoming

    # The four things the algorithm asks of a layer besides replacing it. They
    # are methods so that `RecurrentLayer`, whose units are not a row of a
    # Linear, answers the same questions without the algorithm knowing which
    # kind it holds.

    @property
    def device(self) -> torch.device:
        return self.incoming.weight.device

    @property
    def trained(self) -> bool:
        return self.incoming.weight.requires_grad

    @property
    def saturation_cutoff(self) -> Optional[float]:
        """The |h| past which this layer's activation saturates, or None.

        None means the activation is unbounded (GELU, SiLU, ReLU, or no
        activation), so "saturated" does not describe any of its units. The
        metric is left out for those layers rather than reported as zero, so a
        module's max is over the layers where the number means something.
        """
        for kind, cutoff in _SATURATION_CUTOFFS.items():
            if isinstance(self.activation, kind):
                return cutoff
        return None

    def incoming_abs_sum(self) -> torch.Tensor:
        """`sum_j |w_in[i, j]|` per unit `i`: row `i` of the `(n_units, fan_in)` weight."""
        return self.incoming.weight.detach().abs().sum(dim=1)

    def outgoing_abs_sum(self) -> torch.Tensor:
        """`sum_k |w_out[i, k]|` per unit `i`, over every consumer."""
        terms = [out.weight.detach().abs().sum(dim=0) for out in self.outgoing]
        return sum(terms, torch.zeros(self.num_units, device=self.device))

    def mean_weight_magnitude(self) -> float:
        return float(self.incoming.weight.detach().abs().mean().item())


def _per_weight_slots(slots: Dict[str, Any], param: torch.Tensor) -> List[torch.Tensor]:
    """The optimiser buffers that hold one entry per weight of `param`.

    Adam's moments (and AMSGrad's maximum) always; the timestep too under
    `AdamGnT`, which keeps it per weight. torch Adam's timestep is a scalar for
    the whole tensor and is left alone: it cannot be reset for one unit.
    """
    return [
        value
        for value in slots.values()
        if isinstance(value, torch.Tensor) and value.shape == param.shape
    ]


@dataclass
class RecurrentLayer:
    """The hidden units of the top layer of an `nn.LSTM`, as one replaceable layer.

    A unit `i` is hidden unit `i` of the layer whose output the LSTM returns.
    PyTorch stacks the four gates, so its parameters are scattered:

      incoming  rows `i, H+i, 2H+i, 3H+i` of `weight_ih` and of `weight_hh`, and
                the same four entries of `bias_ih` and `bias_hh`. The gates are
                all *inputs* to the unit, so they are all incoming.
      outgoing  column `i` of `weight_hh` (every gate of every unit reads
                `h_i` at the next step) and column `i` of each head Linear that
                consumes the LSTM's output. Another stacked LSTM layer above
                this one would be a consumer too; only the top layer is covered,
                because only its activation is the module's observable output.

    A replacement resamples the incoming entries, sets the biases to 0 and zeroes
    the outgoing columns, exactly the Linear rule. Zeroing is what makes the new
    unit inert at that instant: nothing reads `h_i`, so its fresh weights reach
    no output. The four entries `weight_hh[g*H+i, i]` are in both sets (the unit
    reading its own previous state); outgoing is applied last, so they end at 0.

    What this does not do, and the Linear case does not need to: the unit's cell
    state `c_i` is not touched, because it is not a parameter. A replacement
    mid-training leaves each stored sequence's carried state as computed with the
    old weights until the sequence is recomputed.
    """

    name: str
    lstm: nn.LSTM
    outgoing: List[nn.Linear]
    #: Which LSTM layer's parameters carry the units. The top one.
    layer_index: int = 0

    def __post_init__(self) -> None:
        if self.lstm.bidirectional or self.lstm.proj_size:
            raise ValueError(
                "RecurrentLayer covers a plain unidirectional LSTM: with "
                "bidirectional or proj_size the output is not the hidden units."
            )

    @property
    def num_units(self) -> int:
        return self.lstm.hidden_size

    @property
    def hook_target(self) -> nn.Module:
        return self.lstm

    def _p(self, kind: str) -> torch.Tensor:
        return getattr(self.lstm, f"{kind}_l{self.layer_index}")

    def _gate_rows(self) -> torch.Tensor:
        h = self.lstm.hidden_size
        return torch.arange(4, device=self.device).unsqueeze(1) * h + torch.arange(
            h, device=self.device
        ).unsqueeze(0)  # (4, H): [gate, unit] -> row

    @property
    def device(self) -> torch.device:
        return self._p("weight_ih").device

    @property
    def trained(self) -> bool:
        return self._p("weight_ih").requires_grad

    @property
    def saturation_cutoff(self) -> Optional[float]:
        """An LSTM's hidden state is a tanh, so it has tanh's 0.9 cutoff."""
        return _SATURATION_CUTOFFS[nn.Tanh]

    def incoming_abs_sum(self) -> torch.Tensor:
        rows = self._gate_rows()
        total = self._p("weight_ih").detach().abs()[rows].sum(dim=(0, 2))
        return total + self._p("weight_hh").detach().abs()[rows].sum(dim=(0, 2))

    def outgoing_abs_sum(self) -> torch.Tensor:
        total = self._p("weight_hh").detach().abs().sum(dim=0)
        for out in self.outgoing:
            total = total + out.weight.detach().abs().sum(dim=0)
        return total

    def mean_weight_magnitude(self) -> float:
        return float(
            torch.cat(
                [
                    self._p("weight_ih").detach().abs().flatten(),
                    self._p("weight_hh").detach().abs().flatten(),
                ]
            )
            .mean()
            .item()
        )

    def reinitialise(self, index: int, generator: Optional[torch.Generator]) -> None:
        """Resample the unit's incoming entries and zero its outgoing ones."""
        h = self.lstm.hidden_size
        # `nn.LSTM`'s own default: U(-1/sqrt(hidden), 1/sqrt(hidden)) for every
        # weight, input and recurrent alike.
        bound = 1.0 / math.sqrt(h)
        rows = [g * h + index for g in range(4)]
        with torch.no_grad():
            for kind in ("weight_ih", "weight_hh"):
                weight = self._p(kind)
                for row in rows:
                    weight[row] = torch.empty_like(weight[row]).uniform_(
                        -bound, bound, generator=generator
                    )
            for kind in ("bias_ih", "bias_hh"):
                if self.lstm.bias:
                    self._p(kind)[rows] = 0.0
            # Outgoing last, so the self-recurrent entries end at 0.
            self._p("weight_hh")[:, index] = 0.0
            for out in self.outgoing:
                out.weight[:, index] = 0.0

    def reset_optimizer_slots(self, optimizer: torch.optim.Optimizer, index: int) -> None:
        """Zero Adam's per-weight state for every entry `reinitialise` just reset."""
        h = self.lstm.hidden_size
        rows = [g * h + index for g in range(4)]
        targets = [("weight_ih", rows, None), ("weight_hh", rows, None), ("weight_hh", None, index)]
        if self.lstm.bias:
            targets += [("bias_ih", rows, None), ("bias_hh", rows, None)]
        with torch.no_grad():
            for kind, row_idx, col_idx in targets:
                param = self._p(kind)
                for buffer in _per_weight_slots(optimizer.state.get(param) or {}, param):
                    if row_idx is not None:
                        buffer[row_idx] = 0.0
                    else:
                        buffer[:, col_idx] = 0.0
            for out in self.outgoing:
                for buffer in _per_weight_slots(optimizer.state.get(out.weight) or {}, out.weight):
                    buffer[:, index] = 0.0


#: A replaceable layer: a Linear block or an LSTM core. Both expose the same
#: small interface, which is why the algorithm does not branch on the type.
Layer = Union[ReplaceableLayer, RecurrentLayer]


# --- Layer discovery --------------------------------------------------------


def _sequential_layers(seq: nn.Sequential, prefix: str) -> List[ReplaceableLayer]:
    """Replaceable layers wholly contained in one `nn.Sequential`.

    A layer is a `Linear -> (activation) -> Linear` run with nothing but
    pass-through modules in between. `blocks.feedforward`, the MoE experts,
    `jepa.predict` and the stock MLP's hidden layers all have exactly this
    shape. `token_embed.token_mlp` does not: it is `Linear -> GELU` with no
    second Linear, so it is never registered - and with nothing else of this
    shape in it, the `lstm` encoder has no replaceable layer at all.
    """
    layers: List[ReplaceableLayer] = []
    children = list(seq)
    for i, first in enumerate(children):
        if not isinstance(first, nn.Linear):
            continue
        activation = None
        for j in range(i + 1, len(children)):
            nxt = children[j]
            if isinstance(nxt, nn.Linear):
                layers.append(
                    ReplaceableLayer(
                        name=f"{prefix}.{i}",
                        incoming=first,
                        outgoing=[nxt],
                        activation=activation,
                    )
                )
                break
            if isinstance(nxt, _ACTIVATIONS) and activation is None:
                activation = nxt
            elif not isinstance(nxt, _PASSTHROUGH):
                # A LayerNorm, an attention block, a reshape - not a plain
                # feed-forward pair, so this Linear has no single consumer.
                break
    return layers


def _head_consumers(heads: List[nn.Module], width: int) -> List[nn.Linear]:
    """The first Linear of each head, where it reads a vector of `width`."""
    consumers = []
    for head in heads:
        first = next((m for m in head.modules() if isinstance(m, nn.Linear)), None)
        if first is not None and first.in_features == width:
            consumers.append(first)
    return consumers


def _trunk_consumers(trunk: TrunkOutput, width: int) -> List[nn.Linear]:
    """Every Linear that reads the trunk's output: `pi`/`vf`, then the extra heads.

    An extra head is a module another extension added and declared in
    `extra_trunk_heads` (cda-discorl's `aux_pi`, `disco_heads`). A container of
    parallel heads (`nn.ModuleDict`, `nn.ModuleList`) contributes each of its
    heads, since every one reads the trunk; any other module, its first Linear.
    Leaving one out would have it read a replaced unit with the old unit's
    weights (#3).
    """
    extra: List[nn.Module] = []
    pending = list(trunk.extra_heads)
    while pending:
        head = pending.pop(0)
        if isinstance(head, (nn.ModuleDict, nn.ModuleList)):
            pending[:0] = list(head.children())
        else:
            extra.append(head)
    return _head_consumers(trunk.heads, width) + _head_consumers(extra, width)


def _trunk_head_layers(module: nn.Module) -> List[ReplaceableLayer]:
    """The layer whose units live in the trunk but whose consumer is the head.

    This is the one a walker confined to the encoder silently misses, and
    missing it would halve the mechanism on the default network. In a stock PPO
    module the encoder ends with `... Linear -> activation` and the pi/vf heads
    begin with their own Linear, so the *last* hidden layer's outgoing weights
    are not in the encoder at all:

        encoder.actor_encoder.net.mlp.2: Linear 256->256   <- incoming
        encoder.actor_encoder.net.mlp.3: Tanh              <- h
        pi.net.mlp.0:                    Linear 256->26    <- outgoing

    Only applied to an MLP trunk. A transformer trunk ends in pooling and a
    LayerNorm rather than a bare Linear, so there is no well-defined unit to
    join across; those encoders contribute their feed-forward blocks through
    `_sequential_layers` and nothing else. Which trunks exist and which heads
    read them comes from `layout.trunk_outputs`, so this function knows no
    attribute path of the model.
    """
    layers: List[ReplaceableLayer] = []
    for trunk in trunk_outputs(module):
        if trunk.mlp is None:
            continue
        children = list(trunk.mlp)
        last_linear = next(
            (i for i in reversed(range(len(children))) if isinstance(children[i], nn.Linear)),
            None,
        )
        if last_linear is None:
            continue
        # Anything after the final Linear other than an activation means the
        # trunk's output is not simply that layer's units.
        tail = children[last_linear + 1 :]
        if any(not isinstance(m, _PASSTHROUGH) for m in tail):
            continue
        activation = next((m for m in tail if isinstance(m, _ACTIVATIONS)), None)

        consumers = _trunk_consumers(trunk, children[last_linear].out_features)
        if consumers:
            layers.append(
                ReplaceableLayer(
                    name=f"{trunk.mlp_path}.{last_linear}",
                    incoming=children[last_linear],
                    outgoing=consumers,
                    activation=activation,
                )
            )
    return layers


def _recurrent_layers(module: nn.Module) -> List["RecurrentLayer"]:
    """The LSTM core of each trunk, paired with the heads that read its output.

    The same trunk-to-head pairing as `_trunk_head_layers`, from
    `layout.trunk_outputs`. A bidirectional or projected LSTM, or one whose
    heads do not read a vector of its width, is skipped rather than guessed at.
    """
    layers: List[RecurrentLayer] = []
    for trunk in trunk_outputs(module):
        lstm = trunk.lstm
        if lstm is None or lstm.bidirectional or lstm.proj_size:
            continue
        consumers = _trunk_consumers(trunk, lstm.hidden_size)
        if consumers:
            layers.append(
                RecurrentLayer(
                    name=str(trunk.lstm_path),
                    lstm=lstm,
                    outgoing=consumers,
                    layer_index=lstm.num_layers - 1,
                )
            )
    return layers


def find_replaceable_layers(module: nn.Module, scope: str = "feedforward") -> List[Layer]:
    """Every layer of this module whose units CBP may replace.

    Two sources, and both are needed for the default network:

      1. Feed-forward blocks wholly inside one `nn.Sequential`.
      2. The trunk's final hidden layer, whose consumer is the pi/vf head.

    On the shipped default (`mlp`, `vf_share_layers: false`) this returns
    exactly four layers - two per network, policy and value - which is the
    (256, tanh, 256, tanh, Linear) network the papers' Continual PPO used.

    Ordered by `named_modules` traversal so the result is deterministic, which
    is what lets the state be keyed by layer name across a checkpoint.

    **Unwrapped first**, which is load-bearing in two ways at `num_learners > 1`.
    RLlib wraps each module in a `TorchDDPRLModule` at the end of
    `TorchLearner.build`, i.e. before anything here runs. That class subclasses
    `DistributedDataParallel`, keeps the real module as a submodule named
    `module`, and defines no attribute forwarding - so `_trunk_head_layers`
    would find no `encoder`, no `pi` and no `vf`, silently return nothing, and
    leave the default network with 2 replaceable layers instead of 4. It would
    also prefix every name from `named_modules` with `module.`, so the state
    keys of a distributed run would not match those of a single-learner one and
    a checkpoint could not move between them. `unwrapped()` is defined on the
    base `RLModule` and returns `self`, so this costs an undistributed run
    nothing.
    """
    if scope not in SCOPES:
        raise ValueError(f"Unknown scope {scope!r}. Available: {', '.join(SCOPES)}.")

    unwrapped = getattr(module, "unwrapped", None)
    if callable(unwrapped):
        module = unwrapped()

    layers: List[Layer] = []
    for name, sub in module.named_modules():
        if isinstance(sub, nn.Sequential):
            layers.extend(_sequential_layers(sub, name))
    layers.extend(_trunk_head_layers(module))
    if scope == "recurrent":
        layers.extend(_recurrent_layers(module))

    # A Linear can be the incoming weight of at most one layer. Nested
    # Sequentials are visited more than once by `named_modules`, so without
    # this a block could be registered twice and have its utility updated
    # twice per step.
    seen, unique = set(), []
    for layer in layers:
        key = id(layer.lstm) if isinstance(layer, RecurrentLayer) else id(layer.incoming)
        if key in seen or not _is_trained(layer):
            continue
        seen.add(key)
        unique.append(layer)
    return unique


def _is_trained(layer: Layer) -> bool:
    """Whether gradient descent is what maintains this layer's weights.

    Continual Backprop replaces units that *learning* has left useless, and
    then lets gradient descent decide whether they earn their way back. A layer
    no optimiser is updating gets neither half of that, so replacing its units
    would be pure damage.

    The case that makes this necessary rather than defensive is the `jepa`
    encoder's `target_trunk`: an EMA copy of the context trunk held under
    stop-gradient, which `_sequential_layers` finds because it is structurally
    identical to the trunk it mirrors. Reinitialising a unit there would break
    the EMA relationship the whole objective rests on, and would not be undone
    by any subsequent update, because nothing updates it.
    """
    return layer.trained


# --- Per-layer state --------------------------------------------------------


@dataclass
class CBPLayerState:
    """Utility, mean activation, age and the replacement accumulator.

    Held on the Learner rather than registered as module buffers, deliberately:
    a champion snapshot is an inference-only copy of the module, and state
    attached to the module would ride into every one of them as dead weight -
    the problem cda-jepa's JEPA learner keeps a training-only list to solve. Keeping
    it here avoids the problem instead of managing it.
    """

    utility: torch.Tensor
    mean_act: torch.Tensor
    age: torch.Tensor
    accumulator: float = 0.0
    replacements: int = 0
    #: The eligible count seen on the previous step, when no replacement has
    #: happened since. Ages only rise until a replacement resets them, so a
    #: positive value proves the next step still has an eligible unit: `arxiv`
    #: can then grow its counter (which needs only the layer width) without
    #: reading the count back from the device (#24).
    n_eligible_last: int = 0

    @classmethod
    def zeros(cls, num_units: int, device=None) -> "CBPLayerState":
        return cls(
            utility=torch.zeros(num_units, device=device),
            mean_act=torch.zeros(num_units, device=device),
            age=torch.zeros(num_units, dtype=torch.long, device=device),
        )

    def get_state(self) -> Dict[str, Any]:
        """A snapshot, not a view.

        `.detach().cpu()` on a tensor already on the CPU returns *the same
        object*, so without the clone the returned dict would alias the live
        state: a checkpoint would serialise whatever the values had become by
        the time it was written rather than what they were when it was taken,
        and any holder of the dict would watch it change underneath them.
        """
        return {
            "utility": self.utility.detach().cpu().clone(),
            "mean_act": self.mean_act.detach().cpu().clone(),
            "age": self.age.detach().cpu().clone(),
            "accumulator": self.accumulator,
            "replacements": self.replacements,
        }

    def set_state(self, state: Dict[str, Any]) -> None:
        """Restore from a snapshot, without aliasing it.

        Cloned for the same reason `get_state` clones, in the other direction:
        `.to(device)` is a no-op returning the same object when the tensor is
        already there, which would leave the live state and the restored dict
        sharing storage - so the next update would write through into the
        checkpoint the caller still holds.
        """
        device = self.utility.device
        self.utility = state["utility"].to(device).clone()
        self.mean_act = state["mean_act"].to(device).clone()
        self.age = state["age"].to(device).clone()
        self.accumulator = float(state["accumulator"])
        self.replacements = int(state["replacements"])
        # Not checkpointed: zero forces the first post-resume step to read the
        # count and rebuild this cache, which is cheaper than another state key.
        self.n_eligible_last = 0


def bias_corrected(value: torch.Tensor, age: torch.Tensor, decay: float) -> torch.Tensor:
    """`v / (1 - decay^age)`, arXiv eqs. 3 and 7.

    A running average started at zero is biased toward zero for as long as it
    has been running; dividing by `1 - decay^age` removes that. Without it a
    freshly reinitialised unit looks useless for the ~1/(1-decay) steps it takes
    its average to charge up, and would be selected again immediately - which is
    the failure the maturity threshold is the *second* line of defence against.

    Age 0 gives a zero denominator; those units have no estimate yet, so the
    uncorrected zero is returned for them.
    """
    correction = 1.0 - decay ** age.clamp(min=1).to(value.dtype)
    return torch.where(age > 0, value / correction, value)


# --- The algorithm ----------------------------------------------------------


def _outgoing_abs_sum(layer: Layer) -> torch.Tensor:
    """`sum_k |w_out[i, k]|` per unit `i`, over every consumer."""
    return layer.outgoing_abs_sum()


def _incoming_abs_sum(layer: Layer) -> torch.Tensor:
    """`sum_j |w_in[i, j]|` per unit `i`."""
    return layer.incoming_abs_sum()


def update_utility(
    state: CBPLayerState,
    layer: Layer,
    stats: Dict[str, torch.Tensor],
    config: CBPConfig,
) -> torch.Tensor:
    """Advance age and utility by one optimiser step; return bias-corrected `u`.

    `stats` comes from the forward hook and holds per-unit reductions of `h`
    over the minibatch - see `activation_stats`. The papers define the utility
    on a single example; with minibatches, Nature's Methods section says the
    instantaneous contribution may be averaged over the minibatch, which is
    what the hook does before this is called.

    Order matters: age is incremented first, so a unit replaced on the previous
    step is age 1 here rather than age 0, and `bias_corrected` has a non-zero
    denominator to work with.
    """
    decay = config.utility_decay
    state.age += 1

    if config.utility == "contribution":
        instantaneous = stats["abs_mean"] * _outgoing_abs_sum(layer)
    else:
        instantaneous = stats["dev_abs_mean"] * _outgoing_abs_sum(layer)
        if config.utility == "overall":
            # Adaptation utility. Clamped because a unit whose incoming weights
            # are all exactly zero - which is possible, though not reachable by
            # a replacement, since only the *outgoing* side is zeroed - would
            # otherwise give an infinite utility and never be replaced again.
            instantaneous = instantaneous / _incoming_abs_sum(layer).clamp(min=1e-12)

    state.utility.mul_(decay).add_(instantaneous, alpha=1.0 - decay)
    state.mean_act.mul_(decay).add_(stats["mean"], alpha=1.0 - decay)
    return bias_corrected(state.utility, state.age, decay)


def activation_rows(h: torch.Tensor, mask: Optional[torch.Tensor] = None) -> torch.Tensor:
    """`h` as one row per observation, keeping only rows where `mask` is true.

    A recurrent module gives `(B, T, n)` and RLlib's `loss_mask` is `(B, T)` or
    `(B*T,)`; every real timestep is an observation and every padded one is
    not. Flattening both before masking is what makes the two layouts agree.
    """
    h = h.detach()
    if h.dim() > 2:
        h = h.reshape(-1, h.shape[-1])
    if mask is not None:
        mask = mask.detach().to(device=h.device, dtype=torch.bool).reshape(-1)
        if mask.numel() != h.shape[0]:
            raise ValueError(
                f"loss_mask has {mask.numel()} rows but the activations have {h.shape[0]}; "
                "the hook cannot tell which rows are padding."
            )
        h = h[mask]
    return h


def activation_stats(
    h: torch.Tensor,
    state: CBPLayerState,
    config: CBPConfig,
    mask: Optional[torch.Tensor] = None,
) -> Dict[str, torch.Tensor]:
    """Reduce a minibatch of activations to the per-unit quantities CBP needs.

    Called from inside a forward hook, so it must not keep `h` or anything
    holding a reference to the autograd graph - the graph would then stay alive
    until the next forward, which is the leak cda-jepa's JEPA learner documents.
    Everything returned here is detached and of shape `(num_units,)`.

    `mask` is RLlib's `loss_mask`, applied so a stateful encoder's zero-padded
    timesteps are not counted as activations (#10). A forward without a mask
    (the MLP encoders) uses every row.

    `dev_abs_mean` is `mean_batch |h - f_hat|` and has to be computed here
    rather than recovered later: it needs the bias-corrected running mean at
    the time of the forward pass, and no reduction of `h` alone determines it.
    """
    h = activation_rows(h, mask)
    f_hat = bias_corrected(state.mean_act, state.age, config.utility_decay)
    return {
        "mean": h.mean(dim=0),
        "abs_mean": h.abs().mean(dim=0),
        "dev_abs_mean": (h - f_hat).abs().mean(dim=0),
        # How many rows these means are over, so calls can be combined exactly (`merge_stats`).
        "rows": torch.tensor(float(h.shape[0]), device=h.device),
    }


def zero_stats(num_units: int, device=None) -> Dict[str, torch.Tensor]:
    """The statistics of a call that observed no rows, for a distributed step.

    Every learner must enter the same collectives in the same order. A layer
    that produced no statistics on this learner (its module was not in this
    learner's minibatch) therefore contributes zero rows instead of skipping
    the all-reduce and deadlocking the others.
    """
    return {
        "mean": torch.zeros(num_units, device=device),
        "abs_mean": torch.zeros(num_units, device=device),
        "dev_abs_mean": torch.zeros(num_units, device=device),
        "rows": torch.tensor(0.0, device=device),
    }


def synchronise_stats(
    stats: Dict[str, torch.Tensor],
) -> Optional[Dict[str, torch.Tensor]]:
    """All-reduce one layer's statistics across the learner group, weighted by rows.

    Several learners keep one set of weights by averaging gradients, but CBP
    replaces units directly and each learner sees only its own minibatch. They
    would rank different units and drift apart (gym-CDA R-12, #182). Reducing the
    statistics first makes every learner update the same utility from the same
    data, so the replacement choice is identical (#31).

    Returns `stats` unchanged outside a distributed run, and None when no
    learner observed a row for this layer in this step.
    """
    if (
        not torch.distributed.is_available()
        or not torch.distributed.is_initialized()
        or torch.distributed.get_world_size() <= 1
    ):
        return stats
    rows = stats["rows"]
    total_rows = rows.clone()
    torch.distributed.all_reduce(total_rows, op=torch.distributed.ReduceOp.SUM)
    if float(total_rows) == 0.0:
        return None
    reduced: Dict[str, torch.Tensor] = {"rows": total_rows}
    for key in ("mean", "abs_mean", "dev_abs_mean"):
        weighted = stats[key] * rows
        torch.distributed.all_reduce(weighted, op=torch.distributed.ReduceOp.SUM)
        reduced[key] = weighted / total_rows
    # The sums above can associate differently on different ranks, which leaves
    # the utility a few ulps apart and, on a tie, could pick a different unit.
    # Broadcast rank 0's result so every learner updates exactly the same state.
    for tensor in (total_rows, reduced["mean"], reduced["abs_mean"], reduced["dev_abs_mean"]):
        torch.distributed.broadcast(tensor, src=0)
    return reduced


def merge_rank_sample(old: Optional[torch.Tensor], new: torch.Tensor, limit: int) -> torch.Tensor:
    """Combine two calls' activation rows, keeping at most `limit` of them.

    A layer can run more than once per step (each ``moe_transformer`` expert once
    per top-k slot; the JEPA trunk on the masked and the full input), and the
    rank metric should see both calls, not the last one. Rows are sampled evenly
    across the concatenation, including the first and last, so neither call is
    dropped when the two together exceed `limit`.
    """
    combined = new if old is None else torch.cat([old, new], dim=0)
    if combined.shape[0] <= limit:
        return combined
    indices = torch.linspace(0, combined.shape[0] - 1, limit, device=combined.device)
    return combined[indices.round().long()]


def merge_stats(
    old: Dict[str, torch.Tensor], new: Dict[str, torch.Tensor]
) -> Dict[str, torch.Tensor]:
    """Combine two calls' statistics of the same layer within one optimiser step.

    A layer can run more than once per step - each MoE expert once per top-k slot, the JEPA
    trunk on the masked context and again on the full observation - and the hook used to keep
    only the last call, so a unit was judged on a partial, order-dependent view (gym-CDA docs/29 R-14,
    #184). Each statistic is a mean over `rows`, so weighting by rows gives exactly the mean
    over all rows of both calls, as if they had been one batch.
    """
    rows = old["rows"] + new["rows"]
    merged = {
        key: (old[key] * old["rows"] + new[key] * new["rows"]) / rows
        for key in old
        if key != "rows"
    }
    merged["rows"] = rows
    return merged


def select_and_replace(
    state: CBPLayerState,
    layer: Layer,
    corrected_utility: torch.Tensor,
    config: CBPConfig,
    generator: Optional[torch.Generator] = None,
    optimizer: Optional[torch.optim.Optimizer] = None,
) -> List[int]:
    """Replace the lowest-utility mature units; return the indices replaced.

    The accumulator is the part most often got wrong. The papers do *not* say
    "replace `rate * n` units per step, rounded". They carry a fractional
    counter, because at a replacement rate of 1e-4 over 256 units the per-step
    quantity is 0.026 and rounding it to an integer would replace nothing, ever:

        c += n_l * replacement_rate          (arxiv)
        c += n_eligible * replacement_rate   (lop, nature)

    `config.count_rule` (see `COUNT_RULES`) picks what the counter grows by and
    what a full one buys: `arxiv`, the arXiv paper's "n_l * rho of eligible
    features", and `lop` replace `floor(c)` units; `nature` is the Nature
    paper's `if c > 1`, one unit per layer per step however high the rate is
    set, which bounds how far a single step can move the function. At a
    realistic rate the counter rarely holds more than one unit, so once every
    unit is mature the three agree on almost every step; `cbp_replacements`
    against the accumulator is what shows a rate high enough for them to differ.
    """
    if not config.replaces:
        return []

    n_units = state.age.numel()
    known_eligible = config.count_rule == "arxiv" and state.n_eligible_last > 0
    if known_eligible:
        # The previous step had an eligible unit and none has been replaced
        # since, so there is still one now. `arxiv` grows by the layer width,
        # which is known without reading the count back from the device.
        state.accumulator += n_units * config.replacement_rate
        if state.accumulator < 1.0:
            return []
        eligible = state.age > config.maturity_threshold
        n_eligible = int(eligible.sum().item())
    else:
        eligible = state.age > config.maturity_threshold
        n_eligible = int(eligible.sum().item())
        if n_eligible == 0:
            state.n_eligible_last = 0
            return []
        # The paper counts the layer's units; lop and the Nature paper the eligible ones.
        counted = n_units if config.count_rule == "arxiv" else n_eligible
        state.accumulator += counted * config.replacement_rate
        if config.count_rule == "arxiv" and state.accumulator < 1.0:
            state.n_eligible_last = n_eligible
            return []

    if config.count_rule == "nature":
        count = 1 if state.accumulator > 1.0 else 0
        # At most one unit a step is spent, so whenever |eligible| * rho > 1 the
        # counter grew without bound (#26). Capped so at most one unit is left
        # pending after the step; at the shipped rate it never reaches the cap.
        state.accumulator = min(state.accumulator, count + 1.0)
    else:
        count = min(int(state.accumulator), n_eligible)
    if count == 0:
        state.n_eligible_last = n_eligible
        return []

    # +inf for ineligible units, so the lowest `count` can only be mature ones.
    masked = torch.where(
        eligible,
        corrected_utility,
        torch.full_like(corrected_utility, float("inf")),
    )
    indices = [int(i) for i in torch.topk(masked, count, largest=False).indices]
    for index in indices:
        _reinitialise(state, layer, index, generator, optimizer, config)
    state.accumulator -= float(count)
    state.replacements += count
    state.n_eligible_last = 0
    return indices


def _reinitialise(
    state: CBPLayerState,
    layer: Layer,
    index: int,
    generator: Optional[torch.Generator],
    optimizer: Optional[torch.optim.Optimizer],
    config: CBPConfig,
) -> None:
    """One replacement: resample incoming, zero outgoing, reset the bookkeeping.

    Zeroing the outgoing weights is what makes the fresh unit inert at the
    instant of replacement - the new random incoming weights are multiplied by
    zero and reach the output not at all. What *does* move the function is
    dropping the old unit's contribution, and nothing makes that zero; it is
    bounded only by having selected the minimum-utility unit. See gym-CDA's
    docs/16 §16.13 for the measured decomposition.
    """
    if isinstance(layer, RecurrentLayer):
        layer.reinitialise(index, generator)
        state.utility[index] = 0.0
        state.mean_act[index] = 0.0
        state.age[index] = 0
        if config.reset_optimizer_state and optimizer is not None:
            layer.reset_optimizer_slots(optimizer, index)
        return

    with torch.no_grad():
        weight = layer.incoming.weight
        # The incoming weights are redrawn from PyTorch's default `nn.Linear`
        # weight init, which is what RLlib's MLP leaves in place:
        # U(-1/sqrt(fan_in), +1/sqrt(fan_in)), the bound the authors'
        # `get_layer_bound` gives for `init="default"`. The bias is NOT drawn from the
        # default's bias distribution: it is set to 0 below, as the continual-
        # backprop papers prescribe (and as the recurrent layer does). An encoder
        # built with a custom initialiser would need this extended; none in this
        # repo is.
        bound = get_layer_bound(layer.incoming, "default", 1.0)
        fresh = torch.empty_like(weight[index]).uniform_(-bound, bound, generator=generator)
        weight[index] = fresh
        if layer.incoming.bias is not None:
            layer.incoming.bias[index] = 0.0

        if config.compensate_mean:
            # What the unit fed the next layer on average, kept as a constant. The running mean
            # is bias-corrected like the one the utility uses; a consumer without a bias has
            # nowhere to put it.
            mean = bias_corrected(
                state.mean_act[index : index + 1],
                state.age[index : index + 1],
                config.utility_decay,
            )[0]
            for out in layer.outgoing:
                bias = out.bias
                if bias is not None:
                    bias.add_(out.weight[:, index] * mean)

        for out in layer.outgoing:
            out.weight[:, index] = 0.0

        state.utility[index] = 0.0
        state.mean_act[index] = 0.0
        state.age[index] = 0

    if config.reset_optimizer_state and optimizer is not None:
        _reset_optimizer_slots(optimizer, layer, index)


def _reset_optimizer_slots(
    optimizer: torch.optim.Optimizer, layer: ReplaceableLayer, index: int
) -> None:
    # (A `RecurrentLayer` clears its own slots; see `_reinitialise`.)
    """Zero Adam's per-weight state for the weights a replacement just reset.

    arXiv Algorithm 2: both moment estimates and the timestep of every reset
    weight go to zero. A reinitialised weight that inherits a large second
    moment takes tiny steps and stays dead, which would defeat the point of
    replacing it; the timestep restarts its bias correction.

    Under `AdamGnT` (`optimizer: "adam_gnt"`) that is all of it. Under torch
    Adam the timestep is one scalar per tensor and is left alone - a documented
    deviation: the new unit's zeroed moments are then bias-corrected by ~1
    instead of by `1 - beta`, so its effective step ramps up over roughly
    `1/(1 - beta_1)` updates rather than being full size immediately. A slower
    start for the replacement, not a wrong one.
    """
    with torch.no_grad():
        for param in (layer.incoming.weight, layer.incoming.bias):
            if param is None:
                continue
            for buffer in _per_weight_slots(optimizer.state.get(param) or {}, param):
                buffer[index] = 0.0

        for out in layer.outgoing:
            for buffer in _per_weight_slots(optimizer.state.get(out.weight) or {}, out.weight):
                buffer[:, index] = 0.0


# --- Plasticity metrics -----------------------------------------------------


def effective_rank(activations: torch.Tensor, threshold: float = 0.99) -> float:
    """Threshold rank: the fewest singular values carrying `threshold` of the total.

    The rank-collapse correlate of loss of plasticity: a representation whose
    units have become redundant has a low rank even when none of them is
    individually dead, which is why the dead-unit fraction alone is not enough.

    **Not numerically the paper's figure.** This is the threshold ("srank")
    form: count singular values until `threshold` of their sum is covered. The
    effective rank the plasticity literature plots is usually the
    entropy-based one, exp of the entropy of the normalised singular values.
    The two move together but sit on different scales, so read this against
    its own history - and against `width` - not against the papers' curves.

    **Read the caller's caveat before reading the number.** The rank of an
    activation matrix depends on the inputs as much as on the network. Here the
    inputs are whatever minibatch training produced, and the policy shapes its
    own input distribution - so this falls when the network loses capacity and
    *also* when the agent simply starts visiting a narrower set of book states.
    Measured on this repo, the second effect alone moved it by -24.6% while the
    network's capacity on a fixed corpus did not move at all (gym-CDA docs/16 §16.16).
    `train/probe/rank.py` is the version that holds the inputs still.

    The definition is gym-CDA's `train.probe.rank.effective_rank`, called
    here rather than copied, so the metric and the probe cannot drift apart.
    It differs in one argument, deliberately. A matrix with fewer than two rows
    has nothing to decompose: this returns NaN, because the value goes into a
    metric series where a plotted 0.0 reads as total collapse, and the probe
    returns 0, because its value goes into a report column read as a rank.
    """
    return float(probe_effective_rank(activations, threshold, too_few_rows=float("nan")))


def plasticity_metrics(
    layer: Layer,
    stats: Dict[str, torch.Tensor],
    corrected_utility: torch.Tensor,
    config: CBPConfig,
    activations: Optional[torch.Tensor] = None,
) -> Dict[str, float]:
    """The three correlates of loss of plasticity, plus the utility spread.

    The three are the ones both papers track: the fraction of dead units, the
    average weight magnitude, and the effective rank of the representation -
    the last of which is reported as `batch_effective_rank`, because on this
    system it is confounded by the policy's own input distribution and the name
    is the only thing standing between a reader and a false positive.
    Continual Backprop is the only algorithm in the Nature paper that keeps all
    three healthy, so they are what says whether it is working - and, run with
    `metrics_only`, whether there is anything for it to work on.

    `saturated_unit_frac` is arXiv Appendix G and is specific to a bounded
    activation: this project's default is tanh, where a unit past |h| > 0.9 has
    a vanishing local gradient and is on its way to being stuck. A GELU or
    other unbounded layer has no saturated units in that sense, so the key is
    omitted for it rather than reported as zero; `_cbp_log`'s max is then over
    the layers where the number means something.
    """
    abs_mean = stats["abs_mean"]
    metrics = {
        "dead_unit_frac": float((abs_mean < config.dead_unit_threshold).float().mean().item()),
        "mean_weight_magnitude": layer.mean_weight_magnitude(),
        "utility_min": float(corrected_utility.min().item()),
        "utility_median": float(corrected_utility.median().item()),
    }
    cutoff = layer.saturation_cutoff
    if cutoff is not None:
        metrics["saturated_unit_frac"] = float((abs_mean > cutoff).float().mean().item())
    if activations is not None:
        # Named for the batch it is measured on, not for what it looks like it
        # measures. It is NOT a clean read of the network's capacity: the
        # training minibatch reflects wherever the policy currently goes, so
        # this moves with the input distribution too. See `effective_rank`,
        # and use the probe harness for the comparable version.
        metrics["batch_effective_rank"] = effective_rank(activations)
    return metrics


def mature_fraction(state: CBPLayerState, config: CBPConfig) -> float:
    """Fraction of units old enough to be replaceable.

    Worth logging on its own: at this repo's update cadence a maturity
    threshold carried over from the papers leaves this pinned at 0.0 forever,
    and a Continual Backprop that never fires looks exactly like one that is
    working unless something says so.
    """
    return float((state.age > config.maturity_threshold).float().mean().item())
