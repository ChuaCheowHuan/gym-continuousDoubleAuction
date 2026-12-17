# cda_disco_rl: history

`cda_disco_rl` was a separate repository, [ChuaCheowHuan/cda_disco_rl](https://github.com/ChuaCheowHuan/cda_disco_rl), until it was
merged into this one under `packages/cda_disco_rl/` with its full commit history.

- `commit-map.csv`: every original commit ID and the ID it has here (git filter-repo).
  Commit messages had `#N` rewritten to `cda_disco_rl#N`, which refers to the files below.
- One file per issue (`ISSUE-N.md`) and pull request (`PR-N.md`), exported with `gh` on 2026-12-17:
  description, comments, reviews and inline review comments. Links to other issues, PRs and commits
  of the merged repositories point at the exported files and the rewritten commit IDs.

| Item | State | Title |
|---|---|---|
| [PR 1](PR-1.md) | merged | Add cda_discorl, DiscoRL's scale-free mechanisms for gym-CDA's PPO learner |
| [PR 2](PR-2.md) | merged | Import from disco_rl what it provides, and add Disco103 |
| [PR 3](PR-3.md) | merged | Remove env_variety: the market draw is now gym-CDA's market_variety |
| [Issue 4](ISSUE-4.md) | closed (completed) | Importing cda_discorl imports JAX and disco_rl, so every gym-CDA run pays for them |
| [Issue 5](ISSUE-5.md) | closed (completed) | Declare aux_pi and disco_heads as extra trunk heads so Continual Backprop sees them |
| [Issue 6](ISSUE-6.md) | closed (completed) | Pin gym-CDA to the version that carries the API this package uses |
| [PR 7](PR-7.md) | merged | Declare aux_pi and disco_heads for Continual Backprop; require gym-CDA 2.1 |
| [PR 8](PR-8.md) | merged | Docs: changelog for #7, Disco103 metrics, development notes |
| [PR 9](PR-9.md) | merged | Docs: components on one page, a short README with a fit diagram |
| [Issue 10](ISSUE-10.md) | closed (completed) | Disco103 drops PPO's KL penalty on the continuous size component |
| [Issue 11](ISSUE-11.md) | closed (completed) | Disco103's value targets use discount 0.997 while the run's gamma is 0.999 |
| [Issue 12](ISSUE-12.md) | closed (completed) | validate accepts a repeated module id, which updates value_norm and Disco103 state twice per batch |
| [Issue 13](ISSUE-13.md) | closed (completed) | validate raises a bare TypeError for wrongly typed numbers, and its "not built" check is dead code |
| [Issue 14](ISSUE-14.md) | closed (completed) | ema_update_ pairs target and online parameters with a non-strict zip |
| [Issue 15](ISSUE-15.md) | closed (duplicate) | Disco103 depends on private attributes of Ray, disco_rl and gym-CDA |
| [Issue 16](ISSUE-16.md) | closed (completed) | Assert that Disco103's episode lengths match the batch rows |
| [Issue 17](ISSUE-17.md) | closed (completed) | Target networks keep units that Continual Backprop has reset in the online network |
| [Issue 18](ISSUE-18.md) | closed (completed) | Performance: unjitted Disco103 meta-net, per-call JAX work in value_norm, extra forward pass in policy_prediction |
| [Issue 19](ISSUE-19.md) | closed (completed) | Test gaps: component combinations, remote runners and learners, LSTM encoders |
| [Issue 20](ISSUE-20.md) | closed (completed) | CI: add a permissions block and pin the JAX stack and gym-CDA ref for reproducible runs |
| [Issue 21](ISSUE-21.md) | closed (completed) | CI runs no lint or format check, though docs/development.md sets the style |
| [Issue 22](ISSUE-22.md) | closed (completed) | Decide whether Disco103 keeps the published discount 0.997 or uses the run's gamma |
| [Issue 23](ISSUE-23.md) | closed (completed) | Apply the Disco103 discount decision in code or docs |
| [Issue 24](ISSUE-24.md) | closed (completed) | Stop reading Ray's private _original_struct in Disco103's size loss |
| [Issue 25](ISSUE-25.md) | closed (completed) | Build Disco103's EMA states without the rule's private _adv_ema and _td_ema |
| [Issue 26](ISSUE-26.md) | closed (completed) | Decide whether gym-CDA makes moe_learner._collect part of the extension contract |
| [Issue 27](ISSUE-27.md) | closed (completed) | Measure how stale target copies affect units Continual Backprop resets |
| [Issue 28](ISSUE-28.md) | closed (completed) | Decide how target copies should follow Continual Backprop resets |
| [Issue 29](ISSUE-29.md) | closed (completed) | Jit Disco103's meta-network unroll |
| [Issue 30](ISSUE-30.md) | closed (completed) | Cache value_norm's (mean, std) instead of recomputing them in JAX on every call |
| [Issue 31](ISSUE-31.md) | closed (completed) | Compute policy_prediction's next-step logits once per batch |
| [PR 32](PR-32.md) | merged | Tidy: faster test suite, CLAUDE.md and project skills, doc fixes |
| [PR 33](PR-33.md) | merged | Fix the open bug issues: strict validation and PPO's KL penalty on size (#10, #12, #13) |
| [PR 34](PR-34.md) | merged | Perf, private APIs, tests and docs: issues 14, 16, 18, 19, 23, 24, 25, 27, 29, 30, 31 |
| [Issue 35](ISSUE-35.md) | closed (completed) | CI: the workflow uses actions by mutable tag, has no job timeout and no Dependabot |
| [Issue 36](ISSUE-36.md) | closed (completed) | Add a Dependabot config for github-actions and a test that the workflow is pinned |
| [Issue 37](ISSUE-37.md) | closed (completed) | Push the workflow patch: pin both actions to SHAs and add a job timeout (needs the workflow scope) |
| [PR 38](PR-38.md) | merged | Docs: what CI runs, and the suite's current size |
| [Issue 39](ISSUE-39.md) | closed (completed) | init_weights_from leaves the target_policy and disco103 EMA copies at random weights |
| [Issue 40](ISSUE-40.md) | closed (completed) | Supply chain: the gym_continuousDoubleAuction requirement resolves from PyPI, where the name is unclaimed |
| [Issue 41](ISSUE-41.md) | closed (completed) | Decide how to close the gym-CDA dependency-confusion gap (reserve the PyPI name or use a direct reference) |
| [Issue 42](ISSUE-42.md) | closed (completed) | Apply the chosen gym-CDA dependency-confusion mitigation in pyproject and the install docs |
| [Issue 43](ISSUE-43.md) | closed (completed) | Remove config.BUILT: every component has landed, so the check is dead code |
| [Issue 44](ISSUE-44.md) | closed (completed) | Tests: redundant and trivial checks, and one Algorithm build too many |
| [Issue 45](ISSUE-45.md) | closed (completed) | Docs: label name, issue-type how-to, the --set claim, suite size |
| [PR 46](PR-46.md) | merged | Trim redundant tests and fix stale docs |
| [PR 47](PR-47.md) | merged | Warm start resets the EMA copies, remove config.BUILT, Dependabot and CI test (#39 #43 #36) |
| [PR 48](PR-48.md) | closed | Bump actions/checkout from 4 to 7 |
| [PR 49](PR-49.md) | closed | Bump actions/setup-python from 5 to 7 |
| [PR 50](PR-50.md) | merged | CI test: drop the xfail marks now that the workflow is pinned (#37) |
| [PR 51](PR-51.md) | merged | Point at gym-CDA's repository through a gymcda extra, not its PyPI name (#42) |
| [PR 52](PR-52.md) | merged | Public MoE-stats helper (#26); document target copies with CBP (#28) |
| [Issue 53](ISSUE-53.md) | open | test_cbp_targets: 'catches up' test depends on the random stream (fails on Ray 2.57.2 in the full suite) |
| [PR 54](PR-54.md) | merged | docs: how cda_rsi has used this package so far |
