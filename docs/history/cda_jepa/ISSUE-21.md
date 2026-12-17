# cda_jepa#21: Pin CI actions by commit SHA and let Dependabot update them

- Kind: issue
- State: closed (completed)
- Author: ChuaCheowHuan
- Opened: 2026-11-08T10:55:45Z
- Closed: 2026-11-09T04:21:48Z
- Labels: S4-minor, agent
- Original: https://github.com/ChuaCheowHuan/cda_jepa/issues/21

## Description

Part of [cda_jepa#16](ISSUE-16.md). `actions/checkout@v4` and `actions/setup-python@v5` are pinned by tag, which the action owner can move. Pin each to a full commit SHA (with the tag as a comment) and add `.github/dependabot.yml` with the `github-actions` ecosystem so the pins stay current.

## Discussion

### Comment by ChuaCheowHuan, 2026-11-09T04:21:47Z

Fixed in 4a14c46b3981ceefc9ba8210b945f2d4b2bb67ee. ^Gctions/checkout and ^Gctions/setup-python are pinned to commit SHAs and .github/dependabot.yml keeps them current.
