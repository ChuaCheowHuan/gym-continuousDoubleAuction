# cda_rsi#3: Plan: algorithm choice at L0, compute options, LLMs, IBKR and the trading-system goal

- Kind: pull request
- State: merged
- Author: ChuaCheowHuan
- Opened: 2026-11-30T03:16:27Z
- Closed: 2026-11-30T04:51:07Z
- Merged: 2026-11-30T04:51:07Z by ChuaCheowHuan
- Branches: `claude/project-thread-qq7wz3` into `main`
- Merge commit: [9d7217b61255](https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction/commit/9d7217b6125508dca386eed044bb19443c006ef6) (was 2df4b68784a2)
- Changes: +154 -34 in 1 files
- Original: https://github.com/ChuaCheowHuan/cda_rsi/pull/3

## Description

<!-- claude-projects-attribution: {"github_login":"ChuaCheowHuan"} -->
_Requested by **Huan** · [project thread](https://claude.ai/code/project/chan_016o9a7fmGusyW7okpD3NK3A?thread=cmsg_016o9a7fmGusyW7okpD3NK3ALoMUK8fiNz3KPN1az17sY9)_

## Summary

Three commits to `docs/RSI_RESEARCH_PLAN.md`.

**1. The L0 algorithm becomes a choice (§2.1).** L2 picks from a menu (PPO, APPO/IMPALA, an off-policy method, learned update rules). L3 can invent a new algorithm as an extension. Methods are compared at equal steps, wall-clock and tuning budget. Mixed-method leagues are built from frozen cross-run snapshots. gym-CDA needs an `algorithm` key, scheduled in P3.

**2. Huan's scoping decisions.**
- **Compute (§10):** local CPU, local GPU and cloud GPU options, with a table of what each phase needs.
- **LLMs in L3 (§5.1):** Claude Code on the Pro subscription is the "architect"; DeepSeek is the high-volume "mutator".
- **Live testing (§11):** crypto feeds for replay and shadow testing, and the IBKR paper account for paper trading. No real-money pilot.
- **Goal:** a working trading system plus personal exploration (new P7 and §11.7).

**3. Follow-ups.**
- **Claude Pro limit:** when it is hit, runs pause and resume at the quota reset. There is no paid-API fallback.
- **`dsh`:** described as DeepSeek Harness (deepseek-ai/deepseek-harness, MIT, developer preview). Its README documents only a web UI, so the mutator has two drivers: `dsh` once a scriptable mode is confirmed, and a plain DeepSeek API client as the default. The `dsh` version is pinned.
- **IBKR market data is optional.** It goes behind a pluggable market-data source. Crypto feeds are the default for every stage, and IBKR depth can be added later without other changes.
- Fixes a broken table row in §11.3.

Docs only.

🤖 Generated with [Claude Code](https://claude.com/claude-code)

https://claude.ai/code/session_015RXJGeQFcWosTrcb1LiLcU

## Commits

- [27ddc5906878](https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction/commit/27ddc5906878e8774af2cc9d1f7fc9cef4ed06bb) Plan: let the loop choose and invent the L0 algorithm (Claude, 2026-11-30T03:16:14Z)
- [442e902d736c](https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction/commit/442e902d736c20fb2bfc000a6008295d4c5b0b51) Plan: compute options, the LLMs for L3, IBKR paper trading, the trading-system goal (Claude, 2026-11-30T04:27:30Z)
- [293bb1dbcc23](https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction/commit/293bb1dbcc23e58dfe9527896c42434723787786) Plan: runs pause at the Claude Pro limit, dsh described, IBKR data optional (Claude, 2026-11-30T04:42:33Z)
