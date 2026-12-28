# 26. Runbook

Every command, in the order you need it, and what to do when something goes wrong. Run them from the repository root.

```mermaid
flowchart LR
    I["1 Install"] --> C["2 Check"]
    C --> K["3 Configure"]
    K --> T["4 Train"]
    T --> W["6 Watch"]
    W -->|stopped| R["7 Resume"]
    R --> T
    W --> V["8 Charts"]
    W --> P["9 Probe"]
```

| Goal | Command |
| --- | --- |
| See the exchange work | `python gym_continuousDoubleAuction_jax/CDA_rand.py --agents 4 --steps 200 --envs 64` |
| Train | `python -m gym_continuousDoubleAuction_jax.train.cli --iters 4` |
| Resume | the same with `--restore --run-id <run_id> --iters 8` |
| Draw charts | `python -m gym_continuousDoubleAuction_jax.visualize.run_all` |
| Score what a network learned | `python -m gym_continuousDoubleAuction_jax.train.probe` |
| Measure speed | `python gym_continuousDoubleAuction_jax/bench/env.py --envs 1 16 256 1024 4096` |

## 26.1 Install

Use Python 3.12 in a virtual environment:

```bash
pip install -e ".[dev,plot]"
```

[00](00_getting_started.md) has the steps and the hardware. On a GPU, which needs Linux or WSL2, also install the CUDA build of the same `jax`. To use the package without developing it, `pip install ".[plot]"` is enough.

### 26.1.1 The GPU container

`docker/gpu/Dockerfile` builds an image with everything in it. The computer needs only the NVIDIA driver and the NVIDIA Container Toolkit.

```bash
docker build -f docker/gpu/Dockerfile -t gym-cda-gpu .
docker run --gpus all --rm gym-cda-gpu
docker run --gpus all --rm -v "$PWD/runs:/workspace/code/runs" gym-cda-gpu \
    python -m gym_continuousDoubleAuction_jax.train.cli --iters 4
```

The first build takes about 8 minutes and makes a 7.6 GB image. The second command is a quick check. The third trains, and mounts `runs/` so that the output stays on your disk; in PowerShell write `"${PWD}/runs:/workspace/code/runs"`. The container runs as user 1000, which must be able to write to that folder.

## 26.2 Check the install

```bash
python gym_continuousDoubleAuction_jax/CDA_rand.py --agents 4 --steps 200 --envs 64
python -m pytest gym_continuousDoubleAuction_jax/test/test_env.py gym_continuousDoubleAuction_jax/test/test_money.py -q
```

The first plays random agents and prints their accounts in about 10 seconds. `--init-cash` and `--seed` are its other flags. All tests take about an hour ([10](10_testing.md)).

## 26.3 Configure

Edit a file in `config/`, or use a flag for one run.

| To change | Edit | Flag |
| --- | --- | --- |
| agents, and how many learn | `num_agents`, `num_trained_agents` | `--agents`, `--trained-agents` |
| episode length | `max_step` | `--max-step` |
| markets run together | `jax_train.num_envs` | `--num-envs` |
| episodes per iteration | `num_episodes_per_iter` | `--episodes-per-iter` |
| the kind of market | `jax_market_presets` | `--market-preset closed` or `realistic` |
| learning rate, epochs, entropy | the `ppo` group | none |
| the league | `league_self_play`, `jax_league` | none |

[18](18_configuration.md) describes every setting.

## 26.4 Train

```bash
# a short try on a CPU, about 27 seconds
python -m gym_continuousDoubleAuction_jax.train.cli --num-envs 16 --max-step 256 --iters 1

# a real run
python -m gym_continuousDoubleAuction_jax.train.cli --iters 100 --run-id league-a --seed 0
```

A GPU is used if there is one. `JAX_PLATFORMS=cpu` forces the CPU.

## 26.5 Output

```text
runs/results/<run_id>/
  progress.jsonl            one line per iteration
  checkpoints/
    iter_00004/             the networks, the league, and the layout they fit
runs/visualize/chart/       charts
runs/episode_data/<run_id>/ step-by-step records, only from evaluation (26.8)
```

## 26.6 What to watch

