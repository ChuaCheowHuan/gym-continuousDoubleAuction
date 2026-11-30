"""The `algorithm` menu (train/algorithms.py, docs/32).

What a run that never sets `algorithm` relies on, and what one that does gets:

  1. **PPO is unchanged.** The default builds a PPOConfig with the same Learner,
     module and `.training()` arguments as before the menu.
  2. **APPO and IMPALA keep gym-CDA's additions.** The MoE loss seam, the action
     mask (on APPO's target network too) and the league's module wiring.
  3. **Settings are checked at config time.** An unknown algorithm, a key the
     algorithm's `.training()` does not take, or a key another group owns.
  4. **Resumes are guarded.** The algorithm is unrestorable, and every
     checkpoint written before the menu reads as `ppo`.
  5. **Extensions and encoders opt in.** An extension runs only under the
     algorithms it lists, PPO by default.
"""

import textwrap

import pytest
import torch
from ray.rllib.algorithms.appo import APPOConfig
from ray.rllib.algorithms.impala import IMPALAConfig
from ray.rllib.algorithms.ppo import PPOConfig
from ray.rllib.core.columns import Columns
from ray.rllib.core.rl_module.apis.target_network_api import TARGET_NETWORK_ACTION_DIST_INPUTS

from gym_continuousDoubleAuction.train import algorithms, extensions
from gym_continuousDoubleAuction.train.checkpoint import (
    PRE_FEATURE_BEHAVIOUR,
    UNRESTORABLE_CONFIG_KEYS,
    _check_restored_config,
    _config_fingerprint,
)
from gym_continuousDoubleAuction.train.model.action_mask import MASK_LOGIT, slices_for
from gym_continuousDoubleAuction.train.model.moe_learner import (
    CDALossMixin,
    CDAPPOTorchLearner,
    CDAPPOTorchRLModule,
)
from gym_continuousDoubleAuction.train.model.vtrace_learner import (
    CDAAPPOTorchLearner,
    CDAAPPOTorchRLModule,
    CDAIMPALATorchLearner,
)
from gym_continuousDoubleAuction.train.train import TrainConfig, _learner_class, build_config

TEST_CFG = dict(
    num_agents=4,
    num_trained_agents=2,
    max_step=64,
    num_episodes_per_iter=2,
    num_epochs=1,
    minibatch_size=64,
    num_env_runners=0,
    num_learners=0,
    num_gpus_per_learner=0,
    episode_data_dir=None,
    log_level="ERROR",
    seed=7,
)


def _cfg(**kw):
    return TrainConfig(**{**TEST_CFG, **kw})


class TestPPOIsUnchanged:
    def test_the_shipped_default_is_ppo(self):
        assert TrainConfig().algorithm == "ppo"

    def test_ppo_builds_a_ppo_config_with_the_same_learner_and_module(self):
        config, _cb = build_config(_cfg())
        assert type(config) is PPOConfig
        assert _learner_class(_cfg()) is CDAPPOTorchLearner
        spec = config.rl_module_spec.rl_module_specs["policy_0"]
        assert spec.module_class is CDAPPOTorchRLModule

    def test_ppo_takes_its_epochs_lambda_and_minibatch_from_the_ppo_group(self):
        config, _cb = build_config(_cfg(num_epochs=3, lambda_=0.9, minibatch_size=32))
        assert (config.num_epochs, config.lambda_, config.minibatch_size) == (3, 0.9, 32)

    def test_the_ppo_learner_is_the_shared_loss_mixin_over_rllibs(self):
        assert CDAPPOTorchLearner.__mro__[1] is CDALossMixin


