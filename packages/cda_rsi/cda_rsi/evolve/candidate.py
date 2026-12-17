"""The `rsi_evolved` gym-CDA extension: runs one evolved candidate inside a training run.

A candidate is one Python file written by the L3 proposer. It may define any of the hooks in
`guard.HOOKS`:

    TRAIN_OVERRIDES = {"lr": 3e-4}                   # gym-CDA training settings
    def reward(agent_id, reward, obs, info): ...     # reward shaping, per agent and step
    def observation(agent_id, obs): ...              # an observation transform, same shape
    class LearnerMixin: ...                          # over gym-CDA's Learner (loss, metrics)
    class ModuleMixin: ...                           # over the trainable RLModule (encoders)

The sandbox (`sandbox.py`) names the file in the environment variable `CDA_RSI_CANDIDATE` of the
training process (Ray's workers inherit it), and the run's settings carry its SHA-256, so a
checkpoint records which candidate trained it and a changed file is refused. The file is checked
by `guard.check_source` again here, before it is executed, so a file edited after the loop
checked it still cannot load.

Loading also installs a socket guard: a connection to anything but the loopback interface
raises, so a candidate cannot reach the network even if the sandbox could not remove it (Ray
itself talks over loopback).
"""

from __future__ import annotations

import hashlib
import ipaddress
import os
import socket
import types
from typing import Any, Dict, Optional

from cda_rsi.evolve import guard

NAME = "rsi_evolved"
VERSION = "0.1.0"
ENV_VAR = "CDA_RSI_CANDIDATE"

DEFAULTS: Dict[str, Any] = {
    # SHA-256 of the candidate file; the run refuses a file that does not match.
    "sha256": "",
}


class NetworkBlocked(PermissionError):
    """A candidate tried to open a connection off the loopback interface."""


def _loopback(address) -> bool:
    if isinstance(address, (str, bytes)):
        return True  # AF_UNIX path
    host = address[0] if isinstance(address, tuple) and address else ""
    if host in ("localhost", ""):
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


_ORIGINAL_CONNECT = socket.socket.connect
_ORIGINAL_CONNECT_EX = socket.socket.connect_ex


def _guarded_connect(self, address):
    if not _loopback(address):
        raise NetworkBlocked(f"candidate sandbox: connection to {address!r} blocked")
    return _ORIGINAL_CONNECT(self, address)


def _guarded_connect_ex(self, address):
    if not _loopback(address):
        raise NetworkBlocked(f"candidate sandbox: connection to {address!r} blocked")
    return _ORIGINAL_CONNECT_EX(self, address)


def block_network() -> None:
    """Refuse non-loopback connections in this process (idempotent)."""
    socket.socket.connect = _guarded_connect  # type: ignore[method-assign]
    socket.socket.connect_ex = _guarded_connect_ex  # type: ignore[method-assign]


def unblock_network() -> None:
    socket.socket.connect = _ORIGINAL_CONNECT  # type: ignore[method-assign]
    socket.socket.connect_ex = _ORIGINAL_CONNECT_EX  # type: ignore[method-assign]


def sha256_file(path: str) -> str:
    with open(path, "rb") as fh:
        return hashlib.sha256(fh.read()).hexdigest()


def load_candidate(path: str, sha256: Optional[str] = None) -> types.ModuleType:
    """Check and execute a candidate file; returns it as a module."""
    with open(path, "rb") as fh:
        raw = fh.read()
    # Hash the bytes, as `sha256_file` does: text mode turns CRLF into LF on Windows (#36).
    if sha256 and hashlib.sha256(raw).hexdigest() != sha256:
        raise ValueError(f"{NAME}: {path} does not match the sha256 the run was given")
    source = raw.decode("utf-8")
    tree = guard.check_source(source)
    guard.literal_overrides(tree)
    block_network()
    module = types.ModuleType("rsi_candidate")
    module.__file__ = path
    exec(compile(tree, path, "exec"), module.__dict__)  # noqa: S102 - checked by guard above
    return module


def validate(settings: Dict[str, Any], train_config) -> None:
    path = os.environ.get(ENV_VAR)
    if not path:
        raise ValueError(f"{NAME}: set {ENV_VAR} to the candidate file (the sandbox does)")
    if not settings.get("sha256"):
        raise ValueError(f"{NAME}: settings need the candidate's sha256")
    if sha256_file(path) != settings["sha256"]:
        raise ValueError(f"{NAME}: {path} does not match settings.sha256")


