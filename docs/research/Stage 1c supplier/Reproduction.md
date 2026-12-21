# Reproducing the supplier comparison

The local research root is the primary `gym-continuousDoubleAuction` checkout. The registered sources and result tables are in `runs/archive/research`, raw batches in `runs`, and the pinned worktree in `.worktree/wt-option-b`. See the [workspace and verification guide](../Research%20workspace.md). In WSL the package working directory is prepared by:

```bash
REPO="/mnt/c/Users/User/Documents/Code/GitHub/gym_CDA/gym-continuousDoubleAuction"
cd "$REPO/.worktree/wt-option-b/packages/cda_selfplay"
source ~/venvs/jaxbench/bin/activate
```

The relative paths in the original commands resolve from that working directory. The read-only verifier is `python "$REPO/runs/research/verify_reproduction.py"`; add `--tests` for saved-evidence regression checks. Training remains paused.


[Registration](Protocol.md) ? [Parameters](../../../runs/archive/research/Stage%201c%20supplier/plan.json) ? [Simulation](../../../runs/archive/research/Stage%201c%20supplier/supplier_run.py) ? [Analysis](../../../runs/archive/research/Stage%201c%20supplier/analyse_supplier.py) ? [Rule tests](../../../runs/archive/research/Stage%201c%20supplier/test_supplier.py) ? [Evidence tests](../../../runs/archive/research/Stage%201c%20supplier/test_evidence.py)

Use revision 73f7cfeb2f067088ddbcea0656f3a860ddcc414f in .worktree/wt-option-b and the existing WSL jaxbench environment. Keep the pinned worktree and runs under the primary checkout. The research adapter is in runs/archive/research. Run from .worktree/wt-option-b/packages/cda_selfplay. The simulator calls the original Stage 1c turn with the supplier center substituted. Customers and signal traders keep the step reference. The signal diagnostic is the regression reference. No optimizer or policy checkpoint is involved.

    source ~/venvs/jaxbench/bin/activate
    export PYTHONPATH=. XLA_PYTHON_CLIENT_PREALLOCATE=false
    D="../../../runs/research/Stage 1c supplier"
    python "$D/supplier_run.py"
    python "$D/analyse_supplier.py"
    python -m pytest "$D"/test*.py -q

The runner resumes complete files in runs/archive/stage1c-supplier/3064955119db. The digest covers both Stage 1c simulation sources and settings and the new protocol. Preserve line endings. To audit the archived arrays directly omit the simulation command. To rerun every market use a clean output tree. Run all three Stage 1c suites with the historical arrays present using the following command.

    python -m pytest ../../../runs/research/Stage\ 1c*/test*.py -q

## Reading the evidence

[Blocks](../../../runs/archive/research/Stage%201c%20supplier/blocks.csv) contain 64 markets each. [Summary](../../../runs/archive/research/Stage%201c%20supplier/summary.csv) gives equal-weight averages over eight blocks, with counts for original, pass and columns ending in blocks. Idle records are controls. [Differences](../../../runs/archive/research/Stage%201c%20supplier/differences.csv) are computed within block. Standard errors describe variation across eight scenarios per comparison. Undefined per-lot statistics remain missing. [Checksums](../../../runs/archive/research/Stage%201c%20supplier/arrays.sha256) cover all raw files.

Net is terminal wealth in ticks at common value after fees. Surplus adds private benefits relative to abstention and deducts the applicable inventory cost. Legacy target holders avoid a target miss charge and the cost of staying away from their target. V2 credits retained desired lots at the sampled private marginal value. Supplier values average two seats except indexed fields for ranks 0 and 1. Customer means include target holders who abstained. Market is the sum across eight seats. Suffixes 16 and 32 subtract estimated independent liquidation costs, including taker fees and residual stress. Joint liquidation would compete for depth.

Spread is signed execution distance per lot from the opening reference of that step, before fees. It can differ from half the live spread. Mark5 includes fees and uses common value four steps after the fill, capped at settlement. Supplier fills on both sides within one step share a mark, so net position change and net cash suffice. Bound is the fraction of end-step observations at absolute position 20. Book1 through book3 are fractions of steps with positive resting quantity on both sides over consecutive 171, 171 and 170 step windows. Individual coverage requires the same supplier on both sides. Lots is median customer volume per market within a block. Completion is executed customer lots divided by requested lots. Customer served is the share of target holders receiving any fill.

Run `python "$D/scorecards.py"` after analysis to regenerate the [scorecards](Scorecards.md). The evidence archive includes the three Stage 1c research folders and raw panels. The simulator checkout and Python environment are external dependencies.
The post-run [price check](../../../runs/archive/research/Stage%201c%20supplier/price_audit.py) reads the saved terminal books and cumulative fees. Run `python "$D/price_audit.py"` after analysis to regenerate the [audit](../../../runs/archive/research/Stage%201c%20supplier/price_audit.csv). It does not change the scorecards.
Verification on 20 December 2026 covered 19 earlier Stage 1c tests and nine supplier tests. All 28 passed. The price regression reproduces the defect in the registered rule.
