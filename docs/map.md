# Documentation map

All of the project's documentation is in this folder. New here? Read [01](01_overview.md), then [00](00_getting_started.md).

```mermaid
flowchart TB
    S["<b>Start</b><br/>00 Getting started<br/>01 Overview<br/>28 Glossary"]
    M["<b>The market</b><br/>03 Matching<br/>04 Accounting<br/>31 Outside traders"]
    L["<b>What agents see and do</b><br/>05 Observation<br/>06 Action<br/>07 Reward"]
    T["<b>Training</b><br/>02 Architecture<br/>08 League<br/>11 Logging<br/>23 Probe"]
    U["<b>Using it</b><br/>26 Runbook<br/>18 Configuration<br/>10 Testing<br/>Contributing"]
    A["<b>Assessment</b><br/>12, 13, 14 Three views<br/>15 Open findings"]
    H["<b>Records</b><br/>16 Verification log<br/>17 Changelog<br/>29 Fixed issues<br/>33 Register<br/>34 Build record"]
    S --> M --> L --> T --> A
    S --> U
    A --> H
```

## Every page

| Page | What it answers |
| --- | --- |
| **Start** | |
| [00 Getting started](00_getting_started.md) | What hardware do I need, and how do I train a first policy? |
| [01 Overview](01_overview.md) | What is this, and what question is it for? |
| [28 Glossary](28_glossary.md) | What does this word mean? |
| **How it works** | |
| [02 Architecture](02_architecture.md) | How do the parts fit together, and what happens in a step? |
| [03 Matching engine](03_matching_engine.md) | How do orders rest and trade? |
| [04 Accounting](04_accounting.md) | How do cash, positions, margin, liquidation and fees work? |
| [05 Observation space](05_observation_space.md) | What does an agent see? |
| [06 Action space](06_action_space.md) | What can an agent do? |
| [07 Reward function](07_reward_function.md) | What is an agent paid for? |
| [08 Self-play league](08_self_play_league.md) | Who plays whom, and how does a network become a champion? |
| [31 Outside traders](31_exogenous_market.md) | How do I add a hidden value, noise and informed traders, or a recorded book? |
| **Using it** | |
| [26 Runbook](26_runbook.md) | Which command do I need, and what do I do when it fails? |
| [18 Configuration](18_configuration.md) | Which setting does what? |
| [11 Logging](11_logging_and_observability.md) | What does a run record? |
| [23 Probe](23_probe_harness.md) | What has a network learned about the market? |
| [10 Testing](10_testing.md) | What is tested, and how? |
| [Contributing](CONTRIBUTING.md) | How do I change something? |
| [27 Agent skills](27_agent_skills.md) | Which procedures do AI agents follow here? |
| **Assessment** | |
| [12 RL researcher](12_perspective_rl_researcher.md) | Is it a sound learning problem? |
| [13 Trader](13_perspective_financial_trader.md) | How real is the market? |
| [14 Software engineer](14_perspective_ai_engineer.md) | How good is the code, and what would production need? |
| [15 Findings](15_findings_and_recommendations.md) | What is still open? |
| **Proposals** | |
| [35 Master roadmap for recursive self-improvement](35_recursive_improvement_plan.md) | What qualifies a general trader for its first historical test, which research can proceed independently, and what would a live pilot require? |
| **Records** | |
| [29 Fixed issues](29_fixed_issues.md) | What was wrong, and what fixed it? |
| [33 Divergence register](33_divergence_register.md) | How does this version differ from the RLlib one? |
| [34 Build record](34_port_build_record.md) | How was the JAX version built and checked, and how fast is it? |
| [16 Verification log](16_verification_log.md) | Which measurements were made? |
| [17 Changelog](17_changelog.md) | What changed, and why? |

Pages 16, 17 and 29 record what was true when each entry was written. They mention files and pages that no longer exist. Page 35 describes proposed work. The other pages describe the current code.

## Reading paths

| I want to | Read |
| --- | --- |
| run it | [00](00_getting_started.md), [26](26_runbook.md), [18](18_configuration.md) |
| understand the code | [01](01_overview.md), [02](02_architecture.md), [03](03_matching_engine.md), [04](04_accounting.md), [05](05_observation_space.md), [06](06_action_space.md), [07](07_reward_function.md) |
| train well | [08](08_self_play_league.md), [11](11_logging_and_observability.md), [18](18_configuration.md) §5, [12](12_perspective_rl_researcher.md) |
| judge the market model | [13](13_perspective_financial_trader.md), [03](03_matching_engine.md), [04](04_accounting.md), [31](31_exogenous_market.md) |
| decide whether to build on it | [01](01_overview.md), [15](15_findings_and_recommendations.md), [14](14_perspective_ai_engineer.md) |
| change the engine or accounts | [CONTRIBUTING](CONTRIBUTING.md), [03](03_matching_engine.md), [04](04_accounting.md), [10](10_testing.md) |
| run on a GPU | [00](00_getting_started.md), [26](26_runbook.md) §26.1.1, [34](34_port_build_record.md#speed) |
| compare with the RLlib version | [33](33_divergence_register.md), [34](34_port_build_record.md), [10](10_testing.md) §1 |

## Missing numbers

Pages 09, 19 to 22, 24, 25, 30 and 32 described the RLlib version or removed packages. They are in git history at the tag `rllib-final`, and their numbers are not reused. Version 1 (2020) is on the [`original_v1`](https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction/blob/original_v1/README.md) branch.
