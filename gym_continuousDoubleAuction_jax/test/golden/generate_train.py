"""Generate the training fixtures from gym-CDA, the reference (issue #548).

    python gym_continuousDoubleAuction_jax/test/golden/generate_train.py

The training-side test files (checkpoints, the episode recorder, the league, the policy, PPO,
the probe, the run driver, the charts) compared the JAX code with gym-CDA's RLlib side. Here each
of their seeded scenarios runs through gym-CDA and its answers are stored; each builder names the
test file it serves. Regenerate only on purpose, with the reason in the commit message.
"""

import os
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent))  # run by path, as the drift test does

from generate_common import HERE, module, quiet, write  # noqa: E402  (puts the reference on sys.path)

from frozen import digest, freeze_tree, pack, render_cases  # noqa: E402


# --- test_checkpoint.py ------------------------------------------------------------------------------


def _checkpoint_listing(t):
    from gym_continuousDoubleAuction.train import checkpoint as gym_ck

    quiet()
    out = []
    with tempfile.TemporaryDirectory() as tmp:
        for trial, case in enumerate(t.listing_trials()):
            a = os.path.join(tmp, f"a{trial}")
            t.build_tree(a, *case)
            want = {
                "listing": [list(x) for x in t._rel(gym_ck.list_checkpoints(a), a)],
                "pruned": [],
            }
            for keep in t.KEEPS:
                ra = os.path.join(tmp, f"ra{trial}{keep}")
                t.build_tree(ra, *case, with_staged=False)
                gym_ck._prune_checkpoints(ra, keep)
                want["pruned"].append(sorted(os.listdir(ra)))
            want["warned"] = [
                [os.path.relpath(p, a) for p in gym_ck.warn_about_foreign_checkpoints(
                    SimpleNamespace(is_restore=is_restore, checkpoint_dir=a))]
                for is_restore in (True, False)
            ]  # fmt: skip
            want["candidates"] = []
            for choice in t.restore_choices(case[0]):
                for is_restore in (True, False):
                    cfg = SimpleNamespace(
                        restore_path=None if choice is None else os.path.join(a, choice),
                        is_restore=is_restore,
                        checkpoint_dir=a,
                    )
                    try:
                        got = [list(x) for x in t._rel(gym_ck.restore_candidates(cfg), a)]
                    except ValueError as e:
                        got = t.raised(e, a)
                    want["candidates"].append(got)
            out.append(want)
    return out


def _layout_check(t):
    from gym_continuousDoubleAuction.envs import layout_version as gym_layout

    outcomes = [
        t.check_outcome(gym_layout.check_layout_stamp, sidecar, book_mode, trade_history)
        for sidecar in t.stamp_sidecars()
        for book_mode, trade_history in t.STAMP_MODES
    ]
    return {"stamp": gym_layout.layout_stamp(), "outcomes": outcomes}


def train_cases():
    from gym_continuousDoubleAuction import config_loader as ref
    from gym_continuousDoubleAuction.envs.exchg import state_helper as gym_sh

    t = module("test_checkpoint.py")
    v = module("test_visualize.py")
    layout = {"dims": [gym_sh.SNAPSHOT_DIM, gym_sh.PRIVATE_DIM]}
    for row in v.ORDERBOOK_ROWS:
        got = gym_sh.obs_row_slice(row, mode="grid")
        layout[row] = [got.start, got.stop, got.step]
    return {
        "checkpoint_listing": _checkpoint_listing(t),
        "layout_check": _layout_check(t),
        "orderbook_layout": layout,
        # test_runtime_independence.py: the reference loader's public functions
        "loader_api": sorted(
            n for n in vars(ref) if not n.startswith("_") and callable(getattr(ref, n))
        ),
    }


# --- test_episode_record.py ------------------------------------------------------------------------


