"""The `rsi_fundreward` gym-CDA extension: the training reward at the fundamental, with a ramped
order charge (roadmap Phase A, item 2; Huan's choices of 13 Dec 2026).

Why (design review §9, §11). In the dial markets the edge pays late: a seat that buys below the
hidden value earns nothing at the mark until the mid drifts its way or the episode settles, and
the per-episode noise is about three times the edge, so PPO's advantage for a good trade is
mostly noise and the policies collapsed to passing. Valuing the position at the settlement value
the market expects, every step, makes the reward for a good trade arrive on the step it is made.
The episode total is unchanged where it matters: on the last step the expected settlement is the
settlement, so the sum of one seat's rewards is exactly its evaluator score at settlement
(`play.final_nav`) less the order charges. Only training changes; the evaluator is untouched.

Reward, per step and seat, in a market with a hidden fundamental:

    r_t = (V_t - V_{t-1}) / NAV_0 - w_t * orders_t
    V_t = the seat's NAV with its open position paid at the expected settlement value
          (gym-CDA `settlement_nav(trader, exogenous.expected_settlement(env, value))`)

In a market without one, `r_t` is gym-CDA's own reward (set its charges to 0 in the arm) less the
same order charge. `orders_t` is gym-CDA's own count (`order_step_placed`, read from the step's
info because the env zeroes the account's step counters before it returns).

The order charge stays on, as Huan asked, and is ramped (his choice of 13 Dec, from §9.2 step 3):
its full weight `full_weight` is about what an order really costs (half a one-tick spread on a
typical 5-lot order at a 1,000,000 starting NAV: 5e-6), training starts at `start` (a quarter)
of it, and it rises to full as the seat's edge appears:

    w_t = full_weight * (start + (1 - start) * clip(edge_ema / target_edge, 0, 1))

where `edge_ema` is an exponential average (`ema`) of the trained seats' per-episode return at
the fundamental, and `target_edge` the panel's pass bar (0.03%). Each env runner keeps its own
average from its own episodes, so a restart begins again at `start` and climbs within a few
dozen episodes.

With `replace_reward` false the rewards pass through untouched and only the logging below runs
(stage 1's control arm).

The wrapper also writes, per agent and step, what the head log (`headlog.py`) needs into the
info (`INFO`): the mid in ticks, the gap (expected settlement - mid) in ticks, the position in
lots and the ramp level; and, if `episode_log` is set, appends one row per trained seat and
episode to `<episode_log>/episodes-<pid>.jsonl` (return at the fundamental and at the mark,
orders, trades, final and largest position, the correlation of position with gap, the ramp
level), which the stage driver reads for its stop rule and report.
"""

from __future__ import annotations

import json
import os
import time
from typing import Any, Dict, List, Optional

import numpy as np

NAME = "rsi_fundreward"
VERSION = "0.1.0"

DEFAULTS: Dict[str, Any] = {
    # Full order charge, a fraction of starting NAV per order placed (see the module docstring).
    "full_weight": 5e-6,
    # Share of it charged while the seat shows no edge.
    "start": 0.25,
    # Edge (return per episode at the fundamental) at which the charge reaches full weight.
    "target_edge": 3e-4,
    # Weight of the newest episode in the edge average.
    "ema": 0.05,
    # Seats whose episodes feed the ramp and the episode log (the trained seats come first).
    "trained_seats": 2,
    # Directory for the per-episode rows, or "" for none.
    "episode_log": "",
    # False: leave gym-CDA's reward as it is and only log (a control arm's setting).
    "replace_reward": True,
}

#: Info key: `[mid_ticks, gap_ticks, position_lots, ramp_level]`.
INFO = "rsi_fundreward"
INFO_FIELDS = ("mid_ticks", "gap_ticks", "position", "ramp")


def validate(settings: Dict[str, Any], train_config) -> None:
    if not float(settings["full_weight"]) >= 0:
        raise ValueError(f"{NAME}: full_weight must be >= 0")
    if not 0.0 <= float(settings["start"]) <= 1.0:
        raise ValueError(f"{NAME}: start must be in [0, 1]")
    if not float(settings["target_edge"]) > 0:
        raise ValueError(f"{NAME}: target_edge must be > 0")
    if not 0.0 < float(settings["ema"]) <= 1.0:
        raise ValueError(f"{NAME}: ema must be in (0, 1]")
    if int(settings["trained_seats"]) < 1:
        raise ValueError(f"{NAME}: trained_seats must be >= 1")
    if not isinstance(settings["replace_reward"], bool):
        raise ValueError(f"{NAME}: replace_reward must be true or false")


