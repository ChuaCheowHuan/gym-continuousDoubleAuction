# cda_cbp#24: Remove per-step host syncs from select_and_replace and the AdamGnT allocation per step

- Kind: issue
- State: closed (completed)
- Author: ChuaCheowHuan
- Opened: 2026-11-08T08:20:50Z
- Closed: 2026-11-09T05:39:06Z
- Labels: enhancement, S4-minor, agent
- Original: https://github.com/ChuaCheowHuan/cda_cbp/issues/24

## Description

Part of [cda_cbp#16](ISSUE-16.md). Blocked on the GPU measurement sub-issue of [cda_cbp#16](ISSUE-16.md): do this only if that shows the cost matters.

- In `select_and_replace` (`cda_cbp/cbp.py`), return before `eligible.sum().item()` when `state.accumulator + n_l * replacement_rate < 1` (no replacement is possible this step under any count rule), so the common step does no host sync.
- Wrap or subclass `lop.utils.AdamGnT` so its beta tensors are built once per param group rather than per parameter per step. Keep the `lop` files unchanged (`tests/test_lop.py` checks the bytes) and keep `tests/test_lop_reference.py` green.

## Discussion

### Comment by ChuaCheowHuan, 2026-11-09T05:39:05Z

Implemented on main in 5baae2f and 38ba3a5: CBPAdamGnT keeps the authors' update but builds its beta scalars once per param group, checked against AdamGnT step by step and in the lop reference run. select_and_replace also caches the previous eligible count for arxiv, so the common step advances the counter without eligible.sum().item(); the read moves to the step where a replacement is possible. CI run 42568379256 is green.
