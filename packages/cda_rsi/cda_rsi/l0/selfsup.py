"""The `rsi_selfsup` gym-CDA extension: a self-supervised head that predicts the book's future.

Arm D6 (2026-12-07). Huan's rule for L0: RL only, no separate predictor, every signal from the
order book and the tape. D0, plain PPO in the dial market, scored -0.011%: the reward is noisy
(per-episode noise about three times the edge) and the policy drifts to not trading. This
extension gives the shared trunk a denser signal that is still only the market's own data: a
linear head on the actor's embedding predicts, from the observation,

- the mid's move over the next `mid_horizons` steps (4 and 16 by default), in ticks, and
- the signed trade flow over the next `flow_horizons` steps (4), in contracts: every print on
  the public tape, + when its aggressor bought, - when it sold.

The targets are read from the episode afterwards (a future value of public data), never from
the hidden fundamental: in the dial market the informed traders are 4 steps late, so the
coming mid move and flow are what the fundamental will do to the book, learned without seeing
it. Unlike `rsi_mispricing`, which reads the simulator's fundamental, this works unchanged on a
real recorded book. The head is never acted on and is not built on env-runner
(inference-only) modules, so the scored policy and its observation are unchanged.

Pieces:

- `SelfSupEnv` (env wrapper): writes the mid (`MID`, in ticks) and the signed flow printed
  since the last observation (`FLOW`, in contracts) into each agent's `info` after every
  `reset` and `step`. It changes no space. Its name sorts after `rsi_curriculum`, so it wraps
  the curriculum wrapper and sees whichever market that wrapper picked.
- `targets` (pure): each row's future mid moves and flow sums, and whether the episode
  fragment reaches that far (the last `h` rows of a fragment have no target at horizon `h`).
- `SelfSupModule` (module mixin): `rsi_selfsup_head`, a linear map from the actor's embedding
  (the input of `pi`) to one number per target, written to `fwd_out[PRED]` on the train pass.
- `SelfSupTargets` (Learner connector piece): the targets of each row, from the episode's
  infos, added to the batch beside the observations.
- `SelfSupLearner` (Learner mixin): adds the piece to the Learner's connector, and
  `cost * mean_k(mse_k / var_k)` to the policy loss, over valid, unmasked rows. Dividing by
  each target's batch variance makes the term 1 - R² per target, so ticks and contracts weigh
  alike and `cost` does not depend on the market's scale.

Settings: `cost` (the loss weight), `mid_horizons` and `flow_horizons` (lists of whole steps;
one may be empty, not both), `clip_ticks` and `clip_flow` (targets clipped, so one jump does not
dominate a batch). PPO only, and a stateless encoder (the head reads one row's embedding).
Logs `rsi_selfsup_loss`, `rsi_selfsup_rows` (the share of trained rows with every target) and
`rsi_selfsup_r2_<target>` per module.
"""

from __future__ import annotations

from typing import Any, Dict, List, Sequence, Tuple

import numpy as np

NAME = "rsi_selfsup"
VERSION = "0.1.0"

DEFAULTS: Dict[str, Any] = {
    # Weight of the auxiliary loss beside PPO's (the loss is a mean of 1 - R² terms).
    "cost": 0.1,
    # Steps ahead for the mid's move, and for the summed signed flow.
    "mid_horizons": [4, 16],
    "flow_horizons": [4],
    # Targets are clipped to +-clip before the squared error.
    "clip_ticks": 20.0,
    "clip_flow": 500.0,
}

#: Info keys the wrapper writes, and batch / fwd_out columns.
MID = "rsi_selfsup_mid_ticks"
FLOW = "rsi_selfsup_flow"
TARGET = "rsi_selfsup_target"
VALID = "rsi_selfsup_valid"
PRED = "rsi_selfsup_pred"
LOSS_KEY = "rsi_selfsup_loss"
ROWS_KEY = "rsi_selfsup_rows"


