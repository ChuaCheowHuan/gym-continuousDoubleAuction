"""The architecture space (plan §7.1.1, P3b): which encoder, and its size.

An architecture is `{"type": encoder_type, "params": {key: value}}`. Each type's space is keyed
by the settings gym-CDA reads for that encoder: for `mlp` the `ppo` group's `fcnet_hiddens`,
`fcnet_activation` and `vf_share_layers`; for every other type the keys of its
`encoder_specs.<type>` block, plus the common `vf_share_layers`. Entries use `learner.menu`'s
forms (`{"choice": [...]}`, `{"log": [lo, hi]}`, `{"uniform": [lo, hi]}`).

    mlp              gym-CDA's default: two 256-unit tanh layers
    transformer      attention over the book's (snapshot, level) cells
    lstm             a recurrent encoder over the rollout, on a per-step tokenizer
    moe_transformer  the transformer with mixture-of-experts feed-forwards
    lob_cnn          a DeepLOB-style convolutional encoder (`learner.lob_cnn`, this package)
    jepa             cda_jepa's encoder with its self-supervised objective (needs cda_jepa)

Every setting here is *structural*: the weights depend on it, so gym-CDA refuses to restore a run
under a different one. An architecture is therefore fixed for a lineage's life; PBT's explore
step perturbs only the method's settings (`menu.perturb`), and architectures compete between
lineages, never within one. The learning rate is the method's (`lr` in every arm's space), not
the encoder block's, so PBT can still tune it.

The observation (`n_hist`, `book_mode`) is not in the space: the evaluator's protocol fixes it.
"""

from __future__ import annotations

import copy
import importlib.util
import json
from functools import lru_cache
from typing import Any, Dict, List, Mapping, Optional, Sequence

import numpy as np

from cda_rsi.learner import menu

_SHARE = {"vf_share_layers": {"choice": [False, True]}}

SPACE: Dict[str, Dict[str, Dict[str, Any]]] = {
    "mlp": {
        "fcnet_hiddens": {
            "choice": [[64, 64], [128, 128], [256, 256], [256, 256, 256], [512, 512]]
        },
        "fcnet_activation": {"choice": ["tanh", "relu"]},
        **_SHARE,
    },
    "transformer": {
        "d_model": {"choice": [32, 64, 128]},
        "num_layers": {"choice": [1, 2, 3]},
        "num_heads": {"choice": [2, 4]},
        "ff_dim": {"choice": [64, 128, 256]},
        "tokenization": {"choice": ["level", "both"]},
        "pool": {"choice": ["mean", "attention"]},
        **_SHARE,
    },
    "lstm": {
        "d_model": {"choice": [32, 64, 128]},
        "hidden_dim": {"choice": [64, 128, 256]},
        "num_layers": {"choice": [1, 2]},
        "max_seq_len": {"choice": [10, 20, 40]},
        **_SHARE,
    },
    "moe_transformer": {
        "d_model": {"choice": [32, 64, 128]},
        "num_layers": {"choice": [1, 2]},
        "num_heads": {"choice": [2, 4]},
        "ff_dim": {"choice": [64, 128]},
        "num_experts": {"choice": [2, 4, 8]},
        "top_k": {"choice": [1, 2]},
        "aux_loss_coeff": {"log": [1e-3, 1e-1]},
        **_SHARE,
    },
    "lob_cnn": {
        "channels": {"choice": [16, 32, 64]},
        "num_layers": {"choice": [1, 2, 3]},
        "level_kernel": {"choice": [2, 3, 5]},
        "time_kernel": {"choice": [1, 2, 4]},
        "out_dim": {"choice": [64, 128, 256]},
        **_SHARE,
    },
    "jepa": {
        "d_model": {"choice": [32, 64, 128]},
        "num_layers": {"choice": [1, 2]},
        "num_heads": {"choice": [2, 4]},
        "mask_ratio": {"uniform": [0.2, 0.6]},
        "aux_loss_coeff": {"log": [1e-2, 1.0]},
        **_SHARE,
    },
}

