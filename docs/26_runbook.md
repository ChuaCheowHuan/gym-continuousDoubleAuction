# 26. Runbook

The operator's page. Every command in the order you will need it, where each output lands, what to
watch while a run is going, and what to do when it goes wrong. gym-CDA is the JAX package
`gym_continuousDoubleAuction_jax/`, run from the repository root. The RLlib implementation's
runbook (Ray, notebooks, Docker, `train.evaluate` and `train.export` as commands) is
`deprecated/docs/26_runbook.md` (tag `rllib-final`).

The detail behind each step lives elsewhere and is linked; this page is the path through it.

Related: [00](00_getting_started.md) (install, with measured times), [18](18_configuration.md)
(every value and where it lives), [11](11_logging_and_observability.md) (what a run records),
[10](10_testing.md) (the suites), [08](08_self_play_league.md) (the league).

---

## 26.0 The loop at a glance

```mermaid
flowchart LR
    I["26.1 Install<br/>venv, pip -e .[dev,plot],<br/>jax, optax"] --> C["26.2 Check<br/>CDA_rand, pytest"]
    C --> K["26.3 Configure<br/>config/*.json or flags"]
    K --> T["26.4 Train<br/>train.cli"]
    T --> O["26.5 Outputs<br/>runs/results/&lt;run_id&gt;/"]
    O --> W["26.6 Watch<br/>console, progress.jsonl"]
    W -->|"stopped, collapsed"| R["26.7 Resume<br/>--restore --run-id"]
    R --> T
    O --> V["26.8 Inspect<br/>visualize.run_all"]
    O --> P["26.9 Reward-free tools<br/>train.probe"]
    P --> K
```

### 26.0.1 Pick a command by goal

Each module runs as `python -m gym_continuousDoubleAuction_jax.<module>`; `CDA_rand.py` and the
`bench/` timers are scripts, run by path.

| Goal | Command | Section |
| --- | --- | --- |
| See the exchange work, no learning | `python gym_continuousDoubleAuction_jax/CDA_rand.py --agents 4 --steps 200 --envs 64` | 26.2 |
| Check the install | `python -m pytest gym_continuousDoubleAuction_jax/test/test_env.py -q` | 26.2 |
| Train a league | `python -m gym_continuousDoubleAuction_jax.train.cli --iters 4` | 26.4 |
| Resume a run | `... train.cli --restore --run-id <run_id> --iters 8` | 26.7 |
| Draw every chart | `python -m gym_continuousDoubleAuction_jax.visualize.run_all` | 26.8 |
| Score the encoder without the reward | `python -m gym_continuousDoubleAuction_jax.train.probe` | 26.9 |
| Measure speed on a GPU | `python gym_continuousDoubleAuction_jax/bench/env.py --envs 1 16 256 1024 4096` | 26.9.2 |
| Train in the GPU container | `docker build -f docker/gpu/Dockerfile -t gym-cda-gpu .`, then `docker run --gpus all ...` | 26.1.1 |

---

## 26.1 Install

[00](00_getting_started.md) §0.3 has the commands: a Python 3.12 venv,
`pip install -r requirements.txt`, then `pip install -e ".[dev,plot]"`.
gym-CDA's own requirements are numpy, `jax==0.12.1` and `optax==0.2.9` (the CUDA wheel of the same
`jax` on a GPU box, under Linux or WSL2). To train or run gym-CDA alone, `pip install ".[plot]"` is
enough, or `pip install .` without the charts.

### 26.1.1 The GPU container

`docker/gpu/Dockerfile` is gym-CDA in an image: Python 3.12, the lock file, the CUDA wheel of the lock's own
`jax` (read from the lock at build time, so the image has no pin of its own; `test_pins.py` checks it), and the
package installed editable at `/workspace/code`. The CUDA libraries come with the wheel, so the host needs only
the NVIDIA driver and the NVIDIA Container Toolkit; under WSL2 the driver is Windows'. From the repository root:

```bash
docker build -f docker/gpu/Dockerfile -t gym-cda-gpu .         # about 8 minutes the first time; 7.6 GB
docker run --gpus all --rm gym-cda-gpu                         # smoke check: CDA_rand, then the devices JAX sees
docker run --gpus all --rm -v "$PWD/runs:/workspace/code/runs" gym-cda-gpu \
    python -m gym_continuousDoubleAuction_jax.train.cli --iters 4
```

PowerShell writes the mount as `-v "${PWD}/runs:/workspace/code/runs"`. A run writes `runs/` (26.5), so mount
it to keep the output; the container runs as uid 1000, so the host folder must be writable by it (it is when your
own uid is 1000, the usual first user). Mount the repository root over `/workspace/code` instead to run a live
tree. Measured on an RTX 4060 in WSL2 (2026-12-26): the smoke check ran 1,000 steps on `CudaDevice(id=0)`, and two
iterations of `--num-envs 16 --max-step 256` wrote their checkpoints and `progress.jsonl` to the host in 2 minutes,
most of it compiling.

