---
name: "rsi-judge-and-record"
description: "Use when an L0 arm or L2/gate search finishes and its result must be judged against the current panel's gate (v6) and recorded in cda_rsi (report, ledger, docs PR, memory)."
---

# Judge and record an RSI result

## The judge (do not change without Huan)
- Panel v6 (v5 before 2026-12-12): edge in dial markets, with and without the size tell (`_u` cells), AND no-harm (no worse than -0.01%, the panel's `no_harm_margin` 0.0001) in the no-information and noise markets, scored at the position cap in the plan.
- Evaluator digest: check it with `python -m cda_rsi.evaluator.freeze` (prints `unchanged: <digest>`). Current: `a3113ee5` (since cda_rsi PR 110, before the package moved into gym-CDA). The ledger's v5 arms were judged under `25f2d3f7` and `e3236fbf`, its v6 arms under `57a4355c` and `a3113ee5`.
- Seed plan (docs/seed_plan.md): look 1 with 3 seeds can only continue or fail; looks 2 (5 seeds) and 3 (8 seeds) can pass. Replicate a pass on fresh seed sets with `python -m cda_rsi.ledger replicate --arm <X> --salt <N>` (`stats.accept`, at the ledger's alpha).
- Baselines: passive 0%, random; compare with the named control arm and reference lines (predictor clone, oracle).
- The sealed test split is opened at most once per panel version (v5's is spent; v6's is unopened), only with Huan's typed OK, and only after `python -m cda_rsi.ledger ready --arm <X>` passes.

## Steps
1. Run the report on the PC output: for L0 arms `python -m cda_rsi.l0 report --arm NAME=CURVE_DIR [--arm ...] --out <dir> --control <control>` (add `--predictor`/`--oracle` for the reference lines); for an L2 search `python -m cda_rsi.l0.search report --out <dir>`; for a gate search `python -m cda_rsi.gate_search report --out <dir>`.
2. Read: edge (mean, p), no-harm per seed, seeds passing, trades and lots per episode in each market type, and the best checkpoint.
3. Look for known failure modes: over-trading in quiet markets, inventory liquidated at episode end, collapse to idle, edge that comes only from size (check at the cap and in the `_u` cells), edge lost once an anchor is removed.
4. Add to the ledger: `python -m cda_rsi.ledger add --arm <X> --from-report <report.json>`. `--from-report` refuses a digest that none of the panel version's arms were judged under (the first result after a re-freeze): add that one by hand (`--decision ... --edge ... --seeds ... --digest <digest> --source ...`) and update the shipped-history digest set in `tests/test_ledger.py`.
5. Open a docs PR in gym-CDA (cda_rsi is `packages/cda_rsi`) with the report, curve and cells under `packages/cda_rsi/docs/results/<run>/`, following skill `cda-branch-and-pr` at the repository root; follow the project's PR attribution lines; assign and request review from ChuaCheowHuan.
6. Update the project guide and project memory: a one-line result and the next-step options.
7. Bring Huan the outcome in plain words, plus a decision card with the next-step options and a recommendation.
