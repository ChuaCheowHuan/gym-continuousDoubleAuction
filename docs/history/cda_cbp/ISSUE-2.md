# cda_cbp#2: count_rule "arxiv" adds |eligible|·ρ; arXiv 2108.06325v3 replaces n_l·ρ

- Kind: issue
- State: closed (completed)
- Author: ChuaCheowHuan
- Opened: 2026-10-22T12:04:24Z
- Closed: 2026-10-22T14:09:10Z
- Labels: bug, S3-moderate
- Original: https://github.com/ChuaCheowHuan/cda_cbp/issues/2

## Description

**Severity:** S3 (review of main fc3d7ab, finding C1)

arXiv 2108.06325v3, Algorithms 1 and 2: "Features to replace: n_l ∗ ρ of eligible features with smallest utility", where n_l is the layer's number of features. The text puts it this way: "At every time-step, replacement-rate, ρ, fraction of features are replaced in every layer." `cbp.select_and_replace` instead advances the counter by `n_eligible * replacement_rate` under both rules. That is lop's `GnT` (`lop/algos/gnt.py:145`), not the paper.

**Reproduced:** in a 256-unit layer with 200 mature units, one step adds 0.020 to the counter; the paper's rule adds 0.0256. At the defaults the shortfall is about ρ·m ≈ 1%, and it grows with the maturity threshold. `docs/continual_backprop.md` quotes n_l·ρ, then writes |eligible|·ρ in its pseudocode, and its table calls ρ a fraction of *eligible* units.

**Decision (Huan, 2026-10-22):** follow the paper, and keep lop's form as its own named rule.

**Fix:**
- `arxiv`: c += n_l · ρ while any unit is eligible; replace min(floor(c), |eligible|).
- New `lop`: c += |eligible| · ρ, then floor (today's `arxiv`). `test_lop_reference` moves to it.
- `nature`: unchanged. It also uses |eligible|, which follows lop's own Nature code.
- Docs and settings updated.

A settings block recorded before this change keeps training with the rule it named.