## 26.2 Check the install

```bash
python gym_continuousDoubleAuction_jax/CDA_rand.py --agents 4 --steps 200 --envs 64
python -m pytest gym_continuousDoubleAuction_jax/test/test_env.py gym_continuousDoubleAuction_jax/test/test_money.py -q
```

`CDA_rand` steps random agents through a batch of markets and prints the accounts; it takes about
10 seconds, most of it compiling. `--init-cash` and `--seed` are its other flags, with defaults in
`config/cli_defaults.json` (`cda_env_rand`). The whole JAX suite is about an hour on one CPU
([10](10_testing.md)).

## 26.3 Configure

Every value is in `config/`; edit the file, or pass a flag for one run ([18](18_configuration.md)).
The settings an operator changes most:

| What | Where | Flag |
| --- | --- | --- |
| agents, and how many train | `train_config.json` `environment.num_agents`, `num_trained_agents` | `--agents`, `--trained-agents` |
| episode length | `environment.max_step` | `--max-step` |
| batch of markets | `tunable_constants.json` `jax_train.num_envs` | `--num-envs` |
| episodes per iteration | `ppo.num_episodes_per_iter` | `--episodes-per-iter` |
| the market (fees, matching, exogenous flow) | `jax_market_presets` | `--market-preset` (`closed`, `realistic`) |
| learning rate, epochs, entropy | `ppo` group | none: edit the file, or `ppo_overrides` from Python |
| promotion and the head-to-head gate | `league_self_play`, `jax_league` | none |

The observation and action layout keys (`n_hist`, `book_mode`, `mkt_max_size`, ...) are read from
`env_defaults.json` only, and a run whose `train_config.json` disagrees is refused
([18](18_configuration.md) §1.3).

## 26.4 Train

```bash
# a short CPU run: one iteration of 16 markets x 256 steps, about 27 s
python -m gym_continuousDoubleAuction_jax.train.cli --num-envs 16 --max-step 256 --iters 1

# the configured run
python -m gym_continuousDoubleAuction_jax.train.cli --iters 100 --run-id league-a --seed 0
```

The run is one process. Each iteration collects `train_batch_size` steps from `num_envs` markets
stepped together, updates the trainable modules with PPO, then runs the league's champion check
([08](08_self_play_league.md)). On a GPU set nothing: JAX uses the device it finds.
`JAX_PLATFORMS=cpu` forces the CPU.

## 26.5 Where the outputs land

```
runs/results/<run_id>/
  progress.jsonl              one JSON line per iteration
  checkpoints/
    iter_00004/               state.npz, state.json, league_state.json, jax_checkpoint.json
runs/visualize/chart/         the charts, from 26.8
```

`--log-base-dir` moves `runs/results`. The episode record (Parquet) is written only when you roll
evaluation episodes with an `EpisodeRecorder` (26.8), under `runs/episode_data/<run_id>/`
([11](11_logging_and_observability.md) §1.7).

## 26.6 What to watch while it runs

| Watch | Where | Healthy |
| --- | --- | --- |
| the iteration line | console | one per iteration, steady time after the first (which compiles) |
| `module_stats.<id>.trades` | `progress.jsonl` | above zero: modules that never trade are passive |
| `vf_explained_var` | `progress.jsonl` | above zero, rising; near zero is a critic that explains nothing |
| `league`, `champions`, `league_elo` | `progress.jsonl`, console promotion lines | champions appear over time; a refused candidate says why (`refused_head_to_head`, `gate`) |
| `nav_conservation_error` | `progress.jsonl` | always 0; anything else stops the run under `strict_nav_check` |
| `book_overflow`, `batch_dropped`, `tape_dropped` | `progress.jsonl` | always 0; anything else means `jax_exchange.book_capacity` is too small |

```bash
tail -n 1 runs/results/<run_id>/progress.jsonl | python -m json.tool
```

## 26.7 Resume a run

```bash
# the newest readable checkpoint of that run, training through iteration 8
python -m gym_continuousDoubleAuction_jax.train.cli --restore --run-id league-a --iters 8

# four more iterations, wherever the restore lands
python -m gym_continuousDoubleAuction_jax.train.cli --restore --run-id league-a --iters 4 --delta

# a specific save, e.g. to roll back past a league that collapsed
python -m gym_continuousDoubleAuction_jax.train.cli --restore --run-id league-a \
    --restore-path runs/results/league-a/checkpoints/iter_00004 --iters 8
```

`--iters` is the iteration to train **through**, not a count, unless `--delta` is given. A restore
takes the newest readable checkpoint and falls back to an older one if it cannot be read. It is
refused, with the difference named, if the observation or action layout, the agent counts or the
network shape changed since the save. Environment states are not saved, so a restored run starts
new episodes.

> **Checkpoints and code.** A JAX checkpoint is arrays in `state.npz` (read by `np.load` without
> pickle) and JSON, so loading one runs no code; `tests/test_ci_configuration.py` fails if anything
> in the package loads a pickle. The deleted RLlib implementation's checkpoints were different: RLlib
> unpickles code from them, so only open one you produced or trust.

