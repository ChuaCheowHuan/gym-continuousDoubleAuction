"""The `rsi_quiet` gym-CDA extension: a training charge on positions held while the market is quiet.

D7's fallback (2026-12-07, Huan's choice: built, not run unless D7 still trades in quiet
markets). On every step, each agent whose own observation reads a quiet market (fewer than
`min_rate` prints per step, `activity.rate`, the same reading D7's policy gets) loses

    coeff * |net position| * mid / starting NAV

from its reward, in every market: the reading is the policy's own, from the book and the tape,
not the market's hidden kind. Measured with a passive seat: 2.2-3.6 prints per step in the dial
markets, 0.3-1.7 in the no-information ones, so the default 2.0 sits between them. Training
only; the evaluator never sees it. Logs each agent's charge in its info as `rsi_quiet_charge`.
"""

from __future__ import annotations

from typing import Any, Dict

from cda_rsi.l0 import activity, flatten

NAME = "rsi_quiet"
VERSION = "0.1.0"

DEFAULTS: Dict[str, Any] = {
    # Charge per step, as a fraction of the position's value at the mid, over starting NAV.
    "coeff": 0.02,
    # Below this many prints per step (the tape the observation shows) the market is quiet.
    "min_rate": 2.0,
    # As `rsi_activity`: tape slots in the observation, and the look-back in steps.
    "prints": 16,
    "window": 32,
}

CHARGE = "rsi_quiet_charge"


def validate(settings: Dict[str, Any], train_config) -> None:
    if float(settings["coeff"]) < 0:
        raise ValueError(f"{NAME}: coeff must be >= 0")
    if float(settings["min_rate"]) < 0:
        raise ValueError(f"{NAME}: min_rate must be >= 0")
    activity.validate({"prints": settings["prints"], "window": settings["window"]}, train_config)


class QuietEnv(flatten.FlattenEnv):
    """Charges each agent's position on the steps its own observation reads a quiet market."""

    def __init__(self, env, settings: Dict[str, Any]):
        super().__init__(env, {"coeff": settings["coeff"], "window": 1})
        self._min_rate = float(settings["min_rate"])
        self._prints, self._look = int(settings["prints"]), int(settings["window"])
        self._private = activity.private_dim()

    def charges_for(self, obs) -> Dict[str, float]:
        if self._coeff == 0:
            return {}
        from cda_rsi.evaluator.baselines import mid_of

        mid = mid_of(self.env)
        out = {}
        for agent, o in obs.items():
            if activity.rate(o, self._prints, self._look, self._private) >= self._min_rate:
                continue
            acc = self.env.traders[self.env.possible_agents.index(agent)].acc
            scale = float(acc.init_nav)
            if scale > 0:
                out[agent] = self._coeff * abs(float(acc.net_position)) * mid / scale
        return out

    def step(self, actions):
        obs, rewards, terminateds, truncateds, infos = self.env.step(actions)
        self.agents = list(getattr(self.env, "agents", self.possible_agents))
        charge = self.charges_for(obs)
        if charge:
            rewards, infos = dict(rewards), dict(infos)
            for agent in rewards:
                c = charge.get(agent, 0.0)
                rewards[agent] = rewards[agent] - c
                infos[agent] = {**dict(infos.get(agent) or {}), CHARGE: c}
        return obs, rewards, terminateds, truncateds, infos


def wrap(env, settings: Dict[str, Any]):
    return QuietEnv(env, settings)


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
