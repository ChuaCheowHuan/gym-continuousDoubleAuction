# Reproducing the corrected supplier comparison

The local research root is the primary `gym-continuousDoubleAuction` checkout. The registered sources and result tables are in `runs/archive/research`, raw batches in `runs`, and the pinned worktree in `.worktree/wt-option-b`. See the [workspace and verification guide](../Research%20workspace.md). In WSL the package working directory is prepared by:

```bash
REPO="/mnt/c/Users/User/Documents/Code/GitHub/gym_CDA/gym-continuousDoubleAuction"
cd "$REPO/.worktree/wt-option-b/packages/cda_selfplay"
source ~/venvs/jaxbench/bin/activate
```

The relative paths in the original commands resolve from that working directory. The read-only verifier is `python "$REPO/runs/research/verify_reproduction.py"`; add `--tests` for saved-evidence regression checks. Training remains paused.


[Registration](Protocol.md) · [Parameters](../../../runs/archive/research/Stage%201c%20corrected/plan.json) · [Simulation](../../../runs/archive/research/Stage%201c%20corrected/corrected_run.py) · [Analysis](../../../runs/archive/research/Stage%201c%20corrected/analyse_corrected.py) · [Rule tests](../../../runs/archive/research/Stage%201c%20corrected/test_corrected.py) · [Evidence tests](../../../runs/archive/research/Stage%201c%20corrected/test_corrected_data.py)

Use revision 73f7cfeb2f067088ddbcea0656f3a860ddcc414f in .worktree/wt-option-b and the existing WSL jaxbench environment. Keep the pinned worktree and runs under the primary checkout. The research adapter is in runs/archive/research. Run from .worktree/wt-option-b/packages/cda_selfplay. The simulator calls the original Stage 1c turn with the supplier center substituted. Customers and signal traders keep the step reference. The signal diagnostic is the regression reference. No optimizer or policy checkpoint is involved.

    source ~/venvs/jaxbench/bin/activate
    export PYTHONPATH=. XLA_PYTHON_CLIENT_PREALLOCATE=false
    D="../../../runs/research/Stage 1c corrected"
    python "$D/corrected_run.py"
    python "$D/analyse_corrected.py"
    python "$D/economics.py"
    python "$D/scorecards.py"
    python -m pytest "$D"/test*.py -q

The runner resumes complete files in runs/archive/stage1c-corrected/9c53af731e53. The digest covers both Stage 1c simulation sources and settings and the new protocol. Preserve line endings. To audit the archived arrays directly omit the simulation command. To rerun every market use a clean output tree. Run all four Stage 1c suites with the historical arrays present using the following command.

    python -m pytest ../../../runs/research/Stage\ 1c*/test*.py -q

## Reading the evidence

[Blocks](../../../runs/archive/research/Stage%201c%20corrected/blocks.csv) contain 64 markets each. [Summary](../../../runs/archive/research/Stage%201c%20corrected/summary.csv) gives equal-weight averages over eight blocks, with counts for original, pass and columns ending in blocks. Idle records are controls. [Differences](../../../runs/archive/research/Stage%201c%20corrected/differences.csv) are computed within block. Standard errors describe variation across eight scenarios per comparison. Undefined per-lot statistics remain missing. [Checksums](../../../runs/archive/research/Stage%201c%20corrected/arrays.sha256) cover all raw files.

Net is terminal wealth in ticks at common value after fees. Surplus adds private benefits relative to abstention and deducts the applicable inventory cost. Legacy target holders avoid a target miss charge and the cost of staying away from their target. V2 credits retained desired lots at the sampled private marginal value. Supplier values average two seats except indexed fields for ranks 0 and 1. Customer means include target holders who abstained. Market is the sum across eight seats. Suffixes 16 and 32 subtract estimated independent liquidation costs, including taker fees and residual stress. Joint liquidation would compete for depth.

Spread is signed execution distance per lot from the opening reference of that step, before fees. It can differ from half the live spread. Mark5 includes fees and uses common value four steps after the fill, capped at settlement. Supplier fills on both sides within one step share a mark, so net position change and net cash suffice. Bound is the fraction of end-step observations at absolute position 20. Book1 through book3 are fractions of steps with positive resting quantity on both sides over consecutive 171, 171 and 170 step windows. Individual coverage requires the same supplier on both sides. Lots is median customer volume per market within a block. Completion is executed customer lots divided by requested lots. Customer served is the share of target holders receiving any fill.

## Corrected comparison

The [new protocol](Protocol.md) freezes the anchor, fresh keys and diagnostics. Keep the original Stage 1c, signal and supplier directories for the reference tests. No prior run is required for the new tests. The historical tests also require the original evidence. The simulator source is pinned by the checkout revision. Only the research adapter changes.

[Intrastep checks](../../../runs/archive/research/Stage%201c%20corrected/price_audit.csv) summarize each batch. The simulator records the extremes of positive-size limit orders on each active learner turn. A taker can trade only at the best level, so the last price of a filled turn covers all lots on that turn. Supplier crossings abort the run. In the raw arrays a zero minimum and maximum execution price together mean no trade. The minimum fee change includes unchanged accounts. Any negative increment fails immediately.

[Customer analysis](../../../runs/archive/research/Stage%201c%20corrected/economics.py) yields [individual blocks](../../../runs/archive/research/Stage%201c%20corrected/customer_blocks.csv) and [pooled target holders](../../../runs/archive/research/Stage%201c%20corrected/customer_groups.csv). The latter weights people equally across each set of 512 markets. The registered summaries still weight blocks equally. The field case describes the dedicated signal trader. Group quality refers to the customer's own draw (0 none, 1 low, 2 high). Group b is the private benefit per desired lot. The all group includes every target holder exactly once. Do not add groups across classifications.

All amounts except fields ending in per_lot are totals per target holder, averaged within group. Volume is lots per holder. Spread is signed cost from step reference, price_error is the additional cost of using that reference instead of true pre-trade value. Their sum is execution. Revalue is subsequent movement of common value on inventory held. Surplus u equals private minus execution plus revalue minus fees minus charge. The absolute value of signed demand is the completion denominator. Loss counts u below −0.02 ticks for consistency with the earlier reporting convention. The gate uses the unrounded mean. Required_per_lot holds all fills fixed and divides the costs net of subsequent revaluation by executed volume. It is undefined without fills. No participant sees the hidden value in its decision.
