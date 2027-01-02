# 14. A software engineer's view

Code quality, dependencies, scale, and what production use would still need.

**In short.** The core is a set of pure functions, compiled once and run over thousands of markets, with a small ordinary Python program around it. It is tested more thoroughly than most research code. It has no way to serve a model, no experiment tracking, and uses one GPU.

## 1. Snapshot

| Signal | Value |
| --- | --- |
| Python code | 27,240 lines across 143 Python files, counting the skill scripts in both of their folders; the package is 108 files and 21,277 lines, of which 8,322 are tests |
| Tests | 911 JAX tests and 105 repository checks ([10](10_testing.md)) |
| CI | four jobs: `lint`, `jax-port` in three parts, `test`, `packaging` ([10](10_testing.md) §5) |
| Style and types | `ruff` for lint and format; `mypy` over `envs/` and `train/` |
| Coverage | at least 92% of lines and branches, checked weekly |
| Before a push | `tools/local_ci.py`; there is no `pre-commit` setup |

## 2. Structure

```mermaid
flowchart TB
    subgraph H["Ordinary Python, once per iteration"]
        CLI["cli.py"] --> RUN["train.py<br/>run loop"]
        RUN --> LG["league"]
        RUN --> CK["checkpoints, progress.jsonl"]
    end
    subgraph D["Compiled, on the device"]
        RO["rollout: many markets"] --> UP["PPO update"]
    end
    RUN --> RO
    UP --> RUN
```

**What this gives.** The inner loop has no Python in it. A step is batched and repeated by JAX itself. Every random draw is an argument, so a test can repeat any step exactly.

**What it costs.** Array sizes are fixed when the step compiles, so the book, the tape and the batch queue have limits, and what does not fit is counted and stops the run. Changing a shape compiles again. Both sides of a condition are computed.

## 3. Dependencies

Installing the package brings only numpy, `jax==0.12.1` and `optax==0.2.9`. Charts and records are extras.

- `setup.py` is the one list of requirements, and `requirements-lock.txt` is the full resolved set. CI installs from it and checks it for known vulnerabilities.
- Every pinned version is written in one place, and a test checks that.
- CI installs the wheel alone in a clean environment and runs it, as a user would.

## 4. Observability

`progress.jsonl` per iteration, the console log, checkpoints, and an optional record of every step ([11](11_logging_and_observability.md)). The money check is exact: any difference stops the run before it is saved.

## 5. Errors

```mermaid
flowchart LR
    A["Bad config"] -->|"before compiling"| X["Refused by name"]
    B["Impossible order<br/>inside a step"] -->|"cannot raise"| C["Counted"]
    C --> R["Run loop"]
    R -->|"money lost or<br/>something dropped"| S["Stop, before the checkpoint"]
    K["Checkpoint that<br/>does not fit"] --> X
```

A compiled step cannot raise an exception, so it counts and the run loop decides. `NavConservationError` and `CapacityError` are the two that stop a run. If the newest checkpoint cannot be read, an older one is used.

A misspelled or out-of-range environment setting is refused by name.

## 6. Scale

A run is one process, and it grows by adding markets to the batch. On an RTX 4060 the environment reaches about 135,000 steps per second with 4,096 markets ([34](34_port_build_record.md#speed)). Most of a step goes to handling orders in sequence and to building the private observations; `bench/profile.py` measures the split ([26](26_runbook.md) §26.9.2).

Training is slower than the environment alone. With 1,024 markets and 262,144 steps an iteration, on the same card, an iteration took 21 to 38 s (2026-12-27), of which updating the two trained modules is about 4 s. That size nearly fills the card's 8 GB.

Limits: one device, since nothing splits a batch over several GPUs; compile time at the start and after every change of shape; and memory, which grows with the batch, the book capacity and the length of a rollout.

## 7. Security

- Loading a checkpoint runs no code: it is arrays and JSON. CI checks that nothing in the package loads a pickle.
- Episode records are Parquet, readable without this package.
- CI has a read-only token, actions pinned to commits, and a GPU image pinned by digest that does not run as root.

## 8. What production would need

| Missing | What there is instead |
| --- | --- |
| Serving a trained model | `train.evaluate` plays it from Python |
| Experiment tracking | `progress.jsonl` and charts |
| Parameter sweeps | a shell loop over `train.cli` |
| A published image | `docker/gpu/Dockerfile`, built on each machine ([26](26_runbook.md) §26.1.1) |

## 9. Checkpoint and restore

A save holds the trained networks, the champions, the step count and the random key, plus the league's records and the layout stamp. It is written aside and then renamed. A restore builds the run from the current config, refuses a checkpoint that does not fit, goes back to the save before a damaged one, loads the arrays, and reports any repair to the league's records. The markets themselves start new episodes.
