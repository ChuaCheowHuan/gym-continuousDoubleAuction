# Phase 5c: risk and execution (plan §7.1.5, RQ12)

**Status (2026-12-01): built, smoke-tested only.** The evaluator change it needs is drafted
and staged, **not applied**: a person reviews it and re-freezes the evaluator (below). Until
then the loop can score only on the staged copy, and those scores are provisional.

The trained module (the *alpha*) decides what to trade. Phase 5c tunes how it is traded: a
parametric **overlay** between the alpha's action and the order, with one parameter set φ,
searched with the alpha frozen.

## The overlay (`cda_rsi/execution/overlay.py`)

The overlay rewrites gym-CDA's five-head action. It sees an `overlay.View` (its own position,
resting orders, NAV and capital, the reference price, the env's action scales), never other
traders, so the same code runs on the simulator and on a live book.

| key | range | default | what it does |
|---|---|---|---|
| `size_mult` | 0.05 to 1 | 1 | scales every order down |
| `vol_window` | 4 to 64 | 16 | steps in the volatility estimate (not searched by default) |
| `vol_budget` | 0 to 200 | 0 (off) | caps an order at `vol_budget / sigma` contracts, sigma the per-step price change in ticks |
| `inv_soft` | 0 to 2000 | 0 (off) | past this many contracts, adding orders shrink (to 0 at `max_position`, else as `inv_soft / abs(position)`) |
| `inv_skew` | 0 to 3 | 0 | ticks per `inv_soft` contracts held: adding orders more passive, reducing ones more aggressive |
| `passive_ticks` | 0 to 5 | 0 | moves every limit order back this many ticks |
| `offset_mode` | keep, passive, join, aggressive | keep | overrides the price-offset head |
| `market_to_limit` | false, true | false | a market order goes as a limit order one tick through the reference |
| `min_rest` | 0 to 20 | 0 | a cancel or modify waits until the side's last order rested this many steps |
| `requote_every` | 1 to 20 | 1 | at most one new limit order per side in this many steps |
| `slice_max` | 0 to 500 | 0 (off) | a larger order is cut; the rest goes a slice at a time on the alpha's next passes |
| `max_position` | 0 to 5000 | 0 (off) | contracts, counting resting orders on the adding side |
| `max_notional` | 0 to 10 | 0 (off) | position value, as a multiple of capital |
| `max_loss` | 0 to 0.2 | 0.02 | past this loss (fraction of capital) only reducing orders and cancels go through |
| `dd_start`, `dd_cut` | 0 to 0.1, 0 to 0.2 | 0, 0 (off) | adding orders shrink linearly from `dd_start` to `dd_start + dd_cut` below the peak NAV |

`overlay.DEFAULT` is Phase 6's hand-set limits (`live/risk.py`: a 2% loss stop, no position or
notional cap) with no sizing or placement change: the arm the gate compares against.
`overlay.NEUTRAL` (the default without the loss stop) changes no action at all
(`test_neutral_is_identity_in_an_episode`). The overlay never enlarges an order or flips its
side; it is more aggressive than the alpha only where φ says so (`offset_mode`,
`market_to_limit`, `inv_skew` on a reducing order).

