# cda_disco_rl#31: Compute policy_prediction's next-step logits once per batch

- Kind: issue
- State: closed (completed)
- Author: ChuaCheowHuan
- Opened: 2026-11-08T10:59:54Z
- Closed: 2026-11-09T05:35:11Z
- Labels: enhancement, S4-minor, agent
- Original: https://github.com/ChuaCheowHuan/cda_disco_rl/issues/31

## Description

Part of [cda_disco_rl#18](ISSUE-18.md), item 3.

`PolicyPredictionLearner._policy_value_loss` runs `module._forward` on `NEXT_OBS` for every minibatch of every epoch. Compute the next-step logits once per update batch in a connector piece after GAE, as `Disco103Targets` does, and read them per row in the loss. They then become a pre-update target, which matches DiscoRL. Note the change in the changelog, because it changes what the loss trains toward when `num_epochs > 1`.
