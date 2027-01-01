"""The feature sets a probe compares: the counterpart of gym-CDA's `probe/features.py`.

  raw          the observation itself, the floor
  <encoder>    that architecture untrained: its inductive bias
  <module>@ckpt  the same architecture with trained weights, restored from a checkpoint

The JAX port has one architecture, the `mlp`: a latent is the last hidden layer of the actor trunk (the
shared encoder when `vf_share_layers`), the output the policy head reads. The transformer, LSTM, MoE and
JEPA encoders and a pretrained-weights directory are not ported (register entry 55). The `mlp` is
stateless, so rows are encoded in batches that do not change the latents.
"""

from typing import NamedTuple

import jax
import jax.numpy as jnp
import numpy as np

from .. import checkpoint as ck
from ..model import model_handler as mh
from ..policy.policy_handler import trainable_policy_ids
from .corpus import ProbeCorpus

#: Name of the `raw` feature set, which has no encoder behind it.
RAW_FEATURES = "raw"
#: The architectures this package has.
ENCODERS = ("mlp",)
#: Rows per forward pass; only a memory knob, the latents do not depend on it.
BATCH_ROWS = 512


class Module(NamedTuple):
    """A network: its shape and its parameters."""

    mcfg: mh.ModelConfig
    params: dict


def selectable_encoder_types():
    return list(ENCODERS)


def raw(corpus: ProbeCorpus) -> np.ndarray:
    """The observation stream itself, as `(N, flat_dim)` float64."""
    return corpus.obs.astype(np.float64)


def build_module(obs_dim: int, encoder_type: str = "mlp", seed: int = 0, **model_kw) -> Module:
    """One freshly initialised module, built as training builds it (`model_handler.init`)."""
    if encoder_type not in ENCODERS:
        raise NotImplementedError(
            f"encoder {encoder_type!r}: the JAX port has {list(ENCODERS)} only (register entry 55)"
        )
    mcfg = mh.model_config(obs_dim, **model_kw)
    return Module(mcfg, mh.init(mcfg, jax.random.PRNGKey(seed)))


def latents(module: Module, corpus: ProbeCorpus) -> np.ndarray:
    """Frozen actor-trunk latents for every row of `corpus`, as `(N, d)` float64."""
    if corpus.obs.shape[1] != module.mcfg.obs_dim:
        raise ValueError(
            f"the corpus rows are {corpus.obs.shape[1]} floats wide but the module takes "
            f"{module.mcfg.obs_dim}"
        )
    act = mh.ACTIVATIONS[module.mcfg.fcnet_activation]
    trunk = module.params["encoder" if module.mcfg.vf_share_layers else "actor"]
    run = jax.jit(lambda x: mh._run(trunk, x, act))
    out = [
        np.asarray(run(jnp.asarray(corpus.obs[s : s + BATCH_ROWS])))
        for s in range(0, len(corpus), BATCH_ROWS)
    ]
    return np.concatenate(out).astype(np.float64)


def _sidecar(checkpoint: str) -> dict:
    side = ck.read_league_state(checkpoint)
    if side is None:
        raise FileNotFoundError(
            f"{checkpoint} has no {ck.LEAGUE_STATE_FILE}: not a checkpoint of this package"
        )
    return side


def available_modules(checkpoint: str, num_trained: int) -> list:
    """The modules a checkpoint holds: the trainable ones, then the champions in the store."""
    return trainable_policy_ids(num_trained) + [
        c for c in _sidecar(checkpoint).get(ck.SLOTS_KEY, []) if c
    ]


def load_module(checkpoint: str, module_id: str, cfg) -> Module:
    """Restore one module from a training checkpoint. `cfg` is the run's `train.RunConfig` (the checkpoint
    holds arrays, not the shape they fill, so the shape comes from the run that wrote it; a mismatch is
    refused by name). A module the checkpoint does not hold is a `KeyError` that lists what it has."""
    from .. import train as tr

    env, mcfg, _pcfg, _tx, _league, store, state, _draw = tr.build(cfg)
    held = available_modules(checkpoint, cfg.num_trained_agents)
    if module_id not in held:
        raise KeyError(f"{module_id!r} is not in {checkpoint}; it holds {held}")
    loaded = ck.load_run_state(checkpoint, tr.checkpoint_state(state, store))
    if module_id in trainable_policy_ids(cfg.num_trained_agents):
        params = loaded["modules"][int(module_id.rsplit("_", 1)[1])].params
    else:
        slot = _sidecar(checkpoint)[ck.SLOTS_KEY].index(module_id)
        params = loaded["champions"][slot]
    return Module(mcfg, params)
