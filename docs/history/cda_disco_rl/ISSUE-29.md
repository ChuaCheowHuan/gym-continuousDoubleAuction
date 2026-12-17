# cda_disco_rl#29: Jit Disco103's meta-network unroll

- Kind: issue
- State: closed (completed)
- Author: ChuaCheowHuan
- Opened: 2026-11-08T10:59:47Z
- Closed: 2026-11-09T05:35:10Z
- Labels: enhancement, S4-minor, agent
- Original: https://github.com/ChuaCheowHuan/cda_disco_rl/issues/29

## Description

Part of [cda_disco_rl#18](ISSUE-18.md), item 1.

`Bridge._unroll` (`cda_discorl/disco103/bridge.py`) runs eagerly, because under `jit` a tracer fails the meta-net's `isinstance(logits, chex.Array)` check. Try `jax.jit` with chex's assertions disabled, or jit only the parts that trace. Measure before and after with one `Bridge.targets` call on a 512 x 4 rollout, and report the times in the PR. The fork must stay unedited.
