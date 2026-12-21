# Local research workspace and reproduction paths

20 December 2026 | Stage 1c closed | Training paused

The primary checkout separates research documentation from saved run evidence. Historical worktree revisions and evidence digests are preserved. Shared Git exclusions and Docker context exclusions keep generated data and linked worktrees outside the repository source. The registered scripts, original protocols, plans, manifests and historical launchers are versioned; raw arrays, result CSVs and archives remain local. A fresh checkout requires the saved run data and pinned worktrees before running the evidence verifier.

| Local item | Location relative to the primary checkout |
|---|---|
| Research plan, reports, scorecards and archived notes | `docs/research/` |
| Registered protocols, simulation adapters, CSVs and checksums | `runs/archive/research/` |
| Saved market arrays, historical launchers and checkpoints | `runs/archive/` (the same folder is `.worktree/runs/`) |
| Archived evidence bundles and RLlib outputs | `runs/archive/evidence-bundles/`, `runs/archive/legacy-rllib-output/` |
| New default RLlib logs, checkpoints, episode records and visualizations | `runs/results/`, `runs/episode_data/`, `runs/visualize/` |
| Pinned Stage 1c and G/H source and reference data | `.worktree/wt-option-b/` at `73f7cfeb2f067088ddbcea0656f3a860ddcc414f` |
| Earlier Stage 2 source | `.worktree/wt-stage0/` at `a764c77c6233a8b641bc5bdff528496bd5e1ae71` |
| Local Windows environment and lint cache | `.venv/`, `.ruff_cache/` |

The primary checkout is `C:\Users\User\Documents\Code\GitHub\gym_CDA\gym-continuousDoubleAuction` on Windows and `/mnt/c/Users/User/Documents/Code/GitHub/gym_CDA/gym-continuousDoubleAuction` in WSL.

## The workspace folder `.worktree/`

`.worktree/` holds the two linked worktrees, `wt-option-b` and `wt-stage0`, and one link, `.worktree/runs`, which points to `runs/archive/`. The link is not optional. The registered Stage 1c runners are frozen, and they address run data relative to a worktree's package folder: from `.worktree/wt-option-b/packages/cda_selfplay`, `../../../runs/research` and `../../../runs/stage1c` land in `.worktree/runs/`. Their bytes feed each run's digest, so the paths cannot be edited; the link makes them resolve to `runs/archive/`.

Create the link once per checkout, from the primary checkout. On Windows:

```powershell
New-Item -ItemType Junction -Path .worktree\runs -Target runs\archive
```

In WSL (not yet tested against a link made on the Windows side; the verifier names the link if it does not resolve):

```bash
ln -s ../runs/archive "$REPO/.worktree/runs"
```

If the worktree folders are moved by hand, `git worktree repair .worktree/wt-option-b .worktree/wt-stage0` re-registers them. `verify_reproduction.py` checks the link, both pinned revisions, the launchers' paths and every saved digest.

## Research organization

The [current design and implementation plan](Self-play%20RSI%20design%20and%20implementation%20plan.md) is the sole active research roadmap. The [archive index](archive/README.md) identifies the four superseded planning documents, the completed evidence ZIP bundles, older RLlib outputs and the archived generated chart snapshots. Readable Stage 1c protocols and scorecards are in this documentation tree. The byte-for-byte registered protocols, adapters, manifests and CSV data are in `runs/archive/research/`; the raw Stage 1c directories remain in `runs/`. Two short pointer files preserve links from the frozen registered protocol to the archived v2 plan and the G/H feasibility report. Package-owned documentation and versioned evaluator fixtures are indexed in [Packages](../packages.md).

## Verify the saved research without re-running market simulations

The [verification script](../../runs/archive/research/verify_reproduction.py) resolves the workspace from its own location, checks both linked worktree revisions, resolves local Markdown file paths and anchors, verifies all prior G/H input and array checksums and rederives every Stage 1c run digest before checking the raw batch manifest. It also provides an optional regression entry point under the correct historical package working directory. Windows Git owns the linked worktree registry and stores drive-letter paths. The verifier resolves those pointers and their backlinks with `wslpath` under WSL, then reads the registered revision using the explicit Git metadata directory. Use Windows Git for worktree operations; the WSL Python experiments use the linked checkout directly. It never calls the training or scripted market runners.

From the primary checkout on Windows, the default verification requires only Python and Git.

