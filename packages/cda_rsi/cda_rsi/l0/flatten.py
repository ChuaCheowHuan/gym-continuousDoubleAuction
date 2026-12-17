"""The `rsi_flatten` gym-CDA extension: a training charge on inventory held near the end.

Why (docs/l0.md, arm D5, 2026-12-06): D4 kept the cloned predictor's edge (+0.099%) and halved
D3's losses in the markets with no information, but still failed every no-harm check
(-0.025% to -0.073% against the 0.01% margin). In those markets it ended episodes about 10 lots
long or short and lost about 0.04% selling them into the book; at the mark it broke even. The
per-step liquidation valuation (`step_charge`) already makes the reward feel that cost, but only
once, as the position is valued; this term asks for the position to be gone before the end.

On each of an episode's last `window` steps, in a market without a hidden fundamental, every
agent's reward is reduced by

    coeff * |net position| * mid / starting NAV

(the reward's own unit, a fraction of starting capital). Holding 10 lots at a mid of 55 through
the default 64-step window costs 0.07% of starting NAV, about twice what selling them at the end
costs, so flattening early pays. The evaluator scores nothing of this: the charge exists only in
training, and acceptance is on the evaluator's liquidation value as always (CLAUDE.md rule 2).

A market's kind is read from the `rsi_curriculum` wrapper's `rsi_regime_fundamental` info; this
wrapper sorts after it by name, so it wraps it. Without that info, the env's own `exogenous` says.

Settings: `coeff` (>= 0), `window` (steps before the episode's horizon, >= 1). Logs the charge
in each agent's info as `rsi_flatten_charge`.
"""

from __future__ import annotations

from typing import Any, Dict

NAME = "rsi_flatten"
VERSION = "0.1.0"

DEFAULTS: Dict[str, Any] = {
    # Charge per step, as a fraction of the position's value at the mid, over starting NAV.
    "coeff": 0.02,
    # The charge applies on the episode's last `window` steps.
    "window": 64,
}

CHARGE = "rsi_flatten_charge"


def validate(settings: Dict[str, Any], train_config) -> None:
    if float(settings["coeff"]) < 0:
        raise ValueError(f"{NAME}: coeff must be >= 0")
    if int(settings["window"]) < 1 or int(settings["window"]) != settings["window"]:
        raise ValueError(f"{NAME}: window must be a whole number of steps >= 1")


def _base_class():
    from ray.rllib.env.multi_agent_env import MultiAgentEnv

    return MultiAgentEnv


class FlattenEnv(_base_class()):  # type: ignore[misc]
    """Charges inventory on an episode's last steps in markets without a fundamental."""

    def __init__(self, env, settings: Dict[str, Any]):
        super().__init__()
        self.env = env
        self._coeff = float(settings["coeff"])
        self._window = int(settings["window"])
        self._t = 0
        self._no_info = False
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

    def _has_fundamental(self, infos) -> bool:
        from cda_rsi.curriculum.extension import FUNDAMENTAL

        for info in infos.values():
            if isinstance(info, dict) and FUNDAMENTAL in info:
                return bool(info[FUNDAMENTAL])
        return getattr(self.env, "exogenous", None) is not None

    def reset(self, *, seed=None, options=None):
        obs, infos = self.env.reset(seed=seed, options=options)
        self._sync()
        self._t = 0
        self._no_info = not self._has_fundamental(infos)
        return obs, infos

    def charges(self) -> Dict[str, float]:
        """Each agent's charge for the step just taken (0 outside the window or the market)."""
        horizon = int(getattr(self.env, "episode_horizon", 0) or 0)
        if not self._no_info or self._coeff == 0 or horizon - self._t >= self._window:
            return {}
        from cda_rsi.evaluator.baselines import mid_of

        mid = mid_of(self.env)
        out = {}
        for index, agent in enumerate(self.env.possible_agents):
            acc = self.env.traders[index].acc
            scale = float(acc.init_nav)
            if scale > 0:
                out[agent] = self._coeff * abs(float(acc.net_position)) * mid / scale
        return out

    def step(self, actions):
        obs, rewards, terminateds, truncateds, infos = self.env.step(actions)
        self.agents = list(getattr(self.env, "agents", self.possible_agents))
        self._t += 1
        charge = self.charges()
        if charge:
            rewards = dict(rewards)
            infos = dict(infos)
            for agent in rewards:
                c = charge.get(agent, 0.0)
                rewards[agent] = rewards[agent] - c
                infos[agent] = {**dict(infos.get(agent) or {}), CHARGE: c}
        return obs, rewards, terminateds, truncateds, infos

    def close(self):
        if hasattr(self.env, "close"):
            self.env.close()


def wrap(env, settings: Dict[str, Any]):
    return FlattenEnv(env, settings)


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
