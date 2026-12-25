# Stage 1a: where does a gym-CDA training run spend its time?

Run 2026-12-18 on the owner's PC (Windows 11, 6 cores and 12 threads, 31.6 GB RAM, RTX 4060 8 GB), on the owner's go. gym-CDA master `af03b04`; the installed copy had the same `gym_continuousDoubleAuction/` and `config/` (checked by diff). Training used the defaults in `config/train_config.json`:

- 8 agents and 2 trained modules;
- episodes of 4,096 steps, 4 episodes per iteration, so 16,384 env steps per iteration;
- PPO with 4 epochs.

Each setup ran 3 iterations. Marks: (measured) = from these runs; (inferred) = arithmetic on them, to be checked; (provisional) = an assumption that later stages replace.

## 1. The env on its own

`scripts/profile_env.py` (removed on 2026-12-25 with the RLlib package it timed, #549; it is in the git history at [`efc4c53`](https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction/blob/efc4c53/packages/cda_selfplay/scripts/profile_env.py)) built the env exactly as training does (`TrainConfig().env_config`) and stepped it 2,000 times with random actions under cProfile (measured):

- **Speed:** 1,151 env steps per second, or 9,206 agent steps per second.
- **Share of the env's own time:**

| Part of `envs/` | Share |
| --- | --- |
| Exchange: observation building and action handling (`envs/exchg`) | 44% |
| numpy, gymnasium and the standard library, called from the env | 24% |
| Agent objects (`envs/agent`) | 22% |
| **Order book and matching (`envs/orderbook`)** | **4.5%** |
| Accounts (`envs/account`) | 4.3% |
| The env's step wrapper | 0.5% |

The order book is a small part of the env. Random actions load the book differently from trained ones, so this share is a guide, not an exact figure.

## 2. A training run

Timers from each iteration's `progress.jsonl` (measured; the three iterations of each setup agreed within 2%):

| Setup | Sampling per iteration | Learner update per iteration | Whole iteration | Env steps per second, end to end |
| --- | --- | --- | --- | --- |
| Default: no remote env runners, GPU learner (`num_gpus_per_learner` 0.25) | 70.4 s | 17.3 s | 88 to 106 s | 155 to 187 |
| 4 env runners | 24.8 s | 14.0 s | 37 to 40 s | 409 to 439 |
| 4 env runners × 2 envs each | 19.4 s | 14.0 s | 33 to 35 s | 475 to 490 |
| 4 env runners × 2 envs each, **CPU learner** | 20.2 s | 12.2 s | 33 s | **493 to 503** |

**Where a sampled step goes** (default setup, from the env-runner timers, per env step of 8 agents):

| Piece | Time |
| --- | --- |
| Env step | 1.1 ms |
| Policy inference | 1.1 ms |
| Turning the network's output into actions (module-to-env connectors) | 2.1 ms |
| Turning observations into network input (env-to-module connectors) | 0.2 ms |

That adds up to about 4.3 ms per step (70.4 s / 16,384 steps).

The default iteration's remaining 0 to 18 s beyond sampling and learning is outside RLlib's training step: the league callback, checkpoints and the episode record.

## 3. What this means

- **The book is not the bottleneck.** It is about 4.5% of env time, and the env is about a quarter of sampling. So a faster book, in Cython or Numba, would save under 2% of a run. It is not worth building (the build plan's Stage 1a fallback is therefore not needed).
- **RLlib's per-step overhead is the bottleneck.** Inference and the action connectors take three times the env's own time. Running more env runners, each with more than one env, spreads that overhead across cores: 2.9 times the default speed with 4 runners × 2 envs.
- **The learner is now 37 to 42% of an iteration.** On the CPU it is 13% faster than on the GPU (12.2 s against 14.0 s), as an earlier note found for these small networks (read, PC notes).
- **Running 2 or 3 seeds at once** (2 runners each) gave about 1,140 env steps per second in total in an earlier cda_rsi benchmark (read). Seeds of a stage can be run that way.

**Recommended run settings for later stages:** `--env-runners 4 --envs-per-runner 2`. The CPU learner is slightly faster. The owner's standing preference is the GPU when possible, so the learner device stays the owner's choice; the difference is about 3% of an iteration.

## 4. Projected hours per stage

At 500 env steps per second when training and about 845 per second when only sampling to score (measured), with these **provisional step budgets**:

- **A training run of 2 million env steps.** cda_rsi's long L0 runs used 2.05 million (read).
- **League runs of 4 million.**
- **Scoring:** about 1.3 million env steps per candidate seed. That is 2 held-out populations × 4 seats × 10 episodes × 4,096 steps × 4 occupants (the candidate, passive, random, and the population's own agent).

| Stage | What runs | Projected PC hours (inferred) | Build plan estimate | Over 2× the estimate? |
| --- | --- | --- | --- | --- |
| 2 | 8 populations × 2M steps, plus instruments | 9.2 | 10 to 15 | No |
| 3 | 6 candidate seeds × 2M, plus scoring | 9.2 | 8 to 15 | No |
| 4 | 6 league seeds × 4M, a matched no-league control, exploiters at 25%, plus scoring | 35.1 | 15 to 25 | No (1.4×), but it is the stage over its estimate |
| 5 | 4 tuning lineages × 4M, plus scoring | 11.5 | 8 to 15 | No |
| 6 | One sealed scoring | 2.6 | 2 to 4 | No |

**Decision 22's trigger does not fire.** No stage is projected at more than twice its estimate, and no stage needs different learners training at once. So the core stays on gym-CDA with RLlib, and there is no JAX port now.

Three things can change this:

- **Stage 4.** Stage 4 is the closest to the line. Its league and its control can run two seeds at once, which the earlier benchmark suggests would cut it to about 25 hours (inferred).
- **The 2-million-step unit.** It is an assumption. Stage 2 measures how many steps a population really needs, and if it needs several times more, the projection is redone then.
- **The core market itself.** It adds signals, need traits and a different action, so Stage 1b repeats the env profile and one timed iteration on it.

## 5. Running from Claude's shell on this PC

Two settings were needed to start training from Claude's shell. They are not gym-CDA bugs:

- `RAY_ENABLE_UV_RUN_RUNTIME_ENV=0`. Ray's `uv run` detection walks the parent processes, and fails with `psutil.NoSuchProcess` when a parent shell has already exited.
- A writable `USERPROFILE`. RLlib's default results folder is `~\ray_results`, which Claude's shell could not create.

The launcher used (kept outside the repository, in the runs folder) sets both, plus `TEMP` and `TMP`, and runs:

    python -m gym_continuousDoubleAuction.train.train --iters 3 --seed 0 --log-base-dir <runs folder> [--env-runners 4 --envs-per-runner 2 --gpus-per-learner 0]

The measured numbers are in [`stage1a_results.json`](stage1a_results.json).

## 6. What this fixes, and what it leaves open

| Item from [stage0.md](stage0.md) | Result |
| --- | --- |
| Run settings | Fixed: 4 env runners × 2 envs; the learner device is the owner's choice |
| JAX port (decision 22) | Not triggered |
| CPU book speed-up | Not needed |
| Snapshot interval, pool size and L2.2 lineages | Still provisional. GPU and RAM memory per lineage were not measured here; Stage 1b measures them on the core market |
