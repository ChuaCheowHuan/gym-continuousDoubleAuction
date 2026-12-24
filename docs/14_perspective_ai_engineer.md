# 14. Perspective: AI Engineer

Scope: code quality, scalability, deployment readiness, dependency management, modularity,
observability, production-level considerations.

**Headline:** gym-CDA is a JAX program: the market is pure functions over arrays, compiled once and
batched over thousands of markets, and the training loop around it is small host-side Python. It is
checked against the RLlib implementation it replaced, step by step and gradient by gradient, which is
a stronger test than most research code has. What it lacks for production is the same as before (no
serving path, no experiment tracking). It no longer imports the deprecated package at run time: it
has its own config loader and charts and is in the wheel, so only its tests need the reference. This page was first written against the RLlib
implementation; that version, with the mixin and Ray analysis, is
[deprecated/docs/14_perspective_ai_engineer.md](../deprecated/docs/14_perspective_ai_engineer.md).

---

## 5.1 Overall code-quality snapshot

| Signal | Measurement |
|---|---|
| Python code | 92,895 lines across 535 Python files, the deprecated reference package, `packages/cda_selfplay` and the `.claude/skills` copies of the skill scripts included; gym-CDA itself is 140 files and 29,486 lines, 13,512 of them tests |
| Tests | 969 in the JAX suite, 2,235 unit tests of the repository and the reference package, 140 reference integration tests; the inventories are in [10](10_testing.md) |
| CI | GitHub Actions on Python 3.12, CPU only: the JAX suite in four shards, `test` (repository checks, the reference suites), `lint`, `packaging`, `selfplay` ([10](10_testing.md) §5) |
| Equality with the reference | differential tests and 450 golden fixtures; every intended difference is an entry in the [divergence register](../gym_continuousDoubleAuction_jax/docs/parity_divergences.md) |
| Lint, format, types | pyflakes (`test_lint.py`), `ruff format --check` (`test_types.py`); `mypy` runs over the reference package's `envs/` |
| Coverage | the JAX suite has no coverage figure; each port phase ran mutation checks instead ([10](10_testing.md) §1) |
| Pre-commit hooks | none; `tools/local_ci.py` runs on `git push` |

