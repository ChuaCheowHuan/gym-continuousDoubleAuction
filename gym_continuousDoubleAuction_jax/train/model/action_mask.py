"""Apply the observation's action mask to the policy's category logits: the counterpart of gym-CDA's
`train/model/action_mask.py`.

The env writes, into the last `category_n` entries of each agent's private block, which of the
action categories the agent can take on the coming step. Masking adds a large negative number to
the logit of every impossible category, so the categorical puts no mass on it: sampling never draws
it, the log-probability of a drawn action is unchanged, and the entropy counts only the live
categories. The constant is finite, not `-inf`, so a softmax over a row can never be NaN.

The mask is at a fixed offset from the END of the observation (the private block is last, and the
mask is the last thing in it), and the category logits are the first `category_n` of the policy
output (the action Dict's first component), so neither slice depends on the book mode or on a
recent-trade block. `test_policy` pins both against gym-CDA's own derivation.
"""

import jax.numpy as jnp

MASK_LOGIT = -1.0e9


def masked_logits(logits, obs, category_n):
    """`logits` with `MASK_LOGIT` added to the category logits where the observation's mask is 0."""
    mask = obs[..., -category_n:].astype(logits.dtype)
    penalty = (1.0 - mask) * MASK_LOGIT
    return logits.at[..., :category_n].add(penalty)


__all__ = ["MASK_LOGIT", "masked_logits", "jnp"]
