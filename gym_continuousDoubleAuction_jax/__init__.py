"""gym-CDA in JAX: the same behavior and file structure, as pure functions on array state.

The plan is packages/cda_selfplay/docs/parity_plan.md. Money is int64 (envs/account/money.py),
so this package turns on JAX's 64-bit mode when it is imported. That is a process-wide setting:
code that assumes float32 defaults, such as `cda_selfplay`, should not be imported beside it.
"""

import jax

jax.config.update("jax_enable_x64", True)
