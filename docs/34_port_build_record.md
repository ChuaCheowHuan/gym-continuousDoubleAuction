# How the port was built and checked

A record of how the JAX package came to be, kept because it says how far "the same as the RLlib version" was tested. It is history: for what the code does today read the other pages, and for the differences that remain read the [register](33_divergence_register.md).

The original plan and the eight build logs are in the git history (`git show 5d17462:gym_continuousDoubleAuction_jax/docs/`).

## What was promised

- **Same behavior.** Given the same config and the same random draws, a JAX step returns the same observation, reward, done flags and info. Every draw is an argument of the step, which is what makes that testable.
- **Same layout.** The same folders and file names, with pure functions on arrays in place of classes.
- **Same training arithmetic, not the same weights.** Loss, advantage and masking agree on the same batch to float tolerance. Two numerical stacks cannot produce identical training runs.

## Decisions

| # | Question | Answer (2026-12-21) |
| --- | --- | --- |
| 1 | Where does it live? | A top-level package, `gym_continuousDoubleAuction_jax/` |
| 2 | How is money stored? | `int64` counts of 10^-8 of a tick-contract. Fee rates with up to four decimals in basis points are exact, and the largest value is about 10^5 times the default starting cash. A config that would not fit is refused at load |
| 3 | What happens to the older research market? | Kept as optional layers, later removed (below) |
| 4 | How much of training is ported? | The whole self-play league |

## How it was checked

```mermaid
flowchart LR
    S["Seeded inputs<br/>and explicit draws"] --> R["RLlib version"]
    S --> J["JAX version"]
    R --> C{"Equal?"}
    J --> C
    C -->|yes| G["Store the RLlib output<br/>as a golden fixture"]
    C -->|no| D["Fix it, or enter it<br/>in the register"]
    G --> T["Today's tests compare<br/>with the stored output"]
```

Each part was also tested by **planted bugs**: a small error was put in the new code on purpose, and the tests had to fail. A count such as 12/13 means 13 bugs were planted and 12 were caught; the ones that survived were examined and either had no effect or led to a new test.

| Part | Built | Planted bugs caught |
| --- | --- | --- |
| Package, config loader, money, fixtures | 2026-12-21 | |
| Order book, one order at a time | 2026-12-21 | 5/5 |
| Batch clearing | 2026-12-21 | 8/8 |
| Account ledger | 2026-12-21 | 10/10 |
| Trader's decisions and cash check | 2026-12-21 | 12/12 |
| Placing and settling orders | 2026-12-21 | 15/17 |
| Action decoding | 2026-12-21 | 8/8 |
| Observation | 2026-12-21 | 12/13 and 19/19 |
| Reward, bankruptcy, terminal valuation | 2026-12-21 | 29/29 |
| Liquidation | 2026-12-21 | 32/32 |
| Info and background traders | 2026-12-21 | 31/31 |
| The step | 2026-12-21 | 20/26 |
| Environment wrapper and batching | 2026-12-21 | 10/12 |
| Policy | 2026-12-21 | 18/18 |
| PPO | 2026-12-21 | 24/24 |
| Rollouts and update loop | 2026-12-22 | 24/24 |
| League | 2026-12-22 | 23/24 |
| Checkpoints and episode record | 2026-12-22 | 26/29 |
| Run driver, evaluation, charts | 2026-12-22 | |
| Probe harness | 2026-12-22 | 14/15 |

A blank means no count is given in the build log's summary for that part. The RLlib version was deleted once its outputs were frozen ([17](17_changelog.md)).

## Speed

Environment steps per second under random actions, on an RTX 4060 under WSL2. These are the figures of the build, after its speed pass; run `python -m gym_continuousDoubleAuction_jax.bench.env` for your machine.

| Version | Environments at once | Steps per second |
| --- | --- | --- |
| RLlib, one core | 1 | 1,815 |
| JAX, CPU | 1 | 4,339 |
| JAX, CPU | 16 | 10,726 |
| JAX, CPU | 256 | 11,569 |
| JAX, GPU | 1 | 152 |
| JAX, GPU | 256 | 12,740 |
| JAX, GPU | 4,096 | 134,808 |
| JAX, GPU | 16,384 | 154,643 |

One environment on the GPU is slower than on the CPU: the GPU pays only when it steps many markets together. Two changes at 4,096 environments: 8 agents gave 65,315 and batch clearing 66,494.

**Book capacity costs time.** At 4,096 environments a step took 157, 49 and 32 ms with 256, 64 and 32 slots a side. That is why `book_capacity` is 64 and not a safely huge number.

## The research layer

A second set of features was built on top on 2026-12-22 and 23: a hidden value with private signals, traits that make agents need to trade, a three-head action, per-episode settings, scripted random seats, and the runners that trained on them. It was off by default and was **removed** when that research moved out of this repository ([17](17_changelog.md) §234, §235). Nothing of it is left in the code or the config.
