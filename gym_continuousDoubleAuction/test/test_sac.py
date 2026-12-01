"""Hybrid-action SAC's module and settings on known answers (docs/32 section 6).

No training here: the module is built directly on the env's own spaces, and the
settings are checked through TrainConfig and build.py's helpers. A real run is in
`integration/test_sac_wiring.py`.
"""

import gymnasium as gym
import numpy as np
import pytest
import torch
from ray.rllib.algorithms.sac.sac_learner import QF_PREDS, QF_TWIN_PREDS
from ray.rllib.core.columns import Columns

from gym_continuousDoubleAuction.train import algorithms, build
from gym_continuousDoubleAuction.train.model.action_mask import mask_slice
from gym_continuousDoubleAuction.train.model.sac_learner import (
    CDASACTorchRLModule,
    heads_of,
    target_entropy_for,
)
from gym_continuousDoubleAuction.train.train import TrainConfig

BASE = dict(
    num_agents=4,
    num_trained_agents=2,
    max_step=64,
    num_episodes_per_iter=4,
    num_env_runners=0,
    num_learners=0,
    num_gpus_per_learner=0,
    episode_data_dir=None,
    log_level="ERROR",
    seed=3,
)


@pytest.fixture(scope="module")
def spaces():
    cfg = TrainConfig(**BASE, algorithm="sac")
    return build.make_spaces(cfg)


def _module(spaces, inference_only=False, twin_q=True):
    obs_space, act_space = spaces
    torch.manual_seed(0)
    module = CDASACTorchRLModule(
        observation_space=obs_space,
        action_space=act_space,
        inference_only=inference_only,
        model_config={"fcnet_hiddens": [32, 32], "fcnet_activation": "tanh", "twin_q": twin_q},
    )
    if not inference_only:
        module.make_target_networks()
    return module


def _obs(spaces, n, mask=None):
    obs_space, _ = spaces
    obs = torch.zeros((n, int(np.prod(obs_space.shape))))
    sl = mask_slice(obs_space)
    obs[:, sl] = 1.0 if mask is None else torch.tensor(mask, dtype=torch.float32)
    return obs


def test_heads_follow_the_dict_order_and_the_entropy_target(spaces):
    _, act_space = spaces
    heads = heads_of(act_space)
    assert [h[0] for h in heads] == list(act_space.spaces)
    assert [h[1] for h in heads].count("box") == 1
    discrete = [n for _, kind, n in heads if kind == "discrete"]
    assert target_entropy_for(act_space) == pytest.approx(0.5 * np.log(discrete).sum() - 1)
    with pytest.raises(TypeError):
        heads_of(gym.spaces.Box(-1, 1, (2,)))


def test_the_policy_never_picks_a_masked_category(spaces):
    module = _module(spaces, inference_only=True)
    mask = np.zeros(9)
    mask[[0, 2]] = 1  # pass and buy limit only
    obs = _obs(spaces, 256, mask)
    logits = module._forward_inference({Columns.OBS: obs})[Columns.ACTION_DIST_INPUTS]
    dist = module.get_exploration_action_dist_cls().from_logits(logits)
    actions = dist.sample()
    assert set(actions["category"].tolist()) <= {0, 2}
    assert torch.all(actions["size"].abs() <= 1.0)
    assert not hasattr(module, "qf")  # the sampler carries no critics


def test_the_actor_sample_is_one_hot_with_gradients_and_finite_logp(spaces):
    module = _module(spaces)
    logits = module._logits(_obs(spaces, 8)).detach().requires_grad_(True)
    enc, logp = module.sample_with_entropy(logits)
    heads = heads_of(spaces[1])
    assert enc.shape == (8, sum(n for _, _, n in heads))
    start = 0
    for _, kind, n in heads:
        block = enc[:, start : start + n]
        if kind == "discrete":
            assert torch.allclose(block.sum(-1), torch.ones(8))
            assert set(block.detach().unique().tolist()) <= {0.0, 1.0}
        else:
            assert torch.all(block.abs() < 1.0)
        start += n
    assert torch.isfinite(logp).all()
    (enc.sum() + logp.sum()).backward()
    assert logits.grad is not None and logits.grad.abs().sum() > 0


