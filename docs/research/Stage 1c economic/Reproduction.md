# Reproducing the economic feasibility review

The local research root is the primary `gym-continuousDoubleAuction` checkout. The registered sources and result tables are in `runs/archive/research`, raw batches in `runs`, and the pinned worktree in `.worktree/wt-option-b`. See the [workspace and verification guide](../Research%20workspace.md). In WSL the package working directory is prepared by:

```bash
REPO="/mnt/c/Users/User/Documents/Code/GitHub/gym_CDA/gym-continuousDoubleAuction"
cd "$REPO/.worktree/wt-option-b/packages/cda_selfplay"
source ~/venvs/jaxbench/bin/activate
```

The relative paths in the original commands resolve from that working directory. The read-only verifier is `python "$REPO/runs/research/verify_reproduction.py"`; add `--tests` for saved-evidence regression checks. Training remains paused.


[Registration](Protocol.md) · [Parameters](../../../runs/archive/research/Stage%201c%20economic/plan.json) · [Simulation](../../../runs/archive/research/Stage%201c%20economic/economic_run.py) · [Analysis](../../../runs/archive/research/Stage%201c%20economic/analyse_economic.py) · [Customer accounts](../../../runs/archive/research/Stage%201c%20economic/economic_accounts.py)

The simulator revision is `73f7cfeb2f067088ddbcea0656f3a860ddcc414f` in `.worktree/wt-option-b`. Use the existing WSL `jaxbench` environment. Keep the pinned `.worktree/wt-option-b` worktree and `runs` under the primary checkout. The research adapter is in `runs/archive/research`. The simulation is a research adapter for the unchanged auction, with no optimizer or checkpoint. Customer D and supplier D reuse the previous customer diagnostic decisions. The natural comparison is regression-tested against that adapter.

Run from `.worktree/wt-option-b/packages/cda_selfplay`:

    source ~/venvs/jaxbench/bin/activate
    export PYTHONPATH=. XLA_PYTHON_CLIENT_PREALLOCATE=false
    D="../../../runs/research/Stage 1c economic"
    python "$D/economic_run.py"
    python "$D/analyse_economic.py"
    python "$D/economic_accounts.py"
    python "$D/scorecards.py"
    python -m pytest "$D"/test*.py -q

The registered digest is `885acfb58d99fa64e8fe16d378eb3c1ffac45f3f9698fe6bc2e826a9c9ce04f9`, with arrays in `runs/archive/stage1c-economic/885acfb58d99`. The simulation resumes complete batches; a new digest selects another output folder. Preserve source line endings. The analysis can be run independently on the saved arrays. Historical tests require their respective earlier raw arrays.

## Reading the evidence

[Blocks](../../../runs/archive/research/Stage%201c%20economic/blocks.csv) contain 64 markets each. [Summary](../../../runs/archive/research/Stage%201c%20economic/summary.csv) averages eight blocks equally, with counts for original, pass and fields ending in blocks. [Differences](../../../runs/archive/research/Stage%201c%20economic/differences.csv) reports paired block changes, descriptive standard errors and signs. Idle is diagnostic. [Checksums](../../../runs/archive/research/Stage%201c%20economic/arrays.sha256) cover every raw batch. [Price audit](../../../runs/archive/research/Stage%201c%20economic/price_audit.csv) checks submitted prices, executions and per-turn fee increments in each batch.

The natural demand vector is saved alongside the assigned target in every batch. Gross demand is the sum of absolute requests. Matched pairs count only one side of overlapping requested lots. Residual demand is the absolute signed net request. Executed imbalance measures the absolute sum of final customer holdings, so opposing requests that remain unfilled appear in the result. Trimmed volume is the difference between assigned and natural gross demand. Any originally eligible customer whose request is trimmed to zero is retained in welfare and service means with zero outcome. Completion divides fills by assigned requests; the absolute executed quantity and original requested quantity are shown separately. All customers exist at reset, and legacy deadlines remain staggered. The matched intervention does not force orders or synchronize actual fills.

Net is terminal wealth after fees at common hidden value. Participation surplus adds private credit and deducts inventory costs, relative to flat. Legacy credits avoided penalty and initial deviation costs. V2 credits desired lots held at settlement. Customer and supplier means are per holder and per supplier, respectively. Market totals sum all eight participants. Tick amounts are rounded for display only. The 16/32 stresses independently assess each seat's liquidation cost and are not simultaneous liquidation or additional primary rewards. The benefit-free exit sensitivity for v2 asks what happens if private consumption value is forfeited upon sale. The no-customer-inventory-charge balance and break-even value per filled lot hold actual fills and prices fixed. They are arithmetic sensitivities only and cannot be used in the registered gate.

[Customer accounts](Customers.md) summarize v2 holders by benefit tier and information quality, weighted by people across all 512 markets per cell. The [block accounts](../../../runs/archive/research/Stage%201c%20economic/customer_blocks.csv) and [pooled accounts](../../../runs/archive/research/Stage%201c%20economic/customer_groups.csv) retain all components and benefit-free exit estimates. See the [prior diagnostic definitions](../Stage%201c%20customer/Reproduction.md) for timing, markout, exposure and liquidation instrumentation. The simulator and historical evidence are unmodified.

Verification on 20 December 2026 covered all 55 historical Stage 1c tests and 11 new economic feasibility checks, totaling 66 passed. The full WSL suite completed in 167.20 seconds. The new tests independently enumerate matching, reproduce the original natural policies and verify the paired evidence and gate counts.