def record_cases():
    import numpy as np

    from gym_continuousDoubleAuction.train import episode_record as gym_er

    quiet()
    t = module("test_episode_record.py")
    out = {
        "columns": {
            "info_columns": [list(c) for c in gym_er.INFO_COLUMNS],
            "reward_terms": list(gym_er.REWARD_TERMS),
            "schema": t.schema_bytes(gym_er._schema()),
            "handled_keys": sorted(gym_er._HANDLED_KEYS),
            "rows": [],
        }
    }
    for info, obs, act, reward in t.row_inputs():
        g = gym_er.EpisodeRecorder.__new__(gym_er.EpisodeRecorder)
        g.run_id = "r"
        row = g._row(
            episode=t.FakeEpisode("e", {}, {}, {}, {}, {"agent_0": "policy_3"}),
            episode_id="e",
            step_index=4,
            agent_id="agent_0",
            info=info,
            obs=obs,
            action=act,
            reward=reward,
            iteration=2,
            now=1.0,
        )
        out["columns"]["rows"].append(digest(row))
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        for k, kw in enumerate(t.FILE_SETTINGS):
            table = t.play(
                gym_er.EpisodeRecorder,
                root / f"files{k}",
                t.FILE_EPISODES,
                tail="close",
                gym=True,
                **kw,
            )
            out[f"files/{k}"] = {
                "schema": t.schema_bytes(table.schema),
                "rows": t.rows_digest(table),
            }
        sampling = {}
        for n in t.SAMPLE_EVERY:
            g = gym_er.EpisodeRecorder(str(root / f"g{n}"), sample_every=n)
            sampling[str(n)] = pack(np.array([g.wants(f"episode-{i}") for i in range(400)], bool))
            g.close()
        out["sampling"] = sampling
        table = t.play(
            gym_er.EpisodeRecorder, root / "evict", t.EVICT_EPISODES, gym=True, max_live_episodes=2
        )
        out["evicted"] = t.rows_digest(table)
        directory = str(root / "cap")
        rec = gym_er.EpisodeRecorder(directory, rows_per_file=1, max_bytes=9000)
        rng = np.random.default_rng(7)
        for episode_id, n_steps, _ in t.CAP_EPISODES:
            for s, infos, obs, acts, rew in t._steps(rng, n_steps):
                rec.record_step(t.FakeEpisode(episode_id, infos, obs, acts, rew, {}), s)
            rec.finish_episode(episode_id)
            rec.flush_finished(wait=5.0)
        rec.close()
        out["capped_files"] = len(os.listdir(directory))
    return out


# --- test_league.py -------------------------------------------------------------------------------


class FakeAlgorithm:
    """Just enough of an RLlib `Algorithm` for `League.create_snapshot` and `remove_oldest`."""

    def __init__(self):
        from ray.rllib.core import COMPONENT_LEARNER, COMPONENT_RL_MODULE

        self._keys = (COMPONENT_LEARNER, COMPONENT_RL_MODULE)
        self.modules = set()
        self.fail_add = False
        self.learner_group = SimpleNamespace(get_state=self._get_state)
        self.env_runner = SimpleNamespace(module=_AnyModule())
        self.env_runner_group = SimpleNamespace(
            foreach_env_runner=lambda fn, local_env_runner: fn(
                SimpleNamespace(set_state=lambda s: None)
            )
        )
        self.eval_env_runner_group = None

    def _get_state(self, components):
        pid = components.rsplit("/", 1)[1]
        learner, module = self._keys
        return {learner: {module: {pid: f"state of {pid}"}}}

    def add_module(self, module_id, module_spec, new_agent_to_module_mapping_fn):
        if self.fail_add:
            raise RuntimeError("add_module failed")
        self.modules.add(module_id)

    def remove_module(self, module_id, new_agent_to_module_mapping_fn):
        self.modules.discard(module_id)

    def set_state(self, state):
        pass


class _AnyModule(dict):
    def __getitem__(self, key):
        return object()


