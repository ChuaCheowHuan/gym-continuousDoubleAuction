# Priority 1: non-RL baselines

Is there an edge in the exogenous market that public information can find? L0's PPO agents
never beat passive and converge to not trading ([sanity_gate.md](sanity_gate.md)). These
scripted seats separate "there is no edge" from "PPO cannot find it". Built 2026-12-04; **not
yet run** beyond a smoke check: every number below the line "Results" will be a new section, never a rewrite.

## The seats (`cda_rsi/evaluator/baselines.py`)

| Seat | Reads | Rule |
|---|---|---|
| `oracle` | the hidden fundamental (`env.exogenous`) | Buys at market when the expected settlement value is `threshold` ticks above the ask, sells on the mirror. The ceiling, not a candidate. Passes where the market has no fundamental. |
| `large_print` | the tape | Follows other traders' prints larger than `large` contracts (default 10): buys when their signed volume over the last `window` steps is at least `trigger`, sells on the mirror. Background noise orders are at most 10 contracts; informed ones are larger (gym-CDA docs/31). |
| `predictor` | the book and the tape | Ridge model of the mispricing (expected settlement minus mid, in ticks) from 13 public features, traded with the oracle's threshold rule. |

Every seat trades market orders of a fixed `contracts`, keeps `|position|` within
`max_position`, and in its last `flatten_last` steps only reduces its position.

**Public means public.** `large_print` and `predictor` touch the env only through
`public.PublicView`: the book, the tape, the mark, the tick, the clock, the size settings and
their own account. `tests/test_baseline.py` plays both through an env proxy that raises on
anything else (and shows the proxy refusing the oracle).

**Prints** are grouped per aggressing order, as an exchange's aggregated-trade feed does: one
market order filling three resting orders is one print of the summed size. A seat skips its
own prints.

**Features** (`PublicView.FEATURES`): signed large-print volume over 1, 4 and 16 steps and
since the start; the same for all prints; touch and depth imbalance (5 levels); spread; the
mid's move since the first step; the share of the episode left.

## The dataset and model (`dataset.py`)

Seed 0 is a passive recorder in the panel's `exo_settlement` market, against the panel's
validation opponents in turn and the protocol's two random noise seats. Seeds start at
7,000,000 (away from the panel's cell seeds) and split by episode, 1/2 train, 1/4 validation,
1/4 held out (32 / 16 / 16 at 64 seeds). `fit` chooses the ridge penalty on validation R² and
reports held-out R² beside Phase 1's −0.56 for the raw 233-float observation.

## Scores are official (`score.py`)

The three seats live in the frozen evaluator, [evaluator/baselines.py](../cda_rsi/evaluator/baselines.py)
(Approval 1 of the priorities plan, given by Huan on 2026-12-04; digest `4b997b77`).
`cda_rsi/baseline/rules.py` and `public.py` re-export them. `panel_score` is the evaluator's own
`score` on the validation split with the baseline in the candidate seat, so its record carries
the evaluator's digest and is compared with passive, random and any trained candidate like
theirs. `sanity_gate.decide` tests it against the cached passive and random records.

The oracle reads the hidden fundamental. Its record says `"reads_hidden_state": true` and
`sanity_gate.decide` never passes it: it is the ceiling a candidate is read against, not a
candidate. Directly from the evaluator:

```bash
python -m cda_rsi.evaluator score --baseline large_print --params '{"window": 4, "contracts": 10}'
python -m cda_rsi.evaluator score --baseline predictor --params '{"model": "runs/p1/model.json"}'
```

A predictor's model file is read into the spec, so the record holds the weights it was scored
with.

`tune` picks settings on the dataset's validation seeds, never on panel cells.

## Commands (runs: deferred)

```bash
python -m cda_rsi.baseline oracle  --out runs/p1 --workers 4    # sizes 6/20/50, thresholds 1/2
python -m cda_rsi.baseline dataset --seeds 64 --out runs/p1 --workers 4
python -m cda_rsi.baseline fit     --out runs/p1
python -m cda_rsi.baseline tune    --kind large_print --out runs/p1 --workers 4
python -m cda_rsi.baseline score   --kind large_print --out runs/p1 --workers 4
python -m cda_rsi.baseline tune    --kind predictor   --out runs/p1 --workers 4
python -m cda_rsi.baseline score   --kind predictor   --out runs/p1 --workers 4
```

Order (the plan's recommendation): the oracle sweep and `large_print` first. If neither shows
an edge, stop and decide on the market before writing more predictors; if `large_print`
passes, the predictor only refines it.

| Result | Meaning | Then |
|---|---|---|
| Passes (beats passive and random, one-sided paired t, Holm, α 0.05) | A public edge exists; L0 is the problem | L0 arm W1 clones the rule ([l0.md](l0.md)) |
| Mispricing R² > 0.1, gate fails | The signal exists, costs eat it | Smaller size, wider threshold; keep the features for L0 |
| R² ≤ 0 and the oracle at 6 contracts stays near +0.04% | Public data says almost nothing | A market-design decision for Huan before more RL |

## Results

None yet.
