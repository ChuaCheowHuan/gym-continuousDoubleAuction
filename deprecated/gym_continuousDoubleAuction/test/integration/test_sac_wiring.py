"""Hybrid-action SAC trains the league end to end (docs/32 section 6).

Built and run for real: training updates the trainable modules only, the sampler
acts without critics, a champion snapshot joins the league, the checkpoint
restores and trains on, a PPO resume of it is refused, and `init_weights_from`
starts a fresh SAC run from saved weights.
"""

import dataclasses
import shutil
import tempfile

import pytest
import ray
import torch

from gym_continuousDoubleAuction.train.build import build_algo
from gym_continuousDoubleAuction.train.checkpoint import save_checkpoint
from gym_continuousDoubleAuction.train.model.sac_learner import CDASACTorchRLModule
from gym_continuousDoubleAuction.train.train import TrainConfig, build_config

TEST_CFG = dict(
    num_agents=4,
    num_trained_agents=2,
    max_step=64,
    num_episodes_per_iter=4,
    num_env_runners=0,
    num_learners=0,
    num_gpus_per_learner=0,
    episode_data_dir=None,
    log_level="ERROR",
    seed=11,
    algorithm="sac",
)


def _settings(cfg_defaults):
    # Learning starts within the first iteration, so one iteration updates.
    block = dict(cfg_defaults["sac"], num_steps_sampled_before_learning_starts=64)
    return {**cfg_defaults, "sac": block}


@pytest.fixture(scope="module")
def run():
    ray.init(ignore_reinit_error=True, include_dashboard=False, log_to_driver=False, num_cpus=2)
    tmp = tempfile.mkdtemp(prefix="cda_sac_")
    base = TrainConfig(**TEST_CFG, log_base_dir=tmp, chkpt_keep=0)
    cfg = dataclasses.replace(base, algorithm_settings=_settings(base.algorithm_settings))
    config, callback = build_config(cfg)
    algo = config.build_algo()
    result = algo.train()
    callback._create_champion_snapshot_from_policy(algo, "policy_0", return_value=0.0, iteration=1)
    path = save_checkpoint(algo, cfg, int(algo.iteration))
    weights = {
        k: v.clone() for k, v in algo.learner_group._learner.module["policy_0"].state_dict().items()
    }
    yield dict(
        cfg=cfg,
        algo=algo,
        result=result,
        path=path,
        weights=weights,
        tmp=tmp,
        champion=callback.champion_history[-1]["id"],
    )
    algo.stop()
    shutil.rmtree(tmp, ignore_errors=True)


def test_one_iteration_trains_only_the_trainable_modules(run):
    learners = run["result"]["learners"]
    for pid in ("policy_0", "policy_1"):
        assert learners[pid].get("num_module_steps_trained", 0) > 0, pid
        assert "qf_loss" in learners[pid] and "alpha_value" in learners[pid]
    for pid in ("policy_2", "policy_3"):
        assert not learners.get(pid, {}).get("num_module_steps_trained"), pid
    sampler = run["algo"].env_runner.module["policy_0"]
    assert isinstance(sampler, CDASACTorchRLModule)


def test_a_champion_joins_the_league_as_an_acting_copy(run):
    module = run["algo"].env_runner.module[run["champion"]]
    assert isinstance(module, CDASACTorchRLModule)


def test_the_checkpoint_restores_and_trains_on(run):
    restored, _cb = build_algo(dataclasses.replace(run["cfg"], is_restore=True))
    try:
        module = restored.learner_group._learner.module["policy_0"]
        for key, value in module.state_dict().items():
            assert torch.equal(value, run["weights"][key]), key
        result = restored.train()
        assert result["learners"]["policy_0"].get("num_module_steps_trained", 0) > 0
    finally:
        restored.stop()


def test_a_ppo_resume_of_a_sac_checkpoint_is_refused(run):
    cfg = dataclasses.replace(run["cfg"], is_restore=True, algorithm="ppo", algorithm_settings={})
    with pytest.raises(Exception, match="algorithm"):
        build_algo(cfg)


def test_a_fresh_run_starts_from_saved_sac_weights(run, tmp_path):
    saved = str(tmp_path / "policy_0")
    run["algo"].learner_group._learner.module["policy_0"].save_to_path(saved)
    cfg = dataclasses.replace(
        run["cfg"], seed=99, init_weights_from={"policy_0": saved}, log_base_dir=str(tmp_path / "r")
    )
    fresh, _ = build_algo(cfg)
    try:
        module = fresh.learner_group._learner.module["policy_0"]
        want = module.state_dict()
        for key, value in run["weights"].items():
            if not key.startswith("target_"):
                assert torch.equal(want[key], value), key
        for online, target in module.get_target_network_pairs():
            for a, b in zip(online.parameters(), target.parameters()):
                assert torch.equal(a, b)
        # The sampler acts with the policy; critics are the Learner's.
        acting = {
            k: v
            for k, v in fresh.env_runner.module["policy_0"].state_dict().items()
            if k.startswith(("pi_encoder.", "pi."))
        }
        assert acting
        for key, value in acting.items():
            assert torch.equal(value, run["weights"][key]), key
    finally:
        fresh.stop()
