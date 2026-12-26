"""The run driver: the counterpart of gym-CDA's `train/train.py` (and of the `Algorithm` + `SelfPlayCallback`
pair it drives).

`train(cfg)` builds the environment, the modules, the league and the optimizer from `config/`, optionally
restores a checkpoint, then runs `num_iters` iterations. Each iteration is one `trainer.iteration`
(collect `train_batch_size` env steps, update every trainable module), followed by what gym-CDA's
`on_train_result` does: the per-module episode returns and activity (`callbk/activity.py`), the
league's champion check and the new opponent pool (`League.assess`), the NAV conservation audit
(`callbk/nav_audit.py`), the progress record and the checkpoint. Iteration numbers are the run's own and
a restore brings them back, so `num_iters` is a target (`num_iters_is_delta` counts from the restore).

The jitted iteration takes the opponent pool as arguments, so a promotion or eviction changes values and
not shapes: the iteration compiles once per run.
"""

import functools
import logging
import os
import time
import uuid
from dataclasses import dataclass, field
from typing import Any, Dict, Optional

import jax

from .. import config_loader
from ..envs.account import money
from ..envs.continuousDoubleAuction_env import continuousDoubleAuctionEnv
from . import checkpoint as ck
from . import ppo, trainer
from .callbk import activity, capacity, league_eval, nav_audit
from .callbk import league as jl
from .model import model_handler as mh
from .policy.policy_handler import trainable_policy_ids
from .progress import append_progress, format_iteration

logger = logging.getLogger(__name__)

PROGRESS_FILE = "progress.jsonl"
CHECKPOINT_SUBDIR = "checkpoints"
#: The env-config keys of the `environment` group that are not the exchange's (they configure the modules).
_NOT_ENV = ("num_trained_agents", "num_agents")
#: Settings of the action and observation layout: read from `config/env_defaults.json` by the exchange, not
#: overridable per run (register entry 53). A run whose `train_config.json` differs from it is refused.
_LAYOUT_KEYS = (
    "action_mask", "book_mode", "is_render", "limit_size_multiple", "min_size", "mkt_max_size",
    "n_hist", "position_scale", "tape_display_length",
)  # fmt: skip


def _merge(base: Dict[str, Any], over: Dict[str, Any]) -> Dict[str, Any]:
    """`base` with `over` merged in, a nested group key by key (so a preset can set one trader's cash)."""
    out = dict(base)
    for k, v in over.items():
        out[k] = _merge(out[k], v) if isinstance(v, dict) and isinstance(out.get(k), dict) else v
    return out


def market_preset(name: str) -> Dict[str, Any]:
    """The keys of the named market in `config/tunable_constants.json` `jax_market_presets` (issue #515).
    A preset that names a layout key is refused: every preset keeps the observation and action layout."""
    presets = {
        k: v for k, v in config_loader.constants("jax_market_presets").items() if k != "default"
    }
    if name not in presets:
        raise ValueError(f"unknown market preset {name!r}; the presets are {sorted(presets)}")
    layout = sorted(set(presets[name]) & set(_LAYOUT_KEYS + _NOT_ENV))
    if layout:
        raise ValueError(f"market preset {name!r} sets {layout}, which no preset may change")
    return presets[name]


def generate_run_id() -> str:
    return time.strftime("%Y%m%d-%H%M%S-") + uuid.uuid4().hex[:6]


#: The default of a `RunConfig` field that `__post_init__` fills from `config/`: typed `Any`, so the
#: field keeps the type it has once filled.
FROM_CONFIG: Any = None


