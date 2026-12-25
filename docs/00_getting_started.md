# 0. Getting Started

What a machine needs, then a fresh clone to a first training run in four steps. Each step links to the page with the
full detail. Once this works, the [runbook](26_runbook.md) is the operator's reference for
everything after it.

gym-CDA is the JAX package `gym_continuousDoubleAuction_jax/`. Everything is run from the repository root. The RLlib
implementation it replaced is in `deprecated/`, and its version of this page is
[deprecated/docs/00_getting_started.md](../deprecated/docs/00_getting_started.md).

---

## 0.1 The path

```mermaid
flowchart LR
    A["1 · Install<br/>Python 3.12 venv,<br/>pip install -e .[dev,plot]<br/>+ jax, optax"] --> B["2 · Check<br/>CDA_rand + pytest"]
    B --> C["3 · Train<br/>train.cli"]
    C --> D["4 · Look<br/>visualize.run_all,<br/>train.probe"]
    D --> E["Next: configure,<br/>resume, probe<br/>(runbook)"]
```

## 0.2 What you need

**The short answer:** a 64-bit machine with Python 3.12, 2 CPU cores, 8 GB of RAM and 10 GB of free disk runs
everything on the CPU. A GPU makes training much faster, because a step of thousands of environments compiles to one
device program. JAX has no CUDA build for native Windows, so a GPU run needs Linux or WSL2.

