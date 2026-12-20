# Packages

The packages remain part of the repository's source and should be retained and versioned.

| Package | Role under the current plan |
|---|---|
| [cda_selfplay](../packages/cda_selfplay/README.md) | JAX self-play implementation used for the staged research program. |
| [cda_rsi](../packages/cda_rsi/README.md) | RSI evaluation, gated candidate search, replay and supporting run infrastructure. |
| [cda_cbp](../packages/cda_cbp/README.md) | Optional continual backpropagation extension for the RLlib reference. |
| [cda_jepa](../packages/cda_jepa/README.md) | Optional JEPA representation-learning extension for the RLlib reference. |
| [cda_disco_rl](../packages/cda_disco_rl/README.md) | Optional DiscoRL learning extension for the RLlib reference. |

The [active research plan](research/README.md) governs research sequencing. The three RLlib extensions are available for reference and future authorized work. Training remains paused.

Package documentation, READMEs and versioned evaluation assets stay with their owning components. The RSI gate search and ledger read files under `packages/cda_rsi/docs/results/`, including the registered model and arms ledger; the self-play stage plan is in `packages/cda_selfplay/docs/stage2_plan.json`. These are versioned experiment inputs and records used by the code or tests. Newly generated local run output belongs under the repository's `runs/` tree. The registered source and checksum manifests there are versioned separately from generated output. See [research documentation](research/README.md) and [extensions](30_extensions.md).
