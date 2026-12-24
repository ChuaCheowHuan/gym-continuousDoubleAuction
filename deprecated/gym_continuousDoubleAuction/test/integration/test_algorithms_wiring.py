"""APPO and IMPALA train the league end to end (docs/32).

Built and run for real: one iteration each, then the checks that something
was learned by the module gym-CDA meant to train and nothing else.
"""

import pytest
import ray

from gym_continuousDoubleAuction.train.model.vtrace_learner import CDAAPPOTorchRLModule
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
    seed=7,
)


@pytest.fixture(scope="module", autouse=True)
def ray_session():
    ray.init(ignore_reinit_error=True, include_dashboard=False, log_to_driver=False, num_cpus=2)
    yield


@pytest.mark.parametrize("name", ["appo", "impala"])
def test_one_iteration_trains_only_the_trainable_modules(name):
    config, _cb = build_config(TrainConfig(**TEST_CFG, algorithm=name))
    algo = config.build_algo()
    try:
        result = algo.train()
        learners = result["learners"]
        for pid in ("policy_0", "policy_1"):
            assert learners[pid].get("num_module_steps_trained", 0) > 0, pid
        for pid in ("policy_2", "policy_3"):
            assert not learners.get(pid, {}).get("num_module_steps_trained"), pid
        module = algo.env_runner.module["policy_0"]
        if name == "appo":
            assert isinstance(module, CDAAPPOTorchRLModule)
    finally:
        algo.stop()


def test_a_fresh_run_starts_from_saved_weights(tmp_path):
    """`init_weights_from`: learner, sampler and APPO's target all hold the loaded weights."""
    import torch

    source, _cb = build_config(TrainConfig(**TEST_CFG, algorithm="appo"))
    algo = source.build_algo()
    try:
        algo.train()
        saved = str(tmp_path / "policy_0")
        algo.learner_group._learner.module["policy_0"].save_to_path(saved)
        want = {
            k: v.clone()
            for k, v in algo.learner_group._learner.module["policy_0"].state_dict().items()
        }
    finally:
        algo.stop()

    cfg = TrainConfig(
        **{**TEST_CFG, "seed": 99}, algorithm="appo", init_weights_from={"policy_0": saved}
    )
    from gym_continuousDoubleAuction.train.build import build_algo

    fresh, _ = build_algo(dataclasses_replace(cfg, log_base_dir=str(tmp_path / "run")))
    try:
        module = fresh.learner_group._learner.module["policy_0"]
        for key, value in module.state_dict().items():
            if not key.startswith("_old_"):
                assert torch.equal(value, want[key]), key
        for online, target in module.get_target_network_pairs():
            for a, b in zip(online.parameters(), target.parameters()):
                assert torch.equal(a, b)
        sampler = fresh.env_runner.module["policy_0"]
        # The sampler is inference-only: the actor and policy head are what it acts with.
        acting = {
            k: v for k, v in sampler.state_dict().items() if k.startswith(("encoder.actor", "pi."))
        }
        assert acting
        for key, value in acting.items():
            assert torch.equal(value, want[key]), key
        other = fresh.learner_group._learner.module["policy_1"]
        assert not all(torch.equal(v, want[k]) for k, v in other.state_dict().items() if k in want)
    finally:
        fresh.stop()


def dataclasses_replace(cfg, **kw):
    import dataclasses

    return dataclasses.replace(cfg, **kw)