#: The gym-CDA extension each non-built-in type needs enabled, and the package providing it.
EXTENSIONS = {"lob_cnn": "rsi_lob_cnn", "jepa": "jepa"}
REQUIRES = {"jepa": "cda_jepa"}

#: The `ppo` group's keys that shape the `mlp` (the other types read their spec block).
MLP_KEYS = ("fcnet_hiddens", "fcnet_activation", "vf_share_layers")

#: gym-CDA's default network: what every Phase 3 lineage trains without this search.
DEFAULT = {"type": "mlp", "params": {}}

#: Settings `pretrained_encoder_path` applies to (an encoder with a self-supervised objective).
PRETRAINABLE = ("jepa",)


def types() -> List[str]:
    return list(SPACE)


def available(kind: str) -> bool:
    req = REQUIRES.get(kind)
    return req is None or importlib.util.find_spec(req) is not None


def check_types(kinds: Sequence[str]) -> List[str]:
    unknown = sorted(set(kinds) - set(SPACE))
    if unknown:
        raise KeyError(f"unknown encoder types {unknown}; known: {sorted(SPACE)}")
    missing = [k for k in kinds if not available(k)]
    if missing:
        raise RuntimeError(
            "encoder types need packages that are not installed: "
            + ", ".join(f"{k} ({REQUIRES[k]})" for k in missing)
        )
    return list(kinds)


def valid(arch: Mapping[str, Any]) -> bool:
    """Constraints across keys that a box space cannot express."""
    p = arch["params"]
    if arch["type"] in ("transformer", "moe_transformer", "jepa"):
        d = p.get("d_model", 128)
        if d % p.get("num_heads", 4) != 0:
            return False
    if arch["type"] == "moe_transformer" and p.get("top_k", 2) > p.get("num_experts", 4):
        return False
    return True


def sample(kind: str, rng: np.random.Generator) -> Dict[str, Any]:
    """A random valid architecture of `kind` (keys in sorted order, so a seed repeats)."""
    space = SPACE[kind]
    for _ in range(100):
        arch = {"type": kind, "params": {k: menu._draw(space[k], rng) for k in sorted(space)}}
        if valid(arch):
            return arch
    raise RuntimeError(f"{kind}: no valid architecture in 100 draws")


def mutate(
    arch: Mapping[str, Any],
    rng: np.random.Generator,
    kinds: Sequence[str],
    p_type: float = 0.15,
) -> Dict[str, Any]:
    """Regularised evolution's mutation: with probability `p_type` a fresh architecture of
    another type in `kinds`, otherwise one key moved to a neighbouring value (or redrawn)."""
    others = [k for k in kinds if k != arch["type"]]
    if others and rng.random() < p_type:
        return sample(others[int(rng.integers(len(others)))], rng)
    space = SPACE[arch["type"]]
    for _ in range(100):
        out = {"type": arch["type"], "params": copy.deepcopy(dict(arch["params"]))}
        key = sorted(space)[int(rng.integers(len(space)))]
        dim = space[key]
        cur = out["params"].get(key)
        if "choice" in dim:
            values = list(dim["choice"])
            i = values.index(cur) if cur in values else 0
            j = int(np.clip(i + rng.choice([-1, 1]), 0, len(values) - 1))
            if j == i:
                j = (i + 1) % len(values) if len(values) > 1 else i
            out["params"][key] = values[j]
        else:
            out["params"][key] = menu._draw(dim, rng)
        if valid(out) and out != dict(arch):
            return out
    return {"type": arch["type"], "params": dict(arch["params"])}


def key(arch: Mapping[str, Any]) -> str:
    """A stable text for an architecture, for names and deduplication."""
    return json.dumps({"type": arch["type"], "params": arch["params"]}, sort_keys=True)


def label(arch: Mapping[str, Any]) -> str:
    p = arch["params"]
    if not p:
        return f"{arch['type']}(default)"
    short = ",".join(
        f"{k}={'x'.join(map(str, v)) if isinstance(v, list) else v}" for k, v in sorted(p.items())
    )
    return f"{arch['type']}({short})"