```powershell
Set-Location 'C:\Users\User\Documents\Code\GitHub\gym_CDA\gym-continuousDoubleAuction'
.venv\Scripts\python.exe runs\archive\research\verify_reproduction.py
```

From WSL, use the existing JAX environment for the complete existing Stage 1c regression suite and historical reset checks. The checks use the CPU by default.

```bash
REPO="/mnt/c/Users/User/Documents/Code/GitHub/gym_CDA/gym-continuousDoubleAuction"
source ~/venvs/jaxbench/bin/activate
python "$REPO/runs/research/verify_reproduction.py" --tests
```

## Original registered reproduction commands

Run their documented commands from `$REPO/.worktree/wt-option-b/packages/cda_selfplay`. From there, `../../../runs/research` addresses the relocated registration and reproduction scripts; `../../../runs` addresses the saved raw data. Every frozen Stage 1c registration and simulation source still has its original digest, so the existing saved evidence directories remain authoritative. The individual reports document how to analyze or reproduce their registered panel. The verifier is the preferred check while work is paused.

- [G/H feasibility replay](RSI%20v2%20evidence/Feasibility.md)
- [Original Stage 1c](Stage%201c/Stage%201c%20results.md)
- [Signal diagnostic](Stage%201c%20signal/Reproduction.md)
- [Supplier diagnostic](Stage%201c%20supplier/Reproduction.md)
- [Corrected comparison](Stage%201c%20corrected/Reproduction.md)
- [Customer comparison](Stage%201c%20customer/Reproduction.md)
- [Economic feasibility](Stage%201c%20economic/Reproduction.md)
- [Informed participation and demand flow](Stage%201c%20informed/Reproduction.md)
- [Stage 1c closeout](Stage%201c%20closeout.md)

The historical `runs/archive/stage2*/run.sh` launchers derive the primary checkout from their own paths and point to the moved worktrees and original output folders. Windows RSI queue examples and watchdog defaults point to the primary checkout's `runs/`. Their launch behavior is unchanged. These launchers can resume training and should be kept paused. Verification does not execute, schedule or register any of them. Previously recorded result metadata and archives retain the paths recorded at the time of the experiment; the relocatable checksum manifests address their current files independently of those historical strings.

The `stage2-option-b` through `stage2-option-g` launchers are historical and refer to the worktree whose branch was advanced during those experiments. That path currently holds the pinned H revision. A future authorized rerun of an earlier option would require the corresponding historical `codex/stage2-option-*` revision and validated plan/checkpoint compatibility. Path and syntax verification alone does not establish that an older training run can resume from the currently checked-out H code. The earlier Stage 2 launcher uses `.worktree/wt-stage0`. All remain paused.

## Relocation verification, 20 December 2026

- Windows and WSL resolved the two registered worktree revisions and all eight historical launcher input/output paths. The worktrees remained clean and at their pinned revisions.
- The local checker resolved 375 Markdown file links and heading anchors and verified 48 G/H inputs, 126 saved G/H replay arrays and 3,024 Stage 1c batch checksums. All seven Stage 1c run digests are unchanged.
- The WSL CPU regression suite passed all 77 Stage 1c tests in 84.99 seconds. The historical check also reconstructed 22 G/H baseline reset batches.
- The historical G/H replay command accepted `--help` from the primary checkout. All eight Bash training launchers passed syntax checks without execution.
- The repository link checker reported zero broken links. The Windows watchdog and example queue loading tests passed 10 tests, and the three updated PowerShell scripts parsed without execution.

No training, experimental panel, Docker build or scheduled task was started.

## Consolidated docs and runs verification, 20 December 2026

- The research index and relocated verifier resolved 434 local Markdown paths and anchors. The repository link checker reported zero broken links.
- All seven registered Stage 1c digests, 3,024 saved batches, 48 G/H inputs and 126 replay arrays were verified again.
- The WSL CPU regression suite passed 77 tests in 83.52 seconds and reproduced 22 G/H reset batches. Both linked worktrees retained their pinned revisions.
- All five scorecard generators ran against the saved CSVs and wrote their reports under `docs/research/`.
- The updated visualization and configuration tests passed (66 tests). The default log, episode record, chart and inspection paths now point under `runs/`; explicit path overrides remain available. Colab's episode record retains its configured VM-local path.
- Git ignores run output, linked worktrees and developer caches; the research docs, component source and versioned evaluator/reference assets remain eligible for version control.

Training remains paused.
