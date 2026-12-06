# Phase 1: give the order book something to say

Plan §4 and §7 P1. Recorded 2026-11-30. Gate: **passed**, on the three checks below.

## What was built

**In gym-CDA** ([PR #383](https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction/pull/383),
gym-CDA docs/31): a new config key, `exogenous`. It is off by default, and a run that leaves it
off is exactly the run it was before.
- A **hidden fundamental**. It is a mean-reverting price with jumps, or the recorded mid in
  replay mode. Agents never observe it; it appears only in `info`.
- **`terminal_valuation: "settlement"`**. On the last step, positions are paid at the
  fundamental, the way a cash-settled future expires. The mark exploit from Phase 0 can't pay
  under it, and no haircut convention is needed.
- **Background traders that don't learn.** Noise takers; informed takers, who see the
  fundamental late and with noise and trade on its expected settlement value; and market makers,
  whose quotes move against their inventory (Kyle's λ). Each one is an account on the ledger, so
  NAV conservation covers them too.
- A **replay mode**. Each step it reposts a recorded book from a CSV of
  `bid_px_k, bid_sz_k, ask_px_k, ask_sz_k`.

**In cda_rsi** (this phase):
- `cda_rsi/market/convert.py`: converters into the replay format, from two sources:
  - the free Imbalance Labs / Hyperliquid depth samples on Hugging Face (CC-BY-4.0);
  - Binance recordings made by `cda-rsi-record` (snapshot plus diff-depth, rebuilt and sampled;
    gaps stay gaps).
- `cda_rsi/market/samples/`: 64 five-minute bars of 10-level BTC from that dataset, bundled so
  replay works without a network. This cloud can reach neither exchanges nor Hugging Face
  downloads.
- `cda_rsi/phase1.py`: the gate (`cda-rsi-phase1`).

```bash
# a depth CSV from the Hugging Face sample, prices rounded to a 1-dollar tick
python -m cda_rsi.market.convert imbalance BTC_sample_7d.csv btc_replay.csv --tick 1
# a cda_rsi recording of a Binance feed, one row a second
python -m cda_rsi.market.convert binance data/raw btc_replay.csv --feed binance.BTCUSDT --interval 1
```

The frozen evaluator is unchanged (digest `7cda33b8…`). Scoring candidates in the exogenous
market means adding regimes to its panel, and that change needs your review (below).

## The gate

```bash
python -m cda_rsi.phase1 --seeds 16 --steps 512 --out docs/results/phase1
```

The setup is 2 agent seats, 512 steps per episode, gym-CDA's `exogenous` defaults and
`terminal_valuation: "settlement"`, over 16 seeds. The output is in
[results/phase1/gate.md](results/phase1/gate.md) and `gate.json`, and runs in about a minute on a CPU.

### 1. The book predicts the fundamental

The probe is a linear map from the book's own state (mid, touch imbalance, depth imbalance) to
the fundamental, measured in ticks from the episode's price anchor. It is trained on 8 seeds and
scored on the other 8. The fundamental's spread is 7.9 ticks.

| Market | R², held-out seeds | Mid vs fundamental correlation |
|---|---|---|
| Background traders, both seats passive | **0.849** (mid alone 0.834) | 0.839 |
| Same, **no informed traders** (control) | −0.274 | −0.073 |
| Background traders, both seats random | 0.705 | |

When informed traders are present, the price carries most of the hidden value. When they are
absent, it carries none, so the information comes from informed flow and not from the probe. It
also holds up when two seats send uninformed random orders. That works only because the informed
traders can take 50 contracts a step: at 10, random seats drowned them out and the correlation
fell to 0.2. That's why gym-CDA's default is 50.

The second probe, a ridge regression from the agent's 233-float observation to the
**mispricing** (fundamental minus mid), scores R² −0.56. The observation doesn't linearly reveal
what the price hasn't yet absorbed. That's expected, since the observation is normalised to the
current price and the mispricing is what the book doesn't know. It means an agent's edge here has
to come from learned order-flow dynamics, not from reading the fundamental off the screen.

### 2. A scripted informed trader profits

Seat 0 runs a script. It is the only policy that reads the fundamental (from the previous step's
`info`, so one step late), and it buys or sells about 6 contracts at market whenever the expected
settlement value beats the touch by a tick. Seat 1 trades at random. Returns are at settlement,
as a fraction of starting cash, and are paired by seed.

| Seat 0 | Return per episode |
|---|---|
| Informed script | **+0.037% ± 0.015** (t ≈ 2.4 against 0) |
| Random | −1.261% ± 0.288 |
| Passive | 0 exactly |
| Informed − random, paired | +1.30%, t = 4.4, informed ahead on 15 of 16 seeds |

The background informed traders made +6,713 ± 2,119 per episode. The makers made +7,705 ± 403,
and the noise traders, who pay the spread, lost 4,333 ± 378.

### 3. NAV conservation holds

`sum(NAV) + fees == starting cash` held on all 24,576 steps checked, background traders included.
In replay of the BTC sample it held on all 4 × 60 steps. gym-CDA's own tests check it on every
step under both clearing modes with fees on.

## What this changes for later phases

- **Settlement replaces the haircut question.** Under settlement, a position is worth what the
  fundamental says, so the sign of the score no longer depends on a haircut convention. This was
  an open decision from Phase 0.
- **Training in this market** is `--set 'exogenous={"enabled": true}' --set
  terminal_valuation=settlement`. It changes the game, so Phase 0's noise floor (2.1 points)
  needs to be measured again here before Phase 2 compares arms.
- **The evaluator panel** still plays the closed league market. Phase 2 needs exogenous regimes
  in it (a fundamental with settlement, plus a replay regime), which means editing
  `panel.json` and `play.py` and re-freezing.

## Decisions for you

1. **Add exogenous regimes to the frozen evaluator?** I recommend adding two held-out regimes:
   `exogenous` with settlement, and replay of a recorded book. Then re-freeze and re-measure the
   noise floor in it. This changes what every later phase is scored on, so it waits for your
   review.
2. **Which data for replay.** The bundled sample is 64 five-minute bars, enough for tests but not
   for training. On your machine, download a full seven-day file (24 instruments, free) or start
   the recorder. You decided the recorder stays off for now.

## Limits

- Replay is "with reset": an agent's fill takes recorded liquidity only until the next step.
- The five-minute sample is coarse: one step spans five minutes of real time.
- The makers anchor at the episode's starting price and learn the fundamental only through their
  inventory. The informed traders know the process; they're a benchmark, not a model of real
  traders.

## Addendum (2026-11-30): evaluator panel version 2, digest `4b7f2bf4…`

You chose to add the exogenous market to the frozen evaluator, and to use the bundled BTC sample
for replay now and your own recordings later. Done, and re-frozen; scores from `7cda33b8…` are
not compared with scores from `4b7f2bf4…`.

- **Three regimes** ([evaluator.md](evaluator.md)): `exo_settlement` (gym-CDA's exogenous
  defaults) and `exo_replay_btc` (the bundled Hyperliquid BTC book, 60 steps) in validation;
  `exo_jumpy_lagged` (more and larger jumps, informed traders 4 steps late) in the sealed test
  split. In these the score pays the final position at the fundamental; the haircut applies only
  in the closed-market regimes.
- **Two evaluator fixes the regimes needed.** The ledger check compared the sum of every
  account with `init_cash × traders`, so every exogenous episode was rejected (the background
  traders start with 10⁷ and 10⁸); it now sums each account's own starting cash. And the score
  valued a settled position against the book instead of at the fundamental.
- **Replay data.** The sample is 64 rows, so the replay regime is short (60 steps) and has only
  four distinct start rows. A longer file replaces it as a reviewed evaluator change (convert,
  update the path and `replay_sha256`, re-freeze); the converters already take the full
  seven-day file and the recorder's output.
- **A gym-CDA fix the training needed** (gym-CDA docs/29 S2-17): its per-episode NAV audit
  ignored the background traders, so a training run in this market stopped on iteration 1.

A correction to "What this changes for later phases" above: gym-CDA's trainer does not take
`--set`. Train in this market with `python -m cda_rsi.noise_floor train --set
'exogenous={"enabled": true}' --set terminal_valuation=settlement`, which writes the overrides
to a `--config` file for each run.

**Noise floor in this market:** 16 seeds at the standard tier, trained with settlement reward,
scored on the new validation split. Scheduled for 2026-11-30 12:17 UTC (a long run); the results
will be added as a new section.

**Update (2026-11-30):** the noise-floor re-measure above was cancelled before it ran, at your
request, so Phase 2 can start. Until it is measured in this market, Phase 2 uses Phase 0's figure
(2.1 points of seed sd at the standard tier, closed market, liquidation value; 16 seeds per arm to
separate a 1-sd gap) as a stand-in. That figure was measured in a different market, so no
improvement claim in the exogenous regimes is accepted until the re-measure is done:
`python -m cda_rsi.noise_floor train --seeds 0 ... 15 --set 'exogenous={"enabled": true}' --set
terminal_valuation=settlement`, then `score` and `report --regimes exo_settlement exo_replay_btc`.

**Update (2026-12-01): the noise floor in this market.** The re-measure ran in the cloud (16 seeds,
standard tier, trained in the exogenous market with settlement; one module of 32 rejected by an
invariant). Reports are in the project files, `rsi/measurements/`.

| Scored on | Run score, mean | Seed sd | Mean eval sem of one checkpoint |
|---|---|---|---|
| `exo_settlement` and `exo_replay_btc` | −1.55% | 1.41 points | 0.48 points |
| every validation regime | −2.78% | 1.30 points | 0.63 points |

The seed sd in the exogenous regimes (1.41 points) is below Phase 0's 2.1. The Phase 2 and 4
reports still use 2.1 until Huan decides when to switch (issue #31).


**Update (2026-12-02): the noise floor re-measured under evaluator digest `7aae8b36…`.** The
cloud record above was scored on `4b7f2bf4…`; PR #21 re-froze the evaluator, and its seeds 0-7
could not be rescored (their checkpoints were overwritten), so the floor was measured again from
scratch on Huan's PC (Windows 11, 6 cores, 5 runs at a time; cda_rsi `7196a08`, gym-CDA 2.5.0
`6492f89`). Same settings: 16 seeds, standard tier, 30 iterations, trained in the exogenous market
with settlement. All 16 seeds trained (exit code 0), and all 32 modules scored `ok` with no
invariant hits. Reports: [results/phase1/noise_floor_7aae8b36/](results/phase1/noise_floor_7aae8b36/noise_floor.md).
The per-cell `scores.json` (371 KB) stays on the PC and is not in the repository.

| Scored on | Run score, mean | Seed sd | Mean eval sem of one checkpoint | At the mark |
|---|---|---|---|---|
| `exo_settlement` and `exo_replay_btc` | −1.20% | 1.00 points | 0.38 points | +1.18% |
| every validation regime | −2.55% | 0.98 points | 0.53 points | +1.23% |

Compared with the cloud measurement on `4b7f2bf4…` (1.41 and 1.30 points), the seed sd is lower,
on the same settings with fresh training runs. With 16 seeds an sd estimate itself moves by about
a fifth, so the two records bracket the floor rather than replace each other; until a third
measurement settles it, a claim should use the larger figure (1.41 points). Two modules (seed 10
and seed 12, `policy_0`) show the Phase 0 pattern again: +10% to +14% at the mark, −6% at
liquidation or settlement. Trading agents in this market still lose on average to the
fundamental, at about 1.2 points over an episode.

**Decision (2026-12-06): re-measure before switching (issues #30, #32).** Both records above were
scored under evaluators since re-frozen (the current digest is `25f2d3f7…`, panel version 5), so
neither is the floor of today's evaluator. Huan chose to measure σ again under `25f2d3f7…` on the
PC once the D-arm runs finish, and only then quote it. The Phase 2, 3, 3b and 4 reports now take
the floor from a file: `report --noise-floor <noise_floor.json>` reads its `sigma_seed` and the
seeds it recommends for a one-sigma gap. Without the option they still quote Phase 0's 2.1 points,
labelled provisional.
