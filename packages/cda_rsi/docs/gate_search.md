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
