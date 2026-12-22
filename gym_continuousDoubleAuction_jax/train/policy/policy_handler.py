"""The names of the league's modules: the counterpart of gym-CDA's `train/policy/policy_handler.py`
(the naming part; the RLlib module specs are not ported).

`policy_i` is the module of seat `i`: trainable for the first `num_trained_agents`, the uniform
random baseline for the rest. `champion_k` is a frozen snapshot of a trainable module. The prefixes
are a naming contract (a sidecar and a checkpoint name modules by them), so they are read from the
same constants as gym-CDA's.
"""

from ... import config_loader

_PREFIXES = config_loader.constants("module_id_prefixes")
POLICY_PREFIX = _PREFIXES["policy_prefix"]
CHAMPION_PREFIX = _PREFIXES["champion_prefix"]


def policy_id(i) -> str:
    """The module id of seat `i`."""
    return f"{POLICY_PREFIX}{i}"


def trainable_policy_ids(num_trained_agents):
    return [policy_id(i) for i in range(num_trained_agents)]


def baseline_policy_ids(num_agents, num_trained_agents):
    return [policy_id(i) for i in range(num_trained_agents, num_agents)]
