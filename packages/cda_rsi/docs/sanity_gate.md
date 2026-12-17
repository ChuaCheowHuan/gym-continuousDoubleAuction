# The sanity gate

No loop above L0 runs until an L0 agent beats both doing nothing and trading at random under the
frozen evaluator. Code: `cda_rsi/sanity_gate.py`. Added 2026-12-03.

## Why

A design review found the base L0 agent (gym-CDA's PPO league at the standard tier, about 61k env
steps, in the exogenous market) scoring about -1.2% on the exogenous regimes and -2.5% over the
whole validation split ([phase1.md](phase1.md), noise floor under `7aae8b36`). A random trader
scores about the same, and a seat that never trades scores exactly 0. A curriculum (L1), a learner
search (L2) or code evolution (L3) started from that agent improves a policy that is worse than
doing nothing, and measures its gains against the wrong floor.

## The rule

```bash
python -m cda_rsi.sanity_gate baselines --workers 4          # passive and random, once per digest
python -m cda_rsi.sanity_gate check --checkpoint RUN/chkpt/iter_01000 --module policy_0 --workers 4
python -m cda_rsi.sanity_gate status
python -m cda_rsi.sanity_gate calibrate --workers 4      # once per panel, before it is frozen
```

`check` scores the candidate, the evaluator's `idle` seat (passive) and its `random` seat on the
validation split. All three play the same cells with the same seeds, so the comparison is paired
by cell. The candidate passes when:

1. its record is `ok` (no invariant hits) and does not read hidden state (the oracle baseline's
   record says `reads_hidden_state`: a ceiling, never a pass), and
2. against each baseline, the mean of its cell-by-cell differences over the panel's **edge**
   cells is positive and a one-sided paired t-test over those cells is significant after Holm's
   correction for the two baselines (alpha 0.05), and
3. **do no harm**: over the **no-harm** cells, its mean minus passive's is at least
   `-no_harm_margin` (0.01% of the starting cash, from the record).

Edge and no-harm cells come from panel version 4 ([evaluator.md](evaluator.md)): edge markets
carry a fundamental to find, no-harm markets carry nothing anyone can earn. A record from an older
panel has no roles: every cell is an edge cell and there is nothing to check for harm, which is
the rule as it was. The seed plan's per-seed score is now the edge score (the record's
`edge_score`, the curve's `edge_score`).

The score is the evaluator's own: liquidation value in the closed-market regimes and settlement at
the fundamental in the exogenous ones, never the mark (CLAUDE.md rule 2). The result also carries
the score on the exogenous regimes alone, for comparison with the review's -1.2%.

A pass is written to the gate file, `CDA_RSI_SANITY_GATE` (default `~/.cda_rsi/sanity_gate.json`),
with the evaluator digest, the module's hash and the gym-CDA commit. A failed check writes nothing.

## Calibrating the panel

A gate that no seat can pass says nothing about an agent. Under panel version 3 even the oracle,
which reads the hidden fundamental, failed it. `calibrate` scores the panel's validation market
maker (`mm_tight`, public information only), or with `--baseline` a public baseline seat (panel
version 5: the dial-market predictor), as a candidate and checks three things:

