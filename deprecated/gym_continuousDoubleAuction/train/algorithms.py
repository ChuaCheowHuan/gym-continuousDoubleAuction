"""The `algorithm` menu: which RLlib algorithm trains the league (docs/32).

`train_config.json` -> `algorithm.algorithm` picks one of `ALGORITHMS`; `ppo`
is the default and builds exactly what `build_config` built before the menu
existed. Each algorithm gets the same additions on top of RLlib's own:

* a Learner with the MoE load-balancing term and the `_policy_value_loss` seam
  (`moe_learner.CDALossMixin`), so tuned Adam and extensions compose over it;
* a module that applies the action mask (`CDAPPOTorchRLModule`, or the APPO
  version with target networks, `vtrace_learner.CDAAPPOTorchRLModule`);
* the league callback, checkpointing and every env setting, unchanged.

`sac` is the exception to the first item: a hybrid-action SAC
(`sac_learner`, docs/32 section 6) with its own module and Q-learning loss, no
MoE term and no seam, trained on the `mlp` encoder only.

`algorithm.algorithm_settings[<name>]` passes extra keyword arguments to that
algorithm's `.training(...)`. A key it does not accept is refused here, at
config time; a key gym-CDA already sets from another group (`lr`, `gamma`, the
entropy schedule, the batch size, and PPO's `num_epochs`, `lambda_` and
`minibatch_size`) is refused too, so a value has one source. Settings for an
algorithm that is not selected are ignored.

What does not carry over: an encoder that brings its own PPO Learner or module
(`jepa`) trains only under `ppo`, and an extension trains under the
algorithms its `Extension.algorithms` lists (`ppo` only unless it says so).
"""

from __future__ import annotations

import importlib
import inspect
from typing import Any, Dict, Mapping, Tuple

#: Every selectable algorithm, in menu order.
ALGORITHMS: Tuple[str, ...] = ("ppo", "appo", "impala", "sac")

#: name -> (module, AlgorithmConfig class), imported on demand.
_CONFIG_CLASSES = {
    "ppo": ("ray.rllib.algorithms.ppo", "PPOConfig"),
    "appo": ("ray.rllib.algorithms.appo", "APPOConfig"),
    "impala": ("ray.rllib.algorithms.impala", "IMPALAConfig"),
    "sac": ("gym_continuousDoubleAuction.train.model.sac_learner", "CDASACConfig"),
}

_MOE = "gym_continuousDoubleAuction.train.model.moe_learner"
_VTRACE = "gym_continuousDoubleAuction.train.model.vtrace_learner"
_SAC = "gym_continuousDoubleAuction.train.model.sac_learner"

#: name -> the Learner every encoder without its own Learner trains with.
_LEARNERS = {
    "ppo": (_MOE, "CDAPPOTorchLearner"),
    "appo": (_VTRACE, "CDAAPPOTorchLearner"),
    "impala": (_VTRACE, "CDAIMPALATorchLearner"),
    "sac": (_SAC, "CDASACTorchLearner"),
}

#: name -> the module class `CDAPPOTorchRLModule` becomes under it. IMPALA needs
#: only the value function, which the PPO module has.
_MODULES = {
    "ppo": (_MOE, "CDAPPOTorchRLModule"),
    "appo": (_VTRACE, "CDAAPPOTorchRLModule"),
    "impala": (_MOE, "CDAPPOTorchRLModule"),
    "sac": (_SAC, "CDASACTorchRLModule"),
}

#: Algorithms with a policy-gradient loss: they take the entropy bonus and the
#: MoE / `_policy_value_loss` seam. SAC learns its own entropy temperature and has
#: a Q-learning loss, so `entropy_coeff` is not passed to it.
POLICY_GRADIENT = frozenset({"ppo", "appo", "impala"})

#: Keys an `algorithm_settings` block may hold that go to `.env_runners()` rather
#: than `.training()`. SAC samples `rollout_fragment_length` steps per env between
#: updates; RLlib's "auto" is its n_step, one step.
ENV_RUNNER_KEYS = frozenset({"rollout_fragment_length"})

#: SAC's learning rates. A block that leaves one out gets the run's `lr`.
SAC_LR_KEYS = ("actor_lr", "critic_lr")

