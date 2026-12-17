# The frozen evaluator

`cda_rsi/evaluator/` is the one scorer every candidate is judged by (plan §5, §8, §9). The
improvement loop reads its scores and never edits it.

## What a score is

A candidate is a trained gym-CDA module (`policy_0` of an `iter_<n>` checkpoint), a scripted
policy, or a baseline seat ([baselines.py](../cda_rsi/evaluator/baselines.py): `oracle`,
`large_print`, `predictor`; see [baseline.md](baseline.md)). For every (opponent, regime) cell of a split it plays `episodes_per_cell` seeded
episodes:

- 4 scored seats: the candidate in one (rotating with the episode), the opponent in the others;
- 2 unscored **noise seats**, uniformly random traders. gym-CDA has no exogenous order flow
  until Phase 1, and without them the scripted rules never trade with each other. Two, because
  one alone cannot trade with itself (self-match prevention).

Seeds depend only on the cell's names and the episode number, so every candidate meets the
same markets, and two candidates' scores are paired.

The **score** is the mean over cells of the candidate's NAV return per episode, with its final
position valued at **liquidation value**: what it fetches against the final book (bids for a
long, asks for a short, own orders skipped, taker fee paid), and whatever the visible book
cannot absorb valued at the deepest price reached moved `liquidation_haircut` (0.5) against
the holder. Seats on one side share the book pro rata (`play.liquidation_values`, gym-CDA
#394): each resting order is split between the seats still closing, in proportion to what each
has left, its owner left out, as gym-CDA's `liquidation_sharing: "pro_rata"` does in training. gym-CDA's own NAV, marked at the mid, is reported beside it as `marked_score`.

Why not the marked NAV: the first trained league scored **+36% at the mark and −16% at
liquidation value** on the same episodes (16 modules, 8 seeds). It ends episodes long thousands of contracts in a
thin book and the mid it is marked at moves with its own buying; no one could collect that
profit. See [phase0.md](phase0.md).

Beside the score, every record carries the activity fractions (pass, rejected, unmatched,
maker share, trades), so a policy that wins by doing nothing is visible, and the invariant log.

## Invariants

Checked after every step of every evaluated episode ([invariants.py](../cda_rsi/evaluator/invariants.py)),
the same four properties as gym-CDA's `cda-ledger-invariants` skill:

1. `sum(NAV) + fees == agents x initial cash`, exactly (Decimal);
2. `cash + cash_on_hold >= 0` for every trader whose NAV is positive;
3. best bid < best ask whenever both rest;
4. `env.step` did not raise.

Any hit makes the score's `status` `rejected` (the CLI exits 2): a candidate must not be
rewarded for finding a simulator bug. The bug is then fixed upstream in gym-CDA.

## The panel

[panel.json](../cda_rsi/evaluator/panel.json) lists the protocol, opponents, regimes and
league snapshots, each in a split.

| Split | Opponents | Regimes |
|---|---|---|
| **validation** (the loop sees these scores) | `random`, `mm_tight` (market maker, 1 tick), `momentum_fast` (8 steps, 2 ticks), `meanrev_fast` (16-step mean, 2 ticks) | edge: `dial_settlement`, `dial_batch`, `dial_taker_10bps`, `dial_high_price` and each again with `_u` (equal-size informed orders); no-harm: `base` (FIFO, sequential, no fees), `batch_clearing`, `taker_10bps`, `exo_replay_btc`, `noise_mm_1tick`, `noise_mm_3tick` |
| **test** (sealed) | `mm_4tick` (market maker, 4 ticks), `momentum_24` (24 steps, 3 ticks), `meanrev_48` (48-step mean, 3 ticks) | edge: `dial_lag6_vol25`, `dial_taker_15bps`, `dial_batch_v6`; no-harm: `pro_rata_taker_8bps`, `noise_mm_2tick` |

**Panel version 6** (approved by Huan 2026-12-12, [design](https://claude.ai/artifact/DxoSLQaDnHE3ChBGymAfXc)).
Version 5's dial markets named the informed trader by print size: it sends 20 lots (the maker's
level) and the noise traders 1 to 10. The version 5 predictor leaned on that, and the hand gate,
which passed version 5's sealed test, never trades once sizes are equal; a predictor refitted on
signed flow alone earns there but does not carry across order-size scales
([gate_search.md](gate_search.md), PRs 100 and 101). Version 6 makes three changes:

- **Equal-size informed orders.** Each dial market appears twice: as in version 5, and as `_u`
  with gym-CDA's `informed_traders.size_mode` `uniform` and `max_size` 10, so the informed trader
  draws its size from 1 to 10 like a noise trader (gym-CDA PR 417). A seat that reads print size
  loses half its edge cells.
- **Noise markets as no-harm.** `noise_mm_1tick` and `noise_mm_3tick` have the noise traders and
  a market maker (1 or 3 ticks from the centre) but no informed trader: there is flow and a
  normal-looking book with nothing to find, so the spread no longer names the market and a seat
  has to sit out flow that carries nothing. They value at the book, not at the fundamental.
- **A fresh sealed test.** New regime names and opponents. The edge cells are three untrained
  dial points (lag 6 with volatility 2.5 and jumps 20; a 15 bps taker fee; batch clearing) in
  which informed and noise traders both draw sizes from 1 to 15, a scale no validation market
  has. The no-harm cells are pro-rata matching with an 8 bps taker fee and a noise market with a
  2-tick maker.

The evaluator's `PublicView` gains flow features that do not scale with order size (below).
Version 5 scores are not comparable with version 6; the ledger counts arms per panel version.

Two parts of the design are not built. The **champion rule** (the first version 6 candidate
that passes validation and its fresh-seed replication becomes the incumbent, and later
candidates must also beat it on the same episodes, paired, one-sided, alpha 0.05) has no code
yet: G2 is `ledger ready` but has not been opened on the sealed test, so no incumbent exists.
And the design's fifth decision, the market-order cap (at `mkt_max_size` 10 a market order is
at most 5 contracts), was filed as gym-CDA #418 and left as it is, so version 6 stays comparable
with training. Huan took the design's five recommended options on 2026-12-12 (build as
written, keep the size tell in half the edge cells, vary market-maker spreads in no-harm cells,
sizes 1 to 15 in the test, file #418).

**The dial markets** (panel version 5, approved by Huan 2026-12-06). The edge regimes are
gym-CDA's exogenous market with the edge turned up: the fundamental moves four times as far
(`volatility_ticks` 2, `jump_ticks` 16) and the informed traders see it 4 steps late
(`lag_steps` 4). Why: in version 4's exogenous market even the oracle earned only +0.006% to
+0.013%, because the informed traders, who see the fundamental at once, priced the mispricing to
within about a tick while the spread is 2 ticks. A sweep of the informed traders' lag and noise
and the fundamental's size (2026-12-06, 14 settings, scripted seats only) found the oracle's
ceiling rising to about +0.22% at lag 4 and four times the movement, and to +0.5% at lag 16; at
lag 4 a ridge model of the mispricing on public book and tape features (the `predictor` seat)
predicts it with held-out R² 0.28 and earns about half the oracle's ceiling. Files:
[results/panel_v5_20261206/](results/panel_v5_20261206/). The four edge regimes vary the rules
inside the dial market as version 4 did (batch clearing, a 10 bps taker fee, prices from 40);
the no-harm regimes are version 4's. The panel is calibrated on the dial-market predictor
([sanity_gate.md](sanity_gate.md)).

**A fresh test split with roles** (panel version 5). Version 4's test split was spent on A5
(2026-12-06). Version 5's has new regime names, so new cell seeds, and new opponents (new
parameter points of the same three rules). Its regimes now carry roles, by Huan's choice: a
test pass needs an edge on the **edge** cells (`dial_holdout` is the training market on the new
seeds, `dial_lag8_vol3` an untrained point of the dial, `dial_batch_rebate` an untrained fee
schedule) and no loss beyond `no_harm_margin` on the **no-harm** cells, which use pro-rata
matching, a rule no validation market uses. The record reports `edge_score` and `no_harm_score`
for the test split as it does for validation.