class TestVTraceAlgorithms:
    @pytest.mark.parametrize(
        "name, config_cls, learner",
        [
            ("appo", APPOConfig, CDAAPPOTorchLearner),
            ("impala", IMPALAConfig, CDAIMPALATorchLearner),
        ],
    )
    def test_each_builds_its_own_config_and_learner(self, name, config_cls, learner):
        cfg = _cfg(algorithm=name)
        config, _cb = build_config(cfg)
        assert type(config) is config_cls
        assert _learner_class(cfg) is learner
        assert issubclass(learner, CDALossMixin)

    def test_appo_trains_the_masked_module_with_target_networks(self):
        config, _cb = build_config(_cfg(algorithm="appo"))
        for pid in ("policy_0", "policy_1"):
            assert config.rl_module_spec.rl_module_specs[pid].module_class is CDAAPPOTorchRLModule

    def test_impala_trains_the_ppo_module(self):
        config, _cb = build_config(_cfg(algorithm="impala"))
        assert config.rl_module_spec.rl_module_specs["policy_0"].module_class is CDAPPOTorchRLModule

    def test_baselines_stay_random(self):
        config, _cb = build_config(_cfg(algorithm="appo"))
        spec = config.rl_module_spec.rl_module_specs["policy_3"]
        assert spec.module_class.__name__ == "RandomRLModule"

    def test_shared_keys_reach_every_algorithm(self):
        config, _cb = build_config(_cfg(algorithm="appo", lr=1e-4, gamma=0.97))
        assert (config.lr, config.gamma) == (1e-4, 0.97)

    def test_settings_reach_the_algorithm_and_nulls_keep_rllibs_default(self):
        settings = {"appo": {"circular_buffer_num_batches": 32, "clip_param": None}}
        config, _cb = build_config(_cfg(algorithm="appo", algorithm_settings=settings))
        assert config.circular_buffer_num_batches == 32
        assert config.clip_param == APPOConfig().clip_param

    def test_the_ppo_groups_epochs_do_not_reach_appo(self):
        config, _cb = build_config(_cfg(algorithm="appo", num_epochs=7))
        assert config.num_epochs == APPOConfig().num_epochs

    def test_the_target_network_is_masked_like_the_live_one(self):
        """V-trace reads the target's log-probabilities: unmasked, every ratio is off."""
        config, _cb = build_config(_cfg(algorithm="appo"))
        spec = config.rl_module_spec.rl_module_specs["policy_0"]
        module = spec.build()
        module.make_target_networks()
        obs_mask, _cat = slices_for(module.observation_space, module.action_space)
        assert obs_mask is not None
        obs = torch.as_tensor(module.observation_space.sample()[None, :], dtype=torch.float32)
        obs[0, obs_mask] = 0.0  # every category masked except the always-legal ones
        out = module.forward_target({Columns.OBS: obs})
        live = module.forward_inference({Columns.OBS: obs})[Columns.ACTION_DIST_INPUTS]
        target = out[TARGET_NETWORK_ACTION_DIST_INPUTS]
        masked = live[0] <= MASK_LOGIT / 2
        assert masked.any()
        assert torch.equal(target[0] <= MASK_LOGIT / 2, masked)


class TestSettingsAreChecked:
    def test_an_unknown_algorithm_raises(self):
        with pytest.raises(ValueError, match="algorithm must be one of"):
            _cfg(algorithm="dqn")

    def test_a_settings_block_for_an_unknown_algorithm_raises(self):
        with pytest.raises(ValueError, match="not algorithms"):
            _cfg(algorithm_settings={"dqn": {}})

    def test_a_key_the_algorithm_does_not_take_raises(self):
        with pytest.raises(ValueError, match="not arguments of APPOConfig.training"):
            _cfg(algorithm_settings={"appo": {"clip_paramm": 0.2}})

    def test_a_key_another_group_owns_raises(self):
        with pytest.raises(ValueError, match="already sets"):
            _cfg(algorithm_settings={"impala": {"lr": 1e-3}})

    def test_ppos_own_group_keys_cannot_be_set_twice(self):
        with pytest.raises(ValueError, match="already sets"):
            _cfg(algorithm_settings={"ppo": {"num_epochs": 2}})

    def test_an_unselected_block_is_still_checked(self):
        with pytest.raises(ValueError, match="IMPALAConfig"):
            _cfg(algorithm="appo", algorithm_settings={"impala": {"nope": 1}})

    def test_appo_may_set_its_own_epochs(self):
        assert _cfg(algorithm="appo", algorithm_settings={"appo": {"num_epochs": 2}})

    def test_an_encoder_with_its_own_learner_trains_only_under_ppo(self, monkeypatch):
        from gym_continuousDoubleAuction.train.model import encoders

        monkeypatch.setitem(encoders.ENCODER_LEARNER_CLASSES, "mlp", ("x", "Y"))
        with pytest.raises(ValueError, match="trains only under algorithm 'ppo'"):
            _cfg(algorithm="impala")

    def test_an_encoders_own_module_class_is_refused_under_appo(self):
        class Custom(CDAPPOTorchRLModule):
            pass

        with pytest.raises(ValueError, match="brings its own PPO module"):
            algorithms.module_class("appo", Custom)
        assert algorithms.module_class("ppo", Custom) is Custom


