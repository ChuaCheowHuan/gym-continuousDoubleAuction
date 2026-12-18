---
name: "rsi-new-experiment"
description: "Use when designing and building a new RSI arm, search or gate experiment in cda_rsi before it runs, so it is pre-registered, smoke-tested and comparable."
---

# Design and build a new RSI experiment

## Design
1. State the hypothesis and the one change from the closest earlier arm (the control). Name the control and the reference lines (D5, predictor, oracle).
2. Respect Huan's choices: RL-only lines stay RL-only unless Huan agrees otherwise; L3/LLM level is locked; levels need not run in order.
3. Pre-register in cda_rsi under `packages/cda_rsi/docs/results/<run>/` (gym-CDA repository): plan.json with fitness, menu or search space, budget, seeds, stop rule and pass bar (sha recorded), plus queue.json for the runner.
4. If the evaluator changes, that is a re-freeze: show that old scores re-score identically, and treat the merge as Huan's approval.
5. Estimate cost in PC hours (measure seconds per score) and check it against the remaining budget.
6. For a big design, write a short design doc and post a decision card: build as designed (recommended) / change / skip.

## Build
- One PR per experiment in gym-CDA, with tests; run cda_rsi's suite and lint (CLAUDE.md rule 4) and follow the root skill `cda-branch-and-pr`.
- Cloud smoke run end to end (a few iterations or evals) to prove it starts, resumes after a stop, and scores.
- Python scripts that call the evaluator need `if __name__ == "__main__"` (the spawn pool re-imports main).
- Write a PC runbook in docs (pull, install, run, report, ledger add); docs/gate_search.md and docs/l2_search.md are the models, docs/runner.md describes queue.json.

## Hand-off
Tell Huan the PR, the cost, any open question (as a card), and the exact phrase to type to start it on the PC. Then follow rsi-pc-run.
