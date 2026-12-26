# 0. Getting started

From a fresh clone to a first training run in four steps. The [runbook](26_runbook.md) covers everything after that: resuming, inspecting, probing and fixing runs.

Run every command from the repository root.

## 0.1 The path

```mermaid
flowchart LR
    A["1. Install<br/>Python 3.12 venv<br/>pip install -e .[dev,plot]"] --> B["2. Check<br/>CDA_rand.py, pytest"]
    B --> C["3. Train<br/>train.cli"]
    C --> D["4. Look<br/>visualize.run_all<br/>train.probe"]
    D --> E["Next<br/>the runbook"]
```

## 0.2 What you need

A 64-bit machine with Python 3.12, 2 CPU cores, 8 GB of RAM and 10 GB of free disk runs everything on the CPU. A GPU makes training much faster, because thousands of markets step together in one compiled program.

| | Minimum | Recommended |
| --- | --- | --- |
| **OS** | 64-bit Linux, or Windows (CPU only) | Linux, or WSL2 on Windows for a GPU: JAX has no CUDA build for native Windows. macOS is not tested |
| **Python** | 3.12 | 3.12 (`setup.py` accepts no other version) |
| **GPU** | none | NVIDIA |
| **Disk** | about 1 GB for the venv | 10 GB, with room for runs |
| **Network** | to install | none at run time |

What to expect on a Windows machine without a GPU (measured 2026-12-24):

| Task | Time |
| --- | --- |
| `CDA_rand.py` with its defaults (1,000 steps, 4 agents, 1 market) | 10 s, mostly compiling |
| `CDA_rand.py --agents 4 --steps 200 --envs 64` | 9 s |
| One training iteration at `--num-envs 16 --max-step 256` | 27 s, mostly compiling |
| All JAX tests (830) | under an hour; CI runs them as three shards at once |

An RTX 4060 steps about 135,000 environments per second with 4,096 markets at once ([34](34_port_build_record.md#speed)).

## 0.3 Install

```bash
git clone https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction.git
cd gym-continuousDoubleAuction
python3.12 -m venv .venv && source .venv/bin/activate
python -m pip install --upgrade pip setuptools wheel
pip install -e ".[dev,plot]"
```

This brings `jax==0.12.1` for the CPU. On a GPU machine, also install the CUDA wheel of the same version ([runbook](26_runbook.md) §26.1).

`setup.py` is the one list of requirements, and `requirements-lock.txt` is the resolved set that CI audits. To use the package without developing it, leave out `dev`:

```bash
pip install .                # numpy, jax, optax
pip install ".[plot]"        # and the charts (matplotlib, pandas, pyarrow)
pip install ".[parquet]"     # and the per-step episode record (pyarrow)
```

Importing the package turns on JAX's 64-bit mode for the whole process, because money is stored as `int64`. Do not import it beside code that relies on 32-bit defaults.

## 0.4 Check that it works

```bash
# the exchange alone, random agents, no learning
python gym_continuousDoubleAuction_jax/CDA_rand.py --agents 4 --steps 200 --envs 64

# one file of the JAX tests, then the repository checks (under a minute)
python -m pytest gym_continuousDoubleAuction_jax/test/test_orderbook.py -q
python -m pytest tests -q
```

The first command ends with `completed 200 steps with 4 random agents in 64 environment(s).`. Always run tests through `pytest`; running a test file with `python` does nothing.

From Python:

```python
import jax
from gym_continuousDoubleAuction_jax.envs.continuousDoubleAuction_env import (
    continuousDoubleAuctionEnv,
)

env = continuousDoubleAuctionEnv({"num_of_agents": 4, "init_cash": 20000, "max_step": 100})
state, obs, info = env.reset(jax.random.PRNGKey(0))
state, out = env.step(state, env.sample_action(jax.random.PRNGKey(1)), jax.random.PRNGKey(2))
# out.obs, out.reward, out.terminated, out.info: arrays with one row per agent
```

`env.step_batch` steps many markets at once and restarts each one that ends.

## 0.5 Train

```bash
python -m gym_continuousDoubleAuction_jax.train.cli --iters 16 --num-envs 256
```

This trains by self-play with PPO. Every value comes from `config/`; a flag changes one value for one run, for example `--seed 1` or `--market-preset realistic`. `--help` lists them all.

| Output | Where |
| --- | --- |
| Metrics of each iteration | `runs/results/<run_id>/progress.jsonl` |
| Checkpoints | `runs/results/<run_id>/checkpoints/iter_<n>/` |

`--restore --run-id <run_id>` continues a run from its last checkpoint. `--log-base-dir` moves the output.

## 0.6 Look at the result

```bash
python -m gym_continuousDoubleAuction_jax.visualize.run_all --run-dir <episode record dir> --training-run-dir runs/results/<run_id>
python -m gym_continuousDoubleAuction_jax.train.probe --checkpoint runs/results/<run_id>/checkpoints/iter_00016 --module-id policy_0
```

Episodes are played and recorded from Python, with `train.evaluate.roll_episode`; there is no command for it yet.

## 0.7 Where to go next

| You want to | Read |
| --- | --- |
| Understand the market and the agents | [01](01_overview.md), then [02](02_architecture.md) |
| Change a value | [18](18_configuration.md) |
| Resume, inspect or troubleshoot a run | [26](26_runbook.md) |
| See what is still open | [15](15_findings_and_recommendations.md) |
| Look up a term | [28](28_glossary.md) |
| Find the page for a file | [map](map.md) |
| Contribute | [CONTRIBUTING](CONTRIBUTING.md) |