def ramp_level(edge_ema: float, start: float, target_edge: float) -> float:
    """The share of the full order charge at an average edge of `edge_ema`."""
    frac = float(np.clip(edge_ema / target_edge, 0.0, 1.0))
    return float(start + (1.0 - start) * frac)


def fundamental_nav(env, index: int) -> Optional[float]:
    """Seat `index`'s NAV with its position paid at the expected settlement value, or None in a
    market without a hidden fundamental (or a replayed one, whose value is not a settlement)."""
    from gym_continuousDoubleAuction.envs.exchg.terminal_value import settlement_nav

    exo = getattr(env, "exogenous", None)
    if exo is None:
        return None
    if (exo.cfg.get("fundamental") or {}).get("process") == "replay":
        return None
    settle = float(exo.expected_settlement(env, float(exo.value)))
    return float(settlement_nav(env.traders[index], settle))


def _gap_and_mid(env) -> tuple:
    from cda_rsi.evaluator.baselines import mid_of

    tick = float(env.min_tick)
    mid = float(mid_of(env))
    exo = getattr(env, "exogenous", None)
    if exo is None or mid <= 0:
        return mid / tick, 0.0
    settle = float(exo.expected_settlement(env, float(exo.value)))
    return mid / tick, (settle - mid) / tick


def _corr(x: List[float], y: List[float]) -> Optional[float]:
    if len(x) < 3:
        return None
    a, b = np.asarray(x, float), np.asarray(y, float)
    if a.std() == 0 or b.std() == 0:
        return None
    return float(np.corrcoef(a, b)[0, 1])


def _new_episode() -> Dict[str, Any]:
    return {"orders": 0, "trades": 0, "max_pos": 0, "pos": [], "gap": []}


def _base_class():
    from ray.rllib.env.multi_agent_env import MultiAgentEnv

    return MultiAgentEnv