@dataclass
class RunConfig:
    """What a run needs. Every field's default is read from `config/train_config.json` (rule 1: no literal
    defaults here); `RunConfig(**override)` overrides some."""

    num_agents: int = FROM_CONFIG
    num_trained_agents: int = FROM_CONFIG
    max_step: int = FROM_CONFIG
    num_episodes_per_iter: int = FROM_CONFIG
    num_iters: int = FROM_CONFIG
    num_iters_is_delta: bool = FROM_CONFIG
    chkpt_freq: int = FROM_CONFIG
    chkpt_keep: int = FROM_CONFIG
    log_base_dir: str = FROM_CONFIG
    run_id: str = FROM_CONFIG  # a fresh id when the config names none
    is_restore: bool = FROM_CONFIG
    restore_path: Optional[str] = FROM_CONFIG
    seed: Optional[int] = FROM_CONFIG
    strict_nav_check: bool = FROM_CONFIG
    num_envs: int = FROM_CONFIG
    market_preset: str = FROM_CONFIG
    env_overrides: Dict[str, Any] = field(default_factory=dict)
    ppo_overrides: Dict[str, Any] = field(default_factory=dict)
    league_overrides: Dict[str, Any] = field(default_factory=dict)

    def __post_init__(self):
        cfg = config_loader.load("train_config.json")
        sources = {
            "num_agents": cfg["environment"],
            "num_trained_agents": cfg["environment"],
            "max_step": cfg["environment"],
            "num_episodes_per_iter": cfg["ppo"],
            "num_iters": cfg["run"],
            "num_iters_is_delta": cfg["run"],
            "chkpt_freq": cfg["run"],
            "chkpt_keep": cfg["run"],
            "log_base_dir": cfg["run"],
            "run_id": cfg["run"],
            "is_restore": cfg["run"],
            "restore_path": cfg["run"],
            "seed": cfg["run"],
            "strict_nav_check": cfg["league_self_play"],
        }
        for name, source in sources.items():
            if getattr(self, name) is None:
                setattr(self, name, source[name])
        if self.num_envs is None:
            self.num_envs = trainer.num_envs()
        if self.market_preset is None:
            self.market_preset = config_loader.constant("jax_market_presets", "default")
        if self.run_id is None:
            self.run_id = generate_run_id()

    @property
    def train_batch_size(self) -> int:
        """Environment steps per iteration: `num_episodes_per_iter` episodes of the expected length,
        as gym-CDA's `TrainConfig.train_batch_size` (`max_step`, or under a random horizon the mean of
        `[max_step_min, max_step_max]`, read from the run's own env config; issue #522)."""
        return self.expected_episode_length * int(self.num_episodes_per_iter)

    @property
    def expected_episode_length(self) -> int:
        env = self.env_config()
        if env["episode_length_mode"] == "random":
            return (int(env["max_step_min"]) + int(env["max_step_max"])) // 2
        return int(self.max_step)

    @property
    def run_dir(self) -> str:
        return os.path.join(self.log_base_dir, self.run_id)

    @property
    def checkpoint_dir(self) -> str:
        return os.path.join(self.run_dir, CHECKPOINT_SUBDIR)

    @property
    def progress_path(self) -> str:
        return os.path.join(self.run_dir, PROGRESS_FILE)

    def env_config(self) -> dict:
        env = {
            k: v
            for k, v in config_loader.group("train_config.json", "environment").items()
            if not k.startswith("_") and k not in _NOT_ENV
        }
        for key in _LAYOUT_KEYS:
            if key in env:
                if env.pop(key) != config_loader.env_default(key):
                    raise NotImplementedError(
                        f"environment.{key} in train_config.json differs from env_defaults.json; the JAX "
                        "exchange reads it from env_defaults.json (set both to the same value)"
                    )
        env = _merge(env, market_preset(self.market_preset))
        env["num_of_agents"] = self.num_agents
        env["max_step"] = self.max_step
        env.update(self.env_overrides)  # a run's own override replaces a whole group, as before
        return env


def build(cfg: RunConfig):
    """The pieces of a run: (env, model config, ppo config, optimizer, league, store, state, reseat fn)."""
    env = continuousDoubleAuctionEnv(cfg.env_config())
    ppo_group = config_loader.group("train_config.json", "ppo")
    mcfg = mh.model_config(
        env.obs_dim,
        fcnet_hiddens=list(ppo_group["fcnet_hiddens"]),
        fcnet_activation=ppo_group["fcnet_activation"],
        vf_share_layers=ppo_group["vf_share_layers"],
        sizes=env.action_heads,
        kind=env.action_kind,
    )
    pcfg = ppo.from_config(cfg.train_batch_size, **cfg.ppo_overrides)
    tx = ppo.optimizer(pcfg)
    league = jl.League.from_config(
        cfg.num_trained_agents, cfg.num_agents - cfg.num_trained_agents, **cfg.league_overrides
    )
    key = jax.random.PRNGKey(0 if cfg.seed is None else int(cfg.seed))
    store = jl.ChampionStore(mh.init(mcfg, key), league.max_champions)
    state = trainer.init(
        env, mcfg, pcfg, tx, key, cfg.num_trained_agents, frozen=store.stack(), n_envs=cfg.num_envs
    )
    if trainer.stagger_start():  # a restore builds its states here too, so it is staggered alike
        state = trainer.stagger(state)
    return (
        env,
        mcfg,
        pcfg,
        tx,
        league,
        store,
        state,
        jl.make_reseat(cfg.num_trained_agents, cfg.num_agents),
    )


