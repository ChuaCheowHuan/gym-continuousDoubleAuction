# gym-continuousDoubleAuction

A multi-agent reinforcement learning environment built around a simulated stock exchange: a
continuous double auction with a price-time priority limit order book. Agents are traders who
place market, limit, modify and cancel orders against each other. By default all liquidity, every
price and every profit come from the agents themselves. The `exogenous` key adds a hidden
fundamental value, traders who do not learn and a replayed order book
([docs/31](docs/31_exogenous_market.md)).

gym-CDA is written in JAX ([`gym_continuousDoubleAuction_jax/`](gym_continuousDoubleAuction_jax/README.md)).
The exchange, the ledger and the league are pure functions over array state, so `jit` compiles a
step and `vmap` runs thousands of markets side by side on one device. Training is league self-play
with PPO, written in JAX as well.

> **The RLlib implementation was retired.** The original Gymnasium / Ray RLlib version was deprecated and then
> deleted (issue #553); it is in git history at the tag `rllib-final`. The JAX tests compare against its outputs,
> frozen as fixtures. [MOVED.md](https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction/blob/c12f7a0df6e09b19ff9fd0f2f069b1512174b3cb/docs/history/rllib/MOVED.md) lists what moved.

> **Research only.** This repository is not meant for real trading in any form. See the
> [disclaimer](#disclaimer).

---

## Highlights

- **A working exchange.** A matching engine with price-time or pro-rata allocation, sequential or
  batch clearing, and self-match prevention. Money is integer units (10^-8), so the ledger is
  exact: total NAV plus fees equals the starting cash, to the unit.
- **Risk controls.** Every order is checked against free cash. Initial and maintenance margin,
  liquidation and auto-deleveraging are built in, and maker and taker fees are configurable,
  or redrawn every episode (`market_variety`).
- **A learning problem designed to be learnable.** Each agent observes the book and its own
  account (233 floats). The action has five heads and is masked to the actions that are
  possible. The reward has six signed terms in units of starting capital.
- **League self-play.** Trainable policies play against random baselines and frozen champion
  snapshots, drawn by weighted matchmaking. A promotion must win a head-to-head gate first, and
  a payoff matrix with Elo ratings tracks the league.
- **Fast.** About 135,000 environment steps per second at 4,096 environments on one RTX 4060,
  against 1,815 for the RLlib implementation
  ([phase4](gym_continuousDoubleAuction_jax/docs/phase4.md)).
- **Reproducible and tested.** Every value lives in `config/*.json`, and every random draw is an
  explicit key. Runs resume from checkpoints. Every difference from the RLlib implementation is a
  numbered entry, with its reason, in the
  [divergence register](gym_continuousDoubleAuction_jax/docs/parity_divergences.md).

## How it fits together

```mermaid
flowchart BT
    L1["<b>Matching engine</b><br/>envs/orderbook/<br/>fixed-slot limit order book, batch clearing"]
    L2["<b>Trader + accounting</b><br/>envs/agent/ · envs/account/<br/>cash check, escrow, int64 ledger, liquidation"]
    L3["<b>Environment</b><br/>envs/exchg/ · continuousDoubleAuction_env.py<br/>observation, action, reward, reset and step"]
    L4["<b>Training</b><br/>train/<br/>PPO, rollouts, league self-play"]
    X["<b>config/</b> · logging<br/>every value, every log record"]
    V["<b>visualize/</b> · train/probe/<br/>charts, reward-free probe"]

    L1 --> L2 --> L3 --> L4
    X -.-> L3
    X -.-> L4
    L4 -.-> V

    classDef learn fill:#2E4986,stroke:#1F3366,color:#fff
    classDef book fill:#0E6F58,stroke:#0A5242,color:#fff
    classDef ledger fill:#A44029,stroke:#7A2F1E,color:#fff
    classDef neutral fill:#49515F,stroke:#2F353F,color:#fff
    class L1 book
    class L2 ledger
    class L3,L4 learn
    class X,V neutral
```

Each layer builds on the one below it. The paths are inside `gym_continuousDoubleAuction_jax/`.
[docs/02_architecture.md](docs/02_architecture.md) draws one step end to end.

## Quick start

Python 3.12. JAX on CPU is enough for everything here. A GPU run needs Linux or WSL2, because JAX
has no CUDA build for native Windows ([requirements](docs/00_getting_started.md)). In a virtual
environment:

```bash
pip install -e ".[dev,plot]"                                      # the development install
pip install "jax==0.12.1" "optax==0.2.9"                          # CPU JAX; the CUDA wheel on a GPU box

python gym_continuousDoubleAuction_jax/CDA_rand.py --agents 4 --steps 200 --envs 64   # the exchange, random agents
python -m gym_continuousDoubleAuction_jax.train.cli --iters 16 --num-envs 256         # league self-play (PPO)
python -m pytest gym_continuousDoubleAuction_jax/test -q                              # the JAX suite (about an hour on CPU)
```

[Getting started](docs/00_getting_started.md) has the details and what to do after the first run.

## Documentation

All documentation is in [`docs/`](docs/map.md). Its index maps every document and gives
reading paths for common goals. The RLlib implementation's documents were in `deprecated/docs/`,
and are at the tag `rllib-final`.

| Start with | For |
|---|---|
| [00 Getting started](docs/00_getting_started.md) | Install, check, first training run |
| [01 Overview](docs/01_overview.md) | What the project is and the question it is built to ask |
| [02 Architecture](docs/02_architecture.md) | Layers, modules, the step lifecycle, data flow |
| [Divergence register](gym_continuousDoubleAuction_jax/docs/parity_divergences.md) | Every way the JAX implementation differs from the RLlib one, and why |
| [26 Runbook](docs/26_runbook.md) | Every command: configure, train, resume, inspect, troubleshoot |
| [15 Findings](docs/15_findings_and_recommendations.md) | Where the project stands, and what is still open |
| [29 Fixed issues](docs/29_fixed_issues.md) | Every problem found and fixed, with how it was found and what fixed it |
| [28 Glossary](docs/28_glossary.md) | The terms the documents use |
| [Contributing](docs/CONTRIBUTING.md) | How to set up, the rules a change follows, what to run before pushing |

## Project status and history

This is version 2. Version 1 (2020) is on the
[`original_v1`](https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction/tree/original_v1)
branch, with its own [README](https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction/blob/original_v1/README.md). The
[changelog](docs/17_changelog.md) records what changed since then and why.

## Acknowledgements

The order book matching engine is adapted from
[dyn4mik3/OrderBook](https://github.com/dyn4mik3/OrderBook).

## Disclaimer

This repository is meant for research purposes only and must **never** be used for trading of
any form. Past performance is no guarantee of future results. If you suffer losses from using
this repository, you alone are responsible for them. The author will **not** be held responsible
in any way.

## How to cite

> Chua Cheow Huan. (2026). *gym-continuousDoubleAuction* (Version 2.8.0) [Computer software].

Citations in other formats are under **"Cite this repository"** on the repository page
([`CITATION.cff`](CITATION.cff)). For version 1.0.0, cite the
[`original_v1`](https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction/tree/original_v1)
branch.

## License

See [LICENSE](LICENSE).
