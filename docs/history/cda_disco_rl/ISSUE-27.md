# cda_disco_rl#27: Measure how stale target copies affect units Continual Backprop resets

- Kind: issue
- State: closed (completed)
- Author: ChuaCheowHuan
- Opened: 2026-11-08T10:59:40Z
- Closed: 2026-11-09T05:35:15Z
- Labels: S4-minor, test-gap, agent
- Original: https://github.com/ChuaCheowHuan/cda_disco_rl/issues/27

## Description

Part of [cda_disco_rl#17](ISSUE-17.md).

Add a real run with cda-cbp and `target_policy` enabled together (and a second one with `disco103`). Force one CBP replacement and record, for the replaced unit, its online weights, its target copy's weights, and `discorl_target_kl` over the next 20 optimiser steps. The result gives the size of the effect for the design decision in the sibling sub-issue. The test should skip when cda-cbp is not installed.
