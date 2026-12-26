# Documentation

The index of everything in this folder: what each document answers, and the order to read them in
for a given goal. The project itself is introduced in the top-level [README](../README.md); what it
is, in depth, starts at [01_overview.md](01_overview.md).

gym-CDA is the JAX package [`gym_continuousDoubleAuction_jax/`](../gym_continuousDoubleAuction_jax/README.md).
The RLlib implementation it replaced was deprecated into `deprecated/` and then deleted (issue
#553). Its code, and its version of every document here, are in git history at the tag
`rllib-final`: every `deprecated/...` path these documents name is at that tag.
[MOVED.md](https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction/blob/c12f7a0df6e09b19ff9fd0f2f069b1512174b3cb/docs/history/rllib/MOVED.md) records what moved. Every document here describes the JAX
implementation ([17](17_changelog.md) sections 219 to 221, and 230). The JAX package's
[own map](../gym_continuousDoubleAuction_jax/docs/map.md) records which phase of the port built each
piece.

The JAX package's own documents are the [divergence register](../gym_continuousDoubleAuction_jax/docs/parity_divergences.md)
(every difference from the RLlib implementation, with its reason) and the build log, one page per
phase ([phase0](../gym_continuousDoubleAuction_jax/docs/phase0.md) to
[phase7](../gym_continuousDoubleAuction_jax/docs/phase7.md), whose research layer was removed, [17 §235](17_changelog.md)). The self-play research plan, its Stage 1c and Stage 2 evidence and its simulator `cda_selfplay` were removed ([17 §237](17_changelog.md)); research starts again on the JAX version.

## Documentation map

```mermaid
mindmap
  root(("gym-continuousDoubleAuction"))
    Orientation
      00 Getting started
      01 Overview
      02 Architecture
      28 Glossary
      17 Changelog
    Simulator
      03 Matching engine
      04 Accounting
      31 Exogenous market
    Learning problem
      05 Observation space
      06 Action space
      07 Reward function
    Training
      08 Self-play league
      11 Logging
    Operations
      26 Runbook
      27 Agent skills
      18 Configuration
      10 Testing
      Contributing
    Assessment
      12 RL researcher
      13 Financial trader
      14 AI engineer
      15 Findings
      29 Fixed issues
      16 Verification log
    Research
      23 Probe harness
    JAX package
      Divergence register
      Build log, phases 0 to 7
```

### Start here

| # | Document | What it answers |
|---|---|---|
| 0 | [00_getting_started.md](00_getting_started.md) | Minimum and recommended hardware with measured run times, then a clone to a first trained policy in four steps |
| 1 | [01_overview.md](01_overview.md) | What this project is, the market it models, the research question, what an episode looks like |
| 26 | [26_runbook.md](26_runbook.md) | Install, check, train, resume, inspect, probe and measure, step by step, with what to watch and a troubleshooting table |
| 2 | [02_architecture.md](02_architecture.md) | The system at a glance, layer map, package tree, the state of one market, one step, batching, a training iteration, where values come from |
| 28 | [28_glossary.md](28_glossary.md) | The market, account, learning and project terms the documents use, each linked to the document that owns it |

### Core mechanisms (reference)

| # | Document | What it answers |
|---|---|---|
| 3 | [03_matching_engine.md](03_matching_engine.md) | Book data structures, limit/market processing, modify-order semantics and the six accounting scenarios, invariants |
| 4 | [04_accounting.md](04_accounting.md) | Cash escrow, order approval, position transitions including atomic flips, mark-to-market, NAV conservation |
| 5 | [05_observation_space.md](05_observation_space.md) | The 48-float grid snapshot (and the 66-float level view): the fixed tick-offset grid shared with the action, `√(V/limit_max_size)` sizing, the six market scalars, temporal stacking, the raw/normalized split, measured bounds and feature scales |
| 6 | [06_action_space.md](06_action_space.md) | The `Dict` action space, ghost-level price anchoring, the two degenerate size dimensions, the legacy `Tuple` design it replaced |
| 7 | [07_reward_function.md](07_reward_function.md) | The six-term formula (five shaping terms, and a sixth shipped at zero for dead order-management actions), its account plumbing, the measured decomposition, a coefficient tuning guide |

### Training

| # | Document | What it answers |
|---|---|---|
| 8 | [08_self_play_league.md](08_self_play_league.md) | League play: seats and modules, champion snapshots, the head-to-head gate and Elo, matchmaking, configuration, how to read a run |
| 10 | [10_testing.md](10_testing.md) | The three suites, how the JAX code is checked against the reference, every JAX test file and repository check, CI, and the gaps |
| 11 | [11_logging_and_observability.md](11_logging_and_observability.md) | What a run records (the `Info`, `progress.jsonl`, the console, the NAV audit, the capacity guard, checkpoints, the episode record) and what the reference package reduced that a JAX run does not |

### Analysis

| # | Document | Audience |
|---|---|---|
| 12 | [12_perspective_rl_researcher.md](12_perspective_rl_researcher.md) | Algorithm, reward design, exploration, sample efficiency, training stability |
| 13 | [13_perspective_financial_trader.md](13_perspective_financial_trader.md) | Microstructure realism, risk, execution, P&L, desk metrics |
| 14 | [14_perspective_ai_engineer.md](14_perspective_ai_engineer.md) | Code quality, packaging, scalability, observability, production readiness |
| 15 | [15_findings_and_recommendations.md](15_findings_and_recommendations.md) | Where the project stands, and what is still open, as GitHub issues |
| 29 | [29_fixed_issues.md](29_fixed_issues.md) | Every problem found and fixed, under its original ID: what was wrong, how it was found, what fixed it |
| 16 | [16_verification_log.md](16_verification_log.md) | Every executed probe and its raw output |
| 17 | [17_changelog.md](17_changelog.md) | What changed since `original_v1` (2020) and why |
| 23 | [23_probe_harness.md](23_probe_harness.md) | Scoring the `mlp` encoder, untrained or from a checkpoint, on microstructure targets without the reward, how to read it, why the probe is linear, and the effective rank of a network on a fixed corpus |
| 31 | [31_exogenous_market.md](31_exogenous_market.md) | The `exogenous` key: a hidden fundamental the position settles at, noise and informed traders, inventory-skewed market makers and a replayed order book, all accounts on the ledger |
| 27 | [27_agent_skills.md](27_agent_skills.md) | The repository's agent skills, where they live, and the ones proposed and not built |

### Configuration and deployment

| # | Document | What it answers |
|---|---|---|
| 26 | [26_runbook.md](26_runbook.md) | The operator's page: every command in order, which command answers which goal, where each output lands, what to watch during a run, and what to do when it goes wrong |
| 18 | [18_configuration.md](18_configuration.md) | The five `config/` files and which implementation reads each, the loader's rules, precedence between file and flags, the layout keys a run cannot change, every key, how to add one |

### Contributing

| Document | What it answers |
|---|---|
| [CONTRIBUTING.md](CONTRIBUTING.md) | How to set up for development, the rules every change follows, the checks to run before pushing, how reviews file issues |

### Version 1

The original 2020 README and its plots are on the
[`original_v1`](https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction/blob/original_v1/README.md)
branch.

---

## Reading paths

**First run**
[00](00_getting_started.md) → [26](26_runbook.md) → [18](18_configuration.md)

**New to the codebase**
[01](01_overview.md) → [28](28_glossary.md) (keep it open) → [02](02_architecture.md) → [03](03_matching_engine.md) →
[04](04_accounting.md) → [05](05_observation_space.md) → [06](06_action_space.md)

**Deciding whether to build on this**
[01](01_overview.md) → [15](15_findings_and_recommendations.md) → [29](29_fixed_issues.md) → [16](16_verification_log.md)

**Planning changes to the RL layer**
[15](15_findings_and_recommendations.md) (what is open) → [29](29_fixed_issues.md) (what was wrong, in severity order) → [12](12_perspective_rl_researcher.md) →
[05](05_observation_space.md) → [07](07_reward_function.md)

**Comparing encoders**
[23](23_probe_harness.md) (a metric that does not go through the reward) →
[18](18_configuration.md) §5.5 (seeds, separate runs, parameter counts)

**Checking a JAX result against the RLlib reference**
[the divergence register](../gym_continuousDoubleAuction_jax/docs/parity_divergences.md) →
the phase page that built the piece → [10](10_testing.md)

**Setting up training**
[26](26_runbook.md) (the commands, in order) → [18](18_configuration.md) (where every value lives) → [08](08_self_play_league.md) →
[11](11_logging_and_observability.md)

**Running it on a GPU**
[00](00_getting_started.md) §0.2 (Linux or WSL2, the CUDA wheel of `jax`) →
[phase4](../gym_continuousDoubleAuction_jax/docs/phase4.md) (the measured speed, and the benchmark commands)

**Modifying the engine or accounts**
[CONTRIBUTING](CONTRIBUTING.md) → [03](03_matching_engine.md) §4 (invariants) → [04](04_accounting.md) →
[10](10_testing.md) §1–2

**Trading / microstructure review**
[13](13_perspective_financial_trader.md) → [03](03_matching_engine.md) → [04](04_accounting.md)

## Retired numbers

The gaps in the numbering are documents that described the RLlib implementation or a removed
package: 09, 19 to 22, 24, 25, 30 and 32. Those that were kept until the end are in git history at
the tag `rllib-final`. The numbers are not reused.
