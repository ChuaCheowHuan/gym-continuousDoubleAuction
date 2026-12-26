# gym-continuousDoubleAuction

A simulated stock exchange in which AI agents learn to trade against each other. It is a continuous double auction with a full order book. Agents place market, limit, modify and cancel orders, and by default every price and every profit comes from the agents themselves.

It is written in JAX, so one graphics card runs thousands of markets at once. Agents learn with PPO in a self-play league.

> **Research only.** Never use this for real trading. See the [disclaimer](#disclaimer).

## What it offers

- **A real matching engine.** Price-time or pro-rata priority, orders matched one by one or in batches, and no trading with oneself.
- **Exact money.** All amounts are whole units of 10^-8, so no money ever appears or vanishes.
- **Risk controls.** Cash checks, margin, liquidation and fees.
- **A clear learning problem.** Each agent sees 233 numbers, chooses a five-part action, and is paid the change in its wealth. Impossible actions are masked.
- **A league.** Networks train against random traders and frozen champions, and a new champion must first win head to head.
- **Outside traders, if you want them.** A hidden true value, informed and noise traders, market makers, or a recorded order book ([31](docs/31_exogenous_market.md)).
- **Speed.** About 135,000 steps per second with 4,096 markets on one RTX 4060 ([34](docs/34_port_build_record.md)).
- **Repeatable.** Every setting is in `config/`, and every random draw comes from a seed.

No run at scale has shown a profitable policy yet. [Findings](docs/15_findings_and_recommendations.md) says what is open.

## How it fits together

```mermaid
flowchart TB
    subgraph E["Environment (envs/)"]
        A["Actions of<br/>all agents"] --> B["Order book<br/>matches orders"]
        B --> C["Accounts<br/>cash, position, risk"]
        C --> O["Observation<br/>and reward"]
    end
    subgraph T["Training (train/)"]
        P["Policies"] --> U["PPO update"]
        U --> P
        P -->|"frozen copies"| L["League of<br/>opponents"]
    end
    O --> P
    P --> A
    L --> A
    CFG["config/"] -.-> E
    CFG -.-> T
    T -.-> V["Charts, probe"]
```

The code is in [`gym_continuousDoubleAuction_jax/`](gym_continuousDoubleAuction_jax/README.md). [Architecture](docs/02_architecture.md) follows one step from end to end.

## Quick start

You need Python 3.12. A CPU is enough to try everything; a GPU needs Linux or WSL2. In a virtual environment:

```bash
pip install -e ".[dev,plot]"

# random agents on the exchange
python gym_continuousDoubleAuction_jax/CDA_rand.py --agents 4 --steps 200 --envs 64

# train a small league
python -m gym_continuousDoubleAuction_jax.train.cli --num-envs 16 --max-step 256 --iters 1
```

[Getting started](docs/00_getting_started.md) explains each step and what to do next.

## Documentation

Everything is in [`docs/`](docs/map.md).

| Read | For |
| --- | --- |
| [Map](docs/map.md) | every page, and reading paths |
| [Overview](docs/01_overview.md) | what this is and why |
| [Runbook](docs/26_runbook.md) | every command, and troubleshooting |
| [Configuration](docs/18_configuration.md) | every setting |
| [Glossary](docs/28_glossary.md) | the terms |
| [Contributing](docs/CONTRIBUTING.md) | how to change something |

## Versions

This is version 2, in JAX. The earlier Ray RLlib version is in git history at the tag `rllib-final`; the [register](docs/33_divergence_register.md) lists how the two differ. Version 1 (2020) is on the [`original_v1`](https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction/tree/original_v1) branch. The [changelog](docs/17_changelog.md) records what changed.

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
