"""The action distribution: the counterpart of gym-CDA's RLlib `TorchMultiDistribution` over the
action Dict.

The policy's output is one flat vector of logits: the four discrete heads in the Dict's order
(`category`, `order_slot`, `price`, `price_offset`), then the `size` head's mean and log standard
deviation (a diagonal Gaussian over one value). The log-probability of an action is the sum over
heads, and so is the entropy, as RLlib's does. The size is the raw Gaussian sample: the env clips it
to `[size_low, size_high]`, which is outside the log-probability.

Functions work on any leading batch shape.
"""

from typing import Dict, NamedTuple, Tuple

import jax
import jax.numpy as jnp

DISCRETE_HEADS = ("category", "order_slot", "price", "price_offset")
HEADS = DISCRETE_HEADS + ("size",)


class Heads(NamedTuple):
    """How wide each head is (a size head takes two logits: mean and log standard deviation)."""

    category: int
    order_slot: int
    price: int
    price_offset: int

    @property
    def n_logits(self) -> int:
        return sum(self) + 2

    def slices(self) -> Dict[str, Tuple[int, int]]:
        out, at = {}, 0
        for name in DISCRETE_HEADS:
            out[name] = (at, at + getattr(self, name))
            at += getattr(self, name)
        out["size"] = (at, at + 2)
        return out


def heads_from_sizes(sizes: dict) -> Heads:
    """The head widths from `layout_version.action_head_sizes()`."""
    return Heads(*(int(sizes[n]) for n in DISCRETE_HEADS))


def split(logits, heads: Heads):
    """The logits of each head: the discrete ones whole, the size head as (mean, log_std)."""
    out = {n: logits[..., a:b] for n, (a, b) in heads.slices().items() if n != "size"}
    a, b = heads.slices()["size"]
    out["size"] = (logits[..., a], logits[..., a + 1])
    return out


def sample(key, logits, heads: Heads):
    """One action per leading index: integers for the discrete heads, the raw Gaussian for size."""
    parts = split(logits, heads)
    keys = jax.random.split(key, len(HEADS))
    act = {
        n: jax.random.categorical(k, parts[n], axis=-1) for n, k in zip(DISCRETE_HEADS, keys[:-1])
    }
    mean, log_std = parts["size"]
    act["size"] = mean + jnp.exp(log_std) * jax.random.normal(keys[-1], mean.shape, mean.dtype)
    return act


def mode(logits, heads: Heads):
    """The deterministic action: the most likely code of each discrete head, the mean of size."""
    parts = split(logits, heads)
    act = {n: jnp.argmax(parts[n], axis=-1) for n in DISCRETE_HEADS}
    act["size"] = parts["size"][0]
    return act


def logp(logits, action: dict, heads: Heads):
    """The log-probability of `action`, summed over heads."""
    parts = split(logits, heads)
    total = 0.0
    for n in DISCRETE_HEADS:
        lp = jax.nn.log_softmax(parts[n], axis=-1)
        total = total + jnp.take_along_axis(lp, action[n][..., None].astype(jnp.int32), -1)[..., 0]
    mean, log_std = parts["size"]
    z = (action["size"] - mean) / jnp.exp(log_std)
    return total + (-0.5 * z * z - log_std - 0.5 * jnp.log(2.0 * jnp.pi))


def entropy(logits, heads: Heads):
    """The entropy, summed over heads."""
    parts = split(logits, heads)
    total = 0.0
    for n in DISCRETE_HEADS:
        lp = jax.nn.log_softmax(parts[n], axis=-1)
        p = jnp.exp(lp)
        total = total - jnp.sum(jnp.where(p > 0, p * lp, 0.0), axis=-1)
    _, log_std = parts["size"]
    return total + (0.5 + 0.5 * jnp.log(2.0 * jnp.pi) + log_std)


def kl(logits_p, logits_q, heads: Heads):
    """KL(p || q) summed over heads, p and q given by their logits: RLlib's `prev.kl(curr)`. A
    category p gives no mass contributes nothing."""
    p, q = split(logits_p, heads), split(logits_q, heads)
    total = 0.0
    for n in DISCRETE_HEADS:
        lp = jax.nn.log_softmax(p[n], axis=-1)
        lq = jax.nn.log_softmax(q[n], axis=-1)
        pr = jnp.exp(lp)
        total = total + jnp.sum(jnp.where(pr > 0, pr * (lp - lq), 0.0), axis=-1)
    mp, sp = p["size"]
    mq, sq = q["size"]
    var_p, var_q = jnp.exp(2.0 * sp), jnp.exp(2.0 * sq)
    return total + (sq - sp + (var_p + (mp - mq) ** 2) / (2.0 * var_q) - 0.5)
