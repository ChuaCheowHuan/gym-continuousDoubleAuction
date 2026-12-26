"""The action distribution: the counterpart of gym-CDA's RLlib `TorchMultiDistribution` over the
action Dict.

The policy's output is one flat vector of logits: the four discrete heads in the Dict's order
(`category`, `order_slot`, `price`, `price_offset`), then two for the `size` head. With
`size_dist` "gaussian" (RLlib's) they are the mean and log standard deviation of a diagonal
Gaussian, whose raw sample the env clips to `[size_low, size_high]`, outside the log-probability.
With "beta" (the default, issues #516-#518) they are the raw `alpha` and `beta` of a Beta on (0, 1),
each `1 + softplus`, so every draw is a legal size and the entropy is bounded; `rollout.size_fraction`
turns the draw into the env's fraction. The log-probability of an action is the sum over heads, and
so is the entropy, as RLlib's does.

Functions work on any leading batch shape.
"""

from typing import Dict, NamedTuple, Tuple, TypeGuard, Union

import jax
import jax.numpy as jnp
from jax.scipy.special import betaln, digamma

DISCRETE_HEADS = ("category", "order_slot", "price", "price_offset")
HEADS = DISCRETE_HEADS + ("size",)
RESEARCH_HEADS = ("target", "bid_offset", "ask_offset")


class Heads(NamedTuple):
    """How wide each head is (a size head takes two logits: mean and log standard deviation)."""

    category: int
    order_slot: int
    price: int
    price_offset: int
    #: the size head (`config/tunable_constants.json` -> `jax_policy`): "gaussian" or "beta", the Beta draw's mapping
    #: to an order ("log" or "linear"), and the clamp of a stored draw for its log-probability
    size_dist: str = "gaussian"
    size_map: str = "linear"
    size_eps: float = 1e-6

    #: The discrete heads in order, whether there is a continuous `size` head, and whether the observation's action mask
    #: applies to the first head (gym-CDA's action space has all three; see `ResearchHeads` for one that has none).
    @property
    def discrete(self) -> Tuple[str, ...]:
        return DISCRETE_HEADS

    @property
    def has_size(self) -> bool:
        return True

    @property
    def masked(self) -> bool:
        return True

    @property
    def n_logits(self) -> int:
        return sum(getattr(self, n) for n in self.discrete) + 2

    def slices(self) -> Dict[str, Tuple[int, int]]:
        return _slices(self)


class ResearchHeads(NamedTuple):
    """The research market's three-head action (`envs/research/action.py`): a target position, a bid offset and an ask offset,
    all categorical, with no continuous head and no action mask."""

    target: int
    bid_offset: int
    ask_offset: int

    @property
    def discrete(self) -> Tuple[str, ...]:
        return RESEARCH_HEADS

    @property
    def has_size(self) -> bool:
        return False

    @property
    def masked(self) -> bool:
        return False

    @property
    def n_logits(self) -> int:
        return sum(self)

    def slices(self) -> Dict[str, Tuple[int, int]]:
        return _slices(self)


#: Either action's heads: what every function below takes.
AnyHeads = Union[Heads, ResearchHeads]


def _slices(heads: AnyHeads) -> Dict[str, Tuple[int, int]]:
    out, at = {}, 0
    for name in heads.discrete:
        out[name] = (at, at + getattr(heads, name))
        at += getattr(heads, name)
    if heads.has_size:
        out["size"] = (at, at + 2)
    return out


def heads_from_sizes(sizes: dict, kind: str = "gym", **size):
    """The head widths from `layout_version.action_head_sizes()` (`kind` "gym"), or from the research action's sizes (`kind`
    "research"). `size` sets the gym heads' size head (`size_dist`, `size_map`, `size_eps`)."""
    if kind == "research":
        return ResearchHeads(*(int(sizes[n]) for n in RESEARCH_HEADS))
    category, order_slot, price, price_offset = (int(sizes[n]) for n in DISCRETE_HEADS)
    return Heads(category, order_slot, price, price_offset, **size)


def _beta_ab(parts):
    """The Beta's (alpha, beta) from the size head's two raw outputs: each 1 + softplus, so the
    density is single-peaked and finite at 0 and 1."""
    ra, rb = parts["size"]
    return 1.0 + jax.nn.softplus(ra), 1.0 + jax.nn.softplus(rb)


def is_beta(heads: AnyHeads) -> TypeGuard[Heads]:
    """Whether `heads` has a Beta size head (only gym-CDA's `Heads` has a size head at all)."""
    return getattr(heads, "size_dist", "gaussian") == "beta"


