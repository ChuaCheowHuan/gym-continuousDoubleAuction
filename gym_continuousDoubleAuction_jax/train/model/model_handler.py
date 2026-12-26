"""The trainable policy: the counterpart of gym-CDA's `train/model/model_handler.py` for the default
`mlp` encoder, which is RLlib's stock `DefaultModelConfig` module.

That module is an actor encoder and a critic encoder (separate MLPs of `fcnet_hiddens` with
`fcnet_activation` between layers, or one shared trunk when `vf_share_layers`), a policy head (one
linear layer to the flat action logits) and a value head (one linear layer to a scalar). The
action mask is applied to the category logits after the head. Layers start as torch's `nn.Linear`
does (uniform in +/- 1/sqrt(fan_in), weights and biases), as RLlib's do.

Parameters are a plain pytree, `Linear = {"w": [in, out], "b": [out]}`, so they `jit`, `vmap` and
differentiate as they are, and an `optax` optimizer takes them directly. A torch layer's weight is
`[out, in]`; `from_torch` transposes it.
"""

from typing import NamedTuple, Optional, Sequence

import jax
import jax.numpy as jnp

from ... import config_loader
from ...envs import layout_version
from . import action_dist as ad
from . import action_mask as am

ACTIVATIONS = {
    "tanh": jnp.tanh,
    "relu": jax.nn.relu,
    "silu": jax.nn.silu,
    "swish": jax.nn.silu,
    "linear": lambda x: x,
}


class ModelConfig(NamedTuple):
    obs_dim: int
    heads: ad.AnyHeads  # `action_dist.Heads` (gym-CDA's action) or `ResearchHeads`
    fcnet_hiddens: tuple
    fcnet_activation: str
    vf_share_layers: bool

    @property
    def category_n(self) -> int:
        # only gym-CDA's heads carry the mask, over their first head
        return self.heads.category if isinstance(self.heads, ad.Heads) and self.heads.masked else 0


def model_config(
    obs_dim,
    fcnet_hiddens=None,
    fcnet_activation=None,
    vf_share_layers=None,
    sizes=None,
    kind="gym",
    size_dist=None,
    size_map=None,
):
    """The network's shape from `train_config.json` -> `ppo` (what gym-CDA's `default_model_config`
    reads) and the size head from `tunable_constants.json` -> `jax_policy`, any of which an argument
    overrides (`size_dist="gaussian"` is RLlib's head, for a comparison with an RLlib module)."""
    ppo = config_loader.group("train_config.json", "ppo")
    hiddens = tuple(
        int(h) for h in (ppo["fcnet_hiddens"] if fcnet_hiddens is None else fcnet_hiddens)
    )
    act = ppo["fcnet_activation"] if fcnet_activation is None else fcnet_activation
    if act not in ACTIVATIONS:
        raise ValueError(f"fcnet_activation must be one of {sorted(ACTIVATIONS)}; got {act!r}.")
    share = bool(ppo["vf_share_layers"] if vf_share_layers is None else vf_share_layers)
    if sizes is None and kind != "gym":
        raise ValueError(
            f"the {kind!r} action has no default head sizes; pass sizes (the env's `action_heads`)"
        )
    sizes = layout_version.action_head_sizes() if sizes is None else sizes
    policy = config_loader.constants("jax_policy")
    size = dict(
        size_dist=str(policy["size_distribution"] if size_dist is None else size_dist),
        size_map=str(policy["size_mapping"] if size_map is None else size_map),
        size_eps=float(policy["size_eps"]),
    )
    if size["size_dist"] not in ("gaussian", "beta") or size["size_map"] not in ("log", "linear"):
        raise ValueError(
            f"jax_policy: size_distribution gaussian|beta, size_mapping log|linear; got {size}"
        )
    heads = ad.heads_from_sizes(sizes, kind, **({} if kind != "gym" else size))
    return ModelConfig(int(obs_dim), heads, hiddens, act, share)