def overrides(
    arch: Optional[Mapping[str, Any]], pretrained: Optional[str] = None
) -> Dict[str, Any]:
    """The gym-CDA overrides that select `arch`. `None` or `DEFAULT` change nothing.

    A spec block is merged over gym-CDA's own defaults for the type, so an omitted key keeps
    gym-CDA's value. `pretrained` (a pretrained-encoder directory) applies only to a type in
    `PRETRAINABLE`.
    """
    if arch is None or (arch["type"] == "mlp" and not arch["params"]):
        return {}
    kind, params = arch["type"], dict(arch["params"])
    unknown = sorted(set(params) - set(SPACE[kind]))
    if unknown:
        raise KeyError(f"{kind}: {unknown} not in its space {sorted(SPACE[kind])}")
    if not valid(arch):
        raise ValueError(f"invalid architecture {label(arch)}")
    if kind == "mlp":
        return {"encoder_type": "mlp", **{k: params[k] for k in MLP_KEYS if k in params}}
    out: Dict[str, Any] = {"encoder_type": kind, "encoder_specs": {kind: params}}
    if kind in EXTENSIONS:
        out["extensions_enabled"] = [EXTENSIONS[kind]]
    if pretrained and kind in PRETRAINABLE:
        out["pretrained_encoder_path"] = pretrained
    return out


def materialize(
    arm: str,
    params: Optional[Mapping[str, Any]],
    arch: Optional[Mapping[str, Any]],
    extra: Optional[Mapping[str, Any]] = None,
    pretrained: Optional[str] = None,
) -> Dict[str, Any]:
    """A (method, architecture) pair as gym-CDA overrides: the arm's, then the architecture's."""
    return menu.materialize(arm, params, menu.merge(overrides(arch, pretrained), extra or {}))


@lru_cache(maxsize=None)
def _compatible(arm: str, arch_key: str) -> Optional[str]:
    import os
    import tempfile

    from gym_continuousDoubleAuction.train.config import TrainConfig

    from cda_rsi import noise_floor

    arch = json.loads(arch_key)
    with tempfile.TemporaryDirectory() as tmp:
        path = noise_floor.write_config(materialize(arm, {}, arch), os.path.join(tmp, "c.json"))
        try:
            TrainConfig.from_json(path)
        except (ValueError, KeyError, TypeError, ImportError) as exc:
            return str(exc).splitlines()[0]
    return None


def incompatibility(arm: str, arch: Mapping[str, Any]) -> Optional[str]:
    """Why gym-CDA refuses `arch` under `arm` (e.g. SAC builds only an MLP), or None.

    gym-CDA's own config check is the oracle, so a rule it adds is followed here unchanged.
    """
    return _compatible(arm, key(arch))


def param_count(config_path: str) -> Optional[int]:
    """Trainable parameters of one trainable module built from a gym-CDA `--config` file
    (both trunks and the heads), or None if the module cannot be built here."""
    try:
        from gym_continuousDoubleAuction.train.build import create_multi_agent_config, make_spaces
        from gym_continuousDoubleAuction.train.config import TrainConfig

        cfg = TrainConfig.from_json(config_path)
        obs_space, act_space = make_spaces(cfg)
        _p, trainable, spec = create_multi_agent_config(
            obs_space,
            act_space,
            num_agents=cfg.num_agents,
            num_trained_agents=cfg.num_trained_agents,
            fcnet_hiddens=cfg.fcnet_hiddens,
            fcnet_activation=cfg.fcnet_activation,
            vf_share_layers=cfg.vf_share_layers,
            encoder_type=cfg.encoder_type,
            encoder_specs=cfg.encoder_specs,
            book_mode=cfg.book_mode,
        )
        module = spec.rl_module_specs[sorted(trainable)[0]].build()
        return int(sum(p.numel() for p in module.parameters() if p.requires_grad))
    except Exception as exc:  # a count is a report column; never fail a run for it
        print(f"param_count: {type(exc).__name__}: {exc}", flush=True)
        return None