def split(logits, heads: AnyHeads):
    """The logits of each head: the discrete ones whole, the size head as (mean, log_std)."""
    out = {n: logits[..., a:b] for n, (a, b) in heads.slices().items() if n != "size"}
    if heads.has_size:
        a, b = heads.slices()["size"]
        out["size"] = (logits[..., a], logits[..., a + 1])
    return out


def sample(key, logits, heads: AnyHeads):
    """One action per leading index: integers for the discrete heads, the raw Gaussian for size."""
    parts = split(logits, heads)
    keys = jax.random.split(key, len(heads.discrete) + int(heads.has_size))
    act = {n: jax.random.categorical(k, parts[n], axis=-1) for n, k in zip(heads.discrete, keys)}
    if heads.has_size and is_beta(heads):
        a, b = _beta_ab(parts)
        act["size"] = jax.random.beta(keys[-1], a, b, dtype=a.dtype)
    elif heads.has_size:
        mean, log_std = parts["size"]
        act["size"] = mean + jnp.exp(log_std) * jax.random.normal(keys[-1], mean.shape, mean.dtype)
    return act


def mode(logits, heads: AnyHeads):
    """The deterministic action: the most likely code of each discrete head, the mean of size."""
    parts = split(logits, heads)
    act = {n: jnp.argmax(parts[n], axis=-1) for n in heads.discrete}
    if heads.has_size and is_beta(heads):
        a, b = _beta_ab(parts)
        act["size"] = jnp.where(a + b > 2.0 + 1e-6, (a - 1.0) / jnp.maximum(a + b - 2.0, 1e-6), 0.5)
    elif heads.has_size:
        act["size"] = parts["size"][0]
    return act


def logp(logits, action: dict, heads: AnyHeads):
    """The log-probability of `action`, summed over heads."""
    parts = split(logits, heads)
    total: jax.Array | float = 0.0
    for n in heads.discrete:
        lp = jax.nn.log_softmax(parts[n], axis=-1)
        total = total + jnp.take_along_axis(lp, action[n][..., None].astype(jnp.int32), -1)[..., 0]
    if not heads.has_size:
        return total
    if is_beta(heads):
        a, b = _beta_ab(parts)
        u = jnp.clip(action["size"], heads.size_eps, 1.0 - heads.size_eps)
        return total + ((a - 1.0) * jnp.log(u) + (b - 1.0) * jnp.log1p(-u) - betaln(a, b))
    mean, log_std = parts["size"]
    z = (action["size"] - mean) / jnp.exp(log_std)
    return total + (-0.5 * z * z - log_std - 0.5 * jnp.log(2.0 * jnp.pi))


def entropy(logits, heads: AnyHeads):
    """The entropy, summed over heads."""
    parts = split(logits, heads)
    total: jax.Array | float = 0.0
    for n in heads.discrete:
        lp = jax.nn.log_softmax(parts[n], axis=-1)
        p = jnp.exp(lp)
        total = total - jnp.sum(jnp.where(p > 0, p * lp, 0.0), axis=-1)
    if not heads.has_size:
        return total
    if is_beta(heads):
        a, b = _beta_ab(parts)
        return total + (
            betaln(a, b)
            - (a - 1.0) * digamma(a)
            - (b - 1.0) * digamma(b)
            + (a + b - 2.0) * digamma(a + b)
        )
    _, log_std = parts["size"]
    return total + (0.5 + 0.5 * jnp.log(2.0 * jnp.pi) + log_std)


def kl(logits_p, logits_q, heads: AnyHeads):
    """KL(p || q) summed over heads, p and q given by their logits: RLlib's `prev.kl(curr)`. A
    category p gives no mass contributes nothing."""
    p, q = split(logits_p, heads), split(logits_q, heads)
    total: jax.Array | float = 0.0
    for n in heads.discrete:
        lp = jax.nn.log_softmax(p[n], axis=-1)
        lq = jax.nn.log_softmax(q[n], axis=-1)
        pr = jnp.exp(lp)
        total = total + jnp.sum(jnp.where(pr > 0, pr * (lp - lq), 0.0), axis=-1)
    if not heads.has_size:
        return total
    if is_beta(heads):
        ap, bp = _beta_ab(p)
        aq, bq = _beta_ab(q)
        return total + (
            betaln(aq, bq)
            - betaln(ap, bp)
            + (ap - aq) * digamma(ap)
            + (bp - bq) * digamma(bp)
            + (aq - ap + bq - bp) * digamma(ap + bp)
        )
    mp, sp = p["size"]
    mq, sq = q["size"]
    var_p, var_q = jnp.exp(2.0 * sp), jnp.exp(2.0 * sq)
    return total + (sq - sp + (var_p + (mp - mq) ** 2) / (2.0 * var_q) - 0.5)