def _linear(key, n_in, n_out):
    kw, kb = jax.random.split(key)
    bound = 1.0 / jnp.sqrt(n_in)
    return {
        "w": jax.random.uniform(kw, (n_in, n_out), jnp.float32, -bound, bound),
        "b": jax.random.uniform(kb, (n_out,), jnp.float32, -bound, bound),
    }


def _mlp(key, n_in, hiddens: Sequence[int]):
    layers, keys = [], jax.random.split(key, max(len(hiddens), 1))
    for k, h in zip(keys, hiddens):
        layers.append(_linear(k, n_in, h))
        n_in = h
    return layers


def init(cfg: ModelConfig, key):
    """Fresh parameters."""
    k = jax.random.split(key, 4)
    width = cfg.fcnet_hiddens[-1]
    params = {
        "pi": _linear(k[2], width, cfg.heads.n_logits),
        "vf": _linear(k[3], width, 1),
    }
    if cfg.vf_share_layers:
        params["encoder"] = _mlp(k[0], cfg.obs_dim, cfg.fcnet_hiddens)
    else:
        params["actor"] = _mlp(k[0], cfg.obs_dim, cfg.fcnet_hiddens)
        params["critic"] = _mlp(k[1], cfg.obs_dim, cfg.fcnet_hiddens)
    return params


def _run(layers, x, act):
    for layer in layers:
        x = act(x @ layer["w"] + layer["b"])
    return x


def _head(layer, x):
    return x @ layer["w"] + layer["b"]


def logits(cfg: ModelConfig, params, obs):
    """The masked action logits for `obs` (any leading batch shape)."""
    act = ACTIVATIONS[cfg.fcnet_activation]
    trunk = params["encoder"] if cfg.vf_share_layers else params["actor"]
    raw = _head(params["pi"], _run(trunk, obs, act))
    return am.masked_logits(raw, obs, cfg.category_n) if cfg.heads.masked else raw


def value(cfg: ModelConfig, params, obs):
    """The value estimate for `obs`."""
    act = ACTIVATIONS[cfg.fcnet_activation]
    trunk = params["encoder"] if cfg.vf_share_layers else params["critic"]
    return _head(params["vf"], _run(trunk, obs, act))[..., 0]


def forward(cfg: ModelConfig, params, obs):
    """(masked logits, value), sharing the trunk's pass when it is shared."""
    act = ACTIVATIONS[cfg.fcnet_activation]
    if cfg.vf_share_layers:
        h = _run(params["encoder"], obs, act)
        h_pi = h_vf = h
    else:
        h_pi, h_vf = _run(params["actor"], obs, act), _run(params["critic"], obs, act)
    raw = _head(params["pi"], h_pi)
    masked = am.masked_logits(raw, obs, cfg.category_n) if cfg.heads.masked else raw
    return masked, _head(params["vf"], h_vf)[..., 0]


def act(cfg: ModelConfig, params, obs, key, deterministic: Optional[bool] = False):
    """An action for `obs`, its log-probability and the value: sampled, or the mode."""
    lg, v = forward(cfg, params, obs)
    action = ad.mode(lg, cfg.heads) if deterministic else ad.sample(key, lg, cfg.heads)
    return action, ad.logp(lg, action, cfg.heads), v


def from_torch(cfg: ModelConfig, module):
    """The parameters of a gym-CDA RLlib module (default `mlp` encoder), as this network's."""

    def lin(layer):
        return {
            "w": jnp.asarray(layer.weight.detach().numpy().T),
            "b": jnp.asarray(layer.bias.detach().numpy()),
        }

    def trunk(mlp):
        return [lin(m) for m in mlp if hasattr(m, "weight")]

    enc = module.encoder
    params = {"pi": lin(module.pi.net.mlp[0]), "vf": lin(module.vf.net.mlp[0])}
    if cfg.vf_share_layers:
        params["encoder"] = trunk(enc.encoder.net.mlp)
    else:
        params["actor"] = trunk(enc.actor_encoder.net.mlp)
        params["critic"] = trunk(enc.critic_encoder.net.mlp)
    return params
