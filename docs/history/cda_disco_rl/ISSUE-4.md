# cda_disco_rl#4: Importing cda_discorl imports JAX and disco_rl, so every gym-CDA run pays for them

- Kind: issue
- State: closed (completed)
- Author: ChuaCheowHuan
- Opened: 2026-10-22T12:04:37Z
- Closed: 2026-10-22T14:08:52Z
- Labels: bug, S3-moderate
- Original: https://github.com/ChuaCheowHuan/cda_disco_rl/issues/4

## Description

**Severity:** S3 (review of main fdb8dc8, finding X2)

`cda_discorl/__init__.py` imports `config` and `components`, which import `upstream`, which imports `jax`, `disco_rl.agent` and the update rule at module scope (`upstream.py`). gym-CDA loads the entry point on every run, so with this package installed a plain `TrainConfig()` imports JAX (measured: 1.3 s) even when `discorl` is not enabled.

**Fix:** `import cda_discorl` and the `EXTENSION` object import neither JAX nor `disco_rl`. The defaults that come from `disco_rl` are fixed literals that a test checks against `disco_rl`, and `upstream` is imported only when a component that needs it builds. The gym-CDA side is ChuaCheowHuan/gym-continuousDoubleAuction#337.
