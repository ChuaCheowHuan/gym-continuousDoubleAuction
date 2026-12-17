# cda_jepa#9: mask_axis "level" under tokenization "level" silently becomes a random mask

- Kind: issue
- State: closed (completed)
- Author: ChuaCheowHuan
- Opened: 2026-11-07T08:47:38Z
- Closed: 2026-11-09T04:22:02Z
- Labels: bug, S3-moderate, agent
- Original: https://github.com/ChuaCheowHuan/cda_jepa/issues/9

## Description

## What is wrong (by reading)

`sample_mask` in `cda_jepa/encoder.py` returns a random draw whenever `tokenization != "both"`:

```python
if mask_axis == "random" or not axis_exists or tokenization != "both":
    return draw(num_tokens, count)
```

`level` tokenisation has `k_rows` level tokens plus one global token (gym-CDA `tokenize.token_shape`), so a contiguous depth band is well defined there. `docs/settings.md` explains the fallback as "there is only one snapshot", which is a reason against *time* masks, not level masks, and its own Rules section says only a *missing* axis falls back to random.

As a result, a `(tokenization x mask_axis)` ablation reports "level" results under `level` tokenisation that are really "random" results.

The `axis_exists` expression just above is made redundant by the `tokenization != "both"` condition, which makes the function harder to read.

## Suggested fix

Under `level` tokenisation, mask a contiguous band of the `k_rows` level tokens and keep the global token visible. Alternatively, raise on (or document) the fallback explicitly. Add a test that the level mask under `level` tokenisation is contiguous.

## Discussion

### Comment by ChuaCheowHuan, 2026-11-09T04:22:01Z

Fixed in 4a14c46b3981ceefc9ba8210b945f2d4b2bb67ee. level masking under level tokenisation now hides a contiguous band and keeps the global token visible; missing axes still fall back to random.
