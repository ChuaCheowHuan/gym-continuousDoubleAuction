# Phase 2: fixed league vs PSRO vs open-ended curriculum

**Provisional.** The noise floor used here is Phase 0's (σ = 2.1%, closed market), not re-measured in the exogenous market; 16 seeds per arm (Phase 0 recommends 16). No arm is accepted on this report alone.

| Arm | Seeds | Final score (mean) | SD across seeds | SEM |
|---|---|---|---|---|
| curriculum | 16 | -2.545% | +0.653% | +0.163% |
| fixed | 16 | -2.692% | +0.931% | +0.233% |
| psro | 16 | -3.113% | +1.791% | +0.448% |

| Comparison | Paired diff | t | Wins | Welch p | Accepted (Holm-corrected) |
|---|---|---|---|---|---|
| psro-fixed | -0.421% | -0.87 | 7/16 | 0.413 | False |
| curriculum-fixed | +0.148% | 0.60 | 8/16 | 0.607 | False |

Final score by regime (mean over seeds):

| Regime | curriculum | fixed | psro |
|---|---|---|---|
| base | -4.005% | -3.619% | -4.136% |
| batch_clearing | -3.399% | -3.630% | -3.505% |
| exo_replay_btc | -0.112% | +0.021% | -0.081% |
| exo_settlement | -1.300% | -2.330% | -3.640% |
| taker_10bps | -3.907% | -3.903% | -4.206% |

Score by generation (RQ1):

| Arm | gen 5 |
|---|---|
| curriculum | -2.545% |
| fixed | -2.692% |
| psro | -3.113% |
