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
| `gated_predictor` | the book and the tape | The predictor behind a public sit-out gate: no order while other traders' aggressing orders per step, averaged over `gate_window` steps, are below `min_prints`, nor in the first `warmup` steps; a signal must point the same way `persist` steps running. Open (`min_prints` 0, `warmup` 0, `persist` 1) it plays exactly as `predictor`. Its settings are searched by [gate_search.md](gate_search.md). |

Every seat trades market orders of a fixed `contracts`, keeps `|position|` within
`max_position`, and in its last `flatten_last` steps only reduces its position.

**Public means public.** `large_print`, `predictor` and `gated_predictor` touch the env only through
`public.PublicView`: the book, the tape, the mark, the tick, the clock, the size settings and
their own account. `tests/test_baseline.py` plays both through an env proxy that raises on
anything else (and shows the proxy refusing the oracle).

**Prints** are grouped per aggressing order, as an exchange's aggregated-trade feed does: one
market order filling three resting orders is one print of the summed size. A seat skips its
own prints.

**Features** (`PublicView.FEATURES`): signed large-print volume over 1, 4 and 16 steps and
since the start; the same for all prints; touch and depth imbalance (5 levels); spread; the
mid's move since the first step; the share of the episode left. Since evaluator digest
`57a4355c` (panel version 6) also two families that do not scale with order size: `count_k`, the
signed number of other traders' aggressing orders (buys minus sells), and `flow_norm_k`, signed
volume divided by volume (from -1 to 1), each over 1, 4 and 16 steps and since the start. Volume
sums such as `flow_k` double when every order doubles; these do not, so a model fitted where
orders are 1 to 10 lots reads a 1-to-15-lot market the same way.

A model names the features it was fitted on (`model["features"]`), and the predictor reads them
by name, so a model fitted on a subset (`dataset.fit(..., features=[...])`) runs unchanged, and a
model naming a feature `PublicView` lacks is refused when the seat is built. Old models list the
first 15 names in their original order, so they score exactly as before.

## The dataset and model (`dataset.py`)

Seed 0 is a passive recorder in the panel's training market (its first validation edge regime, `episodes.default_regime`: `exo_settlement` until panel version 4, `dial_settlement` since version 5), against the panel's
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

### 2026-12-04/05, Huan's PC: scored under `eb53188c`, re-scored official under `4b997b77`

gym-CDA 2.6.0 (with the `claude/nav-check-nan` fix, which touches training only). First scored
unofficially on 2026-12-04 under `eb53188c` (cda_rsi `15de630`), then re-scored on 2026-12-05
under the official digest `4b997b77` (cda_rsi `b04cdc8`, Approval 1): **every number is
identical**; the only change is that the oracle's records now say `reads_hidden_state` and are
never a pass. Dataset, fit and tune (seeds 7,000,000+, 64 episodes) were not re-run: they do not
depend on the digest. Files: [results/p1_20261205/](results/p1_20261205/), the panel's 20
validation cells.

| Seat | Score (20 cells) | vs passive (p) | Gate | `exo_settlement` | `exo_replay_btc` | Other regimes |
|---|---|---|---|---|---|---|
| oracle, threshold 1 tick | +0.0061% | 0.077 | fails | +0.0308% | −0.0002% | 0 (no trades) |
| oracle, threshold 2 ticks | +0.0018% | 0.039 | passed under `eb53188c`; never a pass under `4b997b77` (reads hidden state) | +0.0094% | −0.0005% | 0 |
| large_print (5 contracts, trigger 25, window 4; tuned) | +0.0029% | 0.091 | fails | +0.0142% | +0.0002% | 0 |
| predictor (ridge, 5 contracts, threshold 1; tuned) | −0.1631% | 0.990 | fails | +0.0064% | +0.1070% | −0.20% to −0.41% |
| random (cached baseline) | −0.1257% | | | −0.0592% | −0.0042% | −0.14% to −0.25% |

- The oracle's sizes 6, 20 and 50 score identically: the panel's `mkt_max_size` is 10 since
  Approval 2, so every size above 10 is capped.
- Mispricing ridge (λ 1000): validation R² 0.458, **held-out R² 0.426** (Phase 1's probe on the
  raw observation: −0.56).
- Every seat beats random (p ≤ 0.0002) except the predictor.

**Reading (the table above).** R² > 0.1 and the gate fails: "the signal exists, costs eat it".
Public data predicts the mispricing well, and the large-print rule earns about half of the
oracle's edge in the trained market (+0.014% vs +0.031%), but the whole market pays only
thousandths of a percent: the oracle's best is +0.006% over 20 cells, far below the seed plan's
resolution (sd 1.41 pt). The predictor trades its exogenous-market model in the regimes that have
no fundamental and loses there. The L0 arms ran next ([l0.md](l0.md)).

### 2026-12-05, cloud: re-scored under panel version 4 (`c5caa23d`)

Panel version 4 tests the 16 edge cells (four exogenous markets) and checks the 16 no-harm cells
against a 0.01% margin ([sanity_gate.md](sanity_gate.md)). Same tuned settings as above; files in
[results/panel_v4_20261205/](results/panel_v4_20261205/).

| Seat | Score (32 cells) | Edge cells | Edge vs passive (p) | No-harm vs passive | Gate |
|---|---|---|---|---|---|
| oracle, threshold 1 tick | +0.0077% | +0.0154% | 0.0044 | −0.0000% (holds) | never a pass (reads hidden state); would pass otherwise |
| large_print (5 contracts, trigger 25, window 4) | +0.0029% | +0.0058% | 0.150 | +0.0000% (holds) | fails |
| mm_tight (panel opponent, for calibration) | +0.0009% | +0.0244% | 3.0e-6 | −0.0226% (fails) | fails on harm only |

The oracle now separates from passive, so the panel can see an information edge; large_print's
edge is real but too small to separate. The public market maker earns more on the edge cells
than the oracle and is the warm-start rule for L0 arm A4 ([l0.md](l0.md)).