def target_names(settings: Dict[str, Any]) -> List[str]:
    """The head's outputs, in order: `mid<h>` per mid horizon, then `flow<h>`."""
    return [f"mid{int(h)}" for h in settings["mid_horizons"]] + [
        f"flow{int(h)}" for h in settings["flow_horizons"]
    ]


def _horizons(value, key: str) -> List[int]:
    if not isinstance(value, (list, tuple)):
        raise ValueError(f"{NAME}: {key} must be a list of whole steps")
    out = []
    for h in value:
        if isinstance(h, bool) or int(h) != h or int(h) < 1:
            raise ValueError(f"{NAME}: {key} must hold whole steps >= 1, got {h!r}")
        out.append(int(h))
    if len(set(out)) != len(out):
        raise ValueError(f"{NAME}: {key} repeats a horizon")
    return out


def validate(settings: Dict[str, Any], train_config) -> None:
    if float(settings["cost"]) < 0:
        raise ValueError(f"{NAME}: cost must be >= 0")
    mids = _horizons(settings["mid_horizons"], "mid_horizons")
    flows = _horizons(settings["flow_horizons"], "flow_horizons")
    if not mids and not flows:
        raise ValueError(f"{NAME}: mid_horizons and flow_horizons cannot both be empty")
    for key in ("clip_ticks", "clip_flow"):
        if float(settings[key]) <= 0:
            raise ValueError(f"{NAME}: {key} must be > 0")
    enc = getattr(train_config, "encoder_type", "mlp")
    if enc == "lstm":
        raise ValueError(f"{NAME}: needs a stateless encoder (the head reads one row)")


def targets(
    mids: Sequence[float],
    flows: Sequence[float],
    mid_horizons: Sequence[int],
    flow_horizons: Sequence[int],
    clip_ticks: float = float("inf"),
    clip_flow: float = float("inf"),
) -> Tuple[np.ndarray, np.ndarray]:
    """Each row's targets, `(n, k)`, and `(n,)` 1.0 where every target exists.

    `mids[t]` is the mid (ticks) at observation t; `flows[t]` the signed flow printed between
    observations t-1 and t. Row t's mid target at horizon h is `mids[t+h] - mids[t]`; its flow
    target `sum(flows[t+1 : t+h+1])`. A row whose horizon runs past the fragment has no target
    (0 and invalid); NaN in an input (a row without the info) invalidates every target that
    reads it.
    """
    m = np.asarray(mids, dtype=np.float64)
    f = np.asarray(flows, dtype=np.float64)
    n = len(m)
    cols, ok = [], np.ones(n, dtype=bool)
    for h in mid_horizons:
        col = np.full(n, np.nan)
        if h < n:
            col[: n - h] = m[h:] - m[: n - h]
        cols.append(np.clip(col, -clip_ticks, clip_ticks))
    if flow_horizons:
        csum = np.concatenate([[0.0], np.cumsum(np.nan_to_num(f, nan=0.0))])
        bad = np.concatenate([[0], np.cumsum(np.isnan(f).astype(np.int64))])
        for h in flow_horizons:
            col = np.full(n, np.nan)
            if h < n:
                t = np.arange(n - h)
                s = csum[t + h + 1] - csum[t + 1]
                s[(bad[t + h + 1] - bad[t + 1]) > 0] = np.nan
                col[: n - h] = s
            cols.append(np.clip(col, -clip_flow, clip_flow))
    out = np.stack(cols, axis=1) if cols else np.zeros((n, 0))
    ok &= ~np.isnan(out).any(axis=1)
    out = np.where(np.isnan(out), 0.0, out)
    return out.astype(np.float32), ok.astype(np.float32)


def _base_class():
    from ray.rllib.env.multi_agent_env import MultiAgentEnv

    return MultiAgentEnv


