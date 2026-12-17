# Go/no-go: {{strategy}} on {{account}}

Filled by `python -m cda_rsi.phase7 gonogo` from the run's logs on {{generated_utc}}. Sections
marked **(person)** are written by a person; everything else is measured. This document decides
whether the system may keep running on the paper account. A real-money step is out of scope:
it needs a new plan and Huan's approval.

## 1. What ran

| | |
|---|---|
| Agent | {{agent}} |
| Module hash | {{sha256}} |
| Promoted | {{promoted_utc}} by {{approved_by}} |
| Account | {{account}} (paper) |
| Period | {{first_utc}} to {{last_utc}} ({{days}} days, {{decisions}} decisions) |

## 2. Evidence it was promoted on (V0 and V1, fresh data)

{{evidence}}

## 3. Results on the paper account

Paper fills are simulated by IBKR and optimistic for passive orders, so these numbers test the
system, not the edge (plan §11.2). The edge was judged in V1.

| Metric | Value |
|---|---|
| Return on allocated capital | {{return}} |
| Max drawdown | {{max_drawdown}} |
| Daily P&L (days up / down) | {{days_up}} / {{days_down}} |
| Sharpe (daily) | {{sharpe}} |
| Fills | {{fills}} |
| Markouts 1 s / 10 s / 60 s | {{markouts}} |
| Final position | {{position}} |

## 4. Did the system behave?

| Check | Value | Pass if |
|---|---|---|
| Kill-switch trips | {{kills}} | each one explained in §6 |
| Risk-limit hits | {{risk_hits}} | none unexplained |
| Broker errors | {{broker_errors}} | none unhandled |
| Reconnects | {{reconnects}} | each reconciled |
| Orders cancelled after reconciliation | {{unknown_cancelled}} | 0 |
| Position breaks (ledger vs broker) | {{position_breaks}} | 0 |
| Conduct flags | {{conduct_flags}} | none |
| Feed gaps | {{gaps}} | trading paused on each |
| Feature drift (share of features beyond threshold, last check) | {{drift}} | below the alert level, or explained |
| Critical alerts | {{critical_alerts}} | each one explained in §6 |

Automatic checks: **{{auto_verdict}}** {{auto_reasons}}

## 5. Decision **(person)**

- [ ] GO: keep running on paper.
- [ ] NO-GO: stop, and record why.

Decided by: ______  Date: ______

## 6. Incidents and explanations **(person)**

{{incidents}}