#: `.training()` arguments `build_config` sets from other config groups, for every
#: algorithm: a second source for one of them would be ignored or would win silently.
OWNED_TRAINING_KEYS = frozenset(
    {
        "lr",
        "gamma",
        "entropy_coeff",
        "train_batch_size_per_learner",
        "train_batch_size",
        "learner_class",
        "learner_config_dict",
        "learner_connector",
    }
)

#: Further keys PPO takes from the `ppo` group.
OWNED_PPO_KEYS = frozenset({"num_epochs", "lambda_", "minibatch_size"})


def _resolve(path: Tuple[str, str]):
    module, attribute = path
    return getattr(importlib.import_module(module), attribute)


def check_algorithm(name: str) -> str:
    """`name`, if it is on the menu; raises naming the menu otherwise."""
    if name not in ALGORITHMS:
        raise ValueError(f"algorithm must be one of {list(ALGORITHMS)}; got {name!r}.")
    return name


def config_class(name: str):
    """The RLlib AlgorithmConfig class for `name`."""
    return _resolve(_CONFIG_CLASSES[check_algorithm(name)])


def base_learner(name: str):
    """The gym-CDA Learner for `name`, before any encoder or extension Learner."""
    return _resolve(_LEARNERS[check_algorithm(name)])


def module_class(name: str, ppo_class):
    """The module class a trainable spec built for PPO takes under `name`.

    `ppo_class` is what `model_handler` chose: `CDAPPOTorchRLModule` unless the
    encoder named its own. Under PPO it is returned unchanged.

    Raises:
        ValueError: the encoder's own module class is not `CDAPPOTorchRLModule`
            and `name` needs another (APPO's target networks).
    """
    check_algorithm(name)
    ppo_default = _resolve(_MODULES["ppo"])
    if name == "ppo" or ppo_class is None:
        return ppo_class
    if ppo_class is not ppo_default:
        raise ValueError(
            f"algorithm {name!r} cannot train {ppo_class.__name__}: that encoder brings "
            "its own PPO module. Use algorithm 'ppo' with it."
        )
    return _resolve(_MODULES[name])


def accepted_training_keys(name: str) -> frozenset:
    """Every keyword `config_class(name).training` accepts, through its MRO."""
    keys = set()
    for klass in config_class(name).__mro__:
        fn = klass.__dict__.get("training")
        if fn is None:
            continue
        keys.update(
            p
            for p, param in inspect.signature(fn).parameters.items()
            if p != "self" and param.kind is not inspect.Parameter.VAR_KEYWORD
        )
    return frozenset(keys)


def owned_keys(name: str) -> frozenset:
    """The `.training()` keys `build_config` sets itself under `name`."""
    return OWNED_TRAINING_KEYS | (OWNED_PPO_KEYS if name == "ppo" else frozenset())


def validate_settings(name: str, all_settings: Mapping[str, Any]) -> Dict[str, Any]:
    """Check `algorithm_settings` and return the selected algorithm's block.

    Every block is checked, not only the selected one, so a typo in an
    algorithm a sweep will select later fails now. Null values mean "RLlib's
    default" and are dropped.

    Raises:
        ValueError: an unknown algorithm name, a key that algorithm's
            `.training()` does not accept, or a key gym-CDA sets elsewhere.
    """
    check_algorithm(name)
    unknown = sorted(set(all_settings) - set(ALGORITHMS))
    if unknown:
        raise ValueError(
            f"algorithm_settings names {unknown}, which are not algorithms. "
            f"Valid: {list(ALGORITHMS)}."
        )
    for algo, block in all_settings.items():
        block = dict(block or {})
        owned = sorted(set(block) & owned_keys(algo))
        if owned:
            raise ValueError(
                f"algorithm_settings[{algo!r}] sets {owned}, which gym-CDA already sets "
                "from another group (docs/32 section 2). Set them there."
            )
        bad = sorted(set(block) - accepted_training_keys(algo) - ENV_RUNNER_KEYS)
        if bad:
            raise ValueError(
                f"algorithm_settings[{algo!r}]: {bad} are not arguments of "
                f"{config_class(algo).__name__}.training()."
            )
    return {k: v for k, v in dict(all_settings.get(name) or {}).items() if v is not None}