**Edge and no-harm regimes** (panel version 4, approved by Huan 2026-12-05). Each validation
regime has a `role`. The four **edge** regimes are exogenous markets (below): a hidden
fundamental, informed and noise traders, settlement at the fundamental, so a skilled seat can
earn there. They vary the rules inside that market: `exo_batch` clears in batches,
`exo_taker_10bps` charges takers 10 bps, `exo_high_price` starts prices between 40 and 100. The
four **no-harm** regimes carry no information anyone can use: the three closed markets have no
fundamental, and `exo_replay_btc` (60 steps, no informed traders) paid every seat about 0.
Passive is close to optimal there. The record carries each cell's `role`, the mean over each
role (`edge_score`, `no_harm_score`) and the protocol's `no_harm_margin` (0.0001, i.e. 0.01% of
the starting cash); `score` is still the mean over every cell. The sanity gate tests the edge
cells and only checks the no-harm cells ([sanity_gate.md](sanity_gate.md)). Test regimes had no
role until version 5.

Why: under version 3 the five regimes counted alike and even the oracle, which reads the
fundamental, could not pass the gate (p 0.077; re-drawn with 16 or 32 episodes a cell, median p
about 0.08). Its edge sat in 3 of the 20 cells, because 12 had no fundamental and the replay paid
nothing. On a prototype with information in every cell the panel's public market maker passed
(the review of 2026-12-05). `episodes_per_cell` went from 4 to 8 at the same time: at 4 each seat
plays once, and the market maker separated from passive at p 0.002; at 8 at p 1e-4 and below on
two seed sets.

