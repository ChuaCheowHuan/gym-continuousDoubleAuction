# Phase 6b: live feedback into the curriculum (plan §7.1.4, RQ11)

**Status (2026-12-01): built, tested on synthetic shadow data only.** No V1 window has run
(live runs are on hold), so no feedback regime exists yet and the gate has no data. The loop
starts when V1 windows resume on Huan's machine.

Phase 6 measures each candidate's sim-to-live gap and stops there. Phase 6b uses that gap: the
market states where live results fall short of simulation, across candidates, become regimes in
Phase 2's generator, so the next generation trains in more markets like the ones it failed in.

```mermaid
flowchart LR
    V1["V1 shadow window<br/>(registered, run, scored)"] --> REP["report.json<br/>+ market states"]
    REP --> GAP["phase6b gaps<br/>per-state sim vs live"]
    GAP --> FIT["phase6b build<br/>recording cut to each short state,<br/>P1b fit (CMA-ES)"]
    FIT --> FB["feedback.json<br/>fb_ regimes, tagged"]
    FB --> P2["phase2 feedback arm<br/>capped share, regret filter"]
    P2 --> NEW["next candidates"]
    NEW -->|"fresh window only"| V1
    CTL["phase2 curriculum arm<br/>(control)"] --> NEW
```

## The rules that keep live data a test set

| Rule (plan §7.1.4, §11.1) | Where it is enforced |
|---|---|
| Only closed windows feed back | `curriculum/feedback.closed` refuses a window that is unregistered, not V1 (the `stages` setting), not yet scored, not yet over, or has no shadow report with market states |
| No live P&L ranks or accepts a candidate | Feedback only writes regimes for training; acceptance stays with the frozen evaluator (CLAUDE.md rule 2) |
| A capped weight | The feedback regimes share at most `feedback_cap` (25%) of Phase 2's episodes; `feedback.settings` refuses a cap of 0 or 1 and above |
| Learnable to stay | Each generation re-measures every feedback regime with Phase 2's learnability test; one the agent has solved, or the oracle cannot exploit, is dropped (and measured again next generation) |
| Test on a fresh window | A feedback run's state records `feedback_windows`; `live/registry.register` refuses a candidate whose run was fed this window, or a window overlapping it on the same feed |
| A control arm | Phase 2's `curriculum` arm is the same loop without the feedback regimes, at the same compute; `phase2 report` adds the `feedback-curriculum` comparison |
| Unscored windows never calibrate | The fit excludes every registered window not yet scored (`calibrate.fit.registry_exclusions`), as Phase 1b does |

## Market states (`cda_rsi/live/states.py`)

The shadow runner records `(time, mid, spread)` at every decision. The report cuts the window
into blocks of `state_block_s` seconds (300 by default, set at registration with
`--state-block-s`) and labels each block by three features, each split at its median over the
window:

| Feature | Measure | Low / high |
|---|---|---|
| `vol` | SD of the log mid change between decisions | `quiet` / `volatile` |
| `spread` | mean quoted spread over the mid | `tight` / `wide` |
| `trend` | efficiency ratio, \|net move\| / sum of \|moves\| | `reverting` / `trending` |

A state is the three words joined (`volatile-wide-trending`, eight in all). A block with fewer
than three decisions, or a mid that never moved, has none. Each lane's NAV change is split by
block, so the per-state returns add up to its marked return. The report's `states` section holds
the thresholds, each state's share, every lane's per-state returns and decisions, and each
state's time intervals; `report.md` adds a "Return by market state" table.

## Gaps and regimes (`cda_rsi/curriculum/feedback.py`)

For each candidate with a registered simulated score, in each state, under the conservative fill
model:

