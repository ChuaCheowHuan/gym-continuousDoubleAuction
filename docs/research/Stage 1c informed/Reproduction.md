# Reproducing the informed participation and demand-flow diagnostic

The local research root is the primary `gym-continuousDoubleAuction` checkout. The registered sources and result tables are in `runs/archive/research`, raw batches in `runs`, and the pinned worktree in `.worktree/wt-option-b`. See the [workspace and verification guide](../Research%20workspace.md). In WSL the package working directory is prepared by:

```bash
REPO="/mnt/c/Users/User/Documents/Code/GitHub/gym_CDA/gym-continuousDoubleAuction"
cd "$REPO/.worktree/wt-option-b/packages/cda_selfplay"
source ~/venvs/jaxbench/bin/activate
```

The relative paths in the original commands resolve from that working directory. The read-only verifier is `python "$REPO/runs/research/verify_reproduction.py"`; add `--tests` for saved-evidence regression checks. Training remains paused.


[Registration](Protocol.md) | [Parameters](../../../runs/archive/research/Stage%201c%20informed/plan.json) | [Simulation](../../../runs/archive/research/Stage%201c%20informed/informed_run.py) | [Analysis](../../../runs/archive/research/Stage%201c%20informed/analyse_informed.py) | [Rule tests](../../../runs/archive/research/Stage%201c%20informed/test_informed.py) | [Evidence tests](../../../runs/archive/research/Stage%201c%20informed/test_informed_data.py)

Use the unchanged simulator revision `73f7cfeb2f067088ddbcea0656f3a860ddcc414f` in `.worktree/wt-option-b`, plus the existing WSL `jaxbench` environment. Keep the pinned `.worktree/wt-option-b` worktree and `runs` under the primary checkout. The research adapter is in `runs/archive/research`. The analysis reuses prior Stage 1c economic accounting and exit-stress functions. The natural A-informer and prior exact-trimmed controls are regression-tested against the prior economic adapter on independent keys. No learned policy or optimizer is involved.

Run from `.worktree/wt-option-b/packages/cda_selfplay`.

    source ~/venvs/jaxbench/bin/activate
    export PYTHONPATH=. XLA_PYTHON_CLIENT_PREALLOCATE=false
    D="../../../runs/research/Stage 1c informed"
    python "$D/informed_run.py" --group 4
    python "$D/analyse_informed.py"
    python "$D/scorecards.py"
    python -m pytest "$D"/test*.py -q

The registered run digest is `52401df5ca823b42bae7df16f45adff04887632695a6bb8731588c91c8384c52`, with saved batches in `runs/archive/stage1c-informed/52401df5ca82`. The group argument controls only GPU batching. Each registered batch always contains the same 64 independent market draws. Complete files are resumed; a changed digest selects a separate output folder. Preserve source line endings. To rerun only the analysis, keep the raw arrays and skip the simulation command. The archive includes the current adapter and prior source/accounting dependencies.

## Evidence layout

[Blocks](../../../runs/archive/research/Stage%201c%20informed/blocks.csv) contain 64 markets each. [Summary](../../../runs/archive/research/Stage%201c%20informed/summary.csv) averages eight blocks equally and counts positive or nonnegative individual gate outcomes using the unrounded values. The joint gate is recomputed on unrounded block metrics. [Differences](../../../runs/archive/research/Stage%201c%20informed/differences.csv) gives paired left-minus-right effects with the designated right option and trader condition, mean, descriptive block standard error, range and number of positive blocks. [Price audit](../../../runs/archive/research/Stage%201c%20informed/price_audit.csv) checks quote and trade price ranges and fee increments. [Array checksums](../../../runs/archive/research/Stage%201c%20informed/arrays.sha256) cover every raw batch.

Option names consist of informed rule A/B/C/D and flow natural/minimum/coordinated/independent. All use corrected supplier D and customer D except A_customerA (the previous customer A, natural demand) and A_priorTrimmed (the earlier exact-trimmed idle diagnostic with customer A). Idle turns the dedicated signal trader off. The three primary demand structures compare all four rules under both filtered information qualities. Independent release has the A/D subset and idle only, and the previous controls are diagnostic. The primary gate is joint on active filtered quality and both splits. Natural conditions are required for contract advancement.

Gross requested volume, request imbalance and executed imbalance follow the previous [economic review definitions](../Stage%201c%20economic/Reproduction.md). Minimum, coordinated and independent flows preserve each target holder's absolute original request, and share the same signed minimum-imbalance target vector. Coordinated and independent additionally gate eligibility through scheduled per-lot release. Release step is a zero-based time at which a requested lot becomes executable. Invalid/padding entries in raw release_steps use 512. Paired release share and paired release gap refer to the kth requested lot on each side in physical seat order. Natural and minimum have all requests released at time zero. Independent timing keeps the same buy releases and pair horizons, with independent sell draws. Release quantities are not fills. Actual customer fill step is one-based and remains voluntary. The preexisting deadline, full-target costs and risk ledgers are unchanged. The prior exact-trimmed reference retains the original denominator and is excluded from fixed-volume comparisons.

All financial amounts are ticks. Net is wealth after actual fees at the common terminal mark. Surplus adds private benefit relative to abstention and deducts the appropriate inventory charge. The expected exit allowance in informed C/D is a decision input; actual wealth and surplus are calculated using the original ledgers. Supplier averages are per supplier; customer averages count every original target holder including abstainers. Market sums all eight seats. The signal trader is one seat. Signal direct cost equals its taker fees, attributable maker fees and its own inventory charge. With constant 40/80 bps fees, supplier fees attributable to these trades equal half the dedicated trader's taker fees. This identity is independently checked. The market-without-signal-direct-cost field is fixed-fill arithmetic, not a causal estimate of removing the trader.

The signal trader's volume, number of turns, reversals, risk, fees, costs and participation share are recorded. A no-trade realization has zero fee and inventory cost. The exit stress columns deduct independent 16- or 32-tick residual liquidation estimates, including available final depth and taker fees. These are individual exit sensitivities and are not simultaneous executions. V2 [pooled customer accounts](../../../runs/archive/research/Stage%201c%20informed/customer_groups.csv) and [block accounts](../../../runs/archive/research/Stage%201c%20informed/customer_blocks.csv) retain private value and information subgroups and the fixed-fill break-even benefit. The [paper v3 proposal](V3%20proposal.md) is a design review; there is no v3 simulator arm.

Verification on 20 December 2026 covered all 66 historical Stage 1c tests and 11 new tests, totaling 77 passed. The complete WSL suite ran in 245.54 seconds. Tests include independently enumerated sign assignments, delivery eligibility and paired release checks, causal informed-rule comparisons, exact prior natural and trimmed controls, raw hashes, fees, position conservation, gate recounts and v2 customer denominators.