**Exogenous regimes** (panel version 2). The `exo_` regimes turn on gym-CDA's exogenous market
(gym-CDA docs/31, [phase1.md](phase1.md)): a hidden fundamental, background noise and informed
traders and a market maker, and `terminal_valuation: "settlement"`. In them the score values
the final position at the fundamental (`play.final_nav`), so `liquidation_haircut` does not
apply; elsewhere it is still the liquidation value.

| Regime | Market |
|---|---|
| `exo_settlement` | gym-CDA's `exogenous` defaults (mean-reverting fundamental with jumps, 2 noise, 1 informed, 1 maker), 512 steps |
| `exo_replay_btc` | Each step reposts a recorded Hyperliquid BTC book ([replay/](../cda_rsi/evaluator/replay/README.md), 64 five-minute rows) at 1/100 of its price on a 0.01 tick, with the noise traders; settles at the recorded mid. 60 steps, because the sample has 64 rows |
| `exo_jumpy_lagged` (test, versions 2 to 4) | Jumps three times as often and twice as large; informed traders see the fundamental 4 steps late |
| `dial_*` (version 5) | `exo_settlement` with `volatility_ticks` 2, `jump_ticks` 16 and informed traders 4 steps late; `dial_lag8_vol3` (test): 1.5, 12 and 8 steps |
| `dial_*_u` (version 6) | The same, with the informed trader's size drawn from 1 to 10 (`size_mode` `uniform`, `max_size` 10) |
| `noise_mm_*` (version 6) | gym-CDA's exogenous market with no informed trader: noise traders and one market maker whose touch is 1, 2 or 3 ticks from its centre; valued at the book |
| version 6 test edge | `dial_lag6_vol25` (2.5, 20, 6 steps), `dial_taker_15bps`, `dial_batch_v6`; informed and noise sizes 1 to 15, informed `uniform` |

The replay file is pinned by `replay_sha256` in the panel, and `panel.env_for` refuses a file
that differs. A longer recording (the full seven-day file, or your own from the recorder)
replaces it as an evaluator change: convert it, update the path and the pin, re-freeze.

The ledger check sums every account against its own starting cash, so the background traders,
who start with more than `init_cash`, are covered.

The scripted rules are in [opponents.py](../cda_rsi/evaluator/opponents.py). They read the
market from the env (they are evaluator code, not candidates); a trained module sees only its
observation. The protocol's env keys match the training run's observation-shaping keys
(initial cash, tick, history, grid mode, a fixed 512-step horizon), so a module sees the
observation it was trained on.

**Order sizes and the trade tape** (panel version 3, Approvals 2 and 3 of the 2026-12-04
priorities plan). Every seat plays at `mkt_max_size` 10 and `limit_size_multiple` 2, the L0
arms' training sizes: the size action is a fraction of `mkt_max_size`, so at gym-CDA's defaults
(100, 10) a policy trained small was scored sending orders up to ten times larger. The env shows
the newest 16 prints (`trade_history` 16, gym-CDA's recent-trade block: signed size, distance
from mid, age), a plain tape rather than hand-built order-flow features. A module trained with
fewer prints or none, every checkpoint before this one and the league snapshots among them,
is fed the observation it knows: the newest prints it read, or none
(`opponents.fit_observation`). Any other width is refused. Needs gym-CDA 2.6.