class TestResumesAreGuarded:
    def test_the_algorithm_is_unrestorable(self):
        assert "algorithm" in UNRESTORABLE_CONFIG_KEYS
        assert PRE_FEATURE_BEHAVIOUR["algorithm"] == "ppo"

    @pytest.mark.parametrize("name", algorithms.ALGORITHMS)
    def test_the_fingerprint_names_the_config_class(self, name):
        config, _cb = build_config(_cfg(algorithm=name))
        assert _config_fingerprint(config)["algorithm"] == name

    def test_resuming_a_ppo_checkpoint_as_appo_raises(self):
        ppo, _ = build_config(_cfg())
        appo, _ = build_config(_cfg(algorithm="appo"))
        with pytest.raises(ValueError, match="algorithm: checkpoint has 'ppo'"):
            _check_restored_config(ppo, appo)


DUMMY = textwrap.dedent(
    """
    from gym_continuousDoubleAuction.train.extensions import Extension

    PPO_ONLY = Extension(name="ppoonly", version="0.1.0")
    ANY = Extension(name="anyalgo", version="0.1.0", algorithms=("ppo", "appo", "impala"))
    """
)


@pytest.fixture
def two_extensions(tmp_path, monkeypatch):
    (tmp_path / "cda_algo_ext.py").write_text(DUMMY)
    for name, attr in (("ppoonly", "PPO_ONLY"), ("anyalgo", "ANY")):
        dist = tmp_path / f"cda_algo_ext_{name}-0.1.0.dist-info"
        dist.mkdir()
        (dist / "METADATA").write_text(
            f"Metadata-Version: 2.1\nName: cda-algo-ext-{name}\nVersion: 0.1.0\n"
        )
        (dist / "entry_points.txt").write_text(
            f"[{extensions.ENTRY_POINT_GROUP}]\n{name} = cda_algo_ext:{attr}\n"
        )
    monkeypatch.syspath_prepend(str(tmp_path))
    extensions.available.cache_clear()
    yield
    extensions.available.cache_clear()


class TestExtensionsOptIn:
    def test_an_extension_is_ppo_only_by_default(self):
        assert extensions.Extension(name="x", version="0").algorithms == ("ppo",)

    def test_a_ppo_only_extension_is_refused_under_appo(self, two_extensions):
        with pytest.raises(ValueError, match="works under algorithm \\['ppo'\\]"):
            _cfg(algorithm="appo", extensions_enabled=["ppoonly"])

    def test_a_ppo_only_extension_runs_under_ppo(self, two_extensions):
        assert _cfg(extensions_enabled=["ppoonly"])

    def test_one_that_lists_appo_runs_under_it(self, two_extensions):
        assert _cfg(algorithm="appo", extensions_enabled=["anyalgo"])


class TestInitWeightsIsChecked:
    def test_empty_by_default(self):
        assert TrainConfig().init_weights_from == {}

    def test_a_module_that_is_not_trainable_raises(self, tmp_path):
        with pytest.raises(ValueError, match="not trainable modules"):
            _cfg(init_weights_from={"policy_3": str(tmp_path)})

    def test_a_missing_directory_raises(self, tmp_path):
        with pytest.raises(ValueError, match="no saved module directory"):
            _cfg(init_weights_from={"policy_0": str(tmp_path / "nope")})

    def test_an_existing_directory_is_accepted(self, tmp_path):
        assert _cfg(init_weights_from={"policy_0": str(tmp_path)})
