"""Per-iteration progress: the progress log and the iteration line (gym-CDA's `train/progress.py`).

The progress record is one JSON line per iteration, opened, written and closed per iteration so a
killed run keeps every iteration it finished; every failure to write is a warning, since this is
instrumentation. `json_safe` turns numpy and JAX values into plain JSON, with non-finite floats as
null. What gym-CDA's module also does for RLlib (broadcasting the iteration to env runners and
learners, the run-log paths) has no counterpart: there are no worker processes.
"""

import json
import logging
import math
import os
from typing import Dict, Optional

from .returns import usable_return

logger = logging.getLogger(__name__)


def json_safe(value):
    """`value` as something `json.dump` accepts, numbers staying numbers (see gym-CDA's
    `_json_safe`): NaN and infinities become null, numpy and JAX scalars `.item()`, arrays
    `.tolist()`, anything else its `str()`."""
    if isinstance(value, bool) or value is None or isinstance(value, (int, str)):
        return value
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    if isinstance(value, dict):
        return {str(k): json_safe(v) for k, v in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [json_safe(v) for v in value]
    for unwrap in ("item", "tolist"):
        method = getattr(value, unwrap, None)
        if callable(method):
            try:
                return json_safe(method())
            except Exception:
                continue
    return str(value)


def append_progress(record: dict, path: str) -> bool:
    """Append `record` to the progress file at `path`. Returns False (and warns) on any failure."""
    try:
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        with open(path, "a") as fh:
            json.dump(json_safe(record), fh)
            fh.write("\n")
            fh.flush()
        return True
    except Exception:
        logger.warning(
            "could not append to %s - the run continues without a progress record for this "
            "iteration",
            path,
            exc_info=True,
        )
        return False


def format_iteration(
    i: int,
    total: int,
    steps,
    returns: Dict[str, Optional[float]],
    explained_var: Optional[Dict[str, float]] = None,
) -> str:
    """The line logged each iteration. `vf_explained_var` is formatted to 3 significant figures:
    its whole diagnostic range is near zero, and rounding to 3 decimals prints a dead critic as
    `0.0`, the same as one that reported nothing."""
    vf = ", ".join(f"{m}={v:.3g}" for m, v in (explained_var or {}).items())
    shown = {
        k: (None if usable_return(v) is None else round(usable_return(v), 1))
        for k, v in returns.items()
    }
    return (
        f"iter {i}/{total} | env steps sampled: {steps} | module returns: {shown} | "
        f"vf_explained_var: {vf or 'n/a'}"
    )
