# Stage 1c signal diagnostic · reproduction

The local research root is the primary `gym-continuousDoubleAuction` checkout. The registered sources and result tables are in `runs/archive/research`, raw batches in `runs`, and the pinned worktree in `.worktree/wt-option-b`. See the [workspace and verification guide](../Research%20workspace.md). In WSL the package working directory is prepared by:

```bash
REPO="/mnt/c/Users/User/Documents/Code/GitHub/gym_CDA/gym-continuousDoubleAuction"
cd "$REPO/.worktree/wt-option-b/packages/cda_selfplay"
source ~/venvs/jaxbench/bin/activate
```

The relative paths in the original commands resolve from that working directory. The read-only verifier is `python "$REPO/runs/research/verify_reproduction.py"`; add `--tests` for saved-evidence regression checks. Training remains paused.


[Registered protocol](Protocol.md) · [Settings](../../../runs/archive/research/Stage%201c%20signal/plan.json) · [Simulation](../../../runs/archive/research/Stage%201c%20signal/signal_run.py) · [Audit](../../../runs/archive/research/Stage%201c%20signal/analyse_signal.py) · [Tests](../../../runs/archive/research/Stage%201c%20signal/test_signal.py) · [Original rule check](../../../runs/archive/research/Stage%201c%20signal/test_reference.py)

Use the existing WSL JAX environment and the original self-play checkout at 73f7cfeb2f067088ddbcea0656f3a860ddcc414f. Run in .worktree/wt-option-b/packages/cda_selfplay. The research adapters are under `runs/archive/research` beside the raw-run folders. Keep its Stage 1c and Stage 1c signal subdirectories together. No files from the workspace's archive directory are needed.

```bash
export PYTHONPATH=. XLA_PYTHON_CLIENT_PREALLOCATE=false
D="../../../runs/research/Stage 1c signal"
python -m pytest "$D"/test*.py -q
python "$D/signal_run.py"
python "$D/analyse_signal.py"
```

The six signal tests run independently of the old saved markets. The combined 19-test suite additionally runs the three test files in the original Stage 1c directory and needs those original result arrays. JAX runs the scripted market on the local GPU. It takes no optimizer steps. The adapter reuses the original diagnostic's order decisions, matching, accounting and liquidation. At reset it regenerates the signal using the simulator's original signal key with only the designated seat's quality replaced. Each subsequent step uses the simulator's native signal stream. The historical reference test checks the native quality and raw rule against the original diagnostic for both contracts.

The output folder is runs/archive/stage1c-signal followed by the first twelve characters of the run digest. The digest covers the original adapter and settings, this protocol, settings and simulation source. Keep line endings intact. The runner skips existing batches in that directory and writes new ones atomically. Use a clean workspace for a full rerun. The analysis can be repeated directly from the archived arrays. It checks matched customer signal hashes, market paths, quality, risk, deadline, need, draw alignment between signal qualities, volume, inventory, payment and reversal counts. The original rule uses the same customer action algorithm throughout. A customer lacking private information still sees public prices that can change after an intervention.

[Individual blocks](../../../runs/archive/research/Stage%201c%20signal/blocks.csv) · [Equal-block means](../../../runs/archive/research/Stage%201c%20signal/summary.csv) · [Paired changes](../../../runs/archive/research/Stage%201c%20signal/differences.csv) · [Raw file checksums](../../../runs/archive/research/Stage%201c%20signal/arrays.sha256)

Each row of blocks.csv is a batch of 64 markets. Net profit is in total ticks marked at common value after fees, and participation surplus also includes the private benefit or avoided charge less inventory cost. Customer averages include all preference holders, even with no fills. Supplier averages pool the two suppliers. Gate counts use each separately. Original denotes the inherited screen and pass applies the additional signal safeguard. Columns ending in 16 or 32 are surplus after estimated terminal exit costs. Each focal inventory is liquidated independently, with residuals priced as in the original stress. Mark5 is the signal trader's five-step net markout per lot. RMSE is mean episode root mean square estimation error in ticks before each turn. RMSE and markout are undefined for abstention. Differences are filtered minus comparator within block. Standard errors describe scenario variation only. The eight blocks do not represent trained populations.
