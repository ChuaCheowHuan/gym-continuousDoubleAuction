"""The `rsi_curriculum` gym-CDA extension: an env wrapper that applies the curriculum state.

gym-CDA's league maps `agent_k` (k below `num_trained_agents`) to the trainable `policy_k` and
the other seats to its opponent pool. This wrapper leaves the trainable seats alone and, at each
episode reset:

1. draws the episode's market from the state's `regimes` by weight, and plays it in an env
   built from the run's own env config with that regime's overrides (one env per regime, kept);
2. draws, for every opponent seat, a member of the state's `opponent_mix`. A frozen module
   member then acts in that seat: its action replaces whatever the league's module sent, so
   the trainable modules play the member while RLlib still trains only them. A scripted
   member (any `kind` the evaluator's `opponents.SCRIPTED` knows, e.g. the panel's
   `mm_tight`) acts the same way, reading the env as the evaluator's scripted seats do; it is
   reset with a seed drawn from the wrapper's generator at each episode. An external member
   (`llm_bot`, `llm_step`, `llm_stance`: `cda_rsi.llm_agents`) acts through its own public
   view and child process, its sizes drawn as noise traders' are; one seat object (one child)
   per opponent seat and member is kept for the run and closed with the wrapper. `league`
   leaves the seat to gym-CDA's own pool. A regime that carries its own `opponent_mix` (same
   form) is played with that mix instead (since 0.3.0; arm D9).

With the initial state (one regime, `base`, and `league` only) every episode is the run's own
market and pool: the wrapper changes nothing but the market it was given, which `phase2` sets to
the base regime for every arm.

The state file is re-read when its modification time changes, so a restored run picks up a new
generation's state without rebuilding anything. Gym-CDA calls this on every env RLlib creates,
the driver's included (gym-CDA docs/30 §3).
"""

from __future__ import annotations

import os
from typing import Any, Dict, Optional

import numpy as np

from cda_rsi.curriculum import regimes as regimes_mod
from cda_rsi.curriculum import state as state_mod

NAME = "rsi_curriculum"

#: Info key the wrapper adds for every agent on every reset and step: 1.0 when this episode's
#: market has a hidden fundamental (gym-CDA's exogenous market), 0.0 when it has none. The
#: `rsi_anchor` extension's `edge_only` mode reads it (cda_rsi.l0 arm D4, 2026-12-06).
FUNDAMENTAL = "rsi_regime_fundamental"
VERSION = "0.3.0"

DEFAULTS: Dict[str, Any] = {
    # The curriculum state file (`state.write`); required.
    "state_file": "",
    # Seats 0 .. trained_seats-1 are the trainable modules and are never overridden. Must equal
    # the run's num_trained_agents.
    "trained_seats": 2,
    # Draw module members' actions from their distribution's mode instead of sampling.
    "deterministic": False,
}


def validate(settings: Dict[str, Any], train_config) -> None:
    if not settings.get("state_file"):
        raise ValueError(f"{NAME}: state_file is required")
    trained = getattr(train_config, "num_trained_agents", None)
    if trained is not None and int(settings["trained_seats"]) != int(trained):
        raise ValueError(
            f"{NAME}: trained_seats {settings['trained_seats']} must equal the run's "
            f"num_trained_agents {trained}"
        )


class _ModuleCache:
    """Frozen population modules, loaded once per process."""

    def __init__(self):
        self._mods: Dict[tuple, Any] = {}

    def get(self, spec: Dict[str, Any]):
        key = (os.path.abspath(spec["checkpoint"]), spec["module_id"])
        if key not in self._mods:
            from gym_continuousDoubleAuction.train.probe.features import load_module

            self._mods[key] = load_module(*key)
        return self._mods[key]


def _make_env(config: Dict[str, Any]):
    from gym_continuousDoubleAuction.envs.continuousDoubleAuction_env import (
        continuousDoubleAuctionEnv,
    )

    return continuousDoubleAuctionEnv(config)


def _base_class():
    from ray.rllib.env.multi_agent_env import MultiAgentEnv

    return MultiAgentEnv


