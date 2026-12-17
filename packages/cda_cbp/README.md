# cda_cbp

Continual Backprop (CBP) for [gym-continuousDoubleAuction](https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction),
as an installable training extension.

Continual Backprop is backprop plus the continual, selective reinitialisation of low-utility hidden
units. It keeps a network able to learn when the problem keeps changing, which league self-play
does by construction: the opponents a policy trains against change under it. This package plugs
it into gym-CDA's Learner (PPO, APPO or IMPALA) through the `gym_cda.extensions` entry point. It was part of gym-CDA
until it moved here; [docs/migration.md](docs/migration.md) covers what changed.

- Dohare, Hernandez-Garcia, Lan, Rahman, Mahmood & Sutton, *Loss of plasticity in deep continual
  learning*, Nature 632, 2024.
- Dohare, Sutton & Mahmood, *Continual Backprop: Stochastic Gradient Descent with Persistent
  Randomness*, arXiv:2108.06325.

## How it fits

```mermaid
flowchart LR
    LOP["loss-of-plasticity fork<br/>git submodule, installed unchanged as lop"] -->|"AdamGnT, get_layer_bound"| CBP["cda_cbp<br/>CBPLearnerMixin"]
    CBP -->|"entry point gym_cda.extensions"| GYM["gym-CDA<br/>composes it when a run lists cbp"]
    GYM -->|"layout.py, extensions.py,<br/>probe effective_rank"| CBP
```

The authors' code comes in unchanged from a pinned submodule; gym-CDA reaches this package only
through its entry point. gym-CDA's
[docs/30_extensions.md](https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction/blob/master/docs/30_extensions.md)
draws all three extension packages and their forks.

## Install

gym-CDA is not on PyPI, so this package does not require it by name (pip would fetch whatever
someone uploads under that name). The `gymcda` extra installs gym-CDA 2.7.0 from its repository:

```bash
pip install "cda-cbp[gymcda] @ git+https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction#subdirectory=packages/cda_cbp"
```

With gym-CDA already installed (an editable checkout, say), leave the extra out so pip keeps it:

```bash
pip install "git+https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction#subdirectory=packages/cda_cbp"
```

pip fetches the `lop` submodule (the authors' code, below) itself. Installing changes no run.

## Enable

In the train config:

```json
"extensions_enabled": ["cbp"],
"extension_settings": {"cbp": {"replacement_rate": 1e-4}}
```

Every setting has a default, so `{}` is enough. To measure the correlates of plasticity loss
without replacing anything, set `"metrics_only": true`. [docs/settings.md](docs/settings.md) lists
every setting.

| | |
|---|---|
| Algorithms | PPO, APPO and IMPALA (gym-CDA 2.4 and later; older ones run PPO only); not gym-CDA's SAC, whose separate networks and four optimisers are not the trunk and single optimiser CBP works on |
| Encoders | all of gym-CDA's; `lstm` needs `"scope": "recurrent"` (otherwise it has nothing to replace, and says so) |
| Learners | any number; when replacing, the statistics are all-reduced so every learner replaces the same units (`metrics_only` with several learners has an open bug, [#38](../../docs/history/cda_cbp/ISSUE-38.md)) |
| Composition | wraps every other extension's Learner mixin (`learner_order` 100); keeps the MoE and JEPA loss terms |
| Resumes | the settings are fixed for a run; checkpoints written with gym-CDA's built-in CBP resume with it on |
| Optimiser | when replacing, the authors' `AdamGnT` (from the bundled, unchanged `lop` code), so a replacement resets Adam's timestep per weight; `"optimizer": "torch_adam"` keeps torch Adam |
| Tuned Adam | not here: `adam_betas` and `adam_weight_decay` are gym-CDA settings, used by either optimiser |

## Read the metrics before believing it works

At this project's default budget, CBP is not expected to fire much, and a CBP that never fires
looks exactly like one that is working. Watch `cbp_replacements` and `cbp_mature_unit_frac` first
([docs/metrics.md](docs/metrics.md)). At ~20,000 optimiser steps no loss of plasticity was
detectable here; the measurement that matters is at the 10^6 to 10^8 steps the project needs
([docs/continual_backprop.md](docs/continual_backprop.md) §3.3).

## Documentation

[docs/README.md](docs/README.md) indexes the rest: the method and its fit, settings, metrics,
migration and development.

## Compatibility

Needs gym-CDA 2.1 or later, below 3 (`cda_cbp/_gym_cda.py` checks this on import and says what
to install): 2.1.0 reads the heads other
extensions declare in `extra_trunk_heads`, and imports an installed extension only for a run that
enables it. [docs/development.md](docs/development.md) lists what this package uses from gym-CDA.
CI tests against the ref in [.github/workflows/cda_cbp.yml](../../.github/workflows/cda_cbp.yml), at the repository root.
On 2026-12-11 the suite passed (216 tests) on gym-CDA's move to Ray 2.57.2 (gym-CDA PR 416).

## Use in cda_rsi

[cda_rsi](../cda_rsi/) offers this package as the `ppo_cbp` method in
its learning-method menu (Phase 3's default and the L2 population search). In the first L2 search
(S1, 2026-12-09) the population moved to PPO with Continual Backprop (4 of 6 members) and the
best full score was PPO + CBP with a privileged critic: edge +0.014% against the +0.03% bar, so
no candidate. The next searches kept PPO and PPO + CBP; S3's population moved back to plain PPO,
and none of the five searches found a candidate with either method. These runs say little yet
about plasticity itself: the failures were the policy collapsing to not trading or to one side,
and a read-only look at the trained networks (2026-12-13) found no dead or saturated units
([cda_rsi docs/l2_search.md](../cda_rsi/docs/l2_search.md)).

## License

MIT, the same as gym-CDA, from which this code came.
