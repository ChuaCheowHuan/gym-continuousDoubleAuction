# Deprecated documents

This folder holds the RLlib implementation's documents. Two kinds are here.

The documents for parts of the RLlib implementation that the JAX implementation does not have.
They moved here unchanged, apart from a deprecation note under
each title, and links and paths updated for the new folders. The diagrams are the Mermaid blocks inside
them. [MOVED.md](../MOVED.md) records every move.

| Document | What it covered | Why there is no JAX counterpart |
|---|---|---|
| [09_distributed_training.md](09_distributed_training.md) | `num_env_runners` and `num_learners` | One process, a batch of environments on one device |
| [19_docker.md](19_docker.md) | The Ray and torch GPU training image, now `deprecated/docker/ml/` | JAX runs wherever JAX does; GPU JAX runs under WSL2 |
| [20_colab.md](20_colab.md) | The `CDA_train.ipynb` notebook on Colab | No notebook drives the JAX trainer |
| [30_extensions.md](30_extensions.md) | Extension packages that plug into RLlib's learner | PPO with the `mlp` encoder only |
| [32_algorithms.md](32_algorithms.md) | The algorithm menu: PPO, APPO, IMPALA, SAC | PPO only |

The RLlib implementation's own versions of the documents that describe what both share. The
current ones in [`docs/`](../../docs/map.md) describe the JAX implementation, or will once step 3
is done ([MOVED.md](../MOVED.md)). These were copied
as they were before the rewrite, with a note under each title and links recomputed, so a link
from one RLlib document leads to another: [map](map.md),
[00](00_getting_started.md), [01](01_overview.md), [02](02_architecture.md),
[03](03_matching_engine.md), [04](04_accounting.md), [05](05_observation_space.md),
[06](06_action_space.md), [07](07_reward_function.md), [08](08_self_play_league.md),
[10](10_testing.md), [11](11_logging_and_observability.md), [12](12_perspective_rl_researcher.md),
[13](13_perspective_financial_trader.md), [14](14_perspective_ai_engineer.md),
[18](18_configuration.md), [23](23_probe_harness.md), [26](26_runbook.md), [28](28_glossary.md),
[31](31_exogenous_market.md). The RLlib README is [`deprecated/README.md`](../README.md).

The registers and history (15, 16, 17, 27, 29 and CONTRIBUTING) belong to the repository, not to
either implementation, and stay only in `docs/`.
