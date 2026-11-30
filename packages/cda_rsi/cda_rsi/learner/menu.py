"""The L2 menu: each learning method as gym-CDA overrides plus the space its settings are tuned in.

An arm is a method the loop can choose (plan §2.1): an `algorithm` (gym-CDA 2.4's menu), any
gym-CDA extensions it enables, and a search space over its settings. Every arm trains in the same
market (`base_overrides`: Phase 1's exogenous market, settled at the fundamental) with the same
batch size, so a comparison at equal env steps changes the method and nothing else.

A search-space entry is keyed by a dotted path into the overrides (`lr`,
`algorithm_settings.appo.clip_param`, `extension_settings.cbp.replacement_rate`) and is one of

    {"log": [low, high]}      log-uniform
    {"uniform": [low, high]}  uniform
    {"choice": [a, b, ...]}   one of the values

`materialize(arm, params)` turns an arm and a point in its space into the override dict gym-CDA's
`--config` file takes (`noise_floor.write_config`).
"""

from __future__ import annotations

import copy
import importlib.util
import math
from typing import Any, Dict, List, Mapping, Optional, Sequence

import numpy as np

from cda_rsi.learner import learned_rule

#: Shared by every arm: lr and the entropy bonus, around gym-CDA's PPO defaults.
_COMMON = {
    "lr": {"log": [1e-5, 1e-3]},
    "entropy_coeff": {"log": [1e-3, 3e-2]},
}

_DISCORL_ALL = {"modules": ["policy_0", "policy_1"]}

#: Stands for gym-CDA's own `algorithm_settings` block, read when an arm is materialized.
GYM_CDA_DEFAULT = "<gym-CDA default>"

ARMS: Dict[str, Dict[str, Any]] = {
    "ppo": {
        "about": "gym-CDA's PPO, the baseline",
        "overrides": {},
        "space": dict(_COMMON, num_epochs={"choice": [2, 4, 8]}),
    },
    "appo": {
        "about": "APPO: V-trace, target network, RLlib's default circular buffer",
        "overrides": {"algorithm": "appo"},
        "space": dict(_COMMON, **{"algorithm_settings.appo.clip_param": {"uniform": [0.1, 0.4]}}),
    },
    "appo_replay": {
        "about": "APPO reusing more old data: the menu's off-policy entry",
        "overrides": {
            "algorithm": "appo",
            "algorithm_settings": {
                "appo": {
                    "circular_buffer_num_batches": 32,
                    "circular_buffer_iterations_per_batch": 4,
                }
            },
        },
        "space": dict(
            _COMMON,
            **{
                "algorithm_settings.appo.circular_buffer_num_batches": {"choice": [16, 32, 64]},
                "algorithm_settings.appo.circular_buffer_iterations_per_batch": {
                    "choice": [2, 4, 8]
                },
            },
        ),
    },
    "impala": {
        "about": "IMPALA: V-trace actor-critic",
        "overrides": {"algorithm": "impala"},
        "space": dict(
            _COMMON, **{"algorithm_settings.impala.vf_loss_coeff": {"uniform": [0.25, 1.0]}}
        ),
    },
    "ppo_discorl": {
        "about": "PPO plus cda_disco_rl's target policy, advantage EMA and value normalisation",
        "overrides": {
            "extensions_enabled": ["discorl"],
            "extension_settings": {
                "discorl": dict(_DISCORL_ALL, target_policy=True, adv_ema=True, value_norm=True)
            },
        },
        "space": dict(_COMMON),
        "requires": "cda_discorl",
    },
    "disco103": {
        "about": "DeepMind's frozen meta-learned update rule (cda_disco_rl, experimental)",
        "overrides": {
            "extensions_enabled": ["discorl"],
            "extension_settings": {"discorl": dict(_DISCORL_ALL, disco103=True)},
        },
        "space": {"lr": _COMMON["lr"]},
        "requires": "cda_discorl",
    },
    "ppo_cbp": {
        "about": "PPO plus Continual Backprop (cda_cbp)",
        "overrides": {"extensions_enabled": ["cbp"], "extension_settings": {"cbp": {}}},
        "space": dict(
            _COMMON, **{"extension_settings.cbp.replacement_rate": {"log": [1e-5, 1e-3]}}
        ),
        "requires": "cda_cbp",
    },
    "appo_cbp": {
        "about": "APPO plus Continual Backprop",
        "overrides": {
            "algorithm": "appo",
            "extensions_enabled": ["cbp"],
            "extension_settings": {"cbp": {}},
        },
        "space": dict(
            _COMMON, **{"extension_settings.cbp.replacement_rate": {"log": [1e-5, 1e-3]}}
        ),
        "requires": "cda_cbp",
    },
    "sac": {
        "about": "hybrid-action SAC (gym-CDA 2.5): replay buffer, twin critics, learned temperature",
        # The whole block: an override replaces gym-CDA's, and its replay buffer must stay.
        "overrides": {"algorithm": "sac", "algorithm_settings": {"sac": GYM_CDA_DEFAULT}},
        "space": {
            "lr": _COMMON["lr"],
            "algorithm_settings.sac.tau": {"log": [1e-3, 2e-2]},
            "algorithm_settings.sac.alpha_lr": {"log": [1e-5, 1e-3]},
        },
    },
    "learned_rule": {
        "about": "PPO with the policy objective meta-trained in this market (learner.meta)",
        "overrides": {
            "extensions_enabled": [learned_rule.NAME],
            "extension_settings": {learned_rule.NAME: {"weights": list(learned_rule.PPO_WEIGHTS)}},
        },
        "space": dict(_COMMON),
    },
}