The snapshot this section first recorded for the RLlib code (7,478 lines, 90 tests in the unit
suite, ~86 `print()` calls, no logging module) is in
[29](29_fixed_issues.md#14-51--the-original-code-quality-snapshot).

---

## 5.2 Architecture: functions over arrays

The environment is `reset(key, ...)` and `step(state, actions, key)` over an `EnvState` of arrays
([02](02_architecture.md)). There is no class hierarchy: the work is in modules of functions under
`envs/exchg/` (the step's phases, the observation, the reward, liquidation, the exogenous market),
`envs/orderbook/` (the book as fixed slots) and `envs/account/` (the integer ledger). The reference
package's six-mixin environment, and the composition refactor it never finished
([29](29_fixed_issues.md#14-52--the-costs-of-the-six-mixin-environment)), have no counterpart.

**What this buys.** A step is one compiled program; `vmap` turns it into a batch of markets and
`lax.scan` into a rollout, with no Python in the inner loop. Every random draw is an explicit key, so
a test can feed the reference code and the JAX code the same draws. Observation variants are a
function swap rather than a mixin override.

**What it costs.** Every shape is fixed when the step compiles: the book has
`jax_exchange.book_capacity` slots a side, the tape and the batch queue are bounded, and the
observation and action layout cannot change per run ([18](18_configuration.md) §1.3). Where the
reference package grew a list, the JAX code counts what did not fit and the run stops on it
([11](11_logging_and_observability.md) §1.5). Control flow is `where` and `select`, so code that the
reference package wrote as an early return computes both branches.

---

## 5.3 Dependency management

gym-CDA's wheel requires numpy, `jax==0.12.1` and `optax==0.2.9`, the versions the CI workflow
installs, and nothing else (2026-12-25, [17 §224](17_changelog.md)). That list is what
`gym_continuousDoubleAuction_jax` imports at module level outside its tests; the charts and the
episode record are the `plot` and `parquet` extras. gym-CDA imports nothing of the deprecated package
at run time: it has its own [`config_loader`](../gym_continuousDoubleAuction_jax/config_loader.py)
and its own copies of the episode charts ([17 §222](17_changelog.md)). The deprecated package's stack
(Ray, torch, gymnasium) is the `rllib` extra. The development install is
`pip install -e ".[rllib,dev,plot]"` with `requirements.txt` and the lock file, because gym-CDA's
tests import the reference implementation ([MOVED.md](../deprecated/MOVED.md)).

### What is done well

- **A lock file exists.** `requirements-lock.txt` is a full `pip freeze` with a header recording the
  date and verification method, and the note on picking the CPU or CUDA torch wheel.
- **Each pin has one value** (`test_pins.py`): torch is read from the lock file by the workflows and
  `tools/`, and ruff is pinned once.
- **The wheel is tested as a user gets it**: the `packaging` job installs it into a clean venv and
  steps an env from a directory with no checkout.
- **gym-CDA installs without the RL stack**: a clean venv with the wheel and no extras has numpy,
  jax, optax and their dependencies, runs `CDA_rand` and imports the trainer, and has no Ray, torch
  or gymnasium.

### What is open

- **The wheel still carries the reference package**, `deprecated/gym_continuousDoubleAuction`,
  which without the `rllib` extra cannot be imported. Removing the reference ends that.
- **The `packaging` job's change to step a gym-CDA env from the wheel without extras** is written
  but not yet applied to `.github/workflows/tests.yml`, which only Huan can push.
- **The loader exists twice** (gym-CDA's and the reference's) until the reference is removed;
  `test_runtime_independence.py` checks that both find the same directory and read the same values.

---

## 5.4 Observability

Full description in [11_logging_and_observability.md](11_logging_and_observability.md); the summary:

- **Python `logging`**, at the level the caller sets: iterations, promotions, checkpoints, restores.
- **`progress.jsonl`**, one line per iteration: losses, per-module returns and activity,
  `vf_explained_var`, league state, payoff matrix and Elo, and the conservation and capacity counts.
- **The NAV audit is exact**: `nav_residual` is an integer and any non-zero value at an episode end
  stops the run before its checkpoint.
- **The episode record** is the reference package's Parquet schema, written from evaluation
  episodes.

The reference package reduced more (desk metrics, reward-term shares) inside its training loop;
gym-CDA records what they need without reducing it ([11](11_logging_and_observability.md) §2).

---

## 5.5 Error handling

**Configuration errors are refused before anything compiles**: a missing key raises naming the file
and group, a layout key set per run or in a market preset is refused, an unknown market preset or
PPO setting is a `ValueError`, and a starting cash or fee rate the integer money scale cannot hold
is refused (`check_money_config`).

**Inside the compiled step there are no exceptions.** A JAX program cannot raise on a value, so the
step counts what it refused instead: rejected orders, unmatched modify and cancel actions, clipped
observation elements, and dropped orders or trades for lack of room. The run loop turns the two
that mean corruption into exceptions on the host: `NavConservationError` and `CapacityError`, both
`AssertionError`s, raised after the iteration and before its checkpoint under `strict_nav_check`.

**A restore that cannot be honoured is refused by name**: another layout, agent count or network
shape. An unreadable newest checkpoint falls back to an older one.

---

## 5.6 Scalability

### One process, many markets

A JAX run is one process. Parallelism is the batch: `jax_train.num_envs` markets stepped together
as one device program, and PPO's update as one compiled function per module. There are no env
runners, learners, object store or fault-tolerance restarts, so the distributed-state defects the
reference package had to test for (callbacks pickled into workers, per-process recorders, a stop
decided on the driver) cannot occur.

### Throughput

On an RTX 4060 the environment reaches about 135,000 steps per second at 4,096 markets, against
1,815 for the RLlib implementation on the same machine
([phase4](../gym_continuousDoubleAuction_jax/docs/phase4.md)); on the CPU the batched step is 2.4
times the RLlib env. What is left of a step at that size is mostly the arrival-order loop (every
order type computed for every order) and the private observation; `bench/profile.py` reproduces the
split ([26](26_runbook.md) §26.9.2).

### Limits

- **One device.** Nothing shards a batch across GPUs; a larger run needs `pmap` or `shard_map`.
- **Compile time.** The first iteration compiles the step, the rollout and the update; any change of
  shape (agents, `num_envs`, `max_step`) compiles again.
- **Memory grows with the batch**, the book capacity and the episode length held for GAE.

---

## 5.7 Testing

See [10](10_testing.md). What distinguishes it: most of the JAX suite compares against a second
implementation rather than against expected values written by hand, so a test checks behaviour the
reference package already had tests for. Golden fixtures keep those comparisons fast, and mutation
checks show the comparisons fail when the code is wrong. CI is CPU only, so GPU-only behaviour is not
tested, and nothing yet shows that a policy learns ([10](10_testing.md) §6).

---

## 5.8 Dead and vestigial code

The RLlib implementation is the largest vestige, by design: it is kept, in `deprecated/`, because it
is the reference the JAX tests compare against, and CI still runs its suites. What depends on it at
run time (the config loader and some charts) is the debt to pay before it can go
([MOVED.md](../deprecated/MOVED.md)). The dead code the original audit listed in the RLlib package is
deleted ([S4-1 to S4-4 and S4-18](29_fixed_issues.md#s4--minor)).

---

## 5.9 Deployment readiness

### What exists

- **A command line**: `python -m gym_continuousDoubleAuction_jax.train.cli --help`, every flag
  defaulting to the config file.
- **Checkpoints that load no code**: arrays in `state.npz` and JSON, staged and renamed, the newest
  `chkpt_keep` kept, with the layout stamp checked on restore ([11](11_logging_and_observability.md)
  §1.6).
- **Measured GPU runs** on Huan's PC under WSL2, with the numbers in
  [phase4](../gym_continuousDoubleAuction_jax/docs/phase4.md).

### What is missing for production

| Gap | Impact |
|---|---|
| **No serving path** | `train.evaluate` plays a checkpoint's modules from Python; there is no export to a serving format and no service around it |
| **No experiment tracking** | No MLflow or W&B; results are `progress.jsonl` and the console |
| **No sweep tooling** | A sweep is a shell loop over `train.cli` with different flags or config files |
| **No container for the JAX package** | The Docker image in `deprecated/docker/ml/` is the RLlib implementation's |

### 5.9.1 Checkpoint/restore: what actually happens

A save writes the trainable modules, the champions' parameters, the step count and the key to
`state.npz`, and the league's bookkeeping (which champion is in which slot, the layout stamp, the
structural settings) to `league_state.json`, staged in `iter_<n>.tmp` and renamed. A restore
rebuilds the run from the current config, refuses a checkpoint whose layout, agent counts or network
shape differ, loads the arrays, and repairs the league's bookkeeping against the champions it finds,
logging each repair. Environment states are not saved, so a restored run starts new episodes. The
reference package's restore, and the league-state defect it once had, is
[deprecated/docs/14](../deprecated/docs/14_perspective_ai_engineer.md) §5.9.1.

---

## 5.10 Security and safety

Low risk overall (a self-contained simulator):

1. **A JAX checkpoint executes nothing on load**: `np.load` without pickle, and JSON. The reference
   package's RLlib checkpoints do unpickle code ([26](26_runbook.md) §26.7).
2. **Episode data is Parquet**, readable by pandas or DuckDB without this package.
3. **Nothing in the step can end the process**: refusals are counted, not raised (§5.5).

---

## 5.11 Prioritised engineering agenda

Every reference feature now has a JAX counterpart: gym-CDA no longer imports the deprecated package
at run time ([17 §222](17_changelog.md)), and the `levels` observation mode is ported
([17 §223](17_changelog.md)), and the wheel requires only numpy, jax and optax, with Ray, torch and
gymnasium behind the `rllib` extra ([17 §224](17_changelog.md)). The reference package's removal now
waits only on the parity tests that use it.

1. **Step a gym-CDA env from the wheel, without extras, in the `packaging` job**: the workflow change
   is written ([17 §224](17_changelog.md)) and waits to be applied.
2. **A container for GPU runs**, replacing the RLlib image.
3. **Experiment tracking**, at least a run-level summary beside `progress.jsonl`.

The agenda this document first set for the RLlib code is in
[29](29_fixed_issues.md#14-511--the-engineering-agenda-as-first-set) and
[15](15_findings_and_recommendations.md#open-from-the-perspective-reviews).
