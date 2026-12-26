# gym_continuousDoubleAuction_jax

gym-CDA in JAX: the same behavior and file structure, as pure functions on array state. The plan is [parity_plan.md](../packages/cda_selfplay/docs/parity_plan.md); the state of the work is below.

| Phase | State |
| --- | --- |
| 0. Scaffold: package, config loader, integer money, golden fixtures, register | done ([phase0.md](docs/phase0.md)) |
| 1a. Order book, the sequential engine | done ([phase1.md](docs/phase1.md)) |
| 1b. Batch clearing | done ([phase1.md](docs/phase1.md)) |
| 2a. Account ledger | done ([phase2.md](docs/phase2.md)) |
| 2b-i. Trader decisions | done ([phase2.md](docs/phase2.md)) |
| 2b-ii. Placing and settling | done ([phase2.md](docs/phase2.md)) |
| 3a. Action decoding | done ([phase3.md](docs/phase3.md)) |
| 3b-i, 3b-ii. The observation: public part, private block, trade tape, bounds | done ([phase3.md](docs/phase3.md)) |
| 3c. Reward, bankruptcy, terminal valuation | done ([phase3.md](docs/phase3.md)) |
| 3d. Liquidation (margin, book close-out, ADL, gradual mode) | done ([phase3.md](docs/phase3.md)) |
| 3e. The info record and the exogenous market | done ([phase3.md](docs/phase3.md)) |
| 3f. The step (`reset`, `step`) | done ([phase3.md](docs/phase3.md)) |
| 3b-iii. The levels book mode | not started |
| 4. Env wrapper (`reset`, `step_auto`, batching, `CDA_rand`) | done ([phase4.md](docs/phase4.md)) |
| 5a. The policy (network, action distribution, mask) | done ([phase5.md](docs/phase5.md)) |
| 5b. PPO (GAE, the loss, schedules, Adam) | done ([phase5.md](docs/phase5.md)) |
| 5c. Rollouts and the update loop | done ([phase5.md](docs/phase5.md)) |
| 5d. The league | done ([phase5.md](docs/phase5.md)) |
| 5e. Checkpoints and the episode record | done ([phase5.md](docs/phase5.md)) |
| 5f. The run driver, evaluation, the activity and the NAV audit | done ([phase5.md](docs/phase5.md)) |
| 6a. `visualize/` | done ([phase6.md](docs/phase6.md)) |
| 6b. The probe harness | done ([phase6.md](docs/phase6.md)) |
| 6c. Docs (a [map](docs/map.md) to gym-CDA's numbered documents; getting started, testing, logging, configuration) | done |
| 7a. Research layer: the hidden value | removed ([17 §235](../docs/17_changelog.md)) |
| 7b. Signals, and the overlay mechanism | removed ([17 §235](../docs/17_changelog.md)) |
| 7c. Need traits | removed ([17 §235](../docs/17_changelog.md)) |
| 7d. Settlement at the hidden value (the research reward) | removed ([17 §235](../docs/17_changelog.md)) |
| 7e. The three-head action | removed ([17 §235](../docs/17_changelog.md)) |
| 7f-i. Per-episode ranges and per-agent capital | removed ([17 §235](../docs/17_changelog.md)) |
| 7f-ii. Per-episode fees, fee tiers and the matching draw | removed ([17 §235](../docs/17_changelog.md)) |
| 7f-iii. Random seats and sitting out | removed ([17 §235](../docs/17_changelog.md)) |
| 7g-i. The instruments that read arrays | removed ([17 §234](../docs/17_changelog.md)) |
| 7g-ii. The exchange's record, the census over it, known truth | removed ([17 §235](../docs/17_changelog.md)) |
| 7h-i. The K1 training check | removed ([17 §234](../docs/17_changelog.md)) |
| 7h-ii. Stage 2 | removed ([17 §234](../docs/17_changelog.md)) |

Every place this package differs from gym-CDA is in [docs/parity_divergences.md](docs/parity_divergences.md).

```bash
python -m pytest gym_continuousDoubleAuction_jax/test -q     # from the repository root
python gym_continuousDoubleAuction_jax/test/golden/generate.py   # regenerate fixtures, on purpose only
```

Importing the package turns JAX's 64-bit mode on, process-wide (money is `int64`). Do not import it in the same process as `cda_selfplay`, which assumes float32 defaults.
