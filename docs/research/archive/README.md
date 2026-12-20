# Research archive and artifact index

20 December 2026 | Research workspace organization | Training paused

The [Self-play RSI design and implementation plan](../Self-play%20RSI%20design%20and%20implementation%20plan.md) is the active design and decision document. The [Stage 1c closeout](../Stage%201c%20closeout.md), [V3 service proposal](../Stage%201c%20informed/V3%20proposal.md) and [workspace reproduction guide](../Research%20workspace.md) support the current evidence boundary. Stage 1c is closed; the next deliverable is an independently justified v3 contract specification. Training remains paused.

## Superseded research plans

The earlier complete design/build plans remain useful for provenance and rationale. They are archived here in full, with their relative links rebased to the archive. Use the consolidated plan for future sequencing and decisions.

| Archived document | Purpose |
|---|---|
| [Self-play RSI design](superseded-plans/Self-play%20RSI%20design.md) | Original design principles, research background and numbered decisions |
| [Self-play RSI build plan](superseded-plans/Self-play%20RSI%20build%20plan.md) | Original implementation and Stage 2 sequence |
| [Self-play RSI v2 design](superseded-plans/Self-play%20RSI%20v2%20design.md) | Economic redesign rationale and diagnostic decisions |
| [Self-play RSI v2 build plan](superseded-plans/Self-play%20RSI%20v2%20build%20plan.md) | Earlier v2 implementation and acceptance sequence |

The registered path `runs/research/Self-play RSI v2 build plan.md` contains a small archival pointer because the frozen initial Stage 1c protocol links to that path. Keeping the protocol's bytes intact preserves its original digest and every downstream Stage 1c digest. Earlier dated planning snapshots and literature notes remain in this archive at their existing locations.

## Complete research evidence bundles

Finished exports are grouped together. These ZIPs retain their original contents, including the documentation and arrays as archived at each run. Each is historical evidence. The live research directories and raw `runs/` data remain available for checking and reproduction.

- [RSI v2 review](../../../runs/archive/evidence-bundles/Self-play%20RSI%20v2%20review.zip)
- [Original Stage 1c](../../../runs/archive/evidence-bundles/Stage%201c%20evidence.zip)
- [Signal follow-up](../../../runs/archive/evidence-bundles/Stage%201c%20signal%20evidence.zip)
- [Supplier diagnostic](../../../runs/archive/evidence-bundles/Stage%201c%20supplier%20evidence.zip)
- [Corrected supplier diagnostic](../../../runs/archive/evidence-bundles/Stage%201c%20corrected%20evidence.zip)
- [Customer diagnostic](../../../runs/archive/evidence-bundles/Stage%201c%20customer%20evidence.zip)
- [Economic feasibility diagnostic](../../../runs/archive/evidence-bundles/Stage%201c%20economic%20evidence.zip)
- [Final informed participation and demand-flow diagnostic](../../../runs/archive/evidence-bundles/Stage%201c%20informed%20evidence.zip)

## Historical RLlib outputs

The old August–September 2026 episode recordings, results, checkpoints and snapshots are kept here in their original directory structure. They are outside the active JAX diagnostic run set. The archives retain those artifacts for historical comparisons or later fallback use.

| Former location relative to primary checkout | Archive location |
|---|---|
| `episode_data/` | [repository-root/episode_data](../../../runs/archive/legacy-rllib-output/repository-root/episode_data) |
| `results/` | [repository-root/results](../../../runs/archive/legacy-rllib-output/repository-root/results) |
| `gym_continuousDoubleAuction/episode_data/` | [package-root/episode_data](../../../runs/archive/legacy-rllib-output/package-root/episode_data) |
| `gym_continuousDoubleAuction/results/` | [package-root/results](../../../runs/archive/legacy-rllib-output/package-root/results) |

The default episode and results directories are now `runs/episode_data/` and `runs/results/`. Visualizations are generated under `runs/visualize/`. For historical inspection, supply the archived paths explicitly to `visualize.run_all` or restore the corresponding old directory tree if a legacy tool requires its original location. Archive moves preserve the recorded data and their directory hierarchy. The historical notebook outputs describe their original paths as of the recorded dates.

The example plots formerly in the package's generated chart output directory are now in the repository's [historical visualization snapshot archive](../../history/visualization-snapshots/2026-12-17/README.md). The current plotting source and configuration are retained, and regenerating a chart will recreate its output directory.

## Retained operational and reproducibility assets

- The simulator, packages, tracked technical documentation, configurations, tests, repository metadata and environments stay in their existing locations. The design plan explicitly preserves the Gymnasium/RLlib reference and the JAX self-play implementation.
- The readable `Stage 1c*` and `RSI v2 evidence/` reports are under `docs/research/`. Registered source, checksums and machine-readable results are under `runs/research/`; raw runs and the two linked worktrees retain their relative locations.
- `runs/research/verify_reproduction.py` remains the read-only evidence checker; see the [reproduction guide](../Research%20workspace.md) for the checked commands. No training or new experimental panel is initiated by the archive reorganization.

## Archive verification (20 December 2026)

- All eight evidence ZIPs passed a complete integrity check. Their original contents remain intact.
- All eight generated chart snapshots match their original tracked Git blob hashes.
- The historical RLlib directories retain 500 files (approximately 2.16 GiB). All seven registered Stage 1c digests and 3,024 saved batches, plus 48 G/H inputs and 126 replay arrays, passed the relocation verifier.
- All 34 existing visualization tests passed after moving the generated PNGs. Generated chart PNGs are ignored at the original output path.
- The redundant cache in the outer `gym_CDA` directory was removed as generated Ruff data; the repository cache remained available.
