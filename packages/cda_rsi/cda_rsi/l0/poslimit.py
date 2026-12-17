"""The `rsi_poslimit` gym-CDA extension: a hard position limit on the trained seats, in training.

Why (docs/l2_search.md, 2026-12-09): D10 earned the highest edge of any arm (+0.40%) only by
holding about 2,000 lots; capped at 20 lots at scoring its edge was about 0 (cda_rsi PR 85).
The L2 search scores every member with a position cap (the evaluator's pinned overlay,
`execution/overlay.py`, `max_position`), so a win by size cannot pass. Training under the same
cap means the policy learns in the market it is scored in, rather than learning a large-position
habit that the scoring overlay then cuts.

Each trained seat's action goes through the same overlay the evaluator's capped seat uses,
with only `max_position` set (every other mechanism neutral, the loss stop off). The overlay
only shrinks or drops an order that would take the position, resting orders on the adding side
included, past the limit; it never makes an order larger or turns its side. The policy's own
action is what PPO trains on; the env executes the capped one (like clipping an action to its
bounds).

Seats `0 .. trained_seats-1` are capped, the seats `rsi_curriculum` never overrides; the
opponents are not, as in the evaluator. Its name sorts after `rsi_curriculum`, so it wraps the
curriculum wrapper and caps whichever market that wrapper picked.

Settings: `max_position` (contracts, >= 1), `trained_seats` (must equal the run's trained
agents). Logs `rsi_poslimit_cut` (1 when the step's order was changed) in each capped agent's info.
"""

from __future__ import annotations

from typing import Any, Dict

NAME = "rsi_poslimit"
VERSION = "0.1.0"

DEFAULTS: Dict[str, Any] = {
    "max_position": 50,
    "trained_seats": 2,
}

CUT = "rsi_poslimit_cut"


def validate(settings: Dict[str, Any], train_config) -> None:
    limit, seats = settings["max_position"], settings["trained_seats"]
    if isinstance(limit, bool) or int(limit) != limit or int(limit) < 1:
        raise ValueError(f"{NAME}: max_position must be a whole number of contracts >= 1")
    if isinstance(seats, bool) or int(seats) != seats or int(seats) < 1:
        raise ValueError(f"{NAME}: trained_seats must be a whole number >= 1")
    trained = getattr(train_config, "num_trained_agents", None)
    if trained is not None and int(seats) != int(trained):
        raise ValueError(f"{NAME}: trained_seats {seats} must equal the run's trained agents")


def phi(max_position: int) -> Dict[str, Any]:
    """The overlay settings of a cap and nothing else (the evaluator's capped seat uses these)."""
    from cda_rsi.execution import overlay

    return overlay.validate(dict(overlay.NEUTRAL, max_position=int(max_position)))


def _base_class():
    from ray.rllib.env.multi_agent_env import MultiAgentEnv

    return MultiAgentEnv


class PosLimitEnv(_base_class()):  # type: ignore[misc]
    """Runs each trained seat's action through the overlay with a position cap."""

    def __init__(self, env, settings: Dict[str, Any]):
        super().__init__()
        self.env = env
        self._phi = phi(int(settings["max_position"]))
        self._seats = int(settings["trained_seats"])
        self._overlays: Dict[str, Any] = {}
        self._sync()

    def _sync(self):
        self.possible_agents = list(self.env.possible_agents)
        self.agents = list(getattr(self.env, "agents", self.possible_agents))
        self.observation_spaces = self.env.observation_spaces
        self.action_spaces = self.env.action_spaces
        self.observation_space = getattr(self.env, "observation_space", None)
        self.action_space = getattr(self.env, "action_space", None)

    def get_observation_space(self, agent_id):
        return self.env.get_observation_space(agent_id)

    def get_action_space(self, agent_id):
        return self.env.get_action_space(agent_id)

    def __getattr__(self, name):
        env = self.__dict__.get("env")
        if env is None or name.startswith("__"):
            raise AttributeError(name)
        return getattr(env, name)

    def _base(self):
        """The gym-CDA env under every wrapper (it holds the traders and the book)."""
        env = self.env
        while not hasattr(env, "traders") and hasattr(env, "env"):
            env = env.env
        return env

    def reset(self, *, seed=None, options=None):
        from cda_rsi.execution.overlay import Overlay

        obs, infos = self.env.reset(seed=seed, options=options)
        self._sync()
        self._overlays = {a: Overlay(self._phi) for a in self.possible_agents[: self._seats]}
        return obs, infos

    def capped(self, actions):
        """`actions` with each trained seat's order capped, and which ones changed."""
        from cda_rsi.execution.overlay import view_from_env

        base = self._base()
        out, cut = dict(actions), {}
        for agent, overlay in self._overlays.items():
            if agent not in actions:
                continue
            index = self.possible_agents.index(agent)
            new = overlay.apply(actions[agent], view_from_env(base, index))
            cut[agent] = float(not _same(new, actions[agent]))
            out[agent] = new
        return out, cut

    def step(self, actions):
        actions, cut = self.capped(actions)
        obs, rewards, terminateds, truncateds, infos = self.env.step(actions)
        self.agents = list(getattr(self.env, "agents", self.possible_agents))
        if cut:
            infos = dict(infos)
            for agent, c in cut.items():
                if agent in infos:
                    infos[agent] = {**dict(infos.get(agent) or {}), CUT: c}
        return obs, rewards, terminateds, truncateds, infos

    def close(self):
        if hasattr(self.env, "close"):
            self.env.close()


def _same(a, b) -> bool:
    import numpy as np

    if isinstance(a, dict) and isinstance(b, dict):
        return a.keys() == b.keys() and all(_same(a[k], b[k]) for k in a)
    try:
        return bool(np.array_equal(np.asarray(a), np.asarray(b)))
    except Exception:  # noqa: BLE001 - a type the comparison cannot read is a change
        return False


def wrap(env, settings: Dict[str, Any]):
    return PosLimitEnv(env, settings)


def _extension():
    from gym_continuousDoubleAuction.train.extensions import Extension

    return Extension(
        name=NAME,
        version=VERSION,
        defaults=dict(DEFAULTS),
        validate=validate,
        env_wrapper=wrap,
    )


EXTENSION = _extension()
