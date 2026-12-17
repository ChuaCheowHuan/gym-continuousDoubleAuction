# cda_cbp#3: A replacement leaves extra heads (cda-discorl's aux_pi, disco_heads) reading the new unit

- Kind: issue
- State: closed (completed)
- Author: ChuaCheowHuan
- Opened: 2026-10-22T12:04:29Z
- Closed: 2026-10-22T14:09:10Z
- Labels: bug, S3-moderate
- Original: https://github.com/ChuaCheowHuan/cda_cbp/issues/3

## Description

**Severity:** S3 (review finding X1)

`_trunk_head_layers` and `_recurrent_layers` take a trunk's consumers from gym-CDA's `layout.trunk_outputs`, which lists only `pi`/`vf`. `_head_consumers` keeps only the first Linear of each. cda-discorl adds heads that also read the actor embedding (`aux_pi`; `disco_heads`, a ModuleDict of Linears). A replacement therefore zeroes the unit's outgoing column in `pi` but not in those heads, so the fresh random unit reaches their output at once. The utility's sum|w_out| also leaves them out.

**Reproduced:** with policy_prediction on, after one replacement the `aux_pi` column still holds sum|w| = 8.4, and `aux_pi`'s output moves by 0.013.

**Fix:** once gym-CDA's `trunk_outputs` reports declared extra heads (ChuaCheowHuan/gym-continuousDoubleAuction#338), treat every Linear in an extra head that reads the trunk's width as an outgoing consumer: zero it, reset its Adam slots and count it in the utility.