class FundRewardEnv(_base_class()):  # type: ignore[misc]
    """Replaces each agent's reward with the reward at the fundamental, less the ramped charge."""

    def __init__(self, env, settings: Dict[str, Any]):
        super().__init__()
        self.env = env
        s = {**DEFAULTS, **dict(settings or {})}
        self._full = float(s["full_weight"])
        self._start = float(s["start"])
        self._target = float(s["target_edge"])
        self._alpha = float(s["ema"])
        self._trained = int(s["trained_seats"])
        self._log_dir = str(s["episode_log"] or "")
        self._replace = bool(s["replace_reward"])
        self.edge_ema = 0.0
        self._v: Dict[int, float] = {}
        self._ep: Dict[int, Dict[str, Any]] = {}
        self._market = ""
        self._sync()

    # ---------------------------------------------------------------- the wrapper plumbing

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
        env = self.env
        while not hasattr(env, "traders") and hasattr(env, "env"):
            env = env.env
        return env

    # ---------------------------------------------------------------- the reward

    @property
    def level(self) -> float:
        return ramp_level(self.edge_ema, self._start, self._target)

    @property
    def weight(self) -> float:
        return self._full * self.level

    def _info(self, base, infos, agents):
        mid, gap = _gap_and_mid(base)
        level = self.level
        infos = dict(infos)
        for agent in agents:
            i = self.possible_agents.index(agent)
            pos = float(base.traders[i].acc.net_position)
            infos[agent] = {**dict(infos.get(agent) or {}), INFO: [mid, gap, pos, level]}
        return infos, gap

    def reset(self, *, seed=None, options=None):
        obs, infos = self.env.reset(seed=seed, options=options)
        self._sync()
        base = self._base()
        self._v = {}
        self._ep = {}
        for i in range(len(self.possible_agents)):
            v = fundamental_nav(base, i)
            self._v[i] = v if v is not None else float(base.traders[i].acc.nav)
            self._ep[i] = _new_episode()
        self._market = str(getattr(self.env, "regime_name", "") or "")
        infos, _ = self._info(base, infos, obs.keys())
        return obs, infos

    def step(self, actions):
        obs, rewards, terminateds, truncateds, infos = self.env.step(actions)
        base = self._base()
        w = self.weight
        rewards = dict(rewards)
        for agent in rewards:
            i = self.possible_agents.index(agent)
            acc = base.traders[i].acc
            # From the info dict: the env zeroes the account's step counters before it returns.
            info = infos.get(agent) or {}
            orders = int(info.get("order_step_placed", 0) or 0)
            v = fundamental_nav(base, i)
            nav0 = float(acc.init_nav) or float(base.init_cash)
            if v is None:
                gained = float(rewards[agent])
                v = float(acc.nav)
            else:
                gained = (v - self._v.get(i, nav0)) / nav0
            self._v[i] = v
            if self._replace:
                rewards[agent] = gained - w * orders
            ep = self._ep.setdefault(i, _new_episode())
            ep["orders"] += orders
            ep["trades"] += int(info.get("num_trades_step", 0) or 0)
        infos, gap = self._info(base, infos, obs.keys())
        for i in range(min(self._trained, len(self.possible_agents))):
            ep = self._ep.get(i)
            if ep is None:
                continue
            pos = int(base.traders[i].acc.net_position)
            ep["max_pos"] = max(ep["max_pos"], abs(pos))
            ep["pos"].append(pos)
            ep["gap"].append(gap)
        if terminateds.get("__all__") or truncateds.get("__all__"):
            self._end_episode(base)
        return obs, rewards, terminateds, truncateds, infos

    def _end_episode(self, base) -> None:
        rows = []
        level = self.level
        for i in range(min(self._trained, len(self.possible_agents))):
            acc = base.traders[i].acc
            nav0 = float(acc.init_nav) or float(base.init_cash)
            v = fundamental_nav(base, i)
            fund = (v - nav0) / nav0 if v is not None else None
            ep = self._ep.get(i) or {}
            rows.append(
                {
                    "t": time.time(),
                    "market": self._market,
                    "seat": i,
                    "fund_return": fund,
                    "mark_return": (float(acc.nav) - nav0) / nav0,
                    "orders": int(ep.get("orders", 0)),
                    "trades": int(ep.get("trades", 0)),
                    "final_position": int(acc.net_position),
                    "max_position": int(ep.get("max_pos", 0)),
                    "corr_pos_gap": _corr(ep.get("pos", []), ep.get("gap", [])),
                    "ramp": level,
                }
            )
        edges = [r["fund_return"] for r in rows if r["fund_return"] is not None]
        if edges:
            self.edge_ema += self._alpha * (float(np.mean(edges)) - self.edge_ema)
        if self._log_dir and rows:
            self._write(rows)

    def _write(self, rows) -> None:
        try:
            os.makedirs(self._log_dir, exist_ok=True)
            path = os.path.join(self._log_dir, f"episodes-{os.getpid()}.jsonl")
            with open(path, "a") as fh:
                for r in rows:
                    fh.write(json.dumps(r) + "\n")
        except OSError:
            pass  # instrumentation only; never stop a run that trains fine


def wrap(env, settings: Dict[str, Any]):
    return FundRewardEnv(env, settings)


def read_episodes(log_dir: str) -> List[Dict[str, Any]]:
    """Every row the wrappers wrote under `log_dir`, oldest first."""
    rows: List[Dict[str, Any]] = []
    if not log_dir or not os.path.isdir(log_dir):
        return rows
    for name in sorted(os.listdir(log_dir)):
        if not (name.startswith("episodes-") and name.endswith(".jsonl")):
            continue
        with open(os.path.join(log_dir, name)) as fh:
            for line in fh:
                line = line.strip()
                if not line:
                    continue
                try:
                    rows.append(json.loads(line))
                except json.JSONDecodeError:
                    continue  # a line cut by an interruption
    rows.sort(key=lambda r: r.get("t", 0.0))
    return rows


def _extension():
    from gym_continuousDoubleAuction.train.extensions import Extension

    return Extension(
        name=NAME,
        version=VERSION,
        defaults=DEFAULTS,
        validate=validate,
        env_wrapper=wrap,
    )


EXTENSION = _extension()
