# The gated predictor's search

`python -m cda_rsi.gate_search plan|run|report`, in [gate_search.py](../cda_rsi/gate_search.py).
Built on 2026-12-11 after Huan chose "Predictor + ES-tuned gate" over a fifth PPO search; the
design is the Claude Doc "Design: predictor + ES-tuned gate".

## Why

Four L2 searches (S1 to S4c, [l2_search.md](l2_search.md)) trained PPO and none reached the
candidate rule; the closest was S4c's +0.0292% edge with no-harm -0.0041% (the bar is +0.03%
edge at no-harm -0.01% or better). The frozen panel v5 predictor already has the edge:

| Seat, validation (256 episodes) | Edge | No-harm |
|---|---|---|
| `predictor`, 5 contracts, threshold 2 (2026-12-10) | +0.135% | -0.194% |
| the 2026-12-07 scratch gate at 1.2 orders per step (threshold chosen on these episodes) | +0.130% | +0.005% |

It loses in the markets that carry no information because it keeps trading there (about 100
trades an episode). A public sit-out gate fixed that in a scratch test, but its threshold was
picked on the episodes it was scored on. This search makes that a fair test.

## The seat

`gated_predictor` in the evaluator ([baseline.md](baseline.md)): the frozen predictor (the
panel v5 `model.json`, unchanged) behind a gate, so every score is an official record. The
gate reads only the public view the predictor reads, plus a count of the aggressing orders other
traders sent each step. The searched settings:

