# History

Records of what this repository used to hold, kept where current documents link to them.

| Folder | What it holds |
|---|---|
| [rllib/](rllib/MOVED.md) | `MOVED.md`: where every file of the RLlib implementation went, when it was deprecated and then deleted (issue #553; the code is at the tag `rllib-final`) |
| `visualization-snapshots/` | Chart images from the RLlib implementation's runs, which the changelog links to |

## The merged repositories

Four repositories were merged into this one on 2026-12-17, each with its full commit history, under
`packages/<repo>/`: [cda_jepa](https://github.com/ChuaCheowHuan/cda_jepa),
[cda_cbp](https://github.com/ChuaCheowHuan/cda_cbp),
[cda_disco_rl](https://github.com/ChuaCheowHuan/cda_disco_rl) and
[cda_rsi](https://github.com/ChuaCheowHuan/cda_rsi). The packages were removed on 2026-12-21.

Their exported issues and PRs, and each one's `commit-map.csv` (every old commit ID mapped to its new
one), were under `docs/history/<repo>/` until 2026-12-26 ([17 §239](../17_changelog.md)). They are at the
tag `rllib-final`, under the same paths. A commit message that says `<repo>#N` refers to `PR-N.md` or
`ISSUE-N.md` there.

The merge used `git filter-repo --to-subdirectory-filter packages/<repo>` on every branch of each
repository, so authors, dates and file contents are unchanged and commit IDs changed. Each default branch
was merged with `--allow-unrelated-histories`.
