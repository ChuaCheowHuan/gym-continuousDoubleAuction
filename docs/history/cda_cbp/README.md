# cda_cbp: history

`cda_cbp` was a separate repository, [ChuaCheowHuan/cda_cbp](https://github.com/ChuaCheowHuan/cda_cbp), until it was
merged into this one under `packages/cda_cbp/` with its full commit history.

- `commit-map.csv`: every original commit ID and the ID it has here (git filter-repo).
  Commit messages had `#N` rewritten to `cda_cbp#N`, which refers to the files below.
- One file per issue (`ISSUE-N.md`) and pull request (`PR-N.md`), exported with `gh` on 2026-12-17:
  description, comments, reviews and inline review comments. Links to other issues, PRs and commits
  of the merged repositories point at the exported files and the rewritten commit IDs.

| Item | State | Title |
|---|---|---|
| [PR 1](PR-1.md) | merged | Faithful to arXiv CBP, importing the authors' lop code unchanged |
| [Issue 2](ISSUE-2.md) | closed (completed) | count_rule "arxiv" adds /eligible/·ρ; arXiv 2108.06325v3 replaces n_l·ρ |
| [Issue 3](ISSUE-3.md) | closed (completed) | A replacement leaves extra heads (cda-discorl's aux_pi, disco_heads) reading the new unit |
| [Issue 4](ISSUE-4.md) | closed (completed) | Pin gym-CDA to the version that carries the API this package uses |
| [PR 5](PR-5.md) | merged | count_rule arxiv follows the paper (lop kept by name); reset heads other extensions add; require gym-CDA 2.1 |
| [PR 6](PR-6.md) | merged | Docs: gym-CDA 2.1 pin, the newer settings' defaults, test_moved_checks |
| [PR 7](PR-7.md) | merged | Version 0.2.0 |
| [PR 8](PR-8.md) | merged | Test jepa through whichever package provides it (gym-CDA or cda-jepa) |
| [PR 9](PR-9.md) | merged | Docs: current setting names, the extension-point composition, a fit diagram |
| [Issue 10](ISSUE-10.md) | closed (completed) | LSTM runs: CBP statistics count zero-padded timesteps as real activations |
| [Issue 11](ISSUE-11.md) | closed (completed) | GAE value pass leaks into the critic's first-step CBP statistics |
| [Issue 12](ISSUE-12.md) | closed (completed) | Settings are not type-checked; "metrics_only": "false" silently turns replacement off |
| [Issue 13](ISSUE-13.md) | closed (completed) | CI: pin gym-CDA and cda-jepa, add lint/format/type checks |
| [Issue 14](ISSUE-14.md) | closed (completed) | Resume is not reproducible: CBP's RNG and update counter are not checkpointed |
| [Issue 15](ISSUE-15.md) | closed (completed) | configure_optimizers_for_module skips super() when building AdamGnT |
| [Issue 16](ISSUE-16.md) | closed (completed) | Per-step host syncs and AdamGnT overhead on GPU learners |
| [Issue 17](ISSUE-17.md) | closed (completed) | Stale gym-CDA-era names in a user-facing warning and in docstrings |
| [Issue 18](ISSUE-18.md) | closed (completed) | Version duplicated in __init__ and pyproject; accumulator can carry a burst past n_eligible |
| [Issue 19](ISSUE-19.md) | closed (completed) | CI: pin GYM_CDA_REF and the cda-jepa test dependency; track master on a schedule |
| [Issue 20](ISSUE-20.md) | closed (completed) | CI: add a ruff format, pyflakes and mypy gate |
| [Issue 21](ISSUE-21.md) | closed (completed) | Decide: who owns the optimiser when CBP replaces (document, wrap, or assert) |
| [Issue 22](ISSUE-22.md) | closed (completed) | Implement the chosen optimiser-ownership rule for configure_optimizers_for_module |
| [Issue 23](ISSUE-23.md) | closed (not_planned) | Measure CBP's per-step overhead on a GPU learner |
| [Issue 24](ISSUE-24.md) | closed (completed) | Remove per-step host syncs from select_and_replace and the AdamGnT allocation per step |
| [Issue 25](ISSUE-25.md) | closed (completed) | Read __version__ from the installed package metadata instead of hardcoding it |
| [Issue 26](ISSUE-26.md) | closed (completed) | Decide: cap the replacement accumulator, or document the burst as intended |
| [Issue 27](ISSUE-27.md) | closed (completed) | MoE experts: batch_effective_rank is measured on the last top-k slot only, while the other stats merge every call |
| [Issue 28](ISSUE-28.md) | closed (completed) | cbp_saturated_unit_frac counts GELU units as saturated; the 0.9 cutoff only means saturation for tanh |
| [Issue 29](ISSUE-29.md) | closed (completed) | Remove the dead "CBP twice" check: no supported gym-CDA has cbp_enabled |
| [Issue 30](ISSUE-30.md) | closed (completed) | CI workflow: restrict GITHUB_TOKEN permissions and pin actions by SHA |
| [Issue 31](ISSUE-31.md) | closed (completed) | Synchronise the replacement choice across learners so CBP can replace with num_learners > 1 (gym-CDA R-12) |
| [PR 32](PR-32.md) | merged | Tidy-up: prune tests, fix stale names (#17), add skills and CLAUDE.md, refresh docs |
| [PR 33](PR-33.md) | merged | Bump actions/checkout from 4.2.2 to 7.0.1 |
| [PR 34](PR-34.md) | merged | Bump actions/setup-python from 5.6.0 to 7.1.0 |
| [PR 35](PR-35.md) | merged | Remove a hasattr test the byte-for-byte lop test already covers |
| [PR 36](PR-36.md) | merged | Run under gym-CDA's APPO and IMPALA (algorithm menu) |
| [PR 37](PR-37.md) | merged | CBP: list SAC as not declared (gym-CDA 2.5) |
| [Issue 38](ISSUE-38.md) | closed (completed) | metrics_only with several learners: CBP's statistics all-reduce can desynchronise the ranks |
| [Issue 39](ISSUE-39.md) | closed (completed) | CI: the weekly drift check fails at install (--force-reinstall pulls gym-CDA from PyPI) |
| [Issue 40](ISSUE-40.md) | closed (completed) | CI: pin pyflakes like ruff and mypy |
| [PR 41](PR-41.md) | merged | Prune tests of gym-CDA's code; refresh docs |
| [Issue 42](ISSUE-42.md) | closed (completed) | Supply chain: the gym_continuousDoubleAuction requirement resolves from PyPI, where the name is unclaimed |
| [Issue 43](ISSUE-43.md) | closed (completed) | Decide the gym-CDA dependency-confusion mitigation (reserve the PyPI name or use a direct reference) |
| [Issue 44](ISSUE-44.md) | closed (completed) | Apply the chosen gym-CDA dependency-confusion mitigation in pyproject and the install docs |
| [PR 45](PR-45.md) | merged | metrics_only keeps several learners in step (#38); pin pyflakes (#40); CI edits for #39/#40 |
| [PR 46](PR-46.md) | merged | Point at gym-CDA's repository through a gymcda extra, not its PyPI name (#44) |
| [PR 47](PR-47.md) | merged | Cap the nature replacement counter at one pending unit (#26) |
| [PR 48](PR-48.md) | merged | docs: how cda_rsi has used this package so far |
