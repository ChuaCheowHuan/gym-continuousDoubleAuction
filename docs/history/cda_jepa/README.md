# cda_jepa: history

`cda_jepa` was a separate repository, [ChuaCheowHuan/cda_jepa](https://github.com/ChuaCheowHuan/cda_jepa), until it was
merged into this one under `packages/cda_jepa/` with its full commit history.

- `commit-map.csv`: every original commit ID and the ID it has here (git filter-repo).
  Commit messages had `#N` rewritten to `cda_jepa#N`, which refers to the files below.
- One file per issue (`ISSUE-N.md`) and pull request (`PR-N.md`), exported with `gh` on 2026-12-17:
  description, comments, reviews and inline review comments. Links to other issues, PRs and commits
  of the merged repositories point at the exported files and the rewritten commit IDs.

| Item | State | Title |
|---|---|---|
| [PR 1](PR-1.md) | merged | cda_jepa 0.1.0: the JEPA encoder as a gym-CDA extension, on the unchanged I-JEPA and LeJEPA code |
| [PR 2](PR-2.md) | merged | Docs: this package's paths, the 2.2-only equivalence test, a fit diagram |
| [PR 3](PR-3.md) | merged | Remove the equivalence test that always skips |
| [Issue 4](ISSUE-4.md) | closed (completed) | jepa_latent_std cannot detect a collapse: it measures spread across masked positions, not across observations |
| [Issue 5](ISSUE-5.md) | closed (completed) | Top-level package `src` is shadowed by a user's own `src/`, breaking `import cda_jepa.encoder` |
| [Issue 6](ISSUE-6.md) | closed (completed) | Multi-learner (DDP) training raises: CDAJEPALearner reads `.encoder` off the DDP wrapper |
| [Issue 7](ISSUE-7.md) | closed (completed) | Variance hinge is always active, not "inactive on a healthy encoder" as documented |
| [Issue 8](ISSUE-8.md) | closed (completed) | test_packaging fails on the documented editable dev install |
| [Issue 9](ISSUE-9.md) | closed (completed) | mask_axis "level" under tokenization "level" silently becomes a random mask |
| [Issue 10](ISSUE-10.md) | closed (completed) | CI never tests the supported lower bound (gym-CDA 2.2) and runs no lint |
| [Issue 11](ISSUE-11.md) | closed (completed) | lejepa is installed but unused; apply_masks alone makes the MIT package require CC BY-NC code |
| [Issue 12](ISSUE-12.md) | closed (completed) | Pretrainer edge cases: --log-every 0 crashes, train_loss is one batch, validation shares the training mask RNG |
| [Issue 13](ISSUE-13.md) | closed (completed) | Mask RNG is not part of the checkpoint, so a resumed run draws different masks |
| [Issue 14](ISSUE-14.md) | closed (completed) | Performance: Python-loop EMA and a per-forward CPU-to-device mask copy |
| [Issue 15](ISSUE-15.md) | closed (completed) | Stale docstrings and references to gym-CDA docs that are not in this repo |
| [Issue 16](ISSUE-16.md) | closed (completed) | Security hygiene: pretrained rl_module/ is pickle-based; CI workflow has no permissions block |
| [Issue 17](ISSUE-17.md) | closed (completed) | Correct the comments and docs that call the variance hinge "inactive on a healthy encoder" |
| [Issue 18](ISSUE-18.md) | closed (completed) | Add ruff lint and format checks to CI |
| [Issue 19](ISSUE-19.md) | closed (completed) | Install lejepa and scipy only as an optional extra until SIGReg lands |
| [Issue 20](ISSUE-20.md) | closed (completed) | Document that pretrained_encoder_path must be trusted, and give CI a read-only token |
| [Issue 21](ISSUE-21.md) | closed (completed) | Pin CI actions by commit SHA and let Dependabot update them |
| [Issue 22](ISSUE-22.md) | closed (completed) | Decide the variance hinge's target: keep the provisional 0.2, or choose another |
| [Issue 23](ISSUE-23.md) | closed (completed) | Decide whether to keep supporting gym-CDA 2.2 or raise the floor to 2.3 |
| [Issue 24](ISSUE-24.md) | closed (completed) | Decide whether the default wheel should ship I-JEPA's CC BY-NC src package |
| [Issue 25](ISSUE-25.md) | closed (completed) | The variance-hinge gradient test passes with the hinge detached |
| [Issue 26](ISSUE-26.md) | closed (completed) | The eval-determinism test cannot fail: forward_train runs in train mode and dropout is 0 |
| [Issue 27](ISSUE-27.md) | closed (completed) | The lejepa fork tracks __pycache__ files, so an editable install dirties the submodule |
| [Issue 28](ISSUE-28.md) | closed (completed) | Tests of gym-CDA's checkpoint format and fingerprint live only here; move them upstream |
| [PR 29](PR-29.md) | merged | Review and tidy-up: fix two tests that could not fail, prune tests, correct docs, add agent skills |
| [PR 30](PR-30.md) | merged | Bump actions/setup-python from 5.6.0 to 7.1.0 |
| [PR 31](PR-31.md) | merged | Bump actions/checkout from 4.3.1 to 7.0.1 |
| [PR 32](PR-32.md) | merged | Remove three tests that belong to gym-CDA; correct what the docs say CI runs |
| [Issue 33](ISSUE-33.md) | closed (completed) | Docs and comments misstate the hinge's scale, the training changes since 0.1.0, and a metric name |
| [Issue 34](ISSUE-34.md) | closed (completed) | Remove tests that another test implies or that exercise only gym-CDA |
| [Issue 35](ISSUE-35.md) | closed (completed) | pretrain() defaults differ from the CLI's PRETRAIN_DEFAULTS |
| [Issue 36](ISSUE-36.md) | closed (completed) | Nothing checks that the lejepa extra's commit equals the submodule pin |
| [Issue 37](ISSUE-37.md) | closed (completed) | CI installs torch with --extra-index-url, which lets either index serve it |
| [PR 38](PR-38.md) | merged | Prune redundant tests and correct the docs |
| [Issue 39](ISSUE-39.md) | closed (completed) | Supply chain: the gym_continuousDoubleAuction requirement resolves from PyPI, where the name is unclaimed |
| [Issue 40](ISSUE-40.md) | closed (completed) | Decide how to close the gym-CDA dependency-confusion gap (reserve the PyPI name or use a direct reference) |
| [Issue 41](ISSUE-41.md) | closed (completed) | Apply the chosen gym-CDA dependency-confusion mitigation in pyproject and the install docs |
| [PR 42](PR-42.md) | merged | pretrain() defaults from PRETRAIN_DEFAULTS; check the lejepa extra against the submodule pin (#35 #36) |
| [PR 43](PR-43.md) | merged | Point at gym-CDA's repository through a gymcda extra, not its PyPI name (#41) |
| [PR 44](PR-44.md) | merged | gym-CDA floor 2.7, no I-JEPA in the wheel, ruff pin, hinge target 0.2 (#23 #24 #18 #22) |
| [PR 45](PR-45.md) | merged | docs: how cda_rsi has used this package so far |