def _ray_base():
    from ray.rllib.env.multi_agent_env import MultiAgentEnv

    return MultiAgentEnv


def make_wrapper_class(base: type) -> type:
    class CandidateEnv(base):  # type: ignore[misc, valid-type]
        """Applies a candidate's `reward` and `observation` hooks around a gym-CDA env."""

        def __init__(self, env, module):
            super().__init__()
            self.env = env
            self._reward = getattr(module, "reward", None)
            self._observation = getattr(module, "observation", None)
            self.possible_agents = list(env.possible_agents)
            self.agents = list(getattr(env, "agents", self.possible_agents))
            self.observation_spaces = env.observation_spaces
            self.action_spaces = env.action_spaces
            self.observation_space = getattr(env, "observation_space", None)
            self.action_space = getattr(env, "action_space", None)

        def __getattr__(self, name):
            # Delegate what RLlib and gym-CDA read off the env (config, traders...).
            if name == "env":
                raise AttributeError(name)
            return getattr(self.env, name)

        def get_observation_space(self, agent_id):
            return self.env.get_observation_space(agent_id)

        def get_action_space(self, agent_id):
            return self.env.get_action_space(agent_id)

        def _obs(self, obs):
            if self._observation is None:
                return obs
            out = {}
            for a, o in obs.items():
                new = self._observation(a, o)
                if getattr(new, "shape", None) != getattr(o, "shape", None):
                    raise ValueError(f"{NAME}: observation() changed the shape for {a}")
                out[a] = new.astype(o.dtype, copy=False) if hasattr(new, "astype") else new
            return out

        def reset(self, *, seed=None, options=None):
            obs, infos = self.env.reset(seed=seed, options=options)
            self.agents = list(getattr(self.env, "agents", self.possible_agents))
            return self._obs(obs), infos

        def step(self, actions):
            obs, rewards, terms, truncs, infos = self.env.step(actions)
            self.agents = list(getattr(self.env, "agents", self.possible_agents))
            if self._reward is not None:
                rewards = {
                    a: float(self._reward(a, float(r), obs.get(a), infos.get(a, {})))
                    for a, r in rewards.items()
                }
            return self._obs(obs), rewards, terms, truncs, infos

        def close(self):
            if hasattr(self.env, "close"):
                self.env.close()

    return CandidateEnv


def _build() -> Dict[str, Any]:
    """The Extension fields this process's candidate provides."""
    path = os.environ.get(ENV_VAR)
    if not path:
        return {}
    module = load_candidate(path)
    fields: Dict[str, Any] = {}
    if getattr(module, "reward", None) or getattr(module, "observation", None):
        wrapper_cls = None

        def wrap(env, settings, _module=module):
            nonlocal wrapper_cls
            if wrapper_cls is None:
                wrapper_cls = make_wrapper_class(_ray_base())
            return wrapper_cls(env, _module)

        fields["env_wrapper"] = wrap
    if getattr(module, "LearnerMixin", None) is not None:
        fields["learner_mixin"] = module.LearnerMixin
    if getattr(module, "ModuleMixin", None) is not None:
        fields["module_mixin"] = module.ModuleMixin
    algos = getattr(module, "ALGORITHMS", None)
    if algos:
        fields["algorithms"] = tuple(algos)
    elif "learner_mixin" not in fields and "module_mixin" not in fields:
        # An env-only candidate works under every algorithm on gym-CDA's menu.
        fields["algorithms"] = ("ppo", "appo", "impala")
    return fields


def _extension():
    from gym_continuousDoubleAuction.train.extensions import Extension

    fields = _build()
    if "algorithms" in fields and "algorithms" not in Extension.__dataclass_fields__:
        fields.pop("algorithms")
    return Extension(
        name=NAME, version=VERSION, defaults=dict(DEFAULTS), validate=validate, **fields
    )


def __getattr__(name):
    # Built on first access, not at import: listing extensions never runs a candidate.
    if name == "EXTENSION":
        ext = _extension()
        globals()["EXTENSION"] = ext
        return ext
    raise AttributeError(name)
