"""The capacity guard (issue #521): what the exchange dropped for lack of room.

The JAX exchange keeps three fixed-size buffers where gym-CDA's are unbounded: each side of the book
(`jax_exchange.book_capacity`), the batch-clearing queue (one order per trader) and the tape (the
trades between two frames). What does not fit is counted, not raised (a jitted function cannot
raise): the book's `overflow`, the queue's `dropped`, the tape's `dropped`, reported every step in
`Info` (`book_overflow_step`, `batch_dropped_step`, `tape_dropped_step`). Register entries 44 and 47
say results equal gym-CDA's only while these stay 0, so the run driver sums them per iteration into
`progress.jsonl`, warns on a non-zero count, and a strict run (`strict_nav_check`) stops.
"""

import jax
import jax.numpy as jnp

#: The progress keys, in the order of the trajectory's `capacity` axis.
METRICS = ("book_overflow", "batch_dropped", "tape_dropped")


class CapacityError(AssertionError):
    """A strict run stopped because the exchange dropped orders or prints for lack of room."""


@jax.jit
def counts(traj) -> jax.Array:
    """int [3]: what `traj` dropped, summed over its steps and environments, in `METRICS` order."""
    return jnp.sum(traj.capacity, axis=(0, 1))


def check(iteration: int, counts_, strict: bool):
    """The driver's half: raise `CapacityError` when anything was dropped and the run is strict;
    otherwise return the warning to log, or None when nothing was."""
    found = {k: int(v) for k, v in zip(METRICS, counts_) if int(v) > 0}
    if not found:
        return None
    what = ", ".join(f"{k} {v}" for k, v in found.items())
    message = (
        f"The exchange dropped orders or prints for lack of room during iteration {iteration} ({what}). "
        "The JAX book, batch queue and tape are fixed-size, so the market stopped matching gym-CDA's. "
        "Raise jax_exchange.book_capacity in config/tunable_constants.json (the tape holds "
        "tape.CAPACITY trades a step)."
    )
    if strict:
        raise CapacityError(message)
    return message + " Continuing: strict_nav_check is off."
