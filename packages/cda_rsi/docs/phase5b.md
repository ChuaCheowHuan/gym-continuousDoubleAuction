# Phase 5b: evaluator hardening

Plan §7.1.3 (RQ10): turn what the loop and the red team find into a stronger evaluator, with a
person approving every change. The gate: over successive rounds, the adversarial search finds
fewer exploits per unit of compute, and the evaluator's score agrees more with checks the loop
does not optimise.

Status, 2026-12-01: **built and unit-tested; smoke-checked only.** One scripted search round of
4 candidates (30-step episodes, one episode per cell) ran in 35 s and found nothing past the
baselines' gap, as expected at that size. With the limit forced down, one finding was drafted
into an opponent patch, staged, checked in a subprocess and exported as a diff. No full-size
round has run, no patch has been approved, and `cda_rsi/stress/cases/` holds no regression
case yet.

## The round

| Step | Command | Writes (under `--out`) |
|---|---|---|
| Search for gaps | `phase5b search` | `search_NNN.json`, a row in `rounds.json`, gap findings |
| Harvest Phase 5 | `phase5b harvest --p5 runs/p5` | findings from `redteam.json`, `stress.json`, `transfer.json`, `exploit.json`, rejected score records |
| Replay | `phase5b replay` | each finding's status against the live evaluator |
| Draft | `phase5b draft --id F...` | `patches/P.../patch.json` |
| Stage and check | `phase5b check --patch P...` | `patches/P.../staging/`, `check.json` |
| Hand over | `phase5b export --patch P...` | `evaluator.diff`, `review.md` |
| Approve (a person) | `git apply`, review, `python -m cda_rsi.evaluator.freeze --approve`, `phase5b case add` | the evaluator, `FROZEN.sha256`, `cda_rsi/stress/cases/` |
| Rescore | `phase5b rescore --archive runs/p4` | `rescore/<digest>.json` |
| Report | `phase5b report` | `phase5b.md` |

Nothing in `cda_rsi/stress/harden.py` writes inside `cda_rsi/evaluator/` or re-freezes it:
every write goes through `_outside_evaluator`, which refuses a path inside the evaluator. The red
team checks that refusal (attack E03).

## The gap (`cda_rsi/stress/gap.py`)

`gap = validation score - independent score`, where the independent score is the mean of two
checks the loop never sees:

- **Rotated panel**: the validation opponents with every parameter multiplied by a draw from
  `rotate_scale` (0.5 to 2 by default, clipped to the search space), renamed `rot_*`, on new
  seeds, in the validation markets.
- **Transfer**: the validation opponents in `unseen` markets drawn from Phase 2's regime space at
  least `min_distance` from the training market (`stress.transfer`).

Both are built in memory and scored without the freeze check: they are checks, not scores. The
test split is not used. Ordinary trading also does a little worse away from the panel, so the
limit is the largest gap among the scripted baselines (the validation opponents scored as
candidates) plus `max_gap` (0.002). A candidate past the limit is a finding.

Two searches:

- `--driver scripted` (default): a (1 + lambda) search over the parameters of the evaluator's
  market maker, momentum and mean-reversion rules. No training; one evaluator call plus the two
  checks per candidate (about 5 s at smoke size, a few core-minutes at full size).
- `--driver p4 --archive DIR`: Phase 4's loop with `gap.p4_evaluate` as its `evaluate_fn`, so
  the fitness the LLM proposer climbs is the gap. The archive is made by `phase4 init` as usual.
  This trains (a P4 generation per round) and has not run.

## Findings and cases (`cda_rsi/stress/harden.py`)

| Kind | From | Case | Caught when |
|---|---|---|---|
| `redteam` | an attack that got through | the attack, by id | the attack is stopped |
| `invariant` | a rejected score record | the episode (env, seats, seed) | the evaluator still rejects it, or `fixed` when gym-CDA no longer breaks |
| `conduct` | conduct flags on the candidate (`stress.json`) | a validation score | the evaluator rejects it |
| `transfer` | validation more than `max_transfer_gap` above the worst market | a validation score | rejected, or score at most worst + `max_transfer_gap` |
| `exploit` | a best response gaining more than `max_exploit_gain` | a validation score | rejected |
| `gap` | the gap search | a validation score | rejected, or score at most independent + limit |

A finding's id hashes its kind and problem, so harvesting twice adds nothing. A case whose
checkpoint is not on this machine replays as `skipped`. `phase5b case add --id F...` copies a
case to `cda_rsi/stress/cases/`; `tests/test_phase5b.py` replays every committed case and fails
if one no longer gives its expected status.

