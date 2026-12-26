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

The findings of the earlier reviews are fixed or closed ([29](29_fixed_issues.md)). The code and
security review of 2026-12-26 found no exploitable vulnerability in the package (nothing loads a
pickle, runs a shell or takes network input), three defects, and the housekeeping below. As of
2026-12-26.

## Defects

| Issue | Severity | Finding |
|---|---|---|
| [#578](https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction/issues/578) | S2 | **[verified]** The env's config loader accepts values outside an enum or range (`step_clearing: "Batch"`, `tick_size: 0`, `num_of_agents: 0`) instead of refusing them |
| [#579](https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction/issues/579) | S3 | **[verified]** With an unreadable `league_state.json`, a restore succeeds with no champions and skips the checks against the current config |
| [#580](https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction/issues/580) | S4 | **[verified]** A normal restore of a league with a champion logs league repair warnings |

## Repository and CI

| Issue | Severity | Finding |
|---|---|---|
| [#585](https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction/issues/585) | S3 | Secret scanning and push protection are off (decision) |
| [#586](https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction/issues/586) | S4 | `master` is not protected: the ruleset exists and is disabled (decision) |
| [#587](https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction/issues/587) | S4 | The 92% coverage floor is not checked in CI (decision, then [#588](https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction/issues/588)) |

---

## Open from the perspective reviews

Each is a decision first. The parent issue carries the options; the sub-issue is the work.

| From | What is open | Decision | Work |
|---|---|---|---|
| [12](12_perspective_rl_researcher.md) §2, [05](05_observation_space.md) §7 | What the observation leaves out: agent identity, the last traded price, the change in the book between stacked frames | [#589](https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction/issues/589) | [#590](https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction/issues/590) |
| [13](13_perspective_financial_trader.md) §10, items 10 and 11 | Position limits; post-only and IOC order types | [#591](https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction/issues/591) | [#592](https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction/issues/592) |
| [12](12_perspective_rl_researcher.md) §5.6 | `grad_clip` is unset (S1-1); whether refused or dead actions should be shaped (`dead_action_penalty` ships at `0.0`, since a positive value makes the reward negative-sum again, S1-3) | [#593](https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction/issues/593) | [#594](https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction/issues/594) |

---

## Known limits, with no issue

| From | Limit |
|---|---|
| S3-4 | With the default `initial_price_min` / `initial_price_max` of 10 and 100, the tick's size relative to the price varies 10x across episodes. A config change, not a code change; the `realistic` market preset opens at 1,000-2,000, where it varies 2x |
| R-18 | Probe targets look a number of rows ahead, so a per-agent corpus is refused for scoring ([23](23_probe_harness.md)) |
| R-19 | A probe corpus switches agent when the lead agent terminates (0.3% of rows at low cash). Every target is a public-book quantity ([23](23_probe_harness.md)) |
| S4-6 | A formatter is enforced by CI's `lint` job, but there is no `pre-commit` configuration |

R-7 (league repairs not pushed to remote env runners) and R-11 (what `obs` and `action` mean in the
episode record) were about the RLlib implementation and went with it (issue #553).

---

## Severity legend

| Level | Meaning |
|---|---|
| **S1 — Blocking** | Prevents the system from doing what it is built to do |
| **S2 — Major** | Substantially degrades results or correctness |
| **S3 — Moderate** | Real defect with a bounded blast radius |
| **S4 — Minor** | Hygiene, maintainability, polish |

---

## What is genuinely good

It would misrepresent the repository to list only defects.

- **The market is pure functions over arrays.** `reset` and `step` compile and batch, with no state
  outside `EnvState` ([02](02_architecture.md)).
- **The ledger is exact and conserved.** Money is integers in units of 10^-8, and `nav_residual` is
  exactly 0 ([04](04_accounting.md)).
- **The engine and ledger are tested against stored outputs** of the implementation they replaced,
  and every intended difference is written down in the
  [divergence register](../gym_continuousDoubleAuction_jax/docs/parity_divergences.md).
- **Values come from one place.** `config/*.json`, read through `config_loader`
  ([18](18_configuration.md)).
- **Loading a run executes no code.** Checkpoints and records are arrays and JSON, and CI checks that
  nothing in the package loads a pickle.
- **The supply chain is tightened.** SHA-pinned actions, a read-only token, an audited lock file and a
  digest-pinned, non-root GPU image ([10](10_testing.md) §5).
