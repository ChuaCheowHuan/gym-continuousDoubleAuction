# Priority 4: how many seeds a result needs

Fixed before any L0 arm is trained, so a lucky first seed cannot end a test
(`cda_rsi/seedplan.py`).

**Why it is needed.** The sanity gate tests one checkpoint over 20 cells: that is evaluation
noise. Across training seeds the exogenous noise floor is sd 1.41 pt over 16 seeds, with heavy
tails (3 of 32 modules near −7.5% while the rest sat between −2.3% and −0.1%;
[phase1.md](phase1.md)). Welch's t-test, which `stats.accept` uses, is hurt by such tails.

## The stopping rule

Each seed gives a score (the mean edge score of its final trainable modules, since panel
version 4; before it, the mean exo score; or its paired difference against another arm on the
same seed) and whether any of its checkpoints passed
`sanity_gate check`. Seeds are run in a fixed order and judged at three looks:

| Look | Seeds | Can it pass? | Pass if | Stop as a fail if |
|---|---|---|---|---|
| 1 | 3 | No | | no seed passed the gate, or mean ≤ 0 |
| 2 | 5 | Yes, α 0.025 | ≥ 3 seeds passed the gate and one-sided t p < 0.025 | as look 1 |
| 3 | 8 | Yes, α 0.025 | ≥ 5 seeds passed the gate and one-sided t p < 0.025 | no pass |

Otherwise add seeds to the next look. The two looks that can pass share α 0.05 (Bonferroni), so
the family-wise error stays at or below 0.05 (a test simulates 2,000 null trials of
heavy-tailed seeds). Every look also reports a one-sided Wilcoxon signed-rank p and a bootstrap
p; they do not decide, but they show when a result rests on one seed.

```bash
python -m cda_rsi.seedplan decide --scores seeds.json   # [{"seed", "score", "gate_passed"}, ...]
python -m cda_rsi.seedplan table --sd 1.41 --gaps 2 1 0.5
```

## Seeds needed at today's spread

Normal approximation, two-sided α 0.05, power 0.8, sd 1.41 pt:

| Gap to detect | Seeds vs passive (one sample) | Seeds per arm, two arms |
|---|---|---|
| 2 pt | 4 | 8 |
| 1 pt | 16 | 32 |
| 0.5 pt | 63 | 125 |

The oracle's +0.04% is far below what any affordable seed count resolves at this spread. The
first real step is re-measuring the spread on the arm that passes (8 seeds of `noise_floor`):
a policy that trades less should spread much less. If its sd is at most 0.5 pt, the 5-seed look
resolves a 1 pt gap against passive.

## The spread is smaller now (2026-12-05)

The 1.41-point sd above was measured on agents that sent orders of hundreds of contracts. The
2026-12-05 arms trade at most 10 contracts, and their final exo scores spread about 0.02 points
across seeds (A1: +0.016%, +0.038%, +0.001%). The table above therefore overstates the seeds a
small-order arm needs; the re-measure on an arm that passes (8 seeds) replaces it.

## Across arms: the ledger and a fresh-seed replication (2026-12-08)

The stopping rule above bounds the error of one arm. It does not count the arms tried before it,
and every arm since panel version 3 was judged on the same validation cells, with later markets,
charges and caps chosen after reading earlier arms' cell tables. By 2026-12-07 panel version 5
had judged ten arms (D0 to D7, D6-noaux, D3 with a 20-lot cap). Panel version 4 showed the cost:
A5 with a cap picked after reading A3 and A4 passed look 2 (t p 0.019) and then lost on the sealed
test (-0.0725%, 0 of 30 rows).

`cda_rsi/ledger.py` keeps the count and adds one step before the sealed test:

| Step | Command | Passes when |
|---|---|---|
| Record every arm judged | `ledger add --arm D8 --from-report docs/results/<report>/report.json` (or by hand: `--decision fail --edge 0.0001 --source ...`) | always: entries are appended, never edited; the same arm, decision and seed count is not added twice |
| Replicate on fresh seeds | `ledger replicate --arm D8 --checkpoint CK --module policy_0 --salt 1 --workers 4` | the sanity gate passes on the validation regimes and opponents with a new `base_seed` (drawn from the salt; a salt is used once per panel), candidate, passive and random all on those seeds, at alpha 0.05 / k |
| Check before unsealing | `ledger ready --arm D8` | the arm has a seed-plan `pass` and a replication that still holds at today's alpha |

k is the number of distinct arms the ledger holds for that panel version, so an arm added later
lowers the alpha an earlier replication must meet (Bonferroni across arms; Holm across the two
baselines, as the gate does). Under panel version 5 k was 10 (alpha 0.005) when the ledger
was written and 11 with D7q (alpha 0.0045); A5 with its cap
would have needed 0.0125 under version 4. The replication uses the frozen evaluator's code
unchanged (verified before each score) with only the panel's seed replaced in memory, so it needs
no re-freeze. The ledger is [results/arms_ledger.json](results/arms_ledger.json); its entries
before 2026-12-08 were reconstructed from [l0.md](l0.md) and the PC's reports (D5's entry has no edge figure; its
`l0 report` has since been committed: +0.0909%, in
[results/l0_d3_d7_20261207/reports/report_d5/](results/l0_d3_d7_20261207/reports/report_d5/README.md)). Public rules used to calibrate a panel are not arms; a rule put
forward as a candidate is. The steps for D8 and D9 are in [l0.md](l0.md) ("Scoring D8 and D9
when their runs end").
