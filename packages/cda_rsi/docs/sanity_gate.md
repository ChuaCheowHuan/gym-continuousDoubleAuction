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
```

`check` scores the candidate, the evaluator's `idle` seat (passive) and its `random` seat on the
validation split. All three play the same cells with the same seeds, so the comparison is paired
by cell. The candidate passes when:

1. its record is `ok` (no invariant hits) and does not read hidden state (the oracle baseline's
   record says `reads_hidden_state`: a ceiling, never a pass), and
2. against each baseline, the mean of its cell-by-cell differences is positive and a one-sided
   paired t-test over the cells is significant after Holm's correction for the two baselines
   (alpha 0.05).

The score is the evaluator's own: liquidation value in the closed-market regimes and settlement at
the fundamental in the exogenous ones, never the mark (CLAUDE.md rule 2). The result also carries
the score on the exogenous regimes alone, for comparison with the review's -1.2%.

A pass is written to the gate file, `CDA_RSI_SANITY_GATE` (default `~/.cda_rsi/sanity_gate.json`),
with the evaluator digest, the module's hash and the gym-CDA commit. A failed check writes nothing.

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