| Setting | Range | Meaning |
|---|---|---|
| `threshold` | 0.5 to 4 ticks | Trade when the predicted value clears the touch by this much |
| `contracts` | 1 to 10 | Order size |
| `max_position` | 5 to 200 | Position cap (200 = the seats' default; widened from 5 to 50 by Huan on 2026-12-11, see below) |
| `gate_window` | 8 to 64 steps | Window of the activity average |
| `min_prints` | 0 to 3 | Sit out below this many aggressing orders per step |
| `warmup` | 0 to 32 steps | No orders while the window first fills |
| `persist` | 1 to 4 steps | The signal must hold this many steps running |
| `flatten_last` | 0 to 128 steps | Only reduce the position at the end |

The spread is left out on purpose: background market makers quote a fixed 2-tick spread only in
the dial markets (the 2026-12-09 detectability check), so a spread rule would learn a simulator
artefact, and the sealed test's pro-rata cells have no market makers.

## What `run` does

1. **Search.** CMA-ES from the 2026-12-07 hand gate exactly (200-contract cap), population
   `popsize`, `budget` evaluations, on the validation regimes and opponents with the base seed
   replaced (`tune_base_seed`, its own namespace, never a ledger salt's). Fitness as S3/S4:
   edge - 2 x max(0, -0.01% - no-harm), less 0.05% under 5 trades per episode.
2. **Holdout.** The best point (highest fitness, earliest on ties) on the official validation
   episodes, once: the sanity gate against passive and random, plus the candidate rule. Beside
   it on the same episodes: the 2026-12-10 predictor, the 2026-12-07 hand gate, and the best point
   with its gate open (what the gate adds).
3. **Replication**, only after a holdout pass: the gate on `replicates` fresh seed sets (the
   ledger's next unused salts), at the ledger's alpha counting this search as one more arm.
   Replicated means every one passes.

Every stage resumes: evaluations are lines of `evals.jsonl` (CMA-ES re-asks the same points after
the same answers), and holdout and replication scores are cached as files.

Not done by `run`: adding the arm and its replications to the ledger (a recorded step, from the
results), and the sealed test, which needs Huan's typed OK and is used once.

## Cost

One score is about 50 s on 4 cloud cores (2026-12-07 and 2026-12-10); nothing trains and no
torch runs. G1 is 200 evaluations, about 3 hours, then 6 holdout scores and, after a pass, 15
replication scores (about 20 minutes).

## The position cap

The plan first capped positions at 5 to 50 contracts, the L2 searches' cap (a guard against PPO
inflating its size, D10's lesson). The cloud smoke run of 2026-12-11 (budget 4) found the best
point at a 42-contract cap held to edge +0.053% (no-harm -0.006%) on the held-out episodes,
while the hand gate at the seats' 200-contract cap made +0.130% (no-harm +0.005%). Huan widened
the range to 5 to 200 before G1 ran. Scores are at liquidation value, so a larger position is
not paid at the mark; the risk it adds is in markets that liquidate at the end, which the
no-harm cells and the sealed test's pro-rata cells measure.

## G1

Pre-registered in [results/gate_g1/](results/gate_g1/): `plan.json` (cap 5 to 200, budget 200, population 10,
seed 20261213, tune salt 1, penalty 2, min trades 5, idle penalty 0.0005, 5 replicates; evaluator
digest `e3236fbf`) and `queue.json` for [the runner](runner.md). On the PC, after this merges and
Huan types the go:

```
git -C rsi_src\cda_rsi pull
mkdir rsi_runs\out\gate_g1
copy rsi_src\cda_rsi\docs\results\gate_g1\plan.json rsi_runs\out\gate_g1\
copy rsi_src\cda_rsi\docs\results\gate_g1\queue.json rsi_runs\out\gate_g1\
python -m cda_rsi.runner run rsi_runs\out\gate_g1\queue.json
```

under the "RSI runner" task (headless, relaunched every 10 minutes) as S1 to S4c. The folder's
name is the arm's name in the ledger.

## G1 results (2026-12-11, Huan's PC)

Ran 10:59 to 12:49 UTC: 200 evaluations at about 33 s, no restarts. Report verbatim in
[results/gate_g1/report.md](results/gate_g1/report.md) (the PC's file is CRLF, sha256
`bdeaabbe`; this LF copy converts back to it byte for byte), summary in
[results/gate_g1/summary.json](results/gate_g1/summary.json) (re-flowed; the PC's file has sha256
`73d87f5d`). Ledger: `gate_g1`, fail, panel version 5 now has 15 arms (replication alpha 0.0033).

**The holdout failed, by 0.0011%.** The best point (threshold 1.23, 9 contracts, cap 107, window
25, `min_prints` 1.05, warm-up 32) on the official validation episodes:

| Seat | Edge | No-harm |
|---|---|---|
| G1's best point | +0.1181% (beats passive p 7e-05, random p 9e-05) | -0.0111% (margin -0.01%: fails) |
| the 2026-12-07 hand gate | +0.1302% | +0.0048% |
| the 2026-12-10 predictor, no gate | +0.1353% | -0.1938% |
| G1's best point, gate open | +0.1162% | -0.2444% |

What it shows:

- **The gate works.** The same point with its gate open loses 0.244% on no-harm; gated, 0.011%.
  The gate removes about 95% of that no-harm loss and keeps the edge (+0.118% gated, +0.116%
  open).
- **The fitness let the search lean on the margin.** At penalty 2, a no-harm shortfall of 0.002%
  costs 0.004% fitness, less than the edge a bigger size and a lower threshold buy, so from
  generation 11 the best points sat at or just past -0.01% on the tuning episodes (generation 18,
  the winner: -0.0117%). Held out, it stayed just past it. A point picked from inside the margin
  (generations 4, 6 and 8 had +0.008% to +0.021%) would have had room for the noise.
- **The search did not beat the hand gate.** On the same held-out episodes the hand gate has more
  edge and a safe no-harm. Its threshold was picked on these episodes on 2026-12-07, so this is
  not a fair win for it, but nothing in G1 improved on it.

## The 2026-12-07 hand gate on fresh seeds (2026-12-11, cloud)

Huan's choice after G1: replicate the hand gate first, and run G2 (a stricter no-harm) only if
it fails. Its threshold was picked on the validation episodes, so the fresh seeds are the test
that counts. The resumable script and its output are in
[results/hand_gate_20261211/](results/hand_gate_20261211/). Validation, under `e3236fbf`: the
sanity gate passes (edge +0.1302%, no-harm +0.0048%). Then the ledger's salts 1 to 5 (unused on
panel version 5), at alpha 0.05 / 16 = 0.003125 (16 arms with the hand gate itself):

| Salt | Edge vs passive | p | Edge vs random | p | No-harm | Passed |
|---|---|---|---|---|---|---|
| 1 | +0.1062% | 2.8e-04 | +0.1608% | 5.0e-05 | +0.0145% | yes |
| 2 | +0.0683% | 5.0e-03 | +0.1317% | 1.2e-04 | +0.0066% | no (vs passive p 0.005 > alpha 0.003125) |
| 3 | +0.0867% | 4.1e-04 | +0.1279% | 6.0e-07 | +0.0042% | yes |
| 4 | +0.0812% | 1.1e-03 | +0.1196% | 9.2e-04 | +0.0112% | yes |
| 5 | +0.1145% | 3.5e-05 | +0.1539% | 4.6e-05 | +0.0109% | yes |

Four of five pass; the fifth has a positive edge that does not separate at the corrected alpha.
No-harm is positive on every seed set. The edge on fresh seeds (+0.068% to +0.115%, mean
+0.091%) is below the +0.130% on the episodes the threshold was picked on, as expected after an
in-sample choice. The ledger holds the arm (`hand_gate_7dec`, pass, with the in-sample note) and
all five replications; `ledger ready --arm hand_gate_7dec` says ready (it needs one passing
replication at the current alpha). The sealed test is not opened: that needs Huan's typed OK.

## The 2026-12-07 hand gate on the sealed test split (2026-12-11, cloud)

Huan typed the OK ("Unseal for the hand gate", 14:25 UTC) after `ledger ready` said ready. This is
panel version 5's one use of its test split. The protocol was written to `prereg.json` before any
test episode ran: the hand gate exactly as replicated (no tuning), passive and random on the same
test cells, and the rule it passed on validation, unchanged: `sanity_gate.decide` at alpha 0.05
with Holm over the two baselines, plus no-harm within -0.01%. An edge of at least +0.03% is
reported but does not decide. Files: [results/hand_gate_20261211/test/](results/hand_gate_20261211/test/)
(the script, the three records, `result.json` and `test_access.jsonl`, three entries). The
script there was put through `ruff format` after it ran (one blank line).

**Decision: pass.** Test split, under `e3236fbf`: 3 opponents the arm never met (`mm_mid`,
`momentum_mid`, `meanrev_mid`) by 3 held-out dial markets and 2 pro-rata no-harm markets, 8
episodes a cell.

| | Edge vs passive | p | Edge vs random | p | No-harm | Score |
|---|---|---|---|---|---|---|
| Test | +0.0973% (7 of 9 cells ahead) | 0.017 | +0.1303% (8 of 9) | 0.0032 | -0.0021% (margin -0.01%) | +0.0576% |

Edge cells, mean liquidation return per opponent and market:

| Opponent | dial_holdout | dial_lag8_vol3 | dial_batch_rebate |
|---|---|---|---|
| mm_mid | +0.271% | -0.008% | +0.016% |
| momentum_mid | +0.043% | +0.030% | +0.194% |
| meanrev_mid | -0.052% | +0.184% | +0.198% |

In the no-harm cells the gate kept it out against `mm_mid` and `meanrev_mid` (exactly 0). Against
`momentum_mid` it traded: -0.0003% in `pro_rata_taker_5bps` and -0.012% in
`pro_rata_batch_rebate`, where the mark showed +0.342%, a gain the book could not pay at
liquidation. The test edge (+0.097%) sits inside the fresh-seed range on validation (+0.068% to
+0.115%). It is the first candidate to pass a sealed test in this project; A5 + cap 20 lost its
(version 4) test at -0.0725%. The test split of panel version 5 is now spent for this phase.
