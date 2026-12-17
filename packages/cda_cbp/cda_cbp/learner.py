"""Wiring Continual Backprop into RLlib's Learner.

The algorithm is in `cbp.py`; this file is only the plumbing:

  CBPLearnerMixin - registers forward hooks to observe hidden activations,
                    runs generate-and-test after each optimiser step, logs the
                    plasticity correlates, and carries its own state through a
                    checkpoint.
  _as_config      - reads the settings off the AlgorithmConfig: the `cbp`
                    extension's, or the legacy group of a checkpoint written
                    while CBP was part of gym-CDA.

Why a Learner mixin
-------------------
gym-CDA composes an extension's Learner mixin *over* the Learner its encoder
selected (`extensions.compose_learner`), so the MoE and JEPA loss terms are
inherited untouched and CBP works with every encoder, including the stock
`mlp` that never reaches gym-CDA's encoder registry. Resetting Adam's moments
for replaced units needs the optimiser, which only the Learner can see. The
extension declares the highest `learner_order` so it wraps every other mixin,
as it did when it was part of gym-CDA (docs/continual_backprop.md section 2.5).

Where the step fires
--------------------
`apply_gradients` - once per minibatch, immediately after the optimiser step -
which is a one-to-one correspondence with arXiv Algorithm 3 (Continual PPO):

    for each mini-batch:
        Compute the objectives for policy and value networks
        Update the weights of both networks using Adam
        Update the weights of both networks using generate-and-test

`fire_on: "iteration"` moves it to `after_gradient_based_update` instead, which
runs once per `update()` and so cannot disturb PPO's ratio between minibatches.
The papers use the per-step placement and it held up over 100M steps, so that
is the default; the conservative one stays available.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple

import torch
from ray.rllib.core.columns import Columns
from ray.rllib.core.learner.learner import DEFAULT_OPTIMIZER

from gym_continuousDoubleAuction.logging_setup import get_logger
from gym_continuousDoubleAuction.train.extensions import EXTENSIONS_CONFIG_KEY, settings_for
from gym_continuousDoubleAuction.train.model.optim_learner import adam_settings

from lop.utils.AdamGnT import AdamGnT

from cda_cbp import config as cbp_settings
from cda_cbp.cbp import (
    CBPConfig,
    CBPLayerState,
    ReplaceableLayer,
    activation_rows,
    activation_stats,
    merge_rank_sample,
    merge_stats,
    find_replaceable_layers,
    mature_fraction,
    plasticity_metrics,
    select_and_replace,
    synchronise_stats,
    update_utility,
    zero_stats,
)

logger = get_logger(__name__)

#: Key under which CBP's state rides in the Learner's checkpoint.
CBP_STATE = "continual_backprop"

#: Reserved key inside `CBP_STATE` for the generator state and update counter.
#: A module id could in principle be any string, so this is namespaced rather
#: than mistaken for one; checkpoints written before it simply lack the key.
CBP_META = "__meta__"

#: Key under which gym-CDA's own CBP config group rode on `learner_config_dict`
#: before CBP moved into this package. A checkpoint written then still carries
#: it, and its pickled Learner class resolves to `CBPLearnerMixin` below.
LEGACY_CONFIG_KEY = "continual_backprop"

#: Metric names, logged per module. Prefixed so they do not collide with the
#: MoE and JEPA metrics a composed learner also emits.
CBP_METRIC_PREFIX = "cbp_"

#: How many activation rows to keep for the effective-rank SVD. The full
#: minibatch is 16,384 rows at this project's defaults and the rank of a
#: 256-column matrix is bounded by 256 either way, so more rows buy nothing and
#: cost a much larger decomposition.
_RANK_SAMPLE_ROWS = 1024


def _as_config(learner_config_dict: Optional[Dict[str, Any]]) -> CBPConfig:
    """The CBP settings carried on the AlgorithmConfig, or the off default.

    A run that enabled the `cbp` extension carries them in gym-CDA's
    `extensions` group. A checkpoint written while CBP was part of gym-CDA
    carries the legacy `continual_backprop` group instead; reading it keeps such
    a run's CBP on, with the same settings, when it is resumed.
    """
    lcd = learner_config_dict or {}
    group = lcd.get(EXTENSIONS_CONFIG_KEY) or {}
    if cbp_settings.NAME in (group.get("extensions_enabled") or ()):
        return cbp_settings.to_cbp_config(settings_for(lcd, cbp_settings.NAME))
    return CBPConfig.from_dict(lcd.get(LEGACY_CONFIG_KEY))


class CBPLearnerMixin:
    """Continual Backprop, composed over any gym-CDA Learner it declares (PPO, APPO, IMPALA).

    Composed over the Learner by gym-CDA when `"cbp"` is in
    `extensions_enabled`. Inert if its settings resolve to off (only possible
    for a legacy checkpoint): `build` returns early, no hook is registered, and
    `apply_gradients` adds one attribute lookup to the update path.
    """

    # --- Setup ---------------------------------------------------------------

    def configure_optimizers_for_module(self, module_id, config=None) -> None:
        """The authors' `AdamGnT` (from `lop`) for a replacing run with `optimizer: "adam_gnt"`
        (arXiv Algorithm 2).

        Called inside `build` (and again by RLlib on a restore), before
        `_cbp_config` exists, so the settings are read here. Built from
        gym-CDA's own Adam settings (`adam_settings`, the one reader of the
        `optimizer` group), so `adam_betas` and `adam_weight_decay` mean the
        same thing for both optimisers. Anything else - `torch_adam`,
        `metrics_only`, which must not change the trajectory, or a checkpoint
        whose recorded settings predate the key - defers to the Learner below,
        which is tuned Adam or RLlib's own.

        When it does replace, the base is allowed to register first and is then
        checked, rather than silently bypassed (#15, #21 option 3): it must have
        registered exactly the default `torch.optim.Adam` with one param group.
        That optimizer is removed and `AdamGnT` takes its place over the same
        parameters. A future mixin that adds a second optimizer or param group
        raises here instead of having its work discarded.
        """
        lcd = getattr(self.config, "learner_config_dict", None)
        cbp_config = _as_config(lcd)
        if not (cbp_config.replaces and cbp_config.optimizer == "adam_gnt"):
            super().configure_optimizers_for_module(module_id, config=config)
            return

        super().configure_optimizers_for_module(module_id, config=config)
        registered = self.get_optimizers_for_module(module_id)
        self._cbp_check_base_optimizer(module_id, registered)
        for name, optimizer in registered:
            self._optimizer_parameters.pop(optimizer, None)
            self._named_optimizers.pop(f"{module_id}_{name}", None)
            self._optimizer_lr_schedules.pop(optimizer, None)
        self._module_optimizers[module_id].clear()

        params = self.get_parameters(self.module[module_id])
        self.register_optimizer(
            module_id=module_id,
            optimizer=AdamGnT(params, **adam_settings(lcd)),
            params=params,
            lr_or_lr_schedule=config.lr,
        )

    @staticmethod
    def _cbp_check_base_optimizer(module_id, registered) -> None:
        """Refuse a base that registered anything but its one default Adam.

        This is the optimiser-ownership rule chosen in #21: CBP replaces a
        replacing run's optimizer, so it must see the optimizer it expects to
        replace. Registering more than that - a second optimizer, another
        optimizer name, or several param groups - is a composition this package
        has not been taught to preserve.
        """
        names = [name for name, _optimizer in registered]
        if len(registered) != 1:
            raise ValueError(
                f"module {module_id!r} registered optimizers {names}; continual backprop "
                "with optimizer='adam_gnt' can only take over the single default "
                "torch.optim.Adam. Compose the optimiser mixin inside cbp, or use "
                "optimizer='torch_adam'."
            )
        name, optimizer = registered[0]
        if (
            name != DEFAULT_OPTIMIZER
            or type(optimizer) is not torch.optim.Adam
            or len(optimizer.param_groups) != 1
        ):
            raise ValueError(
                f"module {module_id!r} registered optimizer {name!r} of type "
                f"{type(optimizer).__name__} with {len(optimizer.param_groups)} param "
                "group(s); continual backprop with optimizer='adam_gnt' can only take "
                "over the single default torch.optim.Adam. Compose the optimiser mixin "
                "inside cbp, or use optimizer='torch_adam'."
            )

    def build(self) -> None:
        super().build()

        self._cbp_config = _as_config(getattr(self.config, "learner_config_dict", None))
        self._cbp_layers: Dict[Any, List[ReplaceableLayer]] = {}
        self._cbp_state: Dict[Any, Dict[str, CBPLayerState]] = {}
        self._cbp_stats: Dict[Tuple[Any, str], Dict[str, torch.Tensor]] = {}
        self._cbp_activations: Dict[Tuple[Any, str], torch.Tensor] = {}
        self._cbp_handles: List[Any] = []
        self._cbp_updates = 0
        self._cbp_generator: Optional[torch.Generator] = None
        #: True only while `_uncompiled_update` is running. Hooks ignore every
        #: other forward: the GAE connector's `compute_values` pass and any
        #: inference pass on the Learner must not enter the training statistics
        #: (#11), and no-grad is not a reliable discriminator for both.
        self._cbp_collecting = False
        #: Per-module `loss_mask` for the update in flight, so a stateful
        #: encoder's zero-padded timesteps are excluded (#10).
        self._cbp_loss_masks: Dict[Any, torch.Tensor] = {}

        if not self._cbp_config.active:
            return

        # A dedicated stream, so a replacement drawing random numbers does not
        # shift the global one and make an otherwise seeded run diverge. Same
        # discipline as gym-CDA's `torch.random.fork_rng` fix (its docs/17, 38.2).
        #
        # On the learner's own device, not the default one. `_reinitialise`
        # fills `torch.empty_like(weight[index])`, which lives wherever the
        # parameter does, and `uniform_` refuses a generator from a different
        # device type. A CPU generator on a CUDA run therefore raises - but not
        # until the accumulator first crosses 1.0, which at the shipped
        # replacement rate is some tens of optimiser steps in. A crash that
        # waits until the mechanism first does something is exactly the kind
        # this suite cannot catch, since it runs CPU-only.
        seed = getattr(self.config, "seed", None)
        self._cbp_generator = torch.Generator(device=self._cbp_device())
        if seed is not None:
            self._cbp_generator.manual_seed(int(seed))

        for module_id in self.module.keys():
            self._cbp_attach(module_id)

    def _cbp_device(self) -> torch.device:
        """The device the learner put its modules on.

        `TorchLearner.build` sets `self._device` and moves every module to it
        *before* the mixin's own setup runs, so this is authoritative by the
        time anything here needs it. Guarded anyway: the attribute is a
        `TorchLearner` implementation detail, and defaulting to CPU matches what
        a learner without one would be doing.
        """
        return getattr(self, "_device", None) or torch.device("cpu")

    def _cbp_attach(self, module_id) -> None:
        """Discover a module's replaceable layers and hook their activations.

        Only for modules the algorithm is actually training. Two kinds are
        excluded and both matter:

        * The frozen `RandomRLModule` baselines, which have no network at all.
        * **League champions.** A champion is a snapshot of a past policy, kept
          fixed so the opponent it represents does not drift. It lives in the
          same `MultiRLModule` as the trainable policies, so it is in
          `self.module`, but replacing a unit in it would silently mutate an
          opponent that is supposed to be constant - and the replacement would
          never be undone, because no gradient reaches it.

        This is the same rule `cbp._is_trained` applies one level down to the
        `jepa` encoder's EMA target trunk: continual backprop replaces units
        that gradient descent maintains, and nothing else. It also keeps the
        state keyed consistently across a restore, where champions are present
        from `build()` but were added mid-run the first time round.
        """
        if not self.should_module_be_updated(module_id):
            return

        module = self.module[module_id]
        if not isinstance(module, torch.nn.Module):
            return

        layers = find_replaceable_layers(module, self._cbp_config.scope)
        if not layers:
            # Not silent: a run that asked for continual backprop on a network
            # it cannot touch would otherwise train exactly like one without it,
            # with no replacements and no metrics to show the difference. The
            # `lstm` encoder is the case under scope "feedforward" (docs/continual_backprop.md
            # §3.4); "recurrent" covers its core.
            logger.warning(
                "continual backprop is on, but %s has no layer it can replace "
                "(scope %r); it will train as if continual backprop were off. "
                "An lstm encoder needs extension_settings[\"cbp\"][\"scope\"] = \"recurrent\".",
                module_id,
                self._cbp_config.scope,
            )
            return

        self._cbp_layers[module_id] = layers
        # On the layer's own device rather than the default one. The module has
        # already been moved to the learner's device by `super().build()`, so a
        # state tensor left on the CPU would meet a CUDA `h` in
        # `activation_stats`'s `h - f_hat` on the very first forward pass and
        # raise. Read off the weight rather than from `_cbp_device` so the two
        # cannot drift apart.
        self._cbp_state[module_id] = {
            layer.name: CBPLayerState.zeros(layer.num_units, device=layer.device)
            for layer in layers
        }
        for layer in layers:
            self._cbp_handles.append(
                layer.hook_target.register_forward_hook(self._cbp_hook(module_id, layer))
            )

    def _cbp_hook(self, module_id, layer: ReplaceableLayer):
        """A forward hook reducing `h` to the per-unit statistics CBP needs.

        The reduction happens *here*, inside the hook, for two reasons. The
        cheap one is memory. The load-bearing one is that `mean|h - f_hat|`
        cannot be recovered from any reduction of `h` alone - it needs the
        running mean as it stood at the time of the forward pass.

        Nothing holding the autograd graph may be stored: `activation_stats`
        detaches, and the rank sample is detached and cloned. Keeping a live
        `h` would pin the graph until the next forward, which is the leak
        cda-jepa's JEPA learner documents for its own training-only submodules.
        """
        key = (module_id, layer.name)

        def hook(_module, _inputs, output):
            if not getattr(self, "_cbp_collecting", False):
                return
            # An `nn.LSTM` returns `(sequence, (h_n, c_n))`; the units' activations
            # are the sequence. A Linear or an activation returns the tensor.
            if isinstance(output, tuple) and output and torch.is_tensor(output[0]):
                output = output[0]
            if not torch.is_tensor(output):
                return
            mask = self._cbp_loss_masks.get(module_id)
            state = self._cbp_state[module_id][layer.name]
            stats = activation_stats(output, state, self._cbp_config, mask=mask)
            if int(stats["rows"]) == 0:
                # Every row in this batch was padding. There is no observation
                # to average, and treating the empty mean as a value would
                # poison the utility with NaNs.
                return
            earlier = self._cbp_stats.get(key)
            self._cbp_stats[key] = stats if earlier is None else merge_stats(earlier, stats)
            if self._cbp_wants_rank_sample():
                sample = activation_rows(output, mask)
                earlier = self._cbp_activations.get(key)
                self._cbp_activations[key] = merge_rank_sample(
                    earlier, sample, _RANK_SAMPLE_ROWS
                ).clone()

        return hook

    def _cbp_wants_rank_sample(self) -> bool:
        every = max(1, int(self._cbp_config.metrics_every_n_updates))
        return self._cbp_updates % every == 0

    # --- The update path -----------------------------------------------------

    def _uncompiled_update(self, batch, **kwargs):
        """Mark the training update, so only its forwards are observed.

        RLlib's GAE connector calls `compute_values` on the full train batch,
        on this Learner's module, before the first minibatch. That is a forward
        through the critic encoder and used to be merged into minibatch 1's
        statistics, so the critic's first utility update mostly measured a
        different, larger batch with pre-update weights (#11). Inference passes
        are excluded for the same reason.

        `_uncompiled_update` is the narrowest seam that brackets every
        minibatch's `forward_train` (and the `apply_gradients` that runs CBP
        after it), so a flag here is exact rather than heuristic.
        """
        self._cbp_loss_masks = {
            module_id: module_batch[Columns.LOSS_MASK]
            for module_id, module_batch in batch.items()
            if Columns.LOSS_MASK in module_batch
        }
        self._cbp_collecting = True
        try:
            return super()._uncompiled_update(batch, **kwargs)
        finally:
            self._cbp_collecting = False
            self._cbp_loss_masks = {}

    def apply_gradients(self, gradients_dict) -> None:
        """The optimiser step, then generate-and-test (arXiv Algorithm 3)."""
        super().apply_gradients(gradients_dict)
        if self._cbp_config.active and self._cbp_config.fire_on == "adam_step":
            self._cbp_run()

    def after_gradient_based_update(self, *, timesteps) -> None:
        super().after_gradient_based_update(timesteps=timesteps)
        if self._cbp_config.active and self._cbp_config.fire_on == "iteration":
            self._cbp_run()

    def _cbp_run(self) -> None:
        """One generate-and-test pass over every module's layers."""
        log_metrics = self._cbp_wants_rank_sample()
        for module_id, layers in self._cbp_layers.items():
            optimizer = self._cbp_optimizer(module_id)
            per_layer: List[Dict[str, float]] = []
            for layer in layers:
                stats = self._cbp_stats.pop((module_id, layer.name), None)
                if stats is None:
                    if not self._cbp_synchronises():
                        # No forward pass observed this layer - an inference-only
                        # branch, or a module not in this minibatch.
                        continue
                    # Every learner must enter the same collectives, so a layer
                    # this learner did not see contributes zero rows.
                    stats = zero_stats(layer.num_units, device=layer.device)
                stats = synchronise_stats(stats)
                if stats is None:
                    continue
                state = self._cbp_state[module_id][layer.name]
                corrected = update_utility(state, layer, stats, self._cbp_config)
                if self._cbp_distributed_replacement():
                    # DDP leaves the weights a few ulps apart, and the utility
                    # multiplies those weights by the shared statistics. On a
                    # near tie that is enough to rank different units, so rank
                    # rank 0's utility on every learner before choosing.
                    torch.distributed.broadcast(corrected, src=0)
                select_and_replace(
                    state,
                    layer,
                    corrected,
                    self._cbp_config,
                    generator=self._cbp_generator,
                    optimizer=optimizer,
                )
                if log_metrics:
                    metrics = plasticity_metrics(
                        layer,
                        stats,
                        corrected,
                        self._cbp_config,
                        activations=self._cbp_activations.pop((module_id, layer.name), None),
                    )
                    metrics["mature_unit_frac"] = mature_fraction(state, self._cbp_config)
                    metrics["replacements"] = float(state.replacements)
                    per_layer.append(metrics)
            if per_layer:
                self._cbp_log(module_id, per_layer)
        # A layer that produced no stats this step never had its sample popped,
        # and a sample is a real tensor. Cleared unconditionally so the dict
        # cannot accumulate one entry per such layer for the life of the run.
        self._cbp_activations.clear()
        self._cbp_updates += 1

    def _cbp_synchronises(self) -> bool:
        """Whether `synchronise_stats` all-reduces: any run with several learners,
        replacing or `metrics_only`. Every learner must then enter the same
        collectives, so a layer one learner did not see still contributes (#38)."""
        return (
            torch.distributed.is_available()
            and torch.distributed.is_initialized()
            and torch.distributed.get_world_size() > 1
        )

    def _cbp_distributed_replacement(self) -> bool:
        """Whether this run must synchronise replacement choices across learners."""
        return (
            self._cbp_config.replaces
            and torch.distributed.is_available()
            and torch.distributed.is_initialized()
            and torch.distributed.get_world_size() > 1
        )

    def _cbp_optimizer(self, module_id):
        try:
            return self.get_optimizer(module_id=module_id)
        except (KeyError, ValueError):
            return None

    def _cbp_log(self, module_id, per_layer: List[Dict[str, float]]) -> None:
        """One set of metrics per module, reduced over that module's layers.

        Reduced rather than logged per layer because the metric key space is
        flat: logging each layer under the same module key would leave whichever
        layer happened to be last, which reads as a per-module number and is
        not one. Emitting a series per layer instead would mean 80 of them for a
        16-layer `moe_transformer`.

        Three reductions, and which one a metric gets follows from what a bad
        value would look like:

          sum   `replacements`, because it counts events in the network rather
                than describing a layer.
          worst `dead_unit_frac` and `saturated_unit_frac` (max) and
                `utility_min` (min), because one collapsing layer is the thing
                worth seeing and an average over healthy neighbours hides it.
          mean  everything else - `mean_weight_magnitude`, `utility_median`,
                `batch_effective_rank`, `mature_unit_frac` - where an average
                is what a reader comparing runs would take anyway.

        docs/metrics.md lists the same table from the reader's side; the two have to
        agree, because that table is what someone plots against.
        """
        summed = {"replacements"}
        minimum = {"utility_min"}
        maximum = {"dead_unit_frac", "saturated_unit_frac"}

        reduced: Dict[str, float] = {}
        for name in {key for metrics in per_layer for key in metrics}:
            values = [m[name] for m in per_layer if name in m]
            if name in summed:
                reduced[name] = float(sum(values))
            elif name in minimum:
                reduced[name] = float(min(values))
            elif name in maximum:
                reduced[name] = float(max(values))
            else:
                reduced[name] = float(sum(values) / len(values))

        self.metrics.log_dict(
            {f"{CBP_METRIC_PREFIX}{name}": value for name, value in reduced.items()},
            key=module_id,
            window=1,
        )

    # --- Checkpointing -------------------------------------------------------

    def get_state(self, components=None, *, not_components=None, **kwargs) -> Dict[str, Any]:
        """The base learner's state, plus CBP's utility, ages and accumulators.

        These are *learned* quantities. A resume that dropped them would put
        every unit back at age 0 and utility 0, so the maturity threshold would
        protect all of them and the first eligible sweep afterwards would rank
        by an estimate built from almost no data. On a project whose
        `chkpt_freq` is 2 that is a real and completely silent degradation.

        Filtered by `components` / `not_components` like every other learner
        component, so a full checkpoint carries it and the per-iteration
        weight sync (`components="rl_module"`) does not copy it off the device.
        """
        state = super().get_state(components, not_components=not_components, **kwargs)
        if self._cbp_state and self._check_component(CBP_STATE, components, not_components):
            state[CBP_STATE] = {
                str(module_id): {
                    name: layer_state.get_state() for name, layer_state in layers.items()
                }
                for module_id, layers in self._cbp_state.items()
            }
            meta = {"updates": getattr(self, "_cbp_updates", 0)}
            generator = getattr(self, "_cbp_generator", None)
            if generator is not None:
                meta["generator_state"] = generator.get_state()
            state[CBP_STATE][CBP_META] = meta
        return state

    def set_state(self, state: Dict[str, Any]) -> None:
        """Restore, tolerating a checkpoint written before CBP existed.

        Read defensively rather than with `state[CBP_STATE]`: every checkpoint
        this project has already written lacks the key, and a restore is not
        the place to discover that. A layer absent from the checkpoint keeps
        its freshly zeroed state, which is also what a newly enabled CBP wants.

        The generator state and update counter are restored too (#14). Without
        them a resumed run redraws every replaced unit from the seed, so the
        replacements after the resume differ from an uninterrupted run, and the
        metrics cadence restarts. A checkpoint written before those keys existed
        leaves both untouched, which is the old behaviour.
        """
        super().set_state(state)
        stored = state.get(CBP_STATE)
        if not stored:
            return
        meta = stored.get(CBP_META) or {}
        generator = getattr(self, "_cbp_generator", None)
        if generator is not None and "generator_state" in meta:
            generator.set_state(meta["generator_state"])
        if "updates" in meta:
            self._cbp_updates = int(meta["updates"])
        for module_id, layers in self._cbp_state.items():
            saved = stored.get(str(module_id), {})
            for name, layer_state in layers.items():
                if name in saved:
                    layer_state.set_state(saved[name])