class SelfSupEnv(_base_class()):  # type: ignore[misc]
    """Adds the mid and the flow since the last observation to every agent's info."""

    def __init__(self, env, settings: Dict[str, Any]):
        super().__init__()
        self.env = env
        self._cursor = 0
        self._book = None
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

    def _flow(self) -> float:
        """Signed contracts printed since the last call (+ where the aggressor bought), read
        from the public tape as gym-CDA's own order-flow feature reads it."""
        book = self.env.LOB
        tape = book.tape
        if book is not self._book or len(tape) < self._cursor:
            # A new book (a reset, or the curriculum's other market): count from its start.
            self._book, self._cursor = book, 0
        total = 0.0
        for i in range(self._cursor, len(tape)):
            entry = tape[i]
            side = (entry.get("init_party") or {}).get("side")
            total += (1.0 if side == "bid" else -1.0) * float(entry.get("quantity", 0) or 0)
        self._cursor = len(tape)
        return total

    def _tag(self, obs, infos, flow: float):
        from cda_rsi.evaluator.baselines import mid_of

        lab = {MID: float(mid_of(self.env)) / float(self.env.min_tick), FLOW: float(flow)}
        infos = dict(infos)
        for agent in obs:
            infos[agent] = {**dict(infos.get(agent) or {}), **lab}
        return infos

    def reset(self, *, seed=None, options=None):
        obs, infos = self.env.reset(seed=seed, options=options)
        self._sync()
        self._book = self.env.LOB
        self._cursor = len(self._book.tape)  # prints before the first observation are not flow
        return obs, self._tag(obs, infos, 0.0)

    def step(self, actions):
        obs, rewards, terminateds, truncateds, infos = self.env.step(actions)
        self.agents = list(getattr(self.env, "agents", self.possible_agents))
        return obs, rewards, terminateds, truncateds, self._tag(obs, infos, self._flow())

    def close(self):
        if hasattr(self.env, "close"):
            self.env.close()


def wrap(env, settings: Dict[str, Any]):
    return SelfSupEnv(env, settings)


class SelfSupModule:
    """Module mixin: the head, on the train pass only."""

    #: The head reads the actor embedding, so Continual Backprop resets its input weights with
    #: that trunk's units (gym-CDA `layout.trunk_outputs`).
    extra_trunk_heads = {
        "encoder": ("rsi_selfsup_head",),
        "actor_encoder": ("rsi_selfsup_head",),
    }

    _ss_on = False

    def setup(self):
        super().setup()
        if self.inference_only:
            return
        from torch import nn

        s = (getattr(self, "extension_settings", None) or {}).get(NAME) or dict(DEFAULTS)
        k = len(target_names(s))
        embed = next(m for m in self.pi.modules() if isinstance(m, nn.Linear)).in_features
        self.rsi_selfsup_head = nn.Linear(embed, k)
        self._ss_emb = None
        self.pi.register_forward_pre_hook(self._ss_capture)
        self._ss_on = True

    def _ss_capture(self, _module, args):
        self._ss_emb = args[0]

    def get_non_inference_attributes(self):
        attrs = list(super().get_non_inference_attributes())
        return attrs + (["rsi_selfsup_head"] if self._ss_on else [])

    def _forward_train(self, batch, **kwargs):
        out = super()._forward_train(batch, **kwargs)
        if self._ss_on and self._ss_emb is not None:
            out[PRED] = self.rsi_selfsup_head(self._ss_emb)
            self._ss_emb = None
        return out


def _connector_base():
    from ray.rllib.connectors.connector_v2 import ConnectorV2

    return ConnectorV2


