# The gated predictor's search

`python -m cda_rsi.gate_search plan|run|report`, in [gate_search.py](../cda_rsi/gate_search.py).
Built on 2026-12-11 after Huan chose "Predictor + ES-tuned gate" over a fifth PPO search; the
design is the Claude Doc ["Design: predictor + ES-tuned gate"](https://claude.ai/artifact/Qu2b9sWAfQVAVayiaBn93U).
Its risks still stand: the activity tell (fewer aggressing orders when no one is informed) is a
simulator property that a busy, uninformed real market may not share, and this is not RL; the
design names residual RL on the gated seat as the natural next learner.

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

## Stress test of the hand gate (2026-12-11, cloud, validation only)

Huan's choice after the sealed test: stress the winner before taking it to real data. The test
split is spent, so everything here is on validation episodes and is scratch: no ledger entry, no
evaluator change. Protocol in `prereg.json`, written before any score; script, records summary
and the scratch size patch in [results/hand_gate_20261211/stress/](results/hand_gate_20261211/stress/).

| Check | Result |
|---|---|
| A. Each setting ±25%, one at a time (10 points) | 9 of 10 pass (pre-registered bar: 8, all edge > 0: met). Edge +0.118% to +0.146%. The one failure is `min_prints` 0.9: edge +0.131% but no-harm -0.017% |
| B. Five more seed sets (salts 101-105, outside the ledger's range) | 5 of 5 pass; edge +0.057% to +0.120% (mean +0.085%), no-harm -0.003% to +0.019% |
| D. Taker fee 20 bps in every edge market | Passes; edge +0.125% (+0.130% at the panel's fees) |
| C. No size tell: informed orders capped at 10 lots, sizes drawn 1..10 like the noise traders | **Fails: edge exactly 0.** The seat never trades in a dial market |
| C, exploratory (not pre-registered): same market, threshold 0.5 | Trades, and loses: edge -0.033% (p 0.99) |

**What this says.** The gate is robust: the result does not hang on one setting, more seeds or
higher fees. The predictor is not. In panel v5's dial markets the informed trader always prints 20
lots and noise traders 1 to 10, so any print above 10 is informed, and the frozen ridge model
leans on that (weights: `large_1` 1.35, `large_4` 1.71, against `flow_*` 0.04 to 0.44). Take
the size tell away and the model sees nothing it can trade on. The test split has the same tell,
so the sealed-test pass measures a simulator artefact as much as a skill. The 2026-12-07 size-tell
check found the edge itself survives equal sizes (a predictor refit on signed flow got +0.10% to
+0.12%), so the cure is a predictor that does not read print size, not a different gate.

**The `min_prints` floor is the sensitive knob, on one side.** Lower (0.9) lets the seat trade in
quiet markets and no-harm fails; higher (1.5) is safe (+0.013%).

**`contracts` above 5 changes nothing.** With the panel's `mkt_max_size` 10, gym-CDA's market
order size is `rint(size * 4.5) + 1` with `size` clipped to [0, 1], so 5 contracts is the most a
market order can be: `contracts` 6 scored identically to 5, and the search space's 6-10 are all 5
(G1's best point, `contracts` 9, traded 5).

Latency is not tested: gym-CDA has no order latency setting.

## A predictor without the size tell (2026-12-12, cloud, validation only)

Huan's choice after the stress test: refit the predictor without print-size features, keep the
gate, then build panel v6. Two pre-registered scratch fits, files in
[results/refit_sizefree_20261212/](results/refit_sizefree_20261212/). Both drop `large_1`,
`large_4`, `large_16` and `large_cum` (columns zeroed, weights 0) and run behind the hand gate's
settings unchanged (threshold 2). The rule: `sanity_gate.decide` (alpha 0.05) on panel v5's
validation episodes in both the no-tell market (informed orders capped at 10 lots, sizes 1..10) and
panel v5 as frozen; pass means both.

| Fit | No-tell market | Panel v5 | Primary |
|---|---|---|---|
| `single`: 256 episodes, no-tell market | pass, edge +0.213% (p 8e-4), no-harm +0.011% | edge +0.001% (p 0.49) | fail |
| `mixed`: 256 no-tell + 256 panel v5 | pass, edge +0.147% (p 8e-4), no-harm +0.005% | edge +0.068% (p 0.088) | fail |

Secondary thresholds: `single` passes the no-tell market at 1, 2 and 3 and fails panel v5 at all
three; `mixed` passes panel v5 only at threshold 3 (+0.084%, p 0.019).

**What this says.** Signed order flow carries the signal without the size tell: in the no-tell
market a flow-only predictor earns more (+0.21%) than the frozen predictor did with the tell
(+0.13%). But a flow predictor fitted at one order-size scale does not carry to another. Fitted in
the no-tell market, its R² on panel v5's rows is -0.88, worse than predicting no move; panel v5's
20-lot prints make the flow sums about twice as large as anything it was fitted on. Fitted on
both, it is in between (R² 0.21 and 0.18). The flow features are sums of signed contracts, so their
scale is the market's order size. A real market's order sizes change by asset and by hour, so the
next predictor needs flow features that do not depend on size: signed trade counts, or flow divided
by recent volume. Those are `PublicView` features, which live in the frozen evaluator, so they
belong in panel v6 with its re-freeze.

## Panel version 6: baselines and the first size-free candidates (2026-12-12, cloud)

Evaluator `57a4355c` (PR 102), validation split only. Files are in
[results/v6_20261212/](results/v6_20261212/). The rule is `sanity_gate.decide` (alpha 0.05,
Holm over passive and random, no-harm margin -0.01%) plus edge of at least +0.03%. The "tell"
cells are v5's dial markets; the `_u` cells are the same markets with equal-size informed orders.

| Seat | Edge | Tell cells | `_u` cells | No-harm | Decision |
|---|---|---|---|---|---|
| random | -0.038% | | | -0.148% | baseline |
| oracle (reads the fundamental) | +0.367% | +0.347% | +0.387% | -0.147% | reference, never passes |
| `large_print` (defaults) | +0.040% (p 0.073) | +0.080% | 0 | -0.000% | fail |
| 7 Dec hand gate, v5 model | +0.065% (p 0.0013) | +0.130% | 0 | +0.003% | passes |
| C1: size-free ridge + hand gate | +0.085% (p 0.0025) | +0.026% | +0.144% | -0.078% | **fail** |
| C2: C1 refitted with noise markets | -0.077% | -0.167% | +0.013% | -0.112% | **fail** |

**C1** (pre-registered in `c1/prereg.json`):
- Model: ridge on the size-free features only (`count_*`, `flow_norm_*`, the two imbalances, spread, mid move, time left), fitted on 256 recorder episodes in `dial_settlement` and 256 in `dial_settlement_u`. Test R² is 0.09 and 0.24.
- Seat: the hand gate's settings unchanged.
- Result: it finds edge where the old model has none (+0.144% in the `_u` cells, vs 0), but it loses in the new noise markets: `noise_mm_1tick` -0.28%, `noise_mm_3tick` -0.14%. There, noise traders keep the activity gate open, and the model trades their flow, which carries no information. Thresholds 1 and 3 fail no-harm too (-0.11%, -0.04%).

**C2** adds `noise_mm_1tick` and `noise_mm_3tick` to the fit (fresh recorder seeds). It is worse on both counts. Flow predicts the next move in the noise markets too (R² 0.08 to 0.10), so the model blends two different relations and loses the dial one.

**The v6 judge still passes a size reader.** The frozen v5 model with the hand gate passes v6 validation. It earns +0.130% in the tell cells and nothing in the `_u` cells, and the average clears the bar. The sealed test, with sizes 1 to 15 everywhere, would catch it. A rule requiring edge in the `_u` cells would catch it on validation, but that is a judge change for Huan.

Ledger: `v6_c1` and `v6_c2`, both fail. Panel version 6 has k = 2.

## G2: the gate for C1 (Huan's request, 2026-12-12)

G2 is G1's search, unchanged in code, run with C1's size-free model on panel version 6.

Pre-registered in [results/gate_g2/](results/gate_g2/): `plan.json` (sha256 `302c0755`, evaluator `57a4355c`, model `v6_20261212/c1/model_c1.json` sha256 `038b9036`) and `queue.json`.

What changes from G1:
- **The model:** C1's size-free model in place of panel v5's.
- **The no-harm penalty is 10, not 2.** G1's best point missed no-harm by 0.0011% because penalty 2 let the search sit on the margin. C1 fails only on no-harm, so the search must treat it as a wall.
- **The seed** is 20261214.

Everything else is as G1: the space (the cap from 5 to 200), the start at the hand gate, budget 200, population 10, tune salt 1, min trades 5, idle penalty 0.0005, and 5 replicates. After a holdout pass, the replications run at the ledger's alpha for panel version 6, with G2 counted as its third arm (alpha 0.0167).

**Cloud smoke test** (budget 2, population 2):
- The search, holdout and report all ran.
- The `hand_gate_7dec` reference reproduced C1's record exactly: +0.0849% edge, -0.0780% no-harm.
- The best of the 2 points (`min_prints` 2.6, 2 contracts) held no-harm to -0.006% but its edge was +0.020%, so the holdout failed as expected.
- One score took about 80 s on 4 cloud cores, so G2 is about 3 to 4 hours on the PC.

On the PC, after this merges and Huan types "start G2", the commands are G1's with `gate_g2`:

```
git -C rsi_src\cda_rsi pull
mkdir rsi_runs\out\gate_g2
copy rsi_src\cda_rsi\docs\results\gate_g2\plan.json rsi_runs\out\gate_g2\
copy rsi_src\cda_rsi\docs\results\gate_g2\queue.json rsi_runs\out\gate_g2\
python -m cda_rsi.runner run rsi_runs\out\gate_g2\queue.json
```

Run it under the "RSI runner" and "RSI watchdog" tasks (headless, relaunched every 10 minutes).

## G2 results (2026-12-12, Huan's PC)

**The holdout passed and replicated 5 of 5.** This is the first size-free candidate to pass panel v6 validation. The report is copied verbatim in [results/gate_g2/report.md](results/gate_g2/report.md). The PC's file is CRLF, sha256 `c9cc7e6d`, and this copy reproduces that hash with CRLF line ends. Run notes and hashes are in [results/gate_g2/summary_relayed.md](results/gate_g2/summary_relayed.md).

**Best point** (generation 18):

| Setting | Value |
|---|---|
| threshold | 2.45 |
| contracts | 2 |
| cap | 140 |
| gate window | 8 |
| `min_prints` | 1.08 |
| warm-up | 7 |
| persistence | 2 |
| flatten | last 4 steps |

On the tuning episodes it scored edge +0.028% with no-harm -0.008%, and 67.5 trades per episode.

| Official validation episodes | Edge | No-harm |
|---|---|---|
| **G2 best point** | **+0.0466%** (p 6.1e-04 vs passive, 23 of 32 cells; 9.7e-06 vs random) | **-0.0084%** |
| C1 with the hand gate | +0.0849% | -0.0780% |
| G2's point with the gate open | +0.0553% | -0.0678% |
| C1 ungated | +0.0705% | -0.1946% |

**Fresh seeds**, salts 1 to 5, at alpha 0.0167 (3 arms on panel version 6): all 5 pass. Edge ranges from +0.031% to +0.046%, and no-harm from -0.0075% to -0.0096%. `ledger ready gate_g2` is true.

How to read it:
- **The gate pays for no-harm with edge.** It keeps 55% of C1's edge, and it holds no-harm by trading 2 contracts, waiting 2 steps for a signal to persist, and reading activity over 8 steps instead of 32.
- **No-harm is a small, steady cost, not zero.** It is negative in all 6 scorings and within 0.0016% of the margin each time. The worst salt (1) was 0.0004% from failing.
- **The edge is thin on 2 salts:** +0.031% and +0.033%, against a bar of +0.03%.
- **Replication moves only the seeds.** The markets and opponents are still the validation ones. The sealed test is the first look at unseen markets: three untrained dial points with sizes 1 to 15, pro-rata matching with fees, a 2-tick noise market, and three new opponents. Opening it needs Huan's typed OK.

**The run.** G2 started at 02:01 UTC and finished at 07:01 UTC. A 0x13A bugcheck at about 04:51 UTC left the PC at the sign-in screen for 1 h 26 min. The runner resumed from `evals.jsonl` at sign-in, with no evaluation lost.

## Stress test of G2 (2026-12-12, cloud, validation only)

Huan asked for a stress test before any unseal. It was pre-registered in [results/g2_stress_20261212/](results/g2_stress_20261212/) (`prereg.json`, `stress.py`). A run passes when it clears the sanity gate (alpha 0.05), has edge of at least +0.03%, and has no-harm of at least -0.01%. Nothing here enters the ledger.

| Part | Result | Rule | Verdict |
|---|---|---|---|
| A: each setting about ±25% (16 variants) | 12 of 16 pass. G2's point reproduces its holdout exactly. | at least 13 of 16 | **not robust** |
| B: salts 101 to 105 | 1 of 5 pass | at least 4 of 5 | **not robust** |
| C: 20 bps taker fee in the edge markets | edge +0.045%, no-harm -0.0084% | reported | pass |
| D: sizes 1 to 15 in every validation market | edge +0.051% (p 1.6e-05), no-harm -0.0102% | reported | fail by 0.0002% |

**Part A.** The four failures all move toward more trading:
- threshold 1.84: no-harm -0.018%
- 3 contracts: no-harm -0.012%
- persist 1: no-harm -0.023%
- 1 contract: edge +0.029%, just under the bar

The moves toward less trading all pass: threshold 3.06, persist 3, `min_prints` 1.35, and the cap, window, warm-up and flatten moves.

**Part B.**

| Salt | Edge | No-harm | Fails on |
|---|---|---|---|
| 101 | +0.035% | -0.0102% | no-harm |
| 102 | +0.026% | -0.0103% | both |
| 103 | +0.014% | -0.0087% | edge (p 0.097) |
| 104 | passes | | |
| 105 | +0.033% | -0.0110% | no-harm |

**What this says.** Pool the 11 seed sets G2 has played at its point: the holdout, 5 replications and 5 stress salts.

| Measure | Mean | sd | sem |
|---|---|---|---|
| Edge | +0.035% | 0.010% | 0.003% |
| No-harm | -0.0090% | 0.0013% | 0.0004% |

- **The edge is real and survives the sealed test's size range** (part D: +0.051%).
- **The no-harm cost sits on the margin itself.** Any one seed set lands on either side of -0.01% by chance, and 5 of the 11 fail it.
- **The replication's 5 of 5 was partly luck.** It is a winner's-curse pattern: the search picked the point whose tuning no-harm happened to land inside the margin.
- **The sealed test would be close to a coin flip on no-harm.** Its no-harm cells are new markets, pro-rata matching with an 8 bps taker fee and a 2-tick noise market, so even that is a guess.

## G3: a search that aims inside the margin (built 2026-12-12)

The stress test showed G2's no-harm sits on the margin: it averages -0.0090% with a sem of 0.0004% over 11 seed sets. That happened because the search chose its point on one tuning seed set, and its fitness charged nothing until no-harm crossed -0.01%. G3 changes both, with two new settings in `gate_search` (G1's and G2's plans are unchanged and still check):

- **`tune_sets`** (default 1): each point is scored on that many tuning seed sets (salts `tune_salt`, `tune_salt + 1`, ...), and edge, no-harm and trades are their means. Each set's result is kept under `sets` in `evals.jsonl`.
- **`fitness_margin`** (default None, meaning the panel's margin): the margin the fitness penalises below. The holdout and replication rules keep the panel's -0.01%.

Pre-registered in [results/gate_g3/](results/gate_g3/): `plan.json` (sha256 `7eb08ad1`, evaluator `57a4355c`) and `queue.json`. The settings:
- C1's model
- `fitness_margin` 5e-5, so the search aims at no-harm of -0.005% or better
- penalty 10
- `tune_sets` 2, with tune salts 2 and 3 (G2 tuned on salt 1)
- seed 20261215
- budget 200, population 10, start at the hand gate

Everything else is as G2. Every point costs 2 scores, so G3 is about 6 hours on the PC. After a holdout pass, its replications run at the ledger's alpha with G3 counted as panel version 6's fourth arm (alpha 0.0125). On the PC, after this merges and Huan types "start G3", the steps are G2's with `gate_g3`.

## G3 results (2026-12-12, Huan's PC)

**The holdout passed but G3 did not replicate: 1 of 5 fresh seed sets passed.** The report is copied verbatim in [results/gate_g3/report.md](results/gate_g3/report.md); the PC's file is CRLF with sha256 `26afa8c6`, which this copy reproduces with CRLF line ends. Run notes are in [results/gate_g3/summary_relayed.md](results/gate_g3/summary_relayed.md). The ledger records `gate_g3` as a fail with its 5 replications, so panel version 6 now has k = 4 (alpha 0.0125). G2's replications still hold at 0.0125.

**Best point** (generation 7):

| Setting | Value |
|---|---|
| threshold | 3.31 |
| contracts | 5 |
| cap | 198 |
| window | 55 |
| `min_prints` | 1.72 |
| warm-up | 19 |
| persistence | 1 |
| flatten | last 12 steps |

On its 2 tuning sets it scored edge +0.065% and no-harm -0.0051%.

| | Edge | No-harm |
|---|---|---|
| Holdout (official validation) | +0.0564% (p 9.6e-04 vs passive, 4.2e-05 vs random) | -0.0066% |
| Fresh seeds, salts 6 to 10 | +0.019% to +0.055%, mean +0.037% | -0.0034% to -0.0073%, mean -0.0050% |

Every failed replication fails the same test, edge vs passive (p 0.027, 0.083, 0.023 and 0.189 against alpha 0.0125). Random is beaten and no-harm holds on all 5. Salts 7 and 10 also fall under the +0.03% edge bar. At G2's alpha (0.0167) the result would still be 1 of 5.

**What this says:**
- **The no-harm buffer worked.** G3's fresh-seed no-harm averages -0.0050%, against G2's -0.0088% on its own salts. It stopped the losses in `base`, `batch_clearing` and `taker_10bps`.
- **It did nothing for `noise_mm_1tick`.** That market costs about -0.026% in every scoring of G2 and G3 alike. The PC's per-market reading of the saved records (post hoc) shows it.
- **The edge did not grow, and it got noisier.** The mean is about the same as G2's (+0.037% against +0.038%) but more spread out, so the paired test against passive misses on most seed sets.
- **Where the edge comes from.** It is mostly in the equal-size `_u` markets (+0.026% to +0.095% per scoring). The tell markets give +0.001% to +0.028%, and `dial_batch` is negative on average.
- **Neither tuned gate is a clean candidate.** G2 sits on the no-harm margin, and G3 has too little edge. The next step is a better signal, not another gate search.


## U1: G2 with a signal-aware unwind (pre-registered 2026-12-12)

Diagnosis (exploratory, cloud, validation only; [u1_20261212/diagnosis/diag.md](results/u1_20261212/diagnosis/diag.md)):
G2's no-harm loss is mostly inventory sold at the book at the episode's end (noise_mm_1tick:
marked -0.006%, liquidation -0.026%), while in the dial markets the same held position is
paid at the fundamental and is part of the edge. A plain longer unwind fixes no-harm but costs
edge (flatten 32: +0.031% / -0.0015%); caps do not fix it. A signal-aware unwind (keep the
position while the predictor still backs it by >= 1 tick) kept G2's edge, +0.047%, and cut the
no-harm loss to -0.0036% (scratch patch, evaluator unchanged).

The seat now takes `hold_ticks` (evaluator `a3113ee5`). U1 = G2's point with `flatten_last` 32
and `hold_ticks` 1, pre-registered in [u1_20261212/prereg.json](results/u1_20261212/prereg.json)
before any score under the new digest. Because it was picked on validation, fresh seed sets
decide: PASS = the validation gate passes with edge >= +0.03% and no-harm >= -0.01%, and all 5
next ledger salts pass at the ledger alpha (0.05 / 5 = 0.01 with U1). Run:
`python docs/results/u1_20261212/run_u1.py <out>/u1_unwind 4` (resumable; cloud, ~20 min).

## U1 results (2026-12-12, cloud)

FAIL under its pre-registered rule ([u1_20261212/result.json](results/u1_20261212/result.json)).
Validation gate passed: edge +0.0466%, no-harm -0.0036% (the scratch patch's numbers to the
digit, so the seat does what the patch did). Fresh salts 11-15 at alpha 0.01:

| salt | passed | edge vs passive | p vs passive | p vs random | no-harm |
|---|---|---|---|---|---|
| 11 | yes | +0.0403% | 0.0006 | 3e-6 | -0.0055% |
| 12 | yes | +0.0265% | 0.0030 | 2e-6 | -0.0046% |
| 13 | yes | +0.0269% | 0.0015 | 2e-6 | -0.0056% |
| 14 | no | +0.0291% | 0.0131 | 3e-4 | -0.0040% |
| 15 | yes | +0.0278% | 0.0035 | 4e-7 | -0.0024% |

The unwind fixed no-harm (all five well inside the margin; mean -0.0044% against G2's pooled
-0.0090%). What is left is edge: about +0.030% on fresh seeds, so one set in five misses alpha
0.01. Ledger: `u1_unwind` fail, k = 5 on panel v6 (alpha 0.01); G2 is still ready.

## A stronger predictor for U2? (2026-12-12, cloud, exploratory, validation only)

Huan's next choice after U1 was a stronger predictor, then U2 if a refit won. Ridge refits on
fresh recorder episodes from all eight version 6 dial markets (128 each; the test split untouched)
raised the held-out R² from 0.20 (C1) to 0.21 (all markets, C1's 13 features) and 0.23 (plus 20
products and squares of the flow terms, through a scratch patch since the seat's predictor is
linear). At U1's settings none of them earned more: on three scratch salted seed sets (201 to
203, never used for a choice) C1 averaged +0.040% edge, the all-market refit +0.034% and the
interaction refit +0.040%, no-harm about -0.003% to -0.005% for all. The trades come from the
confident tail, which C1 already gets right, and the refits trade less at the same threshold.
U2 was not pre-registered. Pooling U1's eight fresh seed sets (salts 11 to 15 and 201 to 203):
edge about +0.034%, no-harm about -0.004%, every set positive. Notes:
[refit_u2_20261212/refit.md](results/refit_u2_20261212/refit.md).
