# cda_cbp#26: Decide: cap the replacement accumulator, or document the burst as intended

- Kind: issue
- State: closed (completed)
- Author: ChuaCheowHuan
- Opened: 2026-11-08T08:21:09Z
- Closed: 2026-12-06T07:38:22Z
- Labels: S4-minor, refactor, req_human
- Original: https://github.com/ChuaCheowHuan/cda_cbp/issues/26

## Description

Part of [cda_cbp#18](ISSUE-18.md).

At high `replacement_rate`, the counter in `select_and_replace` can hold more units than can be replaced:

- `arxiv` / `lop`: the surplus carries over and is spent in one burst as units mature.
- `nature`: one unit per step at most, so whenever `|eligible| * rho > 1` the counter grows without bound.

Nothing changes at the shipped `1e-4`. Decide per rule whether to cap (`min(accumulator, n_eligible)` after the subtraction, or `min(accumulator, 1)` under `nature`) or leave it and say so in `docs/settings.md`. Before changing `lop`, check `lop.algos.gnt.GnT` with `accumulate=True`: that rule exists to match the authors' runs, and `tests/test_lop_reference.py` compares against it.

Once decided, an agent can implement and test it.