def league_cases():
    from unittest import mock

    from gym_continuousDoubleAuction.train import returns as gym_returns
    from gym_continuousDoubleAuction.train.callbk import league as gym_league
    from gym_continuousDoubleAuction.train.callbk import league_stats as gym_stats
    from gym_continuousDoubleAuction.train.callbk.activity import MODULE_TRADES_METRIC
    from gym_continuousDoubleAuction.train.config import TrainConfig
    from gym_continuousDoubleAuction.train.policy import policy_handler as gym_ph

    import numpy as np

    quiet()
    t = module("test_league.py")
    out = {}
    patch = mock.patch.object(
        gym_league.RLModuleSpec, "from_module", return_value=SimpleNamespace(inference_only=True)
    )
    with patch:
        for k, cfg in enumerate(t.SETTINGS):
            for seed in t.SEEDS:
                nt, nr = 2, 3
                gym, alg = gym_league.League(nt, nr, **cfg), FakeAlgorithm()
                rng = np.random.default_rng(seed)
                seen = dict(promoted=0, refused=0, evicted=0, failed=0, cooldown=0, idle=0)
                iterations = []
                for it in t.ITERATIONS:
                    ids = list(gym.available_modules)
                    returns, results = t._scenario(rng, ids, [f"policy_{i}" for i in range(nt)])
                    fail = rng.random() < 0.07
                    alg.fail_add = fail
                    before = len(gym.champion_history)
                    a = gym.assess(alg, dict(returns), results, it)
                    iterations.append(digest(t.league_answer(a, gym, alg.modules)))
                    if a is not None:
                        seen["promoted"] += a.promoted
                        seen["refused"] += a.state["refused_passive"]
                        seen["idle"] += a.state["idle_modules"] > 0
                    seen["failed"] += bool(fail and a is not None and a.promoted == 0)
                    seen["evicted"] += len(gym.champion_history) < before + (a.promoted if a else 0)
                out[f"long/{k}/{seed}"] = {"iterations": iterations, "seen": seen}

        gym, alg = gym_league.League(2, 2, **t.SETTINGS[0]), FakeAlgorithm()
        alg.fail_add = True
        gym.assess(alg, dict(t.FAIL_RETURNS), {MODULE_TRADES_METRIC: {"policy_0": 9.0}}, 1)
        out["failed_snapshot"] = digest(gym.state())

        gym, alg = gym_league.League(2, 2, **t.FULL_LEAGUE), FakeAlgorithm()
        full = []
        for it in (1, 2):
            returns_it = dict(t.FAIL_RETURNS, **{c["id"]: 0.0 for c in gym.champion_history})
            alg.fail_add = it == 2
            gym.assess(alg, dict(returns_it), {}, it)
            full.append(digest(gym.state()))
        out["full_league"] = full

    restores = []
    for sidecar, present, own, counter in t.restore_trials():
        gym = t.prepared(gym_league.League(2, 2, **t.SETTINGS[0]), own, counter)
        a = gym.restore(dict(sidecar), present)
        restores.append(digest([a, gym.state()]))
    out["restore"] = restores

    cases = []
    for returns, res in t.stats_inputs():
        a = gym_stats.split_returns({k: v for k, v in returns.items() if not isinstance(v, str)})
        cases.append(digest(t.stats_answer(a, gym_stats.best_trainable(returns, t.TRAINABLE),
                                           gym_stats.candidate_trades(res, "policy_0", MODULE_TRADES_METRIC))))  # fmt: skip
    usable = [gym_returns.usable_return(v) for v in t.RETURN_VALUES]
    out["stats"] = {
        "cases": cases,
        "usable": digest([None if u != u else u for u in usable]),
        "formatted": [gym_returns.format_return(v) for v in t.RETURN_VALUES],
        "metric": MODULE_TRADES_METRIC,
        "prefixes": [gym_ph.POLICY_PREFIX, gym_ph.CHAMPION_PREFIX],
        "baselines": list(gym_ph.baseline_policy_ids(8, 2)),
        "trainable": list(gym_ph.trainable_policy_ids(2)),
    }

    gym = gym_league.League(2, 3, **t.POOL)
    gym.available_modules += ["champion_1", "champion_2"]
    fn = gym_league.League.get_mapping_fn(gym)
    n = 12000
    counts = {}
    for i in range(n):
        m = fn("agent_5", SimpleNamespace(id_=f"episode-{i}"))
        counts[m] = counts.get(m, 0) + 1
    out["pool"] = {
        "frequencies": {m: c / n for m, c in sorted(counts.items())},
        "trainable_seat": fn("agent_1", SimpleNamespace(id_="x")),
    }
    cfg = TrainConfig()
    out["train_config"] = {k: getattr(cfg, k) for k in t.LEAGUE_KEYS}
    return out


# --- test_probe.py --------------------------------------------------------------------------------


