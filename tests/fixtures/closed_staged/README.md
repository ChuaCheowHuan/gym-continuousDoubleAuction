# Closed-staged baseline fixtures (#620)

All records in [cases.json](cases.json) are synthetic. The historical experiment is pinned to
`c1f3899bc328d97ad30f124e376e75b0f43150a4` (c1f3899).

## Reproduction contract

At that commit, the [plan](../../../experiments/20261231-closed-staged/plan.md),
[config.json](../../../experiments/20261231-closed-staged/config.json) and
[run.py](../../../experiments/20261231-closed-staged/run.py) define the control. They are unchanged.
The learner starts with one random opponent in a closed, two-seat market. Seeds 0, 1, 2 and 3 each
target 256 iterations of 4,096 parallel markets × 64 steps (262,144 market steps per iteration).
Episodes last 4,096 steps. The first possible champion is at iteration 65 because only whole
episodes count. Once crowned it is drawn half the time, at episode boundaries; replacement uses
a 128-episode gate and a 64-iteration minimum interval.

Historical entry points, for reference only:

```text
python experiments/20261231-closed-staged/run.py train
python experiments/20261231-closed-staged/run.py train --seed 0
python experiments/20261231-closed-staged/run.py score
```

The runner accepts `--config` (default sibling config.json), `--out` (default runs/<id>),
`--commit` (manifest provenance, defaults to Git HEAD plus dirty flag), and `--seed`
(training one planned seed; score always considers all configured seeds). The internal `one`
subcommand runs a single subprocess. `--config smoke.json` selects a different, 12-iteration,
one-seed configuration and is ineligible as experiment evidence. Config overrides include
environment, PPO, league and league constants; the entropy schedule is converted from iterations
to learner steps. Restart uses the most recent save, with an absolute 256-iteration target.

## Hook dependencies and artefacts

The [train loop](../../../gym_continuousDoubleAuction_jax/train/train.py) rolls out and learns,
assesses the league, inserts the champion via ChampionStore.add and refreshes frozen weights,
logs and appends progress, checks NAV and capacity, then writes its periodic or final checkpoint.
The runner wraps three calls in this order of execution:

1. ChampionStore.add inserts the champion before writing its parameters under
   sN/champions/<id>/ (state.json and state.npz). History can reference champions no longer
   held in the final store.
2. append_progress writes progress.jsonl before appending [iteration, wall time, attempt
   start] to times.jsonl and checking projected runtime. It may stop before the next save.
3. save_checkpoint writes the checkpoint before the iteration-25 activity check; the check
   plays 32 episodes and writes early_check.json before raising Stop. Restoring a save at or
   beyond 25 with the check missing reruns it from save 25. The hooks are restored in finally.

The [checkpoint implementation](../../../gym_continuousDoubleAuction_jax/train/checkpoint.py)
writes checkpoints/iter_00025, etc. in staging directories suffixed .tmp, then renames them.
The marker jax_checkpoint.json contains format_version 1 and iteration; state.npz stores arrays,
state.json their leaf paths, shapes and dtypes, and league_state.json the league, champion slots,
structural config and layout stamp. Training saves modules (including optimizer state), champions,
env_steps and the PRNG key. Environment state is absent: a restart starts fresh markets.
Checkpoint retention is unlimited (chkpt_keep 0); the scorer needs the intermediate saves at
50, 100, 150 and 200 as well as the final save.

The training manifest contains starts (commit, command, device, start, seeds), config and
runs/sN/attempts (start, commit, optional end and exit). Exit 0 marks completion, 3 an intentional
stop (stop.json gives reason and time); other exits permit one retry. An attempt with no exit
is interrupted. A second crash aborts the outer training command. A recorded progress row alone
does not establish a saved or valid iteration.

## Original scoring and activity rule

At iteration 25 the historical stop is triggered by sales outside 20–80% of new orders
(inclusive boundaries) or trades below 0.05 per step. Zero orders give a historical sell share
of zero. The paired activity fixture demonstrates the #653 general-study rule on identical
counts: missing sell share, warning, no activity-driven stop. NAV and capacity audits are
independent of that warning.

The score entry point plays 256 full episodes per final match with alternating seats, comparing
the learner at the last save against random and its initial network rebuilt from the seed.
The difference in terminal NAV changes (relative to starting NAV) at the midpoint must have
a strictly positive lower 95% interval bound in both checks (t multiplier 1.9693).
If either book side is empty, midpoint valuation uses the last trade. The score also records
book liquidation results, prices, positions, activity and champion matches. Price pushing
is flagged when more than 25% of the first two matches' episodes close outside 0.9–1.1 times
opening price. These diagnostics do not alter the historical good flag.

score.json contains the historical verdict and per-seed records. score_episodes.npz holds
per-seat midpoint and book returns, counts, positions, price ratios and seat rows for each
match/save. An early stop is a historical non-good seed. A missing final checkpoint without
a stop aborts scoring. Missing champion weights abort scoring too. Such evidence gaps remain
unknown, distinct from a completed score with good=false.

Four good seeds yield PASS; exactly three yield INCONCLUSIVE; zero, one or two yield FAIL.
The synthetic price collapse case deliberately has historical good=true despite a book failure.
No fixture determines candidate qualification.

## Fixture layout and handoff to #621

The bundle uses case names and original relative artefact paths as keys. JSONL files are
represented as arrays of parsed rows and NPZ files as maps of array names to small JSON lists.
All are projections for parser tests, not executable checkpoints; omitted fields and weights
are unavailable. The synthetic marker on each case applies to every nested record. The bundle
is shared input for the phase 1 import contract; no registry or new scoring policy is introduced.

The first promotion records integer count 1 and champion_1. Both champion cases retain that
ID in the progress row and checkpoint slot; only the complete case has its archive projection.
The complete manifest identifies the regular experiment, and the smoke manifest identifies
the smoke configuration. The checks require synthetic provenance as an exclusion reason for
every case and the smoke ID as a second, independent exclusion reason for the smoke case.

| Case | Expected outcome |
| --- | --- |
| complete | Successful scored seed; historical good |
| stopped | Activity stop at iteration 25; historical non-good |
| twice_failed | Retry exhausted; unknown historical good |
| interrupted | Open attempt; ignore the staging checkpoint; unknown historical good |
| missing_champion | Final marker present but archived champion absent; unknown historical good |
| smoke | Synthetic smoke score retained; excluded from promotion |
| invalid_nav | Failed NAV audit, stop; historical non-good |
| price_collapse | Midpoint good, book failure, price-pushing flag |
| scored_loss | Completed scored loss (good=false) |

Run the fixture-only checks with:

```text
python -m pytest tests/test_closed_staged_fixtures.py -q
```

The checks forbid training imports, subprocesses and network connections. They use the historical
runner's pure verdict function and inspect projection records without invoking train or score.
No fixture is eligible for promotion, regardless of its historical verdict. The historical
experiment, original outputs and training code are outside this change.
