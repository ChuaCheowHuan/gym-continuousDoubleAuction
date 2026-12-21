# Phase 0: scaffold (2026-12-21)

Phase 0 of [parity_plan.md](../../packages/cda_selfplay/docs/parity_plan.md). Marks: (measured) = from a run on 2026-12-21; (inferred) = reasoning.

## What exists

| Piece | Where | Check |
| --- | --- | --- |
| The package and its config loader, reading the root `config/*.json` through gym-CDA's loader with no copy | `gym_continuousDoubleAuction_jax/`, `config_loader.py` | `test_money.py` |
| The money scale, `jax_money.decimals` = 8, in `config/tunable_constants.json` | [docs/18](../../docs/18_configuration.md) | `test_money.py::test_the_scale_is_read_from_config_not_written_in_code` |
| Exact conversion, fee rate and fee in integers, and the load check | `envs/account/money.py` | 19 tests, among them 600 random fees equal to gym-CDA's `Account._charge_fee` |
| A golden-fixture harness: a generator that runs gym-CDA, a stored fixture, and tests in both directions | `test/golden/`, `test/test_golden_fixtures.py` | 400 fee cases, each equal to the stored value; the fixture equals a fresh gym-CDA run |
| The divergence register | [parity_divergences.md](parity_divergences.md) | seven entries, three of them pinned by tests |

Run the tests with `python -m pytest gym_continuousDoubleAuction_jax/test -q` from the repository root. The package is not in the wheel yet (`setup.py` excludes it).

## What 64-bit money costs

`bench/x64.py` times the operation the ledger repeats on every fill: settle each fill into its seat's cash and position and charge a fee, in a `lax.scan` over 4,096 markets and 1,024 steps with 16 fills each. The baseline is the present float32/int32 market; the other is `int64` money with the fee in integers. RTX 4060, WSL2, JAX 0.12.1 (measured; each run is the best and the median of 21 repeats, runs alternated):

| Run | float32/int32, best (s) | int64, best (s) |
| --- | --- | --- |
| 1 | 0.01883 | 0.02070 |
| 2 | 0.01916 | 0.02045 |
| 3 | 0.02151 | 0.02089 |

The best times are 0.0188 to 0.0215 s for 32-bit and 0.0205 to 0.0209 s for 64-bit: **64-bit money costs about 0 to 10% on this operation** (inferred from three runs). The medians varied from 0.021 to 0.054 s for the same width, so the GPU was not quiet and only the best times are used. On the CPU (Windows, 128 markets) the two were within 15% of each other.

What this does not show: it is one operation, not the whole step. The order book and the observation also change width, and their cost is the larger part. The full-step cost is re-measured in Phase 4, when there is a step to time. It is small next to the 2 to 5 times slowdown that [jax_benchmark.md](../../packages/cda_selfplay/docs/jax_benchmark.md) section 3 guessed for the whole port.