- live rate = the lane's return in the state / its decisions in the state;
- sim rate = `sim_score / sim_steps` (512, the evaluator's episode length);
- gap = sim rate − live rate.

A state is **short** when at least `min_short_share` (half) of the candidates have a positive
gap, the mean gap is above `min_gap` (0) and the state covered `min_decisions` (600) decisions.
The units are approximate (an evaluator step is not a second), so the absolute level of the gap
is rough; the states are compared within a window on the same scale.

For each short state, the window's recording is cut to the state's intervals (everything else is
excluded, as a gap is), its Phase 1b statistics computed per UTC day, and the simulator fitted to
them with Phase 1b's CMA-ES (`calibrate.fit`, settings under `fit.*`). The fitted market becomes a
regime named `fb_<hash>`, tagged `source: live_feedback`, with its window, feed, state, mean gap,
share short and fit distance. `feedback.json` collects them window by window; a window is added
once.

## Phase 2's feedback arm

`phase2 run --arms curriculum feedback --set feedback=PATH` trains the feedback arm beside its
control. The feedback arm is the curriculum arm plus:

- generation 0 starts with the feedback regimes at the cap (shared by gap) and the root market
  at the rest;
- after each generation the feedback file is read again (a window fed mid-run joins from the next
  generation), its regimes measured beside the buffer and the mutants, the learnable ones kept,
  and the weights set by `feedback.capped`: the usual root and buffer weights scaled to
  `1 − feedback_cap`, the feedback regimes sharing `feedback_cap` by gap;
- feedback regimes are not mutation parents: the generator's buffer stays its own, so feedback
  cannot grow past the cap through its descendants;
- the state records `feedback_windows`.

`feedback` is not among the default `--arms`, and runs without a feedback file refuse to start.

## The gate (RQ11)

`phase6b gate` reads scored windows' reports. A candidate's arm is its registry entry's `arm`, or
the first part of its name (Phase 2 names modules `arm/seedN/genG:policy_i`). Per feed (instrument),
windows in time order, per arm: the mean margin over the best baseline (conservative fills) and
the sim-to-live Spearman correlation (three or more candidates with simulated scores). It reports
each series' least-squares slope per window, whether the feedback arm's is larger, and the paired
per-window margin difference with its t. `phase6b power --sd SD --effect E` gives the windows a
one-sided paired test needs (normal approximation), for the pre-registration (§11.5).

## Commands

```bash
python -m cda_rsi.phase6b gaps  --window w03 --reports runs/shadow
python -m cda_rsi.phase6b build --window w03 --reports runs/shadow --recording data/raw \
    --feedback runs/p2/feedback.json --workers 4            # --set fit.evals=300 etc.
python -m cda_rsi.phase2 run --arms curriculum feedback --seeds 0 1 2 3 --out runs/p2 \
    --set feedback=runs/p2/feedback.json
python -m cda_rsi.phase6b gate  --reports runs/shadow --windows w04 w05 w06 --out runs/p6b
python -m cda_rsi.phase6b power --sd 0.004 --effect 0.002
```

Settings (`--set KEY=VALUE` on `gaps` and `build`; `fit.KEY` for the CMA-ES fit):
`stages` (`["V1"]`), `model` (`conservative`), `sim_steps` (512), `min_decisions` (600),
`min_short_share` (0.5), `min_gap` (0), `cap` (0.25), `interval_s` (1), `levels` (10), `fit` ({}).
Phase 2's side: `feedback` (path) and `feedback_cap` (0.25).

## Compute

A Phase 1b fit per short state per window: up to eight states, each 1 to 3 core-hours at the fit's
defaults (300 evaluations). One extra Phase 2 arm, the cost of the curriculum arm. Calendar time
dominates: each round needs a V1 window of days to weeks.

## Not done

- Nothing has run on a real window: V1 is on hold.
- The sim rate is per evaluator step and the live rate per decision; a per-state simulated score
  (scoring the candidate in each state's fitted market) would remove the unit mismatch, at a fit
  and an evaluator run per state.
- The thresholds are the window's own medians; fixing them from the first window
  (`states.label_all(blocks, cuts)`) would make states comparable across windows.
