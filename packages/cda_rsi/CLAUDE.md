# CLAUDE.md

cda_rsi: recursive self-improvement research for order-book trading agents on
gym-continuousDoubleAuction. The plan is `docs/RSI_RESEARCH_PLAN.md`, and its §7.3 says where the
work stands; layout and tests are in `docs/development.md`.

## Rules

1. **The evaluator is frozen.** `cda_rsi/evaluator/` is hashed in `FROZEN.sha256`; scoring
   refuses on any difference. A change to it is reviewed by a person, then re-frozen with
   `python -m cda_rsi.evaluator.freeze --approve` in the same commit. The improvement loop
   (proposers, candidates) never writes to it. `ruff format` changes hashes too.
2. **Never accept a change on training return or on the marked NAV.** Use the evaluator's
   `score` (liquidation value) and `stats.accept` with the seed count from the noise floor.
3. **The test split is sealed.** Use `--unseal-test` once per panel version, only after
   `python -m cda_rsi.ledger ready --arm X` holds and only on Huan's typed OK. Version 5's split
   was spent on the hand gate (2026-12-11); version 6's is unopened.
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

- Current panel: version 6, evaluator digest `a3113ee5` (history in `docs/evaluator.md`). Every
  judged arm goes in the ledger (`docs/results/arms_ledger.json`, `python -m cda_rsi.ledger add`);
  the fresh-seed replication alpha is 0.05 / k for the panel's arms (k 5 on version 6).
- A candidate passes on edge in the dial markets AND no-harm (no worse than -0.01%) in the
  no-information markets. The usual way to fail no-harm is inventory sold at the book at the
  episode's end; check trades and lots per market type, and check any edge with equal-size
  informed orders (the `_u` cells) and at a position cap, since the simulator had a size tell.
- Huan's standing rules: long runs go on his PC (Remote Control, started by a message he types,
  not a card) and must resume by themselves after any interruption (`docs/runner.md`); live runs
  are on hold; L3 / Phase 4 real LLMs stay locked until L0 to L2 are done and he approves, and
  then run through Claude Code threads, not API calls.

## Skills

Project skills are in `.claude/skills/`: `rsi-new-experiment` (design, pre-register and build an
arm or search), `rsi-pc-run` (run it on the PC with auto-resume) and `rsi-judge-and-record`
(judge it against the current panel's gate and record it). The copies here are the source of truth: change a
skill in this repository, then re-save it to the account if you use it there.