def checkpoint_state(state, store) -> dict:
    """What a checkpoint holds: the trainable modules, the champions' parameters, the steps sampled, the key."""
    return {
        "modules": state.modules,
        "champions": list(store.params),
        "env_steps": state.env_steps,
        "key": state.key,
    }


def config_fingerprint(cfg: RunConfig, env, mcfg) -> dict:
    ppo_group = config_loader.group("train_config.json", "ppo")
    size = {"size_distribution": getattr(mcfg.heads, "size_dist", "gaussian")}
    return size | ck.config_fingerprint(
        cfg.num_agents,
        cfg.num_trained_agents,
        env.cfg.state.n_hist,
        env.config.get("book_mode", config_loader.env_default("book_mode")),
        env.config.get("trade_history", config_loader.env_default("trade_history")),
        type(
            "M",
            (),
            {k: ppo_group[k] for k in ("fcnet_hiddens", "fcnet_activation", "vf_share_layers")},
        )(),
    )


def restore(cfg: RunConfig, env, mcfg, league, store, state):
    """Restore the newest readable checkpoint (or the pinned `restore_path`), falling back to an older one when
    the newest cannot be read. Returns (state, iteration); (state, 0) when nothing is restored."""
    candidates = ck.restore_candidates(cfg.checkpoint_dir, cfg.restore_path, cfg.is_restore)
    if not cfg.is_restore:
        ck.warn_about_foreign_checkpoints(cfg.checkpoint_dir, False)
        return state, 0
    if not candidates:
        raise FileNotFoundError(
            f"is_restore is true but there is no checkpoint under {cfg.checkpoint_dir}"
        )
    template = checkpoint_state(state, store)
    errors = []
    for iteration, path in reversed(candidates):
        try:
            loaded, repairs = ck.restore_checkpoint(
                path,
                template,
                league,
                store,
                current_config=config_fingerprint(cfg, env, mcfg),
                book_mode=env.config.get("book_mode"),
                trade_history=env.config.get("trade_history", 0),
                research=env.cfg.research,
            )
        except ValueError:
            raise  # a layout or configuration mismatch: an older one will not fit either
        except Exception as exc:  # unreadable: fall back to the one before it
            errors.append(f"{path}: {exc}")
            if cfg.restore_path:
                raise
            logger.warning("could not restore %s (%s); trying an older checkpoint", path, exc)
            continue
        for line in repairs:
            logger.warning("league repair on restore: %s", line)
        sidecar = ck.read_league_state(path) or {}
        iteration = int(sidecar.get("training_iteration", max(iteration, 0)))
        state = state._replace(
            modules=loaded["modules"],
            env_steps=loaded["env_steps"],
            key=loaded["key"],
            frozen=store.stack(),
        )
        logger.info("restored %s (iteration %s)", path, iteration)
        return state, iteration
    raise RuntimeError("no checkpoint could be restored:\n  " + "\n  ".join(errors))


