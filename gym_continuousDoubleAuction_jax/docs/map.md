# JAX port documentation map

> This package is gym-CDA now. The repository's [documentation map](../../docs/map.md) is the index, and its numbered documents
> describe this package (the deprecation's step 3, [MOVED.md](https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction/blob/c12f7a0df6e09b19ff9fd0f2f069b1512174b3cb/docs/history/rllib/MOVED.md)). This page is the port's record: where each
> document's behavior was ported, and by which phase.

The numbered documents of [gym-CDA's `docs/`](../../docs/map.md) describe behavior, and the JAX package has the same behavior, so
they are not copied. This map says, for each one, where it applies unchanged and where the JAX package's own text is. A
difference is never only prose: each is a numbered entry of the [divergence register](parity_divergences.md), with the reason.

Start with [00_getting_started.md](00_getting_started.md). The plan is [parity_plan.md](parity_plan.md); the
build log is the `phase*.md` files, one per phase, each with how it was checked.

## The numbered documents

| gym-CDA document | In the JAX package |
| --- | --- |
| [00 Getting started](../../docs/00_getting_started.md) | [00_getting_started.md](00_getting_started.md) |
| [01 Overview](../../docs/01_overview.md), [02 Architecture](../../docs/02_architecture.md) | Same design; the structure table below maps each file. State is arrays, steps are pure functions ([phase3.md](phase3.md), [phase4.md](phase4.md)) |
| [03 Matching engine](../../docs/03_matching_engine.md) | Same rules, over fixed-size arrays ([phase1.md](phase1.md); register entries on capacity and batch clearing) |
| [04 Accounting](../../docs/04_accounting.md) | Same ledger in integer money units, so conservation is exact ([phase0.md](phase0.md), [phase2.md](phase2.md)) |
| [05 Observation space](../../docs/05_observation_space.md) | Same layout, `grid` mode ([phase3.md](phase3.md)); the `levels` mode since issue #535 (`test/test_levels_mode.py`) |
| [06 Action space](../../docs/06_action_space.md), [07 Reward function](../../docs/07_reward_function.md) | Same ([phase3.md](phase3.md)) |
| [08 Self-play league](../../docs/08_self_play_league.md) | Same league rules over the JAX modules ([phase5.md](phase5.md), 5d) |
| 09 Distributed training (`deprecated/docs/09_distributed_training.md` (tag `rllib-final`)) | Not applicable: one process, a batch of environments on one device ([phase5.md](phase5.md), 5f; entry 53) |
| [10 Testing](../../docs/10_testing.md) | The JAX suite's inventory and method are there now (merged from this package's 10) |
| [11 Logging and observability](../../docs/11_logging_and_observability.md) | Describes a JAX run (merged from this package's 11) |
| [12](../../docs/12_perspective_rl_researcher.md), [13](../../docs/13_perspective_financial_trader.md), [14](../../docs/14_perspective_ai_engineer.md) perspectives | Read against this package; the JAX speed is measured in [phase4.md](phase4.md) |
| [15 Findings](../../docs/15_findings_and_recommendations.md), [29 Fixed issues](../../docs/29_fixed_issues.md) | One register, gym-CDA's; a fix in the JAX port is a changelog entry |
| [16 Verification log](../../docs/16_verification_log.md), [17 Changelog](../../docs/17_changelog.md) | The changelog has an entry for each phase (history file: not edited) |
| [18 Configuration](../../docs/18_configuration.md) | Describes what this package reads (merged from this package's 18) |
| 19 Docker (`deprecated/docs/19_docker.md` (tag `rllib-final`)), 20 Colab (`deprecated/docs/20_colab.md` (tag `rllib-final`)) | Not ported: the package runs wherever JAX does (GPU JAX runs under WSL2), and its GPU image is `docker/gpu/Dockerfile` ([26](../../docs/26_runbook.md) §26.1.1) |
| [23 Probe harness](../../docs/23_probe_harness.md) | Same method ([phase6.md](phase6.md), 6b; entry 55) |
| [26 Runbook](../../docs/26_runbook.md), [27 Agent skills](../../docs/27_agent_skills.md) | The runbook is this package's; the skills are the repository's |
| [28 Glossary](../../docs/28_glossary.md) | Names this package's terms (money units, seats, the champion store's slots) |
| (no gym-CDA counterpart) the research market of `cda_selfplay` | removed ([17 §235](../../docs/17_changelog.md)); [phase7.md](phase7.md) records how it was built |
| 30 Extensions (`deprecated/docs/30_extensions.md` (tag `rllib-final`)), 32 Algorithms (`deprecated/docs/32_algorithms.md` (tag `rllib-final`)) | Not ported: PPO with the `mlp` only (entries 48, 49, 55) |
| [31 Exogenous market](../../docs/31_exogenous_market.md) | Same ([phase3.md](phase3.md), 3e) |

## The structure, file by file

| gym-CDA | JAX package |
| --- | --- |
| `envs/continuousDoubleAuction_env.py`, `envs/layout_version.py` | the same names under `envs/` |
| `envs/orderbook/`, `envs/account/`, `envs/agent/` | the same names (`account/money.py` is new: the integer money scale) |
| `envs/exchg/` (`exchg_helper`, `state_helper`, `action_helper`, `reward_helper`, `done_helper`, `info_helper`, `liquidation_helper`, `exogenous`, `terminal_value`) | the same names; `tape.py` is the trade tape as arrays |
| `CDA_rand.py` | `CDA_rand.py` (`--envs N` runs N environments side by side) |
| `train/train.py`, `cli.py`, `progress.py`, `evaluate.py` | the same names under `train/` |
| `train/checkpoint.py`, `episode_record.py` | the same names |
| `train/model/model_handler.py`, `train/policy/policy_handler.py` | the same names (plain functions over a parameter tree) |
| `train/callbk/` (`league`, `league_stats`, `activity`, `nav_audit`) | the same names; the callback's work is `train/train.py` |
| `train/probe/` | `train/probe/`, with `train/model/obs_layout.py` |
| `visualize/` | `visualize/` (the episode charts are copies of gym-CDA's) |
| (RLlib's learner and sampler) | `train/ppo.py`, `gae.py`, `update.py`, `rollout.py`, `trainer.py` |
| `train/compare.py`, `export.py`, `performance.py`, `run_lock.py`, `pretrain/`, `extensions.py`, `algorithms.py`, `runtime.py`, `build.py` | not ported (RLlib-only or optional) |
| `test/` | `test/` ([docs/10](../../docs/10_testing.md)) |
