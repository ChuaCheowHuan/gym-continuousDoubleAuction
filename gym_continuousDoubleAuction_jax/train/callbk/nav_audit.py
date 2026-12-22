"""The NAV conservation audit: the counterpart of gym-CDA's `callbk/nav_audit.py` (issue #253).

Money is conserved: the traders' NAVs plus the fees they paid the exchange equal the cash they
started with. gym-CDA reads the finished env's Decimal accounts at `on_episode_end`; here the
exchange computes the residual of every step in integer money units (`envs.nav_residual`), exact
and with no tolerance to tune (gym-CDA's `nav_tolerance` headroom is not needed: the arithmetic is
integer, so conserved means equal to 0). The audit is the count of episode-ending steps whose
residual is not 0, and the error of a run that stops on it.
"""

import jax
import jax.numpy as jnp

#: The metric the violations are reported under (gym-CDA's name).
NAV_VIOLATIONS_METRIC = "nav_conservation_error"


class NavConservationError(AssertionError):
    """A run stopped because the NAV conservation invariant broke (an AssertionError, as in gym-CDA)."""


@jax.jit
def violations(traj) -> jax.Array:
    """Episodes of `traj` that ended with money created or destroyed."""
    return jnp.sum(traj.done & (traj.residual != 0))


@jax.jit
def worst(traj) -> jax.Array:
    """The largest |residual| over every step (money units), for the report."""
    return jnp.max(jnp.abs(traj.residual))


def check(iteration: int, count: float, strict: bool, residual=None, unit: float = 1.0):
    """The driver's half: raise `NavConservationError` when `count` > 0 and the run is strict;
    otherwise return the warning to log, or None when nothing was violated."""
    if not count or count <= 0:
        return None
    detail = "" if residual is None else f" The largest residual was {residual / unit:,.8f}."
    message = (
        f"NAV conservation was violated in {count:.0f} episode(s) during iteration {iteration}. "
        f"The ledger has created or destroyed cash, so every reward computed from NAV after this "
        f"point is meaningless.{detail}"
    )
    if strict:
        raise NavConservationError(message)
    return message + " Continuing: strict_nav_check is off."
