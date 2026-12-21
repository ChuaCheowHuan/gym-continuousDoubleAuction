# Divergence register: where the JAX version differs from gym-CDA

The rule is in [parity_plan.md](../../packages/cda_selfplay/docs/parity_plan.md) section 8: every place this package behaves differently from gym-CDA is recorded here with the reason, and a test pins it. A difference that a differential test finds and that is not in this table is a bug until it is entered or fixed. Each phase adds its entries before it merges.

Marks: (measured) = from a run or test; (expected) = foreseen, to be confirmed by the phase that reaches it.

| # | Component | gym-CDA | JAX version | Why | Effect | Pinned by | Status |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | Random draws | numpy's generator | JAX's generator; every draw is an explicit argument of the step | JAX has its own generator and a step must be pure | Seeds do not give the same stream; a differential test passes the draws in, so the step itself is equal | (expected) Phase 3 differential tests | open |
| 2 | Division in money | `Decimal` at 28 digits (pro-rata liquidation shares, ratios) | Integer division with a written rounding rule | Money is `int64` ([money.py](../envs/account/money.py)) | At most one money unit (10^-8 tick-contract) | (expected) Phase 2 and 3 | open |
| 3 | Money range | `Decimal`, unbounded | `int64`, starting cash under 2^62 units (about 4.6 x 10^10 tick-contracts) | The scale accepted for exact integers | A larger starting cash is refused at load | `test_money.py::test_a_starting_cash_that_could_overflow_is_refused` | accepted |
| 4 | Fee rate decimals | any `Decimal` | at most 4 decimals in basis points | Same scale | A finer rate is refused at load, never rounded | `test_money.py::test_a_fee_rate_with_more_decimals_than_the_scale_holds_is_refused` | accepted |
| 5 | 64-bit mode | not applicable | the package turns JAX's 64-bit mode on when imported, process-wide | `int64` money needs it | Code that assumes float32 defaults (`cda_selfplay`) must not be imported in the same process; cost in [phase0.md](phase0.md) | `test_money.py::test_money_arrays_are_int64` | accepted |
| 6 | RLlib callbacks, connectors, env runners, checkpoint format | provided by RLlib | replaced by plain hooks, pure transforms, `vmap` batching and the package's own format; the layout stamp is kept | RLlib-only features are not ported unless needed ([plan](../../packages/cda_selfplay/docs/parity_plan.md) section 8) | (expected) Phase 5 | (expected) Phase 5 | open |
| 7 | GPU platform | CPU or CUDA under any OS RLlib supports | CUDA JAX runs under WSL2 only on this machine | JAX's CUDA support | none on results | not a test | accepted |