def probe_cases():
    """gym-CDA's probe code on a stored corpus: agent 0's observation at every step of seeded
    gym-CDA episodes (pure Python and numpy, so the same floats on any platform)."""
    import dataclasses

    import gymnasium as gym
    import numpy as np

    from gym_continuousDoubleAuction.train.model.encoders import obs_layout as gym_layout
    from gym_continuousDoubleAuction.train.probe import corpus as gym_corpus
    from gym_continuousDoubleAuction.train.probe import probe as gym_probe
    from gym_continuousDoubleAuction.train.probe import rank as gym_rank
    from gym_continuousDoubleAuction.train.probe import report as gym_report
    from gym_continuousDoubleAuction.train.probe import targets as gym_targets

    quiet()
    t = module("test_probe.py")

    def theirs(n_hist, tape_dim):
        width = t.layout_width(n_hist, tape_dim)
        space = gym.spaces.Box(-np.inf, np.inf, shape=(width,), dtype=np.float32)
        return gym_layout.ObsLayout.from_obs_space(space, book_mode="grid", tape_dim=tape_dim)

    out = {"layouts": [dataclasses.asdict(theirs(*nt)) for nt in t.LAYOUTS]}
    from gym_continuousDoubleAuction.envs.continuousDoubleAuction_env import (
        continuousDoubleAuctionEnv,
    )

    rows, index = [], []
    for episode in range(t.CORPUS["num_episodes"]):
        env = continuousDoubleAuctionEnv(
            {"num_of_agents": t.CORPUS["num_agents"], "max_step": t.CORPUS["max_step"]}
        )
        obs, _ = env.reset(seed=t.CORPUS["seed"] + episode)
        for i, space in enumerate(env.action_spaces.values()):
            space.seed(100 * episode + i)
        rows.append(obs["agent_0"])
        while True:
            obs, _, term, trunc, _ = env.step(
                {a: env.action_spaces[a].sample() for a in env.agents}
            )
            if "agent_0" not in obs:
                break
            rows.append(obs["agent_0"])
            if term["__all__"] or trunc["__all__"]:
                break
        index += [episode] * (len(rows) - len(index))
    obs, index = np.stack(rows).astype(np.float32), np.asarray(index, np.int32)
    out["corpus"] = {"obs": pack(obs), "episode_index": pack(index)}
    layout = theirs(4, 0)
    g = gym_corpus.ProbeCorpus(obs=obs, episode_index=index, layout=layout)
    names = gym_targets.selectable_targets()
    out["target_names"] = [x.name for x in gym_targets.resolve(names)]
    out["targets"] = {}
    for name in names:
        for horizon in t.HORIZONS:
            want = gym_targets.build(
                gym_targets.resolve([name])[0], g.snapshots, g.layout, g.episode_index, horizon
            )
            out["targets"][f"{name}/{horizon}"] = [pack(want[0]), pack(want[1])]
    x, y, groups, sets = t.probe_inputs(g)
    out["scores"] = {
        kind: dataclasses.asdict(gym_probe.fit_and_score(x, v, kind, groups=groups))
        for kind, v in (("regression", y), ("binary", (y > 0).astype(float)))
    }
    out["rank"] = digest(gym_rank.render(gym_rank.rank_table(sets), list(sets)))
    rows = gym_report.run(g, sets, names, list(t.HORIZONS))
    out["report"] = digest(gym_report.render(rows, list(sets)))
    return out


# --- test_run_driver.py ---------------------------------------------------------------------------


def run_cases():
    import json
    import logging

    from ray.rllib.utils.metrics import ENV_RUNNER_RESULTS, LEARNER_RESULTS

    from gym_continuousDoubleAuction.train import evaluate as gym_eval
    from gym_continuousDoubleAuction.train import progress as gym_progress
    from gym_continuousDoubleAuction.train.config import TrainConfig

    t = module("test_run_driver.py")
    quiet()
    safe = [
        json.dumps(gym_progress._json_safe(v))
        for v in t.json_values()
        if not isinstance(v, (type, slice))
    ]
    result = {
        ENV_RUNNER_RESULTS: {
            "module_episode_returns_mean": dict(t.ITERATION_RETURNS),
            "num_env_steps_sampled": 4096,
        },
        LEARNER_RESULTS: {
            m: {gym_progress.VF_EXPLAINED_VAR_KEY: v} for m, v in t.ITERATION_VF.items()
        },
    }
    lines = []

    class Grab(logging.Handler):
        def emit(self, record):
            lines.append(record.getMessage())

    logger = logging.getLogger("gym_continuousDoubleAuction.train.train")
    grab, level = Grab(), logger.level
    logger.addHandler(grab)
    logger.setLevel(logging.INFO)
    logging.getLogger("gym_continuousDoubleAuction").setLevel(logging.INFO)
    try:
        gym_progress._log_iteration(
            3, 9, result, SimpleNamespace(num_trained_agents=2, num_env_runners=0)
        )
    finally:
        logger.removeHandler(grab)
        logger.setLevel(level)
        quiet()
    theirs = gym_eval.summarise(t.evaluation_episodes())
    table = gym_eval.render(theirs).splitlines()
    return {
        "json_safe": safe,
        "iteration_line": [x for x in lines if x.startswith("iter 3/9")][0],
        "evaluation": {
            "summary": {m: {k: digest(v) for k, v in row.items()} for m, row in theirs.items()},
            "table_lines": len(table),
            "first_cell": table[2].split("|")[1].strip(),
        },
        "train_config": {
            mode: {
                k: getattr(TrainConfig(episode_length_mode=mode), k)
                for k in (
                    "train_batch_size",
                    "max_step_min",
                    "max_step_max",
                    "num_episodes_per_iter",
                )
            }
            for mode in ("fixed", "random")
        },
    }


