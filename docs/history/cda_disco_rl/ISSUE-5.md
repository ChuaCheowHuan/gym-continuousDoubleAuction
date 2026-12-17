# cda_disco_rl#5: Declare aux_pi and disco_heads as extra trunk heads so Continual Backprop sees them

- Kind: issue
- State: closed (completed)
- Author: ChuaCheowHuan
- Opened: 2026-10-22T12:04:41Z
- Closed: 2026-10-22T14:08:52Z
- Labels: bug, S3-moderate
- Original: https://github.com/ChuaCheowHuan/cda_disco_rl/issues/5

## Description

**Severity:** S3 (review finding X1)

`PolicyPredictionModule.aux_pi` and `Disco103Module.disco_heads` read the actor embedding (the input of `pi`), but gym-CDA's `layout.trunk_outputs` does not know about them. When cda-cbp replaces a unit of that layer, these heads keep reading the new random unit (reproduced: `aux_pi`'s output moves by 0.013 after one replacement).

**Fix:** declare them through the new `extra_trunk_heads` attribute (ChuaCheowHuan/gym-continuousDoubleAuction#338) on the actor trunk, or on the shared `encoder` when `vf_share_layers` is on. cda-cbp then zeroes and counts them (ChuaCheowHuan/cda_cbp, companion issue).
