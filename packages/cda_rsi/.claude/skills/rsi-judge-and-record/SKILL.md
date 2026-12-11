---
name: "rsi-judge-and-record"
description: "Use when an L0 arm or L2/gate search finishes and its result must be judged against the v5 gate and recorded in cda_rsi (report, ledger, docs PR, memory)."
---

# Judge and record an RSI result

## The judge (do not change without Huan)
- Panel v5: edge in dial markets AND no-harm (no worse than -0.01%, the panel's `no_harm_margin` 0.0001) in no-information/pro-rata markets, scored at the position cap in the plan.
- Evaluator digest: check it with `python -m cda_rsi.evaluator.freeze` (prints `unchanged: <digest>`). Current: `e3236fbf` (since PR 94); the panel v5 arms in the ledger were judged under `25f2d3f7`.
- Seed plan (docs/seed_plan.md): look 1 with 3 seeds can only continue or fail; looks 2 (5 seeds) and 3 (8 seeds) can pass. Replicate a pass on fresh seed sets with `python -m cda_rsi.ledger replicate --arm <X> --salt <N>` (`stats.accept`, at the ledger's alpha).
- Baselines: passive 0%, random; compare with the named control arm and reference lines (predictor clone, oracle).
- The sealed test split is opened at most once per phase, only with Huan's typed OK, and only after `python -m cda_rsi.ledger ready --arm <X>` passes.

## Steps
1. Run the report on the PC output: for L0 arms `python -m cda_rsi.l0 report --arm NAME=CURVE_DIR [--arm ...] --out <dir> --control <control>` (add `--predictor`/`--oracle` for the reference lines); for an L2 search `python -m cda_rsi.l0.search report --out <dir>`; for a gate search `python -m cda_rsi.gate_search report --out <dir>`.
2. Read: edge (mean, p), no-harm per seed, seeds passing, trades and lots per episode in each market type, and the best checkpoint.
3. Look for known failure modes: over-trading in quiet markets, inventory liquidated at episode end, collapse to idle, edge that comes only from size (check at the cap), edge lost once an anchor is removed.
4. Add to the ledger: `python -m cda_rsi.ledger add --arm <X> --from-report <report.json>`. `--from-report` refuses a digest other than the one the panel's arms were judged under (so a result under `e3236fbf` is refused today): add it by hand (`--decision ... --edge ... --seeds ... --digest e3236fbf --source ...`) and update the shipped-history digest set in `tests/test_ledger.py`.
5. Open a docs PR in cda_rsi with the report, curve and cells; follow the project's PR attribution lines; assign and request review from ChuaCheowHuan.
6. Update the project guide and project memory: a one-line result and the next-step options.
7. Bring Huan the outcome in plain words, plus a decision card with the next-step options and a recommendation.
