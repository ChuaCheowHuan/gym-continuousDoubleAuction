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