**Baseline seats** (Approval 1 of the 2026-12-04 priorities plan). `oracle`, `large_print` and
`predictor` are evaluator code, under the freeze, so their scores are official.
`opponents.scripted` builds them by `kind`; they are candidates only, not panel opponents.
`large_print` and `predictor` read only the book, the tape, the clock and their own account.
The oracle reads the hidden fundamental, so a record of it says `"reads_hidden_state": true`
and the sanity gate never passes it.

**Test split.** `--split test` needs `--unseal-test "<reason>"`, and each use is appended to
`~/.cda_rsi/test_access.jsonl` (override with `CDA_RSI_TEST_LOG`). A phase uses it once, at
its gate. The loop is never given the flag. Before it is used, `python -m cda_rsi.ledger ready
--arm <arm>` must say READY: a validation pass and a fresh-seed replication at the alpha set by
every arm tried on the panel ([seed_plan.md](seed_plan.md), "Across arms"). The evaluator does not
check this itself; enforcing it inside `score` would be a re-freeze.

**League snapshots.** `python -m cda_rsi.evaluator snapshot --checkpoint C --module policy_0
--name league_g0` prints a panel entry with the module's SHA-256. Adding it to `snapshots` is
an evaluator change (below). A snapshot whose files no longer match its hash is refused.

## The freeze

[FROZEN.sha256](../cda_rsi/evaluator/FROZEN.sha256) holds the SHA-256 of every `.py` and
`.json` file in the evaluator. `score` and `crossplay` call `freeze.verify()` first and refuse
to run if anything differs, naming the files. `tests/test_evaluator.py` checks the same, so a
commit that edits the evaluator without re-freezing fails the suite.

To change the evaluator: make the change, review it, run
`python -m cda_rsi.evaluator.freeze --approve`, and commit the new `FROZEN.sha256` with the
change. Scores carry the evaluator's digest and the gym-CDA version and commit they were made
under, so scores from two digests are never compared. Formatting counts: `ruff format`
over the evaluator changes its hashes too.

### Freeze history

Each re-freeze was a reviewed change, merged with its new `FROZEN.sha256`. The digest is
`freeze.digest` over the hashes (the first 8 hex digits are what reports cite).

| Date | Digest | Panel version | Change | PR |
|---|---|---|---|---|
| 2026-11-30 | `d1557ae7` | 1 | First freeze: panel, invariants, liquidation-value score, cross-play | #4 |
| 2026-11-30 | `7cda33b8` | 1 | The taker fee charged on a short's close-out | #5 |
| 2026-11-30 | `4b7f2bf4` | 2 | The exogenous market: `exo_settlement`, `exo_replay_btc` (validation), `exo_jumpy_lagged` (test), settlement at the fundamental | #7 |
| 2026-12-01 | `7aae8b36` | 2 | The Phase 5c overlay seat, its file pinned by hash (approved by Huan) | #21 |
| 2026-12-03 | `88bf31f6` | 2 | The `Module` seat carries an lstm module's recurrent state (gym-CDA #401); stateless modules play exactly as before | #41 |
| 2026-12-04 | `eb53188c` | 3 | Every seat at the training order sizes (`mkt_max_size` 10, `limit_size_multiple` 2) and a 16-print trade tape in the observation, older modules fed the width they know (gym-CDA 2.6; approved by Huan) | #44 |
| 2026-12-04 | `4b997b77` | 3 | The baseline seats (`oracle`, `large_print`, `predictor`) moved into the evaluator, `score --baseline`, `reads_hidden_state` in the record (Approval 1, given by Huan). Panel and episodes unchanged: existing candidates score the same, but records cite the new digest | #45 |
| 2026-12-05 | `c5caa23d` | 4 | Edge and no-harm regimes: four exogenous edge markets (`exo_settlement`, `exo_batch`, `exo_taker_10bps`, `exo_high_price`), the three closed markets and `exo_replay_btc` as no-harm; `role`, `edge_score`, `no_harm_score` and `no_harm_margin` (0.01%) in the record; 8 episodes a cell (approved by Huan). Scores are not comparable with version 3 | #48 |
| 2026-12-05 | `91dbb076` | 4 | Seats on one side share the final book pro rata, matching gym-CDA 2.8's `liquidation_sharing` (gym-CDA #394, approved by Huan). Panel and episodes unchanged; only seats that end on the same side as another seat, in cells valued at liquidation, score differently. Re-calibrated ([sanity_gate.md](sanity_gate.md)) | #54 |
| 2026-12-06 | `25f2d3f7` | 5 | The dial markets as edge regimes; a fresh test split (new regimes, new opponents) whose regimes carry roles: edge on held-out dial markets, do-no-harm on pro-rata markets (approved by Huan). Calibrated on the dial-market predictor. Scores are not comparable with version 4 | #57 |
| 2026-12-11 | `e3236fbf` | 5 | The `gated_predictor` seat (the predictor behind a public sit-out gate, [gate_search.md](gate_search.md)); the tape also counts other traders' aggressing orders per step. Panel and episodes unchanged, existing seats play exactly as before (the 2026-12-10 predictor score is reproduced to the digit), but records cite the new digest (approved by Huan by merging) | #94 |
| 2026-12-12 | `57a4355c` | 6 | Panel version 6: each dial market also with equal-size informed orders, two noise markets as no-harm, a fresh sealed test (sizes 1 to 15, new opponents); `PublicView` adds signed counts and volume-normalised flow, and a predictor reads its model's features by name. Needs gym-CDA with `informed_traders.size_mode` (PR 417). On version 5's panel the hand gate re-scores identically to the digit (approved by Huan by merging) | #102 |
| 2026-12-12 | `a3113ee5` | 6 | `gated_predictor` takes `hold_ticks`: a signal-aware end-of-episode unwind (keep the position while the predictor still backs it by that many ticks). Off by default, so every existing seat plays exactly as before (a test checks it); records cite the new digest (approved by Huan by merging) | #110 |