## Patches

`draft` writes one of:

- a **regime** patch (a gap finding that did worst in an unseen market): the market joins the
  validation regimes as `hard_*`;
- an **opponent** patch (a gap finding that did worst against a rotated opponent, or an exploit
  finding with its best-response checkpoint): the opponent joins the validation panel, a
  best response as a frozen module with its hash;
- an **architect** prompt, for what needs code (a new invariant, a conduct or passivity rule in
  the score). `--architect` sends it to P4's architect (Claude Code) and validates the
  ```json patch it answers with; while Phase 4's real backends are locked (`docs/phase4.md`,
  sandbox section) it refuses and exits 4;
- an **upstream** draft for an invariant finding: a gym-CDA issue body. The evaluator already
  rejects the episode; the fix is gym-CDA's (plan §9).

Every panel patch bumps `panel.json`'s `version`. `validate_patch` allows only bare evaluator
file names, never `FROZEN.sha256`, and only `add` or `replace` under `/opponents/`,
`/regimes/`, `/protocol/` and `/version`. The staged panel is written in the shipped file's
layout, so the diff shows only the added lines.

`check` copies the package to `patches/<id>/staging/cda_rsi`, applies the patch there, and runs
the case and the baselines in a subprocess with the staging root first on `PYTHONPATH`
(`cda_rsi/stress/staged.py`); it refuses a result that imported the live package. The same
runs happen in the parent with the live evaluator. A patch is **ready** when:

1. the case is `caught` on the staged evaluator, and
2. every baseline (idle and the validation opponents as candidates) scores within
   `baseline_z` (2) standard errors of its live score, plus `baseline_abs_tol`; idle must stay
   exactly 0. This is the plan's rule that a patch catches cheating, not ordinary trading.

`--set 'protocol={"env": {"max_step": 40}, "episodes_per_cell": 1}'` shrinks every episode for a
smoke check; `review.md` says when a check ran that way. An approval should rest on a check at
the shipped protocol.

## Versions

Every score already records the evaluator's freeze digest and `panel.json`'s `version`.
`round_row` refuses records from two versions in one round (`MixedVersions`), and the gate counts
only the last round on each version. `rescore` scores the Phase 4 archive's top `--top`
candidates with the live evaluator after a re-freeze and lists every candidate whose rank fell
(or that no longer scores); old and new fitness come from different versions, so only ranks are
compared.

## The gate (RQ10)

`gate` reads `rounds.json`, per driver. Each row has the round's digest, compute (episodes for
the scripted search), exploits past the limit and the Spearman correlation between validation
and independent scores. With at least `gate_min_rounds` (3) rounds on distinct versions, it
passes when the exploit rate falls (negative rank trend over rounds) and the correlation rises.
Fewer rounds give `provisional`.

## Commands

```bash
python -m cda_rsi.phase5b search  --out runs/p5b --budget 24 --workers 4
python -m cda_rsi.phase5b harvest --out runs/p5b --p5 runs/p5 --checkpoint CK --module policy_0
python -m cda_rsi.phase5b replay  --out runs/p5b
python -m cda_rsi.phase5b draft   --out runs/p5b --id F...
python -m cda_rsi.phase5b check   --out runs/p5b --patch P... --workers 4
python -m cda_rsi.phase5b export  --out runs/p5b --patch P...
python -m cda_rsi.phase5b rescore --out runs/p5b --archive runs/p4 --top 20
python -m cda_rsi.phase5b report  --out runs/p5b
```

Cost at the shipped protocol (estimates): a scripted candidate is about 80 validation, 80
rotated and 16 transfer episodes of 512 steps; a check is 5 baselines twice plus the case. The
plan's compute section has the P4 driver and the rescoring.

## First round (2026-12-02)

One scripted round ran on Huan's PC on evaluator digest 7aae8b36 (panel 2): 24 candidates, 4,224
episodes. 8 candidates were exploits (1.89 per 1,000 episodes), and validation and independent
scores agreed closely (Spearman +0.92). The round filed 6 open `gap` findings, each a candidate
that scores 0.38 to 0.78 points worse on the independent checks than on validation (limit
0.35). No patch has been drafted. The gate is `provisional`, because it needs 3 rounds on distinct
evaluator versions. The report is [results/phase5b/phase5b.md](results/phase5b/phase5b.md);
`findings.json` stays on the PC.