def split_settings(settings: Mapping[str, Any]) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """A validated block as `(training kwargs, env_runners kwargs)`."""
    training = {k: v for k, v in settings.items() if k not in ENV_RUNNER_KEYS}
    runners = {k: v for k, v in settings.items() if k in ENV_RUNNER_KEYS}
    return training, runners


def sac_learning_rates(settings: Mapping[str, Any], lr) -> Dict[str, Any]:
    """SAC's `.training()` learning rates: RLlib refuses a set `lr` under SAC, so it
    becomes None and each of `actor_lr` and `critic_lr` the block does not set
    takes the run's `lr`. `alpha_lr` stays the block's or RLlib's."""
    out: Dict[str, Any] = {"lr": None}
    for key in SAC_LR_KEYS:
        out[key] = settings.get(key, lr)
    return out


def name_of(config) -> str:
    """Which menu entry an AlgorithmConfig is, from its class.

    Exact class first, then the MRO in menu order, so APPOConfig (an
    IMPALAConfig subclass) reads as `appo`. A config of none of them - only a
    test double - reads as `ppo`, which is what every checkpoint written before
    the menu was.
    """
    for name in ALGORITHMS:
        if type(config) is config_class(name):
            return name
    for name in ALGORITHMS:
        if isinstance(config, config_class(name)):
            return name
    return "ppo"


def check_init_weights(mapping: Mapping[str, str], num_trained_agents: int) -> None:
    """Refuse an `init_weights_from` naming a module that is not trainable, or no directory.

    Checked when the config is built, so a typo fails before an algorithm is.
    """
    import os

    from gym_continuousDoubleAuction.train.policy.policy_handler import trainable_policy_ids

    trainable = set(trainable_policy_ids(num_trained_agents))
    unknown = sorted(set(mapping) - trainable)
    if unknown:
        raise ValueError(
            f"init_weights_from names {unknown}, which are not trainable modules "
            f"({sorted(trainable)})."
        )
    missing = sorted(pid for pid, path in mapping.items() if not os.path.isdir(str(path)))
    if missing:
        raise ValueError(
            f"init_weights_from: no saved module directory for {missing} "
            f"({[mapping[m] for m in missing]})."
        )


def load_initial_weights(algo, mapping: Mapping[str, str]) -> None:
    """Load each saved module's whole state into a freshly built run (docs/32 section 5).

    Into the Learner, then pushed to every EnvRunner without a weights sequence
    number, the league's champion route (`callbk/league.py`), so the sampler acts
    with the loaded weights from the first step. A module with target networks
    (APPO) has them set to the loaded online networks, rather than to the source
    file's targets, so V-trace starts from the policy being trained.

    Raises:
        RuntimeError: a source does not fit its module (another class or shape).
    """
    if not mapping:
        return
    from ray.rllib.core import COMPONENT_LEARNER, COMPONENT_RL_MODULE
    from ray.rllib.core.rl_module.apis.target_network_api import TargetNetworkAPI
    from ray.rllib.core.rl_module.rl_module import RLModule

    states = {}
    for pid, path in mapping.items():
        source = RLModule.from_checkpoint(path)
        states[pid] = source.get_state()
    try:
        algo.learner_group.set_state({COMPONENT_LEARNER: {COMPONENT_RL_MODULE: states}})
    except Exception as exc:
        raise RuntimeError(
            f"init_weights_from: a saved module does not fit this run's module "
            f"({type(exc).__name__}: {exc}). The source must have the same algorithm, "
            "encoder and settings."
        ) from exc

    pids = list(mapping)

    def sync_targets(learner):
        for pid in pids:
            module = learner.module[pid].unwrapped()
            if isinstance(module, TargetNetworkAPI):
                for online, target in module.get_target_network_pairs():
                    target.load_state_dict(online.state_dict())

    algo.learner_group.foreach_learner(sync_targets)
    weights = algo.learner_group.get_state(
        components=[f"{COMPONENT_LEARNER}/{COMPONENT_RL_MODULE}/{pid}" for pid in pids],
        inference_only=True,
    )[COMPONENT_LEARNER][COMPONENT_RL_MODULE]
    algo.env_runner_group.foreach_env_runner(
        lambda runner: runner.set_state({COMPONENT_RL_MODULE: weights}),
        local_env_runner=True,
    )