One implementation, three places: the evaluator seat (`overlay.Overlaid`), the shadow runner
(`shadow_run register --overlay NAME=phi.json`) and the Phase 7 service (`phase7 promote
--overlay phi.json`; the service's risk manager then takes the tighter of its configured limits
and φ's, `overlay.risk_limits`). The promotion gate counts a window as evidence for an agent only
if the window ran it with the same φ.

## The evaluator change (needs a person)

The frozen evaluator cannot seat an overlay. `python -m cda_rsi.phase5c evaluator-patch --out
DIR` stages the change on a copy of the package and writes `evaluator.diff` and `review.md`. The
diff changes `evaluator/panel.py` `build_policy` only: a candidate spec may carry `overlay` (φ),
and the seat is then wrapped in `Overlaid`. A spec without it builds the policy it built before,
so no existing score moves. The diff pins `overlay.py` by its SHA-256 (`OVERLAY_SHA256`): the
evaluator refuses an overlay file that differs, so later edits to the overlay's code are
evaluator changes too (re-pin and re-freeze); φ is the candidate's data.

To apply, from the repository root:

```bash
python -m cda_rsi.phase5c evaluator-patch --out runs/p5c/evaluator-patch
git apply runs/p5c/evaluator-patch/evaluator.diff
python -m cda_rsi.evaluator.freeze --approve
python -m pytest -q
```

`test_live_evaluator_is_unpatched_and_live_scorer_refuses` fails once the patch is applied:
that test then changes to check the pin instead (`scoring.live_supports_overlay()`).

Two scorers: `--scorer live` (the frozen evaluator; refuses until the patch is applied) and
`--scorer staged` (a staged copy in a subprocess; every record is `provisional`, and the gate
fails provisional records unless `--allow-provisional`, which only a smoke run uses).

## The search (`objective.py`, `search.py`)

One evaluation is one evaluator call on the validation split plus a **risk pass**: the same tasks
(cells, seeds, seats) played by `stress.episode.play_logged`, which logs conduct events, the
marked NAV's drawdown and the largest position. Their mean returns must agree
(`risk_agrees_with_evaluator`).

    objective = score - 0.5 * max(0, CVaR_0.9(loss)) - 0.5 * mean max drawdown

A φ is infeasible (never selected) when the evaluator rejects the candidate, the risk pass breaks
an invariant, any candidate episode raises a conduct flag, or the position passed φ's
`max_position`. The search evaluates the bare alpha and the default φ first, then runs CMA-ES
over the unit cube from the default's point (`cma`, `pip install -e 'cda_rsi[calibrate]'`;
`--method random` needs nothing). Every evaluation is appended to `evals.jsonl`; a resumed run
replays it and evaluates only what is missing, and may raise `--budget`.

## V0 replay (`replay.py`)

`replay.run` plays a recording slice with the alpha under each named φ, beside Phase 6's
baselines, under both fill models, and returns each φ's margin over the best baseline. Plan
§11.1 holds: a slice that overlaps a registered (scoring) window of the same feed is refused.
`replay-tune` searches φ on such an unregistered slice, for the transfer check.

## The gate (`gate.py`, RQ12)

For a fixed alpha:

- **sim**: tuned φ vs default φ on `--replicates` fresh-seed copies of the validation panel
  (the protocol's `base_seed` changed), by `stats.accept` on the objective; the bare alpha's
  score is reported beside them;
- **v0**: the conservative-fill margin over baselines on held-out `--slice`s must beat the
  default's (by `stats.accept` with two or more slices), and not profit only under optimistic
  fills;
- **transfer** (with `--replay-tuned`): the sim-tuned φ's held-out margin must reach 0.8 x the
  replay-tuned φ's.

## Commands

```bash
python -m cda_rsi.phase5c space
python -m cda_rsi.phase5c evaluator-patch --out runs/p5c/evaluator-patch
python -m cda_rsi.phase5c tune --checkpoint CK --module policy_0 --scorer live \
    --budget 200 --popsize 10 --workers 8 --out runs/p5c/sim
python -m cda_rsi.phase5c replay-tune --checkpoint CK --module policy_0 --spec replay.json \
    --recording data/recordings --budget 60 --out runs/p5c/replay
python -m cda_rsi.phase5c gate --checkpoint CK --module policy_0 --scorer live \
    --tuned runs/p5c/sim --replay-tuned runs/p5c/replay --replicates 8 \
    --spec replay.json --recording data/recordings \
    --slice 2026-12-10T00:00:00Z:6 --slice 2026-12-11T00:00:00Z:6 --out runs/p5c/gate
python -m cda_rsi.phase5c export-phi --run runs/p5c/sim --out phi.json
```

A replay spec is the market part of a Phase 6 window: `feed`, `start_utc`, `hours`,
`instrument` (`map`, `baseline_qty`, `max_position`, optional `env`), `capital`, `decide_ms`,
`fill` and optional `risk`.

## Cost

The plan's estimate: about 200 evaluations per alpha at about 4 core-minutes each (one evaluator
call), about 13 core-hours. The risk pass doubles that unless `--risk-episodes` plays fewer
episodes per cell. A full tuning is a long run.

## What has run

Only smoke runs on 2026-12-01, with `momentum_fast` as the alpha (no checkpoint), the staged
scorer, one regime, two opponents, one 30-step episode per cell: `tune` with CMA-ES (4
evaluations, about 30 s) and `gate` with 2 replicates (about 30 s; not passed, as expected at
that size). No trained alpha has been tuned, no V0 slice replayed outside the tests, and the
evaluator patch is not applied.