# --- test_policy.py and test_ppo.py: gym-CDA's RLlib module ----------------------------------------


def into_torch(cfg, params, module):
    """Set a gym-CDA RLlib module's weights to this network's `params` (`mh.from_torch` inverted)."""
    import numpy as np
    import torch

    def lin(layer, p):
        layer.weight.data = torch.tensor(np.asarray(p["w"]).T.copy())
        layer.bias.data = torch.tensor(np.asarray(p["b"]).copy())

    def trunk(mlp, ps):
        layers = [m for m in mlp if hasattr(m, "weight")]
        assert len(layers) == len(ps)
        for layer, p in zip(layers, ps):
            lin(layer, p)

    enc = module.encoder
    lin(module.pi.net.mlp[0], params["pi"])
    lin(module.vf.net.mlp[0], params["vf"])
    if cfg.vf_share_layers:
        trunk(enc.encoder.net.mlp, params["encoder"])
    else:
        trunk(enc.actor_encoder.net.mlp, params["actor"])
        trunk(enc.critic_encoder.net.mlp, params["critic"])
    return module


def real_observations(env, steps):
    """Every agent's observation through seeded random play, as float32 rows."""
    import numpy as np

    obs, _ = env.reset(seed=0)
    for i, sp in enumerate(env.action_spaces.values()):
        sp.seed(i)
    out = list(obs.values())
    for _ in range(steps):
        obs, *_ = env.step({a: env.action_spaces[a].sample() for a in env.agents})
        out += list(obs.values())
    return np.stack(out).astype(np.float32)


def policy_cases():
    import torch
    from ray.rllib.core.columns import Columns

    from gym_continuousDoubleAuction.envs.continuousDoubleAuction_env import (
        continuousDoubleAuctionEnv,
    )
    from gym_continuousDoubleAuction.train.model import action_mask as gym_mask
    from gym_continuousDoubleAuction.train.model import model_handler as gym_mh
    from gym_continuousDoubleAuction_jax.train.model import model_handler as mh

    quiet()
    t = module("test_policy.py")
    env = continuousDoubleAuctionEnv({"num_of_agents": 4, "init_cash": 20000})
    obs_sp, act_sp = env.observation_spaces["agent_0"], env.action_spaces["agent_0"]

    def torch_module(share):
        return gym_mh.build_trainable_module_spec(obs_sp, act_sp, vf_share_layers=share).build()

    obs_mask, cat = gym_mask.slices_for(obs_sp, act_sp)
    out = {
        "slices": {
            "obs_mask": [obs_mask.start, obs_mask.stop],
            "category": [cat.start, cat.stop],
            "n_logits": int(torch_module(False).pi.net.mlp[0].out_features),
        }
    }
    observations = real_observations(env, 25)
    out["observations"] = pack(observations)
    o = torch.tensor(observations)
    for share in (False, True):
        cfg, params = t.real_params(observations.shape[1], share)
        m = into_torch(cfg, params, torch_module(share))
        with torch.no_grad():
            res = m.forward_train({Columns.OBS: o})
            logits = res[Columns.ACTION_DIST_INPUTS]
            dist = m.get_train_action_dist_cls().from_logits(logits)
            torch.manual_seed(0)
            sampled = dist.sample()
            out[f"real/{share}"] = {
                "logits": pack(logits.numpy()),
                "value": pack(m.compute_values({Columns.OBS: o}).numpy()),
                "sampled": {
                    k: pack(v.numpy().reshape(len(observations), -1)[:, 0])
                    for k, v in sampled.items()
                },
                "logp": pack(dist.logp(sampled).numpy()),
                "entropy": pack(dist.entropy().numpy()),
            }
    cfg, params = t.random_params(233)
    m = into_torch(cfg, params, torch_module(False))
    x = torch.tensor(t.random_observations())
    with torch.no_grad():
        out["random"] = {
            "logits": pack(m.forward_train({Columns.OBS: x})[Columns.ACTION_DIST_INPUTS].numpy()),
            "value": pack(m.compute_values({Columns.OBS: x}).numpy()),
        }
    for share in (False, True):
        theirs = mh.from_torch(mh.model_config(233, vf_share_layers=share), torch_module(share))
        out[f"shapes/{share}"] = t.param_shapes(theirs)
    return out