class SelfSupTargets(_connector_base()):  # type: ignore[misc]
    """Adds each row's targets and validity, computed from the episode fragment's infos."""

    def __init__(self, settings: Dict[str, Any], **kwargs):
        super().__init__(**kwargs)
        self._s = dict(settings)

    def __call__(self, *, rl_module, batch, episodes, **kwargs):
        s = self._s
        for sa_episode in self.single_agent_episode_iterator(
            episodes, agents_that_stepped_only=False
        ):
            n = len(sa_episode)
            infos = sa_episode.get_infos(slice(0, n))
            mids = [float((i or {}).get(MID, np.nan)) for i in infos]
            flows = [float((i or {}).get(FLOW, np.nan)) for i in infos]
            tgt, ok = targets(
                mids,
                flows,
                s["mid_horizons"],
                s["flow_horizons"],
                float(s["clip_ticks"]),
                float(s["clip_flow"]),
            )
            self.add_n_batch_items(batch, TARGET, tgt, n, sa_episode)
            self.add_n_batch_items(batch, VALID, ok, n, sa_episode)
        return batch


class SelfSupLearner:
    """Learner mixin: targets in the batch, the auxiliary loss beside PPO's."""

    _ss_cost = None

    def build(self) -> None:
        super().build()
        from gym_continuousDoubleAuction.train.extensions import settings_for
        from ray.rllib.connectors.common import AddObservationsFromEpisodesToBatch

        s = settings_for(self.config.learner_config_dict, NAME)
        if not s:
            return
        self._ss_cost = float(s["cost"])
        self._ss_names = target_names(s)
        # Right after the observations, so the targets are batched the way they are.
        self._learner_connector.insert_after(AddObservationsFromEpisodesToBatch, SelfSupTargets(s))

    def _policy_value_loss(self, *, module_id, config, batch, fwd_out):
        loss = super()._policy_value_loss(
            module_id=module_id, config=config, batch=batch, fwd_out=fwd_out
        )
        if self._ss_cost is None or PRED not in fwd_out or TARGET not in batch:
            return loss
        term, stats = selfsup_loss(
            fwd_out[PRED], batch[TARGET], batch[VALID], _loss_mask(batch), self._ss_names
        )
        for key, value in stats.items():
            self.metrics.log_value((module_id, key), value, window=1)
        return loss + self._ss_cost * term


def _loss_mask(batch):
    from ray.rllib.core.columns import Columns

    return batch[Columns.LOSS_MASK] if Columns.LOSS_MASK in batch else None


def selfsup_loss(pred, target, valid, loss_mask, names: Sequence[str]):
    """`mean_k(mse_k / var_k)` over valid, unmasked rows (each term 1 - R²), and the stats.

    The variance is the batch's own, held constant, so the head cannot lower the loss by moving
    it, and a target with no spread (a quiet batch) is floored rather than divided by zero.
    """
    import torch

    weight = valid.float()
    if loss_mask is not None:
        weight = weight * loss_mask.float()
    target = target.float()
    denom = weight.sum().clamp_min(1.0)
    w = weight.unsqueeze(-1)
    mse = (((pred - target) ** 2) * w).sum(0) / denom
    with torch.no_grad():
        mean = (target * w).sum(0) / denom
        var = (((target - mean) ** 2) * w).sum(0) / denom
        var = var.clamp_min(1e-6)
    nmse = mse / var
    term = nmse.mean()
    stats = {LOSS_KEY: term.detach()}
    with torch.no_grad():
        total = (
            loss_mask.float().sum().clamp_min(1.0)
            if loss_mask is not None
            else torch.tensor(float(len(weight)))
        )
        stats[ROWS_KEY] = weight.sum() / total
        for k, name in enumerate(names):
            stats[f"rsi_selfsup_r2_{name}"] = 1.0 - nmse[k].detach()
    return term, stats


def _extension():
    from gym_continuousDoubleAuction.train.extensions import Extension

    return Extension(
        name=NAME,
        version=VERSION,
        defaults=dict(DEFAULTS),
        validate=validate,
        learner_mixin=SelfSupLearner,
        module_mixin=SelfSupModule,
        env_wrapper=wrap,
        # The head has one output per target.
        structural_keys=("mid_horizons", "flow_horizons"),
    )


EXTENSION = _extension()
