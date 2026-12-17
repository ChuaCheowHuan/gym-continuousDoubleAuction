# cda_jepa#4: jepa_latent_std cannot detect a collapse: it measures spread across masked positions, not across observations

- Kind: issue
- State: closed (completed)
- Author: ChuaCheowHuan
- Opened: 2026-11-07T08:47:01Z
- Closed: 2026-11-09T04:21:53Z
- Labels: bug, S2-major, agent
- Original: https://github.com/ChuaCheowHuan/cda_jepa/issues/4

## Description

## What is wrong

`_jepa_loss` (`cda_jepa/encoder.py`, around line 735) computes

```python
flat = online.reshape(-1, online.shape[-1])   # (B * M, D)
std = flat.std(dim=0).mean()
```

over **batch x masked positions**. The predictor adds a learned time and level embedding to every masked slot, so the rows differ by *position* even when they do not differ by *observation*. The statistic mostly measures positional spread.

## Reproduced

On a freshly built default encoder (gym-CDA master, torch 2.13, Ray 2.56.1):

| Input | `latent_std` |
|---|---|
| 64 random observations | 0.882 |
| 64 **identical** observations | 0.870 |
| Online trunk blind to its input (`trunk.project.weight.zero_()`) | 0.876 |

## Consequences

- A total collapse reads as healthy, so the Learner metric `jepa_latent_std` (README: "watch `jepa_latent_std`") gives no warning.
- `PretrainReport.usable` (`latent_std >= 0.1`) would save a collapsed pretrained encoder under a valid fingerprint.
- The variance hinge built from the same number can be satisfied by the predictor's position embeddings alone, so it does not force the trunk to keep any per-observation information.

`tests/test_encoder.py::test_collapse_is_visible_in_latent_std` forces collapse by zeroing *every* predictor parameter, position embeddings included. That removes the positional variation too, so the test passes. A realistic collapse (the trunk ignores its input) is untested.

## Suggested fix

Take the spread across the batch **per masked position**: `online` is `(B, M, D)`, so take `std(dim=0)` and then the mean over M and D. Alternatively, use a pooled per-observation latent. Add regression tests with identical observations and with a blind trunk.

## Discussion

### Comment by ChuaCheowHuan, 2026-11-09T04:21:52Z

Fixed in 4a14c46b3981ceefc9ba8210b945f2d4b2bb67ee. jepa_latent_std and jepa_offdiag_cov now measure across the batch at each masked position; identical-observation and blind-trunk regression tests added. The hinge target was provisionally retuned to 0.2; the [cda_jepa#22](ISSUE-22.md) decision remains separate.