| Look at | Healthy |
| --- | --- |
| the iteration line on the console | steady time after the first, which compiles |
| `module_stats.<id>.trades` | above 0; otherwise the agent has stopped trading |
| `vf_explained_var` | above 0 and rising |
| `champions`, `league_elo` | new champions now and then; `gate` and `refused_head_to_head` say why one was refused |
| `nav_conservation_error` | always 0 |
| `book_overflow`, `batch_dropped`, `tape_dropped` | always 0 |

```bash
tail -n 1 runs/results/<run_id>/progress.jsonl | python -m json.tool
```

## 26.7 Resume

```bash
# continue through iteration 8
python -m gym_continuousDoubleAuction_jax.train.cli --restore --run-id league-a --iters 8

# four more, wherever it stopped
python -m gym_continuousDoubleAuction_jax.train.cli --restore --run-id league-a --iters 4 --delta

# go back to an earlier checkpoint
python -m gym_continuousDoubleAuction_jax.train.cli --restore --run-id league-a \
    --restore-path runs/results/league-a/checkpoints/iter_00004 --iters 8
```

`--iters` is the iteration to train **through**, unless `--delta` is given. If the newest checkpoint cannot be read, an older one is used. A checkpoint that does not fit the current settings is refused, with the difference named. Markets start new episodes.

Loading a checkpoint runs no code: it holds only arrays and JSON.

## 26.8 Charts

```bash
python -m gym_continuousDoubleAuction_jax.visualize.run_all
python -m gym_continuousDoubleAuction_jax.visualize.run_all --run-dir runs/episode_data/<run_id> \
    --training-run-dir runs/results/<run_id> --out-dir charts/
```

`--episode-id`, `--agent-id` and `--trained-agents` choose what is drawn. The training chart needs only `progress.jsonl`. The others need an episode record, which you make by playing a checkpoint without learning: call `train.evaluate.evaluate(...)` from Python with `recorder=EpisodeRecorder(...)`.

## 26.9 The probe

```bash
python -m gym_continuousDoubleAuction_jax.train.probe
python -m gym_continuousDoubleAuction_jax.train.probe \
    --checkpoint runs/results/<run_id>/checkpoints/iter_00012 --module-id policy_0
```

[23](23_probe_harness.md) explains the report.

### 26.9.1 Using a trained network

`state.npz` in a checkpoint is the network's weights. There is no export step. Continue training it (26.7), play it (26.8) or score it (26.9).

### 26.9.2 Measuring speed

```bash
python gym_continuousDoubleAuction_jax/bench/env.py --envs 1 16 256 1024 4096 --agents 4
python gym_continuousDoubleAuction_jax/bench/profile.py --envs 4096
```

The first gives steps per second at each number of markets (`--json` saves them), the second the time of each part of a step. Published figures are in [34](34_port_build_record.md#speed).

## 26.10 Troubleshooting

| Problem | Cause | Fix |
| --- | --- | --- |
| Install fails on scipy | not Python 3.12 | make the environment with 3.12 |
| `Could not locate the config/ directory` | run outside the checkout | run from the root, or set `CDA_CONFIG_DIR` |
| `KeyError ... has no key` | a key is missing from a config file | put it back |
| `... differs from env_defaults.json` | a layout key was changed in one file | change it in both ([18](18_configuration.md) §1.3) |
| `unknown market preset`, `unknown PPO settings` | a misspelled name | correct it |
| A restore is refused | the settings changed since the save | change them back, or start a new run |
| `NavConservationError` | money appeared or vanished: a bug | keep the run folder and open an issue |
| `CapacityError` | the book, tape or queue was full | set `max_resting_orders` (7 for 8 agents), or raise `jax_exchange.book_capacity` |
| No champion ever appears | none was far enough ahead, or it lost the head-to-head test | read `league` in `progress.jsonl`, and [08](08_self_play_league.md) §7 |
| The first iteration is slow | JAX is compiling | normal; it repeats when a size changes |
| Another JAX program in the same process behaves oddly | this package turns on 64-bit numbers | use separate processes |
| `python test_x.py` does nothing | tests need pytest | `python -m pytest path/to/test_x.py` |

## 26.11 Before you push

[CONTRIBUTING](CONTRIBUTING.md) §3 has the checks.