class CurriculumEnv(_base_class()):  # type: ignore[misc]
    """Wraps one gym-CDA env; see the module docstring."""

    def __init__(self, env, settings: Dict[str, Any], make_env=_make_env):
        super().__init__()
        self._settings = dict(settings)
        self._state_file = os.path.abspath(settings["state_file"])
        self._trained = int(settings["trained_seats"])
        self._deterministic = bool(settings.get("deterministic", False))
        self._make_env = make_env
        self._base_config = dict(getattr(env, "config", {}) or {})
        self._envs: Dict[str, Any] = {}
        self.env = env
        self._mtime: Optional[float] = None
        self._state: Optional[Dict[str, Any]] = None
        self._modules = _ModuleCache()
        self._rng = np.random.default_rng()
        self._seat_members: Dict[str, Optional[Dict[str, Any]]] = {}
        self._scripted: Dict[str, Any] = {}
        self._external: Dict[tuple, Any] = {}
        self._last_obs: Dict[str, Any] = {}
        self.regime_name: Optional[str] = None
        self._sync_spaces()

    # -- what RLlib reads off the env ------------------------------------------------------

    def _sync_spaces(self):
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
        # Only reached for attributes this wrapper lacks: the env's own (traders, LOB, ...).
        env = self.__dict__.get("env")
        if env is None or name.startswith("__"):
            raise AttributeError(name)
        return getattr(env, name)

    # -- the curriculum --------------------------------------------------------------------

    def _load_state(self) -> Dict[str, Any]:
        mtime = os.path.getmtime(self._state_file)
        if self._state is None or mtime != self._mtime:
            self._state = state_mod.read(self._state_file)
            self._mtime = mtime
        return self._state

    def _env_for(self, regime: Dict[str, Any]):
        name = regime["name"]
        if name not in self._envs:
            config = regimes_mod.merge(self._base_config, regimes_mod.env_overrides(regime))
            env = self._make_env(config)
            if env.possible_agents != self.possible_agents:
                raise ValueError(f"regime {name!r} changed the agents")
            self._envs[name] = env
        return self._envs[name]

    def reset(self, *, seed=None, options=None):
        if seed is not None:
            self._rng = np.random.default_rng(seed)
        state = self._load_state()
        regimes = state["regimes"]
        pick = regimes[int(self._rng.choice(len(regimes), p=state_mod.weights(regimes)))]
        self.env = self._env_for(pick)
        self.regime_name = pick["name"]
        # A regime may name its own opponent mix (e.g. the panel's bots only where nothing
        # settles at a fundamental); without one, the state's mix applies.
        mix = pick.get("opponent_mix") or state["opponent_mix"]
        p = state_mod.weights(mix)
        self._seat_members = {}
        self._scripted = {}
        for agent in self.possible_agents[self._trained :]:
            name = mix[int(self._rng.choice(len(mix), p=p))]["member"]
            spec = None if name == state_mod.LEAGUE else state_mod.member(state, name)
            self._seat_members[agent] = spec
            if spec is not None and spec.get("kind", "module") != "module":
                policy = self._policy_for(agent, spec)
                policy.reset(int(self._rng.integers(2**31 - 1)))
                self._scripted[agent] = policy
        env_seed = None if seed is None else int(self._rng.integers(2**31 - 1))
        obs, infos = self.env.reset(seed=env_seed, options=options)
        self._last_obs = dict(obs)
        self._sync_spaces()
        return obs, self._tag(obs, infos)

    def _policy_for(self, agent: str, spec: Dict[str, Any]):
        from cda_rsi.llm_agents import seats as external

        if spec["kind"] in external.KINDS:
            key = (agent, spec["name"])
            if key not in self._external:
                self._external[key] = external.build(spec, "train")
            return self._external[key]
        from cda_rsi.evaluator import opponents

        return opponents.scripted(spec["kind"], spec.get("params"))

    def _tag(self, obs, infos):
        flag = 0.0 if getattr(self.env, "exogenous", None) is None else 1.0
        infos = dict(infos)
        for agent in obs:
            infos[agent] = {**dict(infos.get(agent) or {}), FUNDAMENTAL: flag}
        return infos

    def step(self, actions):
        from gym_continuousDoubleAuction.train.evaluate import act

        actions = dict(actions)
        for agent, spec in self._seat_members.items():
            if spec is None or agent not in actions or agent not in self._last_obs:
                continue
            if agent in self._scripted:
                index = self.env.possible_agents.index(agent)
                actions[agent] = self._scripted[agent].act(self.env, index, self._last_obs[agent])
                continue
            module = self._modules.get(spec)
            actions[agent] = act(
                module, self._last_obs[agent], self._deterministic, normalize=True, clip=False
            )
        obs, rewards, terminateds, truncateds, infos = self.env.step(actions)
        self._last_obs.update(obs)
        self.agents = list(getattr(self.env, "agents", self.possible_agents))
        return obs, rewards, terminateds, truncateds, self._tag(obs, infos)

    def seat_members(self) -> Dict[str, Optional[str]]:
        """Which member plays each opponent seat this episode (`None`: the league's pool)."""
        return {a: (m["name"] if m else None) for a, m in self._seat_members.items()}

    def close(self):
        for seat in self._external.values():
            seat.close()
        self._external = {}
        for env in self._envs.values():
            if env is not self.env and hasattr(env, "close"):
                env.close()
        if hasattr(self.env, "close"):
            self.env.close()


def wrap(env, settings: Dict[str, Any]):
    return CurriculumEnv(env, settings)


#: The wrapper touches only the env, so it works under every gym-CDA algorithm (gym-CDA 2.4's
#: `algorithm` menu); Phase 3's mixed-method leagues rely on it.
ALGORITHMS = ("ppo", "appo", "impala")


def _extension():
    from gym_continuousDoubleAuction.train.extensions import Extension

    menu = {"algorithms": ALGORITHMS} if "algorithms" in Extension.__dataclass_fields__ else {}
    return Extension(
        name=NAME,
        version=VERSION,
        defaults=dict(DEFAULTS),
        validate=validate,
        env_wrapper=wrap,
        **menu,
    )


EXTENSION = _extension()