## 26.8 Inspect a finished run

```bash
# every chart from the newest run's files, into runs/visualize/chart/
python -m gym_continuousDoubleAuction_jax.visualize.run_all
python -m gym_continuousDoubleAuction_jax.visualize.run_all --run-dir runs/episode_data/<run_id> \
    --training-run-dir runs/results/<run_id> --out-dir charts/
```

`run_all`'s other flags pick an `--episode-id`, an `--agent-id` and the `--trained-agents` count.
The training chart needs only `progress.jsonl`; the NAV, reward, execution, order-book and module
charts need an episode record. To make one, roll evaluation episodes with a checkpoint's modules from
Python: `train.evaluate.evaluate(env, mcfg, params_stack, module_row, n_episodes, key,
recorder=EpisodeRecorder(...))` plays them with no learning, writes the record and returns a
per-module summary (`train.evaluate.render` prints it).

## 26.9 Reward-free tools: the probe

```bash
# score the untrained mlp against the raw observation on microstructure targets
python -m gym_continuousDoubleAuction_jax.train.probe

# score a checkpoint's module alongside it
python -m gym_continuousDoubleAuction_jax.train.probe \
    --checkpoint runs/results/<run_id>/checkpoints/iter_00012 --module-id policy_0
```

[23](23_probe_harness.md) says how to read the report. The research runners (K1 and Stage 2) were removed
([17 §234](17_changelog.md)); the research plan is in [docs/research/](research/README.md), and
Stage 2 and training are paused.

### 26.9.1 Use a trained checkpoint

A checkpoint's `state.npz` holds the trainable modules and the champions as arrays. Restore one into
a run with 26.7, play it with `train.evaluate` (26.8), or score it with the probe (26.9). There is
no separate export step: the arrays are the weights.

### 26.9.2 Measure speed

```bash
python gym_continuousDoubleAuction_jax/bench/env.py --envs 1 16 256 1024 4096 --agents 4
JAX_PLATFORMS=cpu python gym_continuousDoubleAuction_jax/bench/env.py --envs 1 64
python gym_continuousDoubleAuction_jax/bench/profile.py --envs 4096
```

`bench/env.py` reports compile time and environment steps per second at each batch size (`--json`
writes them; the deprecated RLlib env's baseline was removed with #552, and its numbers are in
`phase4.md`);
`bench/profile.py` times each piece of a batched step on its own. The
published numbers, from an RTX 4060 in WSL2, are in
[phase4.md](../gym_continuousDoubleAuction_jax/docs/phase4.md).

---

## 26.10 Troubleshooting

| Symptom | Cause | Do |
|---|---|---|
| `pip install -r requirements.txt` fails on scipy | Python is not 3.12 | build the venv with `python3.12` |
| `FileNotFoundError: Could not locate the config/ directory` | run from a copy without the config tree | run from the checkout, or set `CDA_CONFIG_DIR` to a `config/` directory |
| `KeyError: train_config.json: ... has no key` | a key was removed or misspelled in a config file | restore it; every key must be present ([18](18_configuration.md) §1.1) |
| `NotImplementedError: environment.<key> in train_config.json differs from env_defaults.json` | a layout key set per run | set both files to the same value ([18](18_configuration.md) §1.3) |
| `ValueError: unknown market preset` | `--market-preset` names no group in `jax_market_presets` | use `closed` or `realistic`, or add a preset |
| `ValueError: unknown PPO settings` | a `ppo_overrides` key is not a PPO setting | fix the spelling |
| a restore is refused, naming a layout, an agent count or a network shape | the config changed since the save | revert the change, or start a fresh run with a new `--run-id` |
| `NavConservationError` stops the run | the ledger created or destroyed money | a bug, not a tuning problem: keep the run directory and open an issue with the console output |
| `CapacityError` stops the run | a book side, the batch queue or the tape ran out of room | raise `jax_exchange.book_capacity` (at least `4 x agents + background quotes`) |
| no champion ever appears | the promotion threshold never cleared, the best module traded under `min_champion_trades`, or the head-to-head gate refused it | read the `league` state in `progress.jsonl`; [08](08_self_play_league.md) |
| the first iteration is slow, the rest fast | JAX compiles the step and the update once | expected; a change of shape (agents, `num_envs`, `max_step`) compiles again |
| JAX and `packages/cda_selfplay` disagree on dtypes in one process | importing gym-CDA turns on 64-bit mode for the process | run them in separate processes, and their tests in separate `pytest` calls |
| `python test_x.py` does nothing | the suite is pytest-native | `python -m pytest path/to/test_x.py` |

---

## 26.11 Before you push

The commands CI runs, the checks the suite adds (pyflakes, `mypy`, `ruff format`, the link
checker), the packaging job and where a change is recorded are in
[CONTRIBUTING.md](CONTRIBUTING.md) §3–§4, and the jobs themselves in [10](10_testing.md) §5.
