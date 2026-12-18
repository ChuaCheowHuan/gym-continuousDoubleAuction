# Stage 0 checklist

Stage 0 is desk work: every test, rule and budget is written before any code runs. This file records what is written, and which numbers are provisional until a later stage measures them.

## What Stage 0 had to write

| Item (from the build plan) | Where | Status, 2026-12-18 |
| --- | --- | --- |
| Profit accounting | [judge.md](judge.md) section 1 | Written |
| Known-truth markets and the anchor set | [judge.md](judge.md) sections 2 and 3 | Written |
| The held-out population protocol | [judge.md](judge.md) sections 4 and 5 | Written |
| The pass bar (decision 19) | [judge.md](judge.md) section 6 | Written; the share is fixed after Stage 2 |
| The exploiter test, the sealed split, the panel refresh | [judge.md](judge.md) sections 7 to 9 | Written |
| The behaviour census and its cells | [instruments.md](instruments.md) section 1 | Written |
| The probes and alarms | [instruments.md](instruments.md) sections 2 to 4 | Written |
| Stylized facts and the trade floor | [instruments.md](instruments.md) sections 5 and 6 | Written; bands loose until Stage 2 |
| The core loops' rules | [loops.md](loops.md) | Written |
| The research question for each probe failure | [research.md](research.md) section 1 | Written |
| The budgets and approvals | [loops.md](loops.md), last section | Written |
| The e-value pacing rule | [statistics.md](statistics.md) section 5 | Written |
| The rule that counts each search once | [statistics.md](statistics.md) section 4 | Written |
| Each stage's primary test | [statistics.md](statistics.md) section 2 | Written |
| The power calculation | [statistics.md](statistics.md) section 6 | Written, provisional |

## Numbers that stay provisional, and who fixes them

| Number | Provisional value | Fixed by |
| --- | --- | --- |
| Fee-to-edge rule: oracle edge per episode against one round-trip fee | at least 5 times | Stage 1b, before any learner trains |
| Rule P&L limit | 10% of the candidate's absolute edge | Stage 1b, from the told-value and random seats |
| Population seeds | 8 | The power calculation, at the end of Stage 2 |
| Share of E_inf in the bar | one quarter | The power calculation, at the end of Stage 2 |
| Bound B and λ for e-values | B from the measured spread; λ 0.5 | End of Stage 2 |
| Exploiter budget and retention | 25% of env steps; 70% kept | Stage 4's plan.json |
| Census thresholds | as listed | End of Stage 2, from the measured distributions |
| Probe threshold | R² 0.1 and 3 sd above shuffled | Stage 1b, on the told-value seat |
| Stylized-fact bands | as listed | Stage 2, after the light realism check (decision 21) |
| Trade floor | 1 trade per seat per 50 steps | Stage 2 |
| Snapshot interval and pool size | 20 iterations; 20 snapshots | Stage 1b (Stage 1a measured speed, not memory) |
| Lineages in L2.2 | 4 | Stage 1b (Stage 1a measured speed, not memory) |
| Panel refresh tau | 0.5 | Stage 4's plan.json |

A provisional number may change only at the point named in the "Fixed by" column. Once fixed, it is written into that stage's `plan.json`, with its sha-256 digest recorded, and it does not change again.

## Next

Stage 1a is done ([stage1a.md](stage1a.md)): the order book is not the bottleneck, run settings are 4 env runners × 2 envs, and decision 22's JAX trigger did not fire. By decision 25 the core is built in JAX, with gym-CDA kept unchanged; Stage 1b is complete ([stage1b.md](stage1b.md)): the market and its checks, the instruments, and the core PPO loop, which passes the K1 check. Stage 2 is next, on the owner's go.