def base_overrides() -> Dict[str, Any]:
    """The market every arm trains in: Phase 1's exogenous market, settled at the fundamental."""
    return {"exogenous": {"enabled": True}, "terminal_valuation": "settlement"}


def _gym_cda_algorithms() -> Sequence[str]:
    from gym_continuousDoubleAuction.train import algorithms

    return algorithms.ALGORITHMS


def _gym_cda_settings(algorithm: str) -> Dict[str, Any]:
    """gym-CDA's own `algorithm_settings` block for `algorithm`, from its config."""
    from gym_continuousDoubleAuction.config_loader import group

    return copy.deepcopy(group("train_config.json", "algorithm")["algorithm_settings"][algorithm])


def available(arm: str) -> bool:
    """Whether the package an arm needs is installed, and gym-CDA has its algorithm."""
    req = ARMS[arm].get("requires")
    if req is not None and importlib.util.find_spec(req) is None:
        return False
    return algorithm_of(arm) in _gym_cda_algorithms()


def check(arms: Sequence[str]) -> List[str]:
    unknown = sorted(set(arms) - set(ARMS))
    if unknown:
        raise KeyError(f"unknown arms {unknown}; known: {sorted(ARMS)}")
    missing = [a for a in arms if not available(a)]
    if missing:
        raise RuntimeError(
            "arms need packages or a gym-CDA version that are not installed: "
            + ", ".join(
                f"{a} ({ARMS[a].get('requires') or 'gym-CDA with ' + algorithm_of(a)})"
                for a in missing
            )
        )
    return list(arms)


def algorithm_of(arm: str) -> str:
    return ARMS[arm]["overrides"].get("algorithm", "ppo")


def _set(tree: Dict[str, Any], path: str, value: Any) -> None:
    keys = path.split(".")
    node = tree
    for k in keys[:-1]:
        node = node.setdefault(k, {})
    node[keys[-1]] = value


def merge(a: Mapping[str, Any], b: Mapping[str, Any]) -> Dict[str, Any]:
    """`b` over `a`: dicts merged key by key, `extensions_enabled` lists joined, the rest replaced."""
    out = copy.deepcopy(dict(a))
    for k, v in b.items():
        if k == "extensions_enabled":
            out[k] = list(dict.fromkeys(list(out.get(k, [])) + list(v)))
        elif isinstance(v, Mapping) and isinstance(out.get(k), Mapping):
            out[k] = merge(out[k], v)
        else:
            out[k] = copy.deepcopy(v)
    return out


def materialize(
    arm: str, params: Optional[Mapping[str, Any]] = None, extra: Optional[Mapping[str, Any]] = None
) -> Dict[str, Any]:
    """The gym-CDA overrides for `arm` at `params`, over the base market and then `extra`."""
    overrides = copy.deepcopy(ARMS[arm]["overrides"])
    blocks = overrides.get("algorithm_settings", {})
    for name, block in blocks.items():
        if block == GYM_CDA_DEFAULT:
            blocks[name] = _gym_cda_settings(name)
    out = merge(base_overrides(), overrides)
    if extra:
        out = merge(out, extra)
    for path, value in (params or {}).items():
        if path not in ARMS[arm]["space"]:
            raise KeyError(
                f"{arm}: {path!r} is not in its search space {sorted(ARMS[arm]['space'])}"
            )
        _set(out, path, value)
    return out


def _draw(dim: Mapping[str, Any], rng: np.random.Generator) -> Any:
    if "log" in dim:
        lo, hi = dim["log"]
        return float(math.exp(rng.uniform(math.log(lo), math.log(hi))))
    if "uniform" in dim:
        lo, hi = dim["uniform"]
        return float(rng.uniform(lo, hi))
    if "choice" in dim:
        values = list(dim["choice"])
        return values[int(rng.integers(len(values)))]
    raise ValueError(f"unknown search dimension {dim}")


def sample(arm: str, rng: np.random.Generator) -> Dict[str, Any]:
    """A random point in the arm's space, dimensions in sorted order so a seed repeats."""
    space = ARMS[arm]["space"]
    return {path: _draw(space[path], rng) for path in sorted(space)}


def perturb(
    arm: str, params: Mapping[str, Any], rng: np.random.Generator, factor: float = 1.2
) -> Dict[str, Any]:
    """PBT's explore step: each continuous value times `factor` or 1/`factor` (kept in range),
    each choice moved to a neighbouring value."""
    space = ARMS[arm]["space"]
    out = dict(params)
    for path in sorted(space):
        dim = space[path]
        if path not in out:
            out[path] = _draw(dim, rng)
            continue
        if "choice" in dim:
            values = list(dim["choice"])
            i = values.index(out[path]) if out[path] in values else 0
            out[path] = values[int(np.clip(i + rng.choice([-1, 1]), 0, len(values) - 1))]
        else:
            lo, hi = dim.get("log") or dim.get("uniform")
            scale = factor if rng.random() < 0.5 else 1.0 / factor
            out[path] = float(np.clip(float(out[path]) * scale, lo, hi))
    return out