Scores made under one digest are not compared with scores made under another; after a re-freeze,
earlier candidates are rescored (`phase5b rescore` for the Phase 4 archive).

### The overlay seat (Phase 5c)

A candidate spec may carry `overlay`, a risk and execution φ ([phase5c.md](phase5c.md)); the
seat is then wrapped in `cda_rsi.execution.overlay.Overlaid`. That file lives outside this
directory, so `panel.py` pins it by its SHA-256 (`OVERLAY_SHA256`) and refuses one that differs.
A change to the overlay's code is re-pinned (`python -m cda_rsi.phase5c evaluator-patch`) and
re-frozen like any evaluator change. Applied 2026-12-01.

## Cross-play and ratings

`python -m cda_rsi.evaluator crossplay` plays every pair of policies in markets where half
the scored seats are each (seats alternate, and swap on odd episodes), over the validation
regimes. `M[i][j]` is i's mean NAV return (liquidation value) against j. Two ratings:

- **mean**: the row mean, the score against a uniform field;
- **Nash**: Nash averaging (Balduzzi et al. 2018) on `A = (M - M^T)/2`: the payoff of each
  policy against the maximum-entropy Nash mix. Copies of a weak policy do not move it, and a
  cycle shows as several policies in the mix with rating 0, not as a false order.

Non-transitive triangles are listed beside the ratings. α-rank is not implemented yet.

## Acceptance statistics

[stats.py](../cda_rsi/evaluator/stats.py): `accept(child, parent, candidates_tried)` accepts
a child only if it is better and Welch's t-test separates it at `alpha / candidates_tried`;
`holm` for a family of comparisons; `seeds_needed` and `min_detectable` for power. The noise
floor ([phase0.md](phase0.md)) says how many seeds per arm that takes.

## Commands

```bash
python -m cda_rsi.evaluator score --checkpoint RUN/chkpt/iter_00030 --module policy_0 --workers 4 --out s.json
python -m cda_rsi.evaluator score --scripted mm_tight
python -m cda_rsi.evaluator score --baseline large_print --params '{"window": 4}' --workers 4
python -m cda_rsi.evaluator crossplay --checkpoint A --checkpoint B --scripted idle --with-panel --workers 4
python -m cda_rsi.evaluator.freeze            # unchanged, or what changed
```

Cost on one CPU core: about 30 s per scripted candidate and 80 s per trained module for the
validation split (48 episodes of 512 steps); `--workers` splits episodes across processes
with identical results.
