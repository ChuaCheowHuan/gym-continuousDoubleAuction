"""The league's head-to-head gate and progress measures (issue #509; the JAX trainer only).

A trainable module that clears the champion threshold on one iteration's returns must also beat the
current champions face to face before it is promoted: `gate` plays `gate_episodes` episodes with the
candidate in seat 0 and the champions in the other seats (cycled), and passes when the candidate's
mean NAV change exceeds the champions' by more than `gate_margin`. Every `payoff_every` iterations,
`payoff` plays each pair of champions against each other (alternate seats) and `elo` rates them from
that matrix. Settings: `config/tunable_constants.json` -> `jax_league`. gym-CDA's league has neither
(register entry 51): evaluation episodes are cheap in JAX and costly in RLlib.

The episodes are played to their own end with every seat fixed and nothing trained, as
`evaluate.roll_episode` plays one, but batched: one compiled scan for all of them.
"""

from typing import Dict, List, Sequence

import jax
import jax.numpy as jnp
import numpy as np

from .. import rollout


class Evaluator:
    """Plays batches of fixed-seat episodes of `env` under `mcfg`'s network, compiled once per shape."""

    def __init__(self, env, mcfg):
        self.env, self.mcfg = env, mcfg
        self.horizon = int(env.cfg.state.time_left_horizon)  # the latest an episode can end
        self._run = jax.jit(self._episodes)

    def _episodes(self, stack, rows, key):
        env, mcfg, a = self.env, self.mcfg, self.env.cfg.action
        n_envs, n_seats = rows.shape
        k_reset, k_run = jax.random.split(key)
        states, obs, _ = env.reset_batch(jax.random.split(k_reset, n_envs))
        nav0 = states.accs.nav[:, :n_seats]

        def body(carry, k):
            states, obs, done, nav = carry
            k_act, k_step = jax.random.split(k)
            actions, _, _, _ = rollout.act(mcfg, stack, obs, rows, k_act, a.size_low, a.size_high)
            sent = env.action_from(rollout.env_actions(a, mcfg.heads, actions, rows))
            new, out = jax.vmap(env.step)(states, sent, jax.random.split(k_step, n_envs))

            def keep(old, fresh):
                return jnp.where(done.reshape(done.shape + (1,) * (old.ndim - 1)), old, fresh)

            states = jax.tree_util.tree_map(keep, states, new)
            nav = jnp.where(done[:, None], nav, out.end_nav)
            done = done | out.all_terminated | out.all_truncated
            return (states, keep(obs, out.obs), done, nav), None

        init = (states, obs, jnp.zeros(n_envs, bool), nav0)
        (_, _, _, nav), _ = jax.lax.scan(body, init, jax.random.split(k_run, self.horizon))
        return nav, nav0

    def play(self, stack, rows, key) -> np.ndarray:
        """float [episodes, seats]: each seat's NAV change over its episode, as a fraction of the
        NAV it started with, an open position paid as `terminal_valuation` says (not at the market
        price, which the players' own orders move). `rows[e, s]` is the module code seat `s` plays in episode `e` (an index
        into `stack`, or `rollout.RANDOM`)."""
        nav, nav0 = self._run(stack, jnp.asarray(rows, jnp.int32), key)
        nav, nav0 = np.asarray(nav, np.float64), np.asarray(nav0, np.float64)
        return (nav - nav0) / nav0


def gate(
    ev: Evaluator,
    stack,
    candidate: int,
    champions: Sequence[int],
    key,
    episodes: int,
    margin: float,
):
    """(passed, detail): whether the candidate (module code `candidate`) beats the champions (their
    codes) face to face by more than `margin`, in mean NAV change. With no champion there is nothing
    to beat, and it passes."""
    if not champions:
        return True, {"reason": "no champions"}
    n = ev.env.cfg.n_agents
    row = [candidate] + [champions[i % len(champions)] for i in range(n - 1)]
    frac = ev.play(stack, np.tile(row, (int(episodes), 1)), key)
    cand, champs = float(frac[:, 0].mean()), float(frac[:, 1:].mean())
    passed = bool(cand - champs > margin)
    return passed, {
        "candidate": cand,
        "champions": champs,
        "margin": float(margin),
        "episodes": int(episodes),
    }


def payoff(
    ev: Evaluator, stack, codes: Sequence[int], ids: Sequence[str], key, episodes: int
) -> Dict[str, Dict[str, float]]:
    """`{i: {j: x}}`: champion `i`'s mean NAV change when it plays champion `j` (alternate seats,
    `episodes` episodes a pair, all pairs in one batch). Champions are given by module code and id."""
    n = ev.env.cfg.n_agents
    pairs = [(a, b) for a in range(len(codes)) for b in range(a + 1, len(codes))]
    out: Dict[str, Dict[str, float]] = {i: {} for i in ids}
    if not pairs:
        return out
    rows = np.concatenate(
        [
            np.tile([codes[a] if s % 2 == 0 else codes[b] for s in range(n)], (int(episodes), 1))
            for a, b in pairs
        ]
    )
    frac = ev.play(stack, rows, key)
    even = np.arange(n) % 2 == 0
    for p, (a, b) in enumerate(pairs):
        block = frac[p * int(episodes) : (p + 1) * int(episodes)]
        out[ids[a]][ids[b]] = float(block[:, even].mean())
        out[ids[b]][ids[a]] = float(block[:, ~even].mean())
    return out


def elo(
    matrix: Dict[str, Dict[str, float]], ids: List[str], k: float, start: float
) -> Dict[str, float]:
    """An Elo rating per champion from a payoff matrix: every pair is one game, in `ids` order, won
    by the side with the higher payoff (a tie is half a point each). Ratings start at `start` and
    move by `k` times the surprise, so their total is kept."""
    r = {i: float(start) for i in ids}
    for x in range(len(ids)):
        for y in range(x + 1, len(ids)):
            a, b = ids[x], ids[y]
            pa, pb = matrix[a][b], matrix[b][a]
            score = 1.0 if pa > pb else (0.5 if pa == pb else 0.0)
            expected = 1.0 / (1.0 + 10.0 ** ((r[b] - r[a]) / 400.0))
            delta = float(k) * (score - expected)
            r[a], r[b] = r[a] + delta, r[b] - delta
    return r