def train(cfg: RunConfig):
    """Run the full training loop. Returns (state, league, store, result), `result` being the last
    iteration's record (empty when nothing ran: a restore already at or past the target)."""
    env, mcfg, pcfg, tx, league, store, state, draw = build(cfg)
    state, start = restore(cfg, env, mcfg, league, store, state)
    target = start + cfg.num_iters if cfg.num_iters_is_delta else cfg.num_iters
    if start:
        logger.info("resuming at iteration %s, training through %s", start, target)
    if start >= target:
        logger.warning(
            "checkpoint is already at iteration %s, at or past the target of %s - nothing to do. "
            "Raise num_iters, or set num_iters_is_delta to run %s more from here.",
            start, target, cfg.num_iters,
        )  # fmt: skip
        return state, league, store, {}
    n_steps = trainer.rollout_length(cfg.train_batch_size, cfg.num_envs)
    n_slots = league.max_champions
    # the head-to-head gate and the payoff matrix and Elo (issue #509): their own episodes, seeded
    # apart from training's
    lc = config_loader.constants("jax_league")
    evaluator = league_eval.Evaluator(env, mcfg)
    eval_key = jax.random.PRNGKey(1_000_003 + (0 if cfg.seed is None else int(cfg.seed)))

    def champions_now():
        held = [(s, c) for s, c in enumerate(store.slots) if c is not None]
        return [cfg.num_trained_agents + s for s, _ in held], [c for _, c in held]

    @jax.jit
    def step_fn(s, tally, index, prob):
        s, metrics, traj = trainer.iteration(
            env, mcfg, pcfg, tx, s, n_steps, functools.partial(draw, index=index, prob=prob),
            return_traj=True,
        )  # fmt: skip
        tally, ended = activity.finish(tally, traj)
        return (
            s, metrics, tally, ended, nav_audit.violations(traj), nav_audit.worst(traj),
            capacity.counts(traj),
        )  # fmt: skip

    n_seats = cfg.num_agents
    # an environment whose clock was staggered is not in its episode from the start: its first
    # episode is left out of the statistics
    tally = activity.new_tally(cfg.num_envs, n_seats, whole=state.states.t_step == 0)
    trainable = trainable_policy_ids(cfg.num_trained_agents)
    os.makedirs(cfg.run_dir, exist_ok=True)
    fingerprint = config_fingerprint(cfg, env, mcfg)
    stamp = dict(
        book_mode=env.config.get("book_mode"),
        trade_history=env.config.get("trade_history", 0),
        research=env.cfg.research,
    )
    iteration, saved_at, result = start, None, {}

    def save(it):
        return ck.save_checkpoint(
            cfg.checkpoint_dir, cfg.chkpt_keep, it, checkpoint_state(state, store), league, store,
            config=fingerprint, **stamp,
        )  # fmt: skip

    for _ in range(target - start):
        iteration += 1
        index, prob = league.reseat_arrays(store, n_slots)
        state, metrics, tally, ended, violations, residual, dropped = step_fn(
            state, tally, index, prob
        )
        violations, residual = float(violations), float(residual)
        slots = list(store.slots)
        stats = activity.module_stats(
            ended, activity.module_ids(cfg.num_trained_agents, n_seats, slots)
        )
        returns, env_results = activity.league_inputs(stats, league.available_modules)
        k_gate, k_payoff = jax.random.split(jax.random.fold_in(eval_key, iteration))
        stack = trainer.stack_params(state.modules, state.frozen)
        codes = champions_now()[0]

        def gate(candidate, stack=stack, codes=codes, key=k_gate):
            return league_eval.gate(
                evaluator, stack, int(candidate.split("_")[-1]), codes, key,
                int(lc["gate_episodes"]), float(lc["gate_margin"]),
            )  # fmt: skip

        assessment = league.assess(
            store,
            lambda m, modules=state.modules: modules[int(m.split("_")[-1])].params,
            returns,
            env_results,
            iteration,
            gate=gate,
        )
        if assessment is not None and assessment.promoted:
            state = state._replace(frozen=store.stack())
        result = _record(
            iteration, state, metrics, stats, assessment, league, violations, trainable
        )
        dropped = [int(v) for v in dropped]
        result.update(zip(capacity.METRICS, dropped))  # issue #521
        codes, ids = champions_now()
        every = int(lc["payoff_every"])
        if every and iteration % every == 0 and len(ids) >= 2:
            matrix = league_eval.payoff(
                evaluator, trainer.stack_params(state.modules, state.frozen), codes, ids, k_payoff,
                int(lc["payoff_episodes"]),
            )  # fmt: skip
            result["league_payoff"] = matrix
            result["league_elo"] = league_eval.elo(
                matrix, ids, float(lc["elo_k"]), float(lc["elo_start"])
            )
        logger.info(
            format_iteration(
                iteration,
                target,
                result["env_steps"],
                {m: s["return"] for m, s in stats.items()},
                result["vf_explained_var"],
            )
        )
        append_progress(result, cfg.progress_path)
        warning = nav_audit.check(iteration, violations, cfg.strict_nav_check, residual, money.UNIT)
        if warning:
            logger.warning(warning)
        warning = capacity.check(iteration, dropped, cfg.strict_nav_check)
        if warning:
            logger.warning(warning)
        if cfg.chkpt_freq and iteration % cfg.chkpt_freq == 0:
            saved_at = iteration
            logger.info("checkpoint at iter %s: %s", iteration, save(iteration))
    if saved_at != iteration:
        logger.info("final checkpoint: %s", save(iteration))
    return state, league, store, result


def _record(iteration, state, metrics, stats, assessment, league, violations, trainable) -> dict:
    """One iteration's record for `progress.jsonl`: gym-CDA's result dict, as far as this package has it."""
    return {
        "training_iteration": iteration,
        "env_steps": int(state.env_steps),
        "modules": {
            module_id: {k: v for k, v in m.items()} for module_id, m in zip(trainable, metrics)
        },
        "module_stats": stats,
        "vf_explained_var": {
            module_id: float(m["vf_explained_var"])
            for module_id, m in zip(trainable, metrics)
            if "vf_explained_var" in m
        },
        "league": None if assessment is None else assessment.state,
        "league_mean": None if assessment is None else assessment.mean,
        "league_std": None if assessment is None else assessment.std,
        "champions": league.champion_count,
        nav_audit.NAV_VIOLATIONS_METRIC: violations,
    }
