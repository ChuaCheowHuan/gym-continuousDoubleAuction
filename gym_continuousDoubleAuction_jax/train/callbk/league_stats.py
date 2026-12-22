"""What the league check reads out of one iteration's results: the counterpart of gym-CDA's
`train/callbk/league_stats.py`. Pure, so the rules for NaN returns, idle modules and the
does-it-trade guard's input are tested without a trainer."""

import math
from typing import Dict, List, NamedTuple, Optional, Sequence

import numpy as np

from ..returns import usable_return


def as_float(value) -> Optional[float]:
    """`value` as a float, or None when it is not a number."""
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


class Returns(NamedTuple):
    """The modules' mean returns this iteration, split by whether they played."""

    valid: List[float]  # the returns that are numbers
    idle: List[str]  # modules that played no episodes (None or NaN), sorted


def split_returns(policy_returns: Dict[str, Optional[float]]) -> Returns:
    """Separate the returns that are numbers from the modules that played nothing. NaN as well as
    None: one NaN poisons the mean, the threshold becomes NaN, and the champion trigger stops
    firing for good."""
    idle = sorted(
        module_id for module_id, value in policy_returns.items() if value is None or np.isnan(value)
    )
    valid = [v for v in policy_returns.values() if v is not None and not np.isnan(v)]
    return Returns(valid, idle)


class Candidate(NamedTuple):
    module_id: Optional[str]
    value: float


def best_trainable(
    policy_returns: Dict[str, Optional[float]], trainable_ids: Sequence[str]
) -> Candidate:
    """The trainable module with the highest usable return; `(None, -inf)` when none has one."""
    best, best_return = None, -float("inf")
    for module_id in trainable_ids:
        if module_id in policy_returns:
            value = usable_return(policy_returns[module_id])
            if value is not None and value > best_return:
                best_return, best = value, module_id
    return Candidate(best, best_return)


def candidate_trades(env_runner_results, module_id, metric) -> Optional[float]:
    """The module's mean trades per episode this iteration (`metric`'s entry), or None if absent."""
    by_module = env_runner_results.get(metric)
    if not isinstance(by_module, dict):
        return None
    value = as_float(by_module.get(module_id))
    if value is None or math.isnan(value):
        return None
    return value
