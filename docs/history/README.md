# Merged repositories: history

Four repositories were merged into this one on 2026-12-17, each with its full commit
history, under `packages/<repo>/`:

| Folder | Former repository | Issues and PRs | Commit map |
|---|---|---|---|
| `packages/cda_jepa/` | [ChuaCheowHuan/cda_jepa](https://github.com/ChuaCheowHuan/cda_jepa) | [cda_jepa/](cda_jepa/README.md) | [commit-map.csv](cda_jepa/commit-map.csv) |
| `packages/cda_cbp/` | [ChuaCheowHuan/cda_cbp](https://github.com/ChuaCheowHuan/cda_cbp) | [cda_cbp/](cda_cbp/README.md) | [commit-map.csv](cda_cbp/commit-map.csv) |
| `packages/cda_disco_rl/` | [ChuaCheowHuan/cda_disco_rl](https://github.com/ChuaCheowHuan/cda_disco_rl) | [cda_disco_rl/](cda_disco_rl/README.md) | [commit-map.csv](cda_disco_rl/commit-map.csv) |
| `packages/cda_rsi/` | [ChuaCheowHuan/cda_rsi](https://github.com/ChuaCheowHuan/cda_rsi) | [cda_rsi/](cda_rsi/README.md) | [commit-map.csv](cda_rsi/commit-map.csv) |

How it was done:

- `git filter-repo --to-subdirectory-filter packages/<repo>` on every branch of each repository.
  Authors, dates and file contents are unchanged; commit IDs changed, and
  `commit-map.csv` maps each old ID to its new one. Messages had `#N` rewritten to
  `<repo>#N`, which refers to `docs/history/<repo>/PR-N.md` or `ISSUE-N.md`.
- Each default branch (`main`) was merged with `--allow-unrelated-histories`. Every other
  branch is kept as `<repo>/<branch>`, and tags as `<repo>/<tag>`.
- Submodules are declared in the top-level `.gitmodules`. `packages/cda_disco_rl/third_party/disco_rl`
  stays pinned to a fixed commit of the [ChuaCheowHuan/disco_rl](https://github.com/ChuaCheowHuan/disco_rl)
  fork, which remains its own repository.
- Third-party code and licences: [THIRD_PARTY_NOTICES](../../THIRD_PARTY_NOTICES).
