"""Who is out of the episode and whether it is over: the counterpart of gym-CDA's
`envs/exchg/done_helper.py` (`EpisodeStatus`).

A trader whose NAV is zero or less is terminated, once: its resting orders are cancelled (their
escrow returned) so the market stops trading against a participant that no longer exists, and it
is not scored again. The episode terminates when every trader is out and truncates when the step
being completed is the last of the horizon. The set of traders already out is a bool array the
caller carries (gym-CDA's `done_set`).
"""

from typing import NamedTuple

import jax
import jax.numpy as jnp

from ..agent import trader as jt


class Done(NamedTuple):
    book: object
    accs: object
    done: jax.Array  # bool [n]: out of the episode, now or earlier
    newly: jax.Array  # bool [n]: terminated on this call (gym-CDA's `terminateds[agent] = True`)


def set_done(book, accs, done) -> Done:
    """gym-CDA's `EpisodeStatus.set_done` for every trader, in trader order."""
    newly = (accs.nav <= 0) & ~done

    def body(i, carry):
        book, accs = carry
        cancelled = jt.cancel_all_orders(book, accs, i)
        out = jax.tree_util.tree_map(
            lambda new, old: jnp.where(newly[i], new, old), cancelled[:2], (book, accs)
        )
        return out

    book, accs = jax.lax.fori_loop(0, done.shape[0], body, (book, accs))
    return Done(book, accs, done | newly, newly)


def is_live(done):
    """Whether each trader still takes part in the episode."""
    return ~done


class AllDone(NamedTuple):
    terminated: jax.Array  # bool [n]: reported terminated this step (the newly out)
    all_terminated: jax.Array  # bool: every trader is out
    all_truncated: jax.Array  # bool: this step is the horizon's last
    agents: jax.Array  # bool [n]: the agents still active after this step


def set_all_done(newly, done, agents, t_step, episode_horizon) -> AllDone:
    """gym-CDA's `set_all_done`. `agents` are those active going into the step, `t_step` is the
    0-based index of the step being completed."""
    return AllDone(
        terminated=newly,
        all_terminated=jnp.all(done),
        all_truncated=(jnp.asarray(t_step) + 1) >= episode_horizon,
        agents=agents & ~done,
    )
