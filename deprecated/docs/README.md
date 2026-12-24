# Deprecated documents

These documents describe parts of the RLlib implementation of gym-CDA that the JAX
implementation does not have. They moved here unchanged, apart from a deprecation note under
each title, and links and paths updated for the new folders. The diagrams are the Mermaid blocks inside
them. [MOVED.md](../MOVED.md) records every move.

| Document | What it covered | Why there is no JAX counterpart |
|---|---|---|
| [09_distributed_training.md](09_distributed_training.md) | `num_env_runners` and `num_learners` | One process, a batch of environments on one device |
| [19_docker.md](19_docker.md) | The Ray and torch GPU training image, now `deprecated/docker/ml/` | JAX runs wherever JAX does; GPU JAX runs under WSL2 |
| [20_colab.md](20_colab.md) | The `CDA_train.ipynb` notebook on Colab | No notebook drives the JAX trainer |
| [30_extensions.md](30_extensions.md) | Extension packages that plug into RLlib's learner | PPO with the `mlp` encoder only |
| [32_algorithms.md](32_algorithms.md) | The algorithm menu: PPO, APPO, IMPALA, SAC | PPO only |

The documents that describe what both implementations share stay in [`docs/`](../../docs/map.md).
They are rewritten for the JAX implementation in step 3.