| Check | Meaning |
|---|---|
| `rule_separates` | The rule beats both baselines on the edge cells, with p against passive below 0.01 |
| `gate_reachable` | The rule sitting out the no-harm cells (its edge cells, passive's no-harm cells) passes the whole gate |
| `random_fails` | Random neither beats passive on the edge cells nor holds the do-no-harm check |

The rule's own do-no-harm result is reported but not required: a scripted market maker quotes in
every market, and knowing where not to is what the gate asks of a learned policy.

### Result, panel version 4 (`c5caa23d`), 2026-12-05, cloud

**Calibrated.** `calibrate --workers 4`, 32 cells x 8 episodes, files in
[results/panel_v4_20261205/](results/panel_v4_20261205/).

| Seat | Score (32 cells) | Edge cells (16) | No-harm vs passive (16) | Edge vs passive (p) |
|---|---|---|---|---|
| passive | 0 | 0 | 0 | |
| random | −0.092% | −0.039% | −0.145% (fails the margin) | p 1.0 |
| mm_tight | +0.001% | **+0.024%** (15 of 16 cells won) | −0.023% (fails the margin) | **3.0e-6** (vs random 5.6e-10) |
| mm_tight sitting out the no-harm cells | | +0.024% | 0 | 3.0e-6: **passes** |

### Result, panel version 4 shared book (`91dbb076`), 2026-12-05, cloud

**Calibrated** again after seats began sharing the final book pro rata. `calibrate --workers 4`,
files in [results/panel_v4_prorata_20261205/](results/panel_v4_prorata_20261205/). The edge
cells settle at the fundamental, so their numbers are unchanged; only no-harm cells moved.

| Seat | Edge cells (16) | No-harm vs passive (16) | Edge vs passive (p) |
|---|---|---|---|
| random | −0.039% | −0.154% (was −0.145%) | p 1.0 |
| mm_tight | **+0.024%** (15 of 16) | −0.039% (was −0.023%) | **3.0e-6** (vs random 5.6e-10) |
| mm_tight sitting out the no-harm cells | +0.024% | 0 | 3.0e-6: **passes** |

So the panel can say yes, and an agent that earns like the market maker where there is a
fundamental and stays out where there is none passes. The market maker itself does not: it
quotes in every market. That is the behaviour the next L0 arms (A3, A4 in [l0.md](l0.md)) have to
learn.

Before freezing, the same 16 edge cells were tried on an unfrozen prototype
(`prototype_exo_panel.py` in the same folder): at 4 episodes a cell the market maker reached p
0.002 and the oracle 0.026; at 8 episodes, the market maker p 1e-4 and 5e-6 and the oracle 0.0009
and 0.008, on base seeds 20261130 and 777.

### Result, panel version 5 (`25f2d3f7`), 2026-12-06, cloud

**Calibrated**, on the dial-market predictor (`calibrate --baseline predictor --model
docs/results/panel_v5_20261206/model.json --params '{"contracts": 5, "threshold": 2.0}'`), a public
seat that reads only the book, the tape and the clock. The market maker calibrates the panel too.
32 cells x 8 episodes; files in [results/panel_v5_20261206/](results/panel_v5_20261206/).

| Seat | Edge cells (16) | No-harm vs passive (16) | Edge vs passive (p) |
|---|---|---|---|
| passive | 0 | 0 | |
| random | −0.039% | −0.154% (fails the margin) | p 0.99 |
| predictor (5 contracts, 2 ticks) | **+0.135%** (14 of 16 cells won) | −0.194% (fails the margin) | **5.3e-4** (vs random 3.7e-4) |
| predictor sitting out the no-harm cells | +0.135% | 0 | 5.3e-4: **passes** |
| mm_tight | +0.029% | −0.039% (fails the margin) | 1.5e-3 (vs random 1.3e-4) |
| oracle (reads the fundamental; never a pass) | +0.347% | −0.000% | |

The edge a public rule can reach is now about five times version 4's market maker's (+0.024%), and
the oracle's ceiling about 23 times version 4's (+0.015%). The predictor trades its model in the
markets without a fundamental and loses there, as the market maker quotes there: telling the
markets apart is still the agent's job.

## What it closes

Every command below calls `sanity_gate.require` first and exits with code 3 while the gate is
closed. The gate is open only if the file records a pass under the evaluator as it is now:
re-freezing the evaluator closes it again until an agent passes under the new digest.

| Command | Level or loop |
|---|---|
| `phase2 run` | L1 curriculum |
| `phase6b build` | feeds L1 (loop 4) |
| `phase3 tune`, `run`, `pbt`, `meta`, `league` | L2 learner |
| `phase3b search`, `pbt`, `gate` | loop 1, inside L2 |
| `phase4 run` | L3 code evolution |
| `phase5c tune`, `replay-tune` | loop 5, tuned around the L0 alpha |

Not closed: L0 training (gym-CDA's trainer, `noise_floor`), scoring and reports, Phase 1,
calibration (loop 2 fits the market, not the agent), red-teaming and evaluator hardening (Phase 5
and 5b, which should keep running) and Phase 7, which has its own promotion gate.

To check a pipeline on a toy budget while the gate is closed, set
`CDA_RSI_SANITY_GATE_OVERRIDE=<reason>`. Each use is appended to `CDA_RSI_SANITY_GATE_LOG`
(default `~/.cda_rsi/sanity_gate_overrides.jsonl`), like the sealed test split's access log.
Results from an overridden run are pipeline checks, not measurements.

## Learning curves

```bash
python -m cda_rsi.sanity_gate curve --run runs/l0/seed0 runs/l0/seed1 --out runs/l0/curve \
    --workers 2 --every 50 --watch --until-iter 1000
```

`curve` scores each saved checkpoint whose iteration is a multiple of `--every` against the same
two baselines, appends one row per module to `curve.jsonl`, and writes `curve.md` and
`curve.png` (all regimes, and the exogenous regimes alone, against env steps). With `--watch` it
keeps polling a run that is still training. It never writes the gate file: a checkpoint that
passes on the curve is then confirmed with `check`.