def ppo_cases():
    import copy

    import jax
    import numpy as np
    import torch
    from ray.rllib.algorithms.ppo import PPOConfig as RLlibPPOConfig
    from ray.rllib.core.columns import Columns
    from ray.rllib.evaluation.postprocessing import Postprocessing
    from ray.rllib.utils.postprocessing.value_predictions import compute_value_targets
    from ray.rllib.utils.schedules.scheduler import Scheduler

    from gym_continuousDoubleAuction.envs.continuousDoubleAuction_env import (
        continuousDoubleAuctionEnv,
    )
    from gym_continuousDoubleAuction.train.config import TrainConfig
    from gym_continuousDoubleAuction.train.model import model_handler as gym_mh
    from gym_continuousDoubleAuction.train.model.moe_learner import CDAPPOTorchLearner
    from gym_continuousDoubleAuction_jax.train import ppo
    from gym_continuousDoubleAuction_jax.train.model import model_handler as mh

    quiet()
    t = module("test_ppo.py")  # the helper; the learner's module is `net` below
    MODULE = "default_policy"
    env = continuousDoubleAuctionEnv({"num_of_agents": 4, "init_cash": 20000})
    obs_sp, act_sp = env.observation_spaces["agent_0"], env.action_spaces["agent_0"]
    spec = gym_mh.build_trainable_module_spec(obs_sp, act_sp)
    rl_cfg = (
        RLlibPPOConfig()
        .framework("torch")
        .environment(observation_space=obs_sp, action_space=act_sp)
        .rl_module(rl_module_spec=spec)
        .training(
            gamma=0.99, lambda_=0.95, entropy_coeff=0.01, lr=5e-5, train_batch_size_per_learner=64,
            learner_class=CDAPPOTorchLearner,
        )
        .learners(num_learners=0)
    )  # fmt: skip
    learner = rl_cfg.build_learner(spaces={"__all__": (obs_sp, act_sp), MODULE: (obs_sp, act_sp)})
    observations = real_observations(env, 40)
    mcfg, params = t.initial(observations.shape[1])
    net = into_torch(mcfg, params, learner.module[MODULE].unwrapped())
    out = {"observations": pack(observations)}
    o = torch.tensor(observations)
    batches = {}
    for seed in t.BATCH_SEEDS:
        rng = np.random.default_rng(seed)
        with torch.no_grad():
            cur = net.forward_train({Columns.OBS: o})[Columns.ACTION_DIST_INPUTS]
            noise, adv, targets = t.noisy_batch(rng, len(observations), cur)
            old = cur + torch.tensor(noise) * (cur > -1e8)
            dist = net.get_train_action_dist_cls().from_logits(old)
            torch.manual_seed(seed)
            actions = dist.sample()
            old_logp = dist.logp(actions)
        n = len(observations)
        batches[seed] = {
            Columns.OBS: o, Columns.ACTIONS: actions, Columns.ACTION_LOGP: old_logp,
            Columns.ACTION_DIST_INPUTS: old, Postprocessing.ADVANTAGES: torch.tensor(adv),
            Postprocessing.VALUE_TARGETS: torch.tensor(targets),
        }  # fmt: skip
        out[f"batch/{seed}"] = {
            "actions": {k: pack(v.numpy().reshape(n, -1)[:, 0]) for k, v in actions.items()},
            "logp": pack(old_logp.numpy()),
            "logits": pack(old.numpy()),
            "adv": pack(adv),
            "targets": pack(targets),
        }

    def torch_loss(m, batch, kl_coeff):
        original = learner.module[MODULE]
        try:
            learner.module._rl_modules[MODULE] = m
            learner.curr_kl_coeffs_per_module[MODULE].data = torch.tensor(kl_coeff)
            return learner.compute_loss_for_module(
                module_id=MODULE, config=rl_cfg.get_config_for_module(MODULE), batch=batch,
                fwd_out=m.forward_train(batch),
            )  # fmt: skip
        finally:
            learner.module._rl_modules[MODULE] = original

    def grads_as_params(m):
        twin = copy.deepcopy(m)
        for (_, p), (_, q) in zip(m.named_parameters(), twin.named_parameters()):
            q.data = p.grad.clone() if p.grad is not None else torch.zeros_like(p)
        return mh.from_torch(mcfg, twin)

    tb = batches[0]
    fwd = net.forward_train(tb)
    loss = learner.compute_loss_for_module(
        module_id=MODULE, config=rl_cfg.get_config_for_module(MODULE), batch=tb, fwd_out=fwd
    )
    net.zero_grad()
    loss.backward()
    out["loss"] = {
        "loss": float(loss),
        "kl_coeff": float(learner.curr_kl_coeffs_per_module[MODULE]),
        "entropy_coeff": float(
            learner.entropy_coeff_schedulers_per_module[MODULE].get_current_value()
        ),
        "grads": freeze_tree(jax.tree_util.tree_leaves(grads_as_params(net))),
    }

    m = copy.deepcopy(net)
    kl_coeff = float(learner.curr_kl_coeffs_per_module[MODULE])
    a = t.ADAM
    opt = torch.optim.Adam(
        m.parameters(), lr=a["lr"], betas=a["adam_betas"], weight_decay=a["adam_weight_decay"]
    )
    for _ in range(t.ADAM_STEPS):
        opt.zero_grad()
        torch_loss(m, batches[5], kl_coeff).backward()
        opt.step()
    out["adam"] = {
        "kl_coeff": kl_coeff,
        "params": freeze_tree(jax.tree_util.tree_leaves(mh.from_torch(mcfg, m))),
    }

    gamma, lam = 0.97, 0.9
    trials, _rng = t.gae_trials()
    gaes = []
    for values, rewards, terminated in trials:
        n = len(rewards)
        term, trunc = t.gae_flags(n, terminated)
        want = compute_value_targets(
            values=values[: n + 1], rewards=np.append(rewards, 0.0), terminateds=term, truncateds=trunc,
            gamma=gamma, lambda_=lam,
        )[:n]  # fmt: skip
        gaes.append(pack(np.asarray(want, np.float64)))
    out["gae"] = gaes

    sched = Scheduler([[0, 0.01], [1600, 0.001]], framework="torch")
    entropy = [float(sched.update(timestep=step)) for step in t.SCHEDULE_STEPS]
    rl = rl_cfg.get_config_for_module(MODULE)
    kls = []
    for kl in t.KL_LOSSES:
        learner.curr_kl_coeffs_per_module[MODULE].data = torch.tensor(0.2)
        learner._update_module_kl_coeff(module_id=MODULE, config=rl, kl_loss=kl)
        kls.append(float(learner.curr_kl_coeffs_per_module[MODULE]))
    out["schedules"] = {"entropy": entropy, "kl_coeff": kls}

    defaults, gym = RLlibPPOConfig(), TrainConfig()
    train = {k: getattr(gym, k) for k in t.TRAIN_KEYS}
    train.update(
        train_batch_size=gym.train_batch_size,
        minibatch_size=gym.minibatch_size,
        entropy_decay_iters=gym.entropy_decay_iters,
    )
    cfg = ppo.from_config(gym.train_batch_size)
    sched = Scheduler(gym.entropy_setting, framework="torch")
    out["constants"] = {
        "rllib": {
            **{k: getattr(defaults, k) for k in t.RLLIB_KEYS},
            "grad_clip": defaults.grad_clip,
            "minibatch_size": defaults.minibatch_size,
        },
        "train_config": train,
        "schedule": [
            float(sched.update(timestep=s)) for s in t.constant_schedule_steps(cfg, train)
        ],
    }
    return out


FIXTURES = {
    "ppo_cases.json": (ppo_cases, render_cases),
    "policy_cases.json": (policy_cases, render_cases),
    "run_cases.json": (run_cases, render_cases),
    "probe_cases.json": (probe_cases, render_cases),
    "league_cases.json": (league_cases, render_cases),
    "train_cases.json": (train_cases, render_cases),
    "record_cases.json": (record_cases, render_cases),
}


if __name__ == "__main__":
    write(HERE, FIXTURES)