def test_replayed_actions_encode_as_one_hots_and_the_size(spaces):
    module = _module(spaces)
    actions = {
        name: torch.tensor([1, 0]) if kind == "discrete" else torch.tensor([[0.5], [-2.0]])
        for name, kind, _ in heads_of(spaces[1])
    }
    enc = module.encode_actions(actions)
    start = 0
    for _, kind, n in heads_of(spaces[1]):
        if kind == "discrete":
            assert enc[0, start + 1] == 1 and enc[1, start] == 1
        else:
            assert enc[:, start].tolist() == [0.5, -1.0]  # clamped to the squash range
        start += n


def test_forward_train_gives_the_continuous_loss_its_keys(spaces):
    module = _module(spaces)
    n = 5
    actions = {
        name: torch.zeros(n, dtype=torch.long) if kind == "discrete" else torch.zeros(n, 1)
        for name, kind, _ in heads_of(spaces[1])
    }
    out = module._forward_train(
        {Columns.OBS: _obs(spaces, n), Columns.NEXT_OBS: _obs(spaces, n), Columns.ACTIONS: actions}
    )
    for key in (QF_PREDS, QF_TWIN_PREDS, "q_curr", "q_target_next"):
        assert out[key].shape == (n,), key
    for key in ("logp_resampled", "logp_next_resampled"):
        assert out[key].shape == (n,), key
    assert not out["q_target_next"].requires_grad
    # The actor's critic value moves the policy only.
    out["q_curr"].sum().backward()
    assert all(p.grad is None for p in module.qf.parameters())
    assert any(p.grad is not None for p in module.pi.parameters())


def test_target_networks_and_inference_attributes(spaces):
    module = _module(spaces)
    assert len(module.get_target_network_pairs()) == 4
    for online, target in module.get_target_network_pairs():
        for a, b in zip(online.parameters(), target.parameters()):
            assert torch.equal(a, b)
    assert set(module.get_non_inference_attributes()) >= {"qf", "qf_twin", "target_qf"}
    single = _module(spaces, twin_q=False)
    assert len(single.get_target_network_pairs()) == 2


def test_sac_is_on_the_menu_with_its_own_classes():
    assert "sac" in algorithms.ALGORITHMS
    assert algorithms.base_learner("sac").__name__ == "CDASACTorchLearner"
    ppo_module = algorithms._resolve(algorithms._MODULES["ppo"])
    assert algorithms.module_class("sac", ppo_module) is CDASACTorchRLModule
    assert algorithms.config_class("sac").__name__ == "CDASACConfig"


def test_sac_settings_split_and_learning_rates():
    cfg = TrainConfig(**BASE, algorithm="sac")
    training = build._algorithm_training_kwargs(cfg)
    assert "rollout_fragment_length" not in training
    assert training["replay_buffer_config"]["type"] == "MultiAgentEpisodeReplayBuffer"
    assert build._env_runner_settings(cfg) == {
        "rollout_fragment_length": cfg.algorithm_settings["sac"]["rollout_fragment_length"]
    }
    shared = build._shared_training_kwargs(cfg)
    assert shared["lr"] is None and "entropy_coeff" not in shared
    assert shared["actor_lr"] == shared["critic_lr"] == cfg.lr
    assert build._reporting_settings(cfg) == {
        "min_sample_timesteps_per_iteration": cfg.train_batch_size
    }

    own = {"sac": {**cfg.algorithm_settings["sac"], "actor_lr": 1e-4}}
    shared = build._shared_training_kwargs(
        TrainConfig(**BASE, algorithm="sac", algorithm_settings=own)
    )
    assert shared["actor_lr"] == 1e-4 and shared["critic_lr"] == cfg.lr

    ppo = TrainConfig(**BASE)
    assert "entropy_coeff" in build._shared_training_kwargs(ppo)
    assert build._reporting_settings(ppo) == {} and build._env_runner_settings(ppo) == {}


def test_sac_refuses_an_encoder_other_than_mlp():
    with pytest.raises(ValueError, match="encoder_type 'mlp'"):
        TrainConfig(**BASE, algorithm="sac", encoder_type="transformer")


def test_sac_refuses_a_key_its_training_does_not_take():
    with pytest.raises(ValueError, match="not arguments"):
        TrainConfig(
            **BASE, algorithm="sac", algorithm_settings={"sac": {"circular_buffer_num_batches": 3}}
        )


def test_sac_refuses_a_single_agent_replay_buffer():
    # An override that replaces the shipped block loses its buffer; RLlib's default is
    # single-agent and would fail inside the first sample, not here.
    with pytest.raises(ValueError, match="MultiAgent"):
        TrainConfig(**BASE, algorithm="sac", algorithm_settings={"sac": {"tau": 0.01}})