| | Minimum | Recommended |
|---|---|---|
| **OS** | 64-bit Linux, or Windows (CPU) | Linux (CI uses GitHub's `ubuntu-latest`), or Windows with WSL2 for a GPU. macOS is not tested |
| **Python** | 3.12 | 3.12, the only version CI tests (`setup.py` says `>=3.12,<3.13`) |
| **JAX** | `jax==0.12.1`, `optax==0.2.9`, CPU | The CUDA wheel of the same `jax` on a GPU box |
| **GPU** | None | Optional, NVIDIA under Linux or WSL2 |
| **Disk** | A few GB: the install includes Ray and torch, which the deprecated reference implementation needs | 10 GB, with room for run output |
| **Network** | Install time only | None at run time |

### What to expect

Measured on this repository's Windows CPU machine (2026-12-24), JAX on CPU:

| Task | Wall time |
|---|---|
| `CDA_rand.py`, defaults (1,000 steps, 4 random agents, 1 environment) | 10 s, most of it compiling |
| `CDA_rand.py --agents 4 --steps 200 --envs 64` | 9 s |
| One training iteration at `--num-envs 16 --max-step 256` (1,024 env steps) | 27 s, most of it compiling |
| The JAX suite, `pytest gym_continuousDoubleAuction_jax/test` (974 tests) | 1 h 05 min. CI splits it into four shards of 13 to 23 minutes each |

On an RTX 4060 (8 GB) the environment alone reaches about 135,000 steps per second at 4,096 environments, against
1,815 for the deprecated RLlib implementation ([phase4](../gym_continuousDoubleAuction_jax/docs/phase4.md)).

## 0.3 Install

```bash
git clone https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction.git
cd gym-continuousDoubleAuction
python3.12 -m venv .venv && source .venv/bin/activate
python -m pip install --upgrade pip setuptools wheel

# CPU-only machine: take the CPU torch wheel first so the CUDA build is not pulled in.
pip install torch==2.13.0 --index-url https://download.pytorch.org/whl/cpu

pip install -r requirements.txt
pip install -e ".[rllib,dev,plot]"          # jax==0.12.1, optax==0.2.9 (CPU); on a GPU box, the CUDA wheel of the same jax
```

That is the development install: gym-CDA, `gym_continuousDoubleAuction_jax`, and the deprecated RLlib package,
`gym_continuousDoubleAuction`, from `deprecated/`, with everything the tests need. gym-CDA imports nothing of the
deprecated package at run time: it reads the root `config/` through its own loader. Its tests compare against it step by
step, which is why the repository still installs it ([MOVED.md](../deprecated/MOVED.md)).

To use gym-CDA without the reference, install the package with no extras. Its requirements are numpy, `jax==0.12.1` and
`optax==0.2.9`, with no Ray, torch or gymnasium, and no torch wheel to pick first:

```bash
pip install .                               # gym-CDA: numpy, jax, optax
pip install ".[plot]"                       # + the charts in visualize/ (matplotlib, pandas, pyarrow)
pip install ".[parquet]"                    # + the per-step episode record (pyarrow)
pip install ".[rllib]"                      # + the deprecated RLlib package's stack (Ray, torch, gymnasium, ...)
```

Importing the JAX package turns JAX's 64-bit mode on for the whole process, because money is `int64`. Do not import it
in the same process as `packages/cda_selfplay`, which assumes 32-bit defaults.

## 0.4 Check that it works

```bash
# the exchange alone, random agents, no learning
python gym_continuousDoubleAuction_jax/CDA_rand.py --agents 4 --steps 200 --envs 64

# the JAX suite (about an hour on one CPU; a single file is quicker)
python -m pytest gym_continuousDoubleAuction_jax/test -q
python -m pytest gym_continuousDoubleAuction_jax/test/test_orderbook.py -q

# the repository checks, and the deprecated reference package's own tests (about 3 minutes)
python -m pytest tests deprecated/gym_continuousDoubleAuction/test -q
```

The first command ends with `completed 200 steps with 4 random agents in 64 environment(s).`. Use `pytest` to run
tests. Running a test file directly with `python test_x.py` does nothing.

From Python:

```python
import jax
from gym_continuousDoubleAuction_jax.envs.continuousDoubleAuction_env import (
    continuousDoubleAuctionEnv,
)

env = continuousDoubleAuctionEnv({"num_of_agents": 4, "init_cash": 20000, "max_step": 100})
state, obs, info = env.reset(jax.random.PRNGKey(0))
state, out = env.step(state, env.sample_action(jax.random.PRNGKey(1)), jax.random.PRNGKey(2))
# out.obs, out.reward, out.terminated, out.info ...: arrays with one row per agent
```

`env.step_batch` steps a batch of environments at once, with auto-reset ([phase4](../gym_continuousDoubleAuction_jax/docs/phase4.md)).

## 0.5 Train

```bash
python -m gym_continuousDoubleAuction_jax.train.cli --iters 16 --num-envs 256
```

This runs league self-play with PPO, with every value from `config/train_config.json` and the `jax_*` groups of
`config/tunable_constants.json` (`num_envs` defaults to 64). A flag overrides one value for one run: `--iters 2` for a
short run, `--seed 1` to pin randomness, `--market-preset realistic` for a fine tick and a background market.
`--help` lists every flag. The run writes:

| What | Where |
|---|---|
| Per-iteration metrics | `runs/results/<run_id>/progress.jsonl` |
| Checkpoints | `runs/results/<run_id>/checkpoints/iter_<n>/` |

`--restore --run-id <run_id>` resumes a run from its last checkpoint. `--log-base-dir` moves the output.

## 0.6 Look at the result

```bash
python -m gym_continuousDoubleAuction_jax.visualize.run_all --run-dir <episode record dir> --training-run-dir runs/results/<run_id>
python -m gym_continuousDoubleAuction_jax.train.probe --checkpoint runs/results/<run_id>/checkpoints/iter_00016 --module-id policy_0
```

`train.evaluate` plays and records episodes from Python (`roll_episode`); it has no command line yet.

## 0.7 Where to go next

| You want to | Read |
|---|---|
| Understand what the market and the agents are | [01_overview.md](01_overview.md), then [02_architecture.md](02_architecture.md) |
| Know how the JAX implementation differs from the RLlib one | the [divergence register](../gym_continuousDoubleAuction_jax/docs/parity_divergences.md) |
| Change a value: agents, cash, reward, network | [18_configuration.md](18_configuration.md) |
| Resume, inspect, probe, troubleshoot | [26_runbook.md](26_runbook.md) |
| Know where the project stands | [15_findings_and_recommendations.md](15_findings_and_recommendations.md) (open), [29_fixed_issues.md](29_fixed_issues.md) (fixed) |
| Look up a term (NAV, mark, ADL, champion…) | [28_glossary.md](28_glossary.md) |
| Contribute | [CONTRIBUTING.md](CONTRIBUTING.md) |
