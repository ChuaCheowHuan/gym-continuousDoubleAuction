# 15. Findings and Recommendations

Where the project stands, and what is still open. **Every fixed finding is in
[29_fixed_issues.md](29_fixed_issues.md)**, under the ID it was filed with. This document keeps only
what is open. Each open item is a GitHub issue; the
[issue list](https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction/issues?q=is%3Aissue+is%3Aopen) is the current state, with options and a
recommendation in the comments of every issue that needs a decision.

Severity is a label (`S1-blocking` to `S4-minor`, see the legend below). `agent` marks work an AI
agent can finish; `req_human` marks work that needs a decision, a merge, compute or access.

---

## Status in brief

Nothing is open. The three defects and the housekeeping that the code and security review of 2026-12-26
found are fixed ([29](29_fixed_issues.md#from-the-2026-12-26-review-fixed-2026-12-27)); it found no
exploitable vulnerability in the package (nothing loads a pickle, runs a shell or takes network input).
As of 2026-12-27.

## Waiting for a training run

| What | Why |
|---|---|
| `grad_clip` 0.5 ([#593](https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction/issues/593)) | Chosen as a precaution. Compared with null over five seeds of 10 million steps: inconclusive, so it stays ([report](../experiments/20261228-grad-clip-order-limit/report.md)) |

## Decided, not planned

Reopen the issue if the reason stops holding.

| From | What | Why not |
|---|---|---|
| [12](12_perspective_rl_researcher.md) §2, [05](05_observation_space.md) §6 | Adding agent identity, the last traded price or the change in the book between frames to the observation ([#589](https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction/issues/589)) | No run shows a need, and any addition stops existing checkpoints from loading. Reopen if a run shows the policy ignoring changes in order flow |
| [13](13_perspective_financial_trader.md) §10 | Post-only and IOC orders ([#591](https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction/issues/591)) | They need new order types in both clearing modes and a new action layout. The position limit from the same issue is in |
| [12](12_perspective_rl_researcher.md) §5.6 | A penalty for refused or dead actions ([#593](https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction/issues/593)) | A positive `dead_action_penalty` makes the reward negative-sum again (S1-3) |

---

## Known limits, with no issue

| From | Limit |
|---|---|
| S3-4 | With the default `initial_price_min` / `initial_price_max` of 10 and 100, the tick's size relative to the price varies 10x across episodes. A config change, not a code change; the `realistic` market preset opens at 1,000-2,000, where it varies 2x |
| R-18 | Probe targets look a number of rows ahead, so a per-agent corpus is refused for scoring ([23](23_probe_harness.md)) |
| R-19 | A probe corpus switches agent when the lead agent terminates (0.3% of rows at low cash). Every target is a public-book quantity ([23](23_probe_harness.md)) |
| S4-6 | A formatter is enforced by CI's `lint` job, but there is no `pre-commit` configuration |

---

## Severity legend

| Level | Meaning |
|---|---|
| **S1 — Blocking** | Prevents the system from doing what it is built to do |
| **S2 — Major** | Substantially degrades results or correctness |
| **S3 — Moderate** | Real defect with a bounded blast radius |
| **S4 — Minor** | Hygiene, maintainability, polish |

---

## What is good

- **The market is pure functions over arrays.** `reset` and `step` compile and batch, with no state
  outside `EnvState` ([02](02_architecture.md)).
- **The ledger is exact and conserved.** Money is integers in units of 10^-8, and `nav_residual` is
  exactly 0 ([04](04_accounting.md)).
- **The engine and ledger are tested against stored outputs** of the implementation they replaced,
  and every intended difference is written down in the
  [register](33_divergence_register.md).
- **Values come from one place.** `config/*.json`, read through `config_loader`
  ([18](18_configuration.md)).
- **Loading a run executes no code.** Checkpoints and records are arrays and JSON, and CI checks that
  nothing in the package loads a pickle.
- **The supply chain is tightened.** SHA-pinned actions, a read-only token, an audited lock file and a
  digest-pinned, non-root GPU image ([10](10_testing.md) §5).
