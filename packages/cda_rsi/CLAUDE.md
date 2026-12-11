# CLAUDE.md

cda_rsi: recursive self-improvement research for order-book trading agents on
gym-continuousDoubleAuction. The plan is `docs/RSI_RESEARCH_PLAN.md`; Phase 0's results are
`docs/phase0.md`; layout and tests are in `docs/development.md`.

## Rules

1. **The evaluator is frozen.** `cda_rsi/evaluator/` is hashed in `FROZEN.sha256`; scoring
   refuses on any difference. A change to it is reviewed by a person, then re-frozen with
   `python -m cda_rsi.evaluator.freeze --approve` in the same commit. The improvement loop
   (proposers, candidates) never writes to it. `ruff format` changes hashes too.
2. **Never accept a change on training return or on the marked NAV.** Use the evaluator's
   `score` (liquidation value) and `stats.accept` with the seed count from the noise floor.
3. **The test split is sealed.** Use `--unseal-test` once per phase, at its gate.
4. **Run `python -m pytest -q`**, then `ruff format --check .` and
   `python -m pyflakes cda_rsi tests`. Install: `docs/development.md`.
5. **No real-money trading**, and nothing in the loop places orders. The recorder only reads
   public feeds. Credentials live in the environment, never in the repository.
6. **Results are recorded, not rewritten.** `docs/phase0.md` and later phase reports keep what
   was measured; a new measurement is a new section.

## Facts worth not re-deriving

- A score's episodes: 4 scored seats (candidate rotates through them) plus 2 random noise
  seats, 512 steps, seeds from the cell's names, so candidates are paired.
- gym-CDA's PPO league at the standard tier ends episodes long thousands of contracts; at the
  mark it looks like +36%, at liquidation value it loses (`docs/phase0.md`).
- A single random trader cannot trade with itself (self-match prevention): one noise seat is
  not flow.
- This cloud environment cannot reach exchange APIs; the recorder runs on Huan's machine.
- Phase 1 needs gym-CDA with the `exogenous` key (gym-CDA PR #383). Under `terminal_valuation:
  "settlement"` positions are paid at the hidden fundamental. The panel's `exo_` regimes score in
  that market, at the fundamental. Train in it with `noise_floor train --set
  'exogenous={"enabled": true}' --set terminal_valuation=settlement` (gym-CDA's trainer itself
  takes a `--config` file, not `--set`).

## Skills

Project skills are in `.claude/skills/`: `rsi-new-experiment` (design, pre-register and build an
arm or search), `rsi-pc-run` (run it on the PC with auto-resume) and `rsi-judge-and-record`
(judge it against the v5 gate and record it). The copies here are the source of truth: change a
skill in this repository, then re-save it to the account if you use it there.
