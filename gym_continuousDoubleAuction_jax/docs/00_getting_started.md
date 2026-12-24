# Getting started

> This package is gym-CDA now, and the repository's [getting started](../../docs/00_getting_started.md) is its getting-started page.
> This page is kept as the port's record.

The package is `gym_continuousDoubleAuction_jax`: gym-CDA's environment and league self-play as pure JAX functions. Everything is
run from the repository root. [map.md](map.md) says where the other documents are.

## Install

The package reads gym-CDA's config files and loader and its tests compare against gym-CDA, so install gym-CDA first, then JAX and
optax. JAX on CPU is enough for everything here; a GPU run needs WSL2 or Linux (JAX has no CUDA build for native Windows).

```bash
pip install -e ".[plot]"                  # gym-CDA, with matplotlib for the charts
pip install "jax==0.12.1" "optax==0.2.9"  # CPU; use the CUDA wheel of jax on a GPU box
```

Importing the package turns JAX's 64-bit mode on for the whole process, because money is `int64`. Do not import it in the same
process as `cda_selfplay`, which assumes 32-bit defaults.

## The environment

```bash
python gym_continuousDoubleAuction_jax/CDA_rand.py                       # the smoke run: defaults from config/cli_defaults.json
python gym_continuousDoubleAuction_jax/CDA_rand.py --agents 8 --steps 200 --envs 64
```

```python
import jax
from gym_continuousDoubleAuction_jax.envs.continuousDoubleAuction_env import (
    continuousDoubleAuctionEnv,
)

env = continuousDoubleAuctionEnv({"num_of_agents": 4, "init_cash": 20000, "max_step": 100})
state, obs, info = env.reset(jax.random.PRNGKey(0))
state, out = env.step(state, env.sample_action(jax.random.PRNGKey(1)), jax.random.PRNGKey(2))
# out.obs, out.reward, out.reported, out.terminated, out.info ... : arrays over agents
```

`env.step_batch` steps a batch of environments at once, with auto-reset. [phase4.md](phase4.md) has the API.

## Train

```bash
python -m gym_continuousDoubleAuction_jax.train.cli --iters 16 --num-envs 256 --log-base-dir runs/results
python -m gym_continuousDoubleAuction_jax.train.cli --iters 32 --restore --run-id <the run id>   # resume
python -m gym_continuousDoubleAuction_jax.train.cli --iters 16 --market-preset realistic       # the realistic market
```

Every flag defaults to `config/train_config.json`; a flag overrides it. A run writes `<log-base-dir>/<run-id>/progress.jsonl` and
`checkpoints/iter_<n>/`. See [11_logging_and_observability.md](11_logging_and_observability.md). From Python, `train.train.train(RunConfig(...))`. `--market-preset` picks a named market from `jax_market_presets` in
`config/tunable_constants.json`: `closed` (the default, today's market) or `realistic` (a fine tick and the background
market; [docs/18](../../docs/18_configuration.md)).

## Look at a run

```python
from gym_continuousDoubleAuction_jax.train import evaluate  # play and (optionally) record episodes
from gym_continuousDoubleAuction_jax.visualize import (
    run_all,
)  # every chart, from the episode record and progress.jsonl
```

```bash
python -m gym_continuousDoubleAuction_jax.visualize.run_all --run-dir <episode record dir> --training-run-dir <run dir>
python -m gym_continuousDoubleAuction_jax.train.probe --episodes 3 --steps 512               # reward-free encoder probe
python -m gym_continuousDoubleAuction_jax.train.probe --checkpoint <iter_dir> --module-id policy_0
```

`evaluate` is a library (there is no command line for it yet): `roll_episode(env, mcfg, params_stack, module_row, key, recorder)`.

## Speed

```bash
python gym_continuousDoubleAuction_jax/bench/env.py --envs 1 64 4096      # environment steps per second
python gym_continuousDoubleAuction_jax/bench/profile.py --envs 4096       # where a step spends its time
```

On the author's RTX 4060 (8 GB) the environment reaches about 135,000 steps per second at 4,096 environments, against 1,815 for
gym-CDA ([phase4.md](phase4.md)).

## Test

```bash
python -m pytest gym_continuousDoubleAuction_jax/test -q                 # about 25 minutes on CPU
```
