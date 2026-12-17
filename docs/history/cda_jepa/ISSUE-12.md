# cda_jepa#12: Pretrainer edge cases: --log-every 0 crashes, train_loss is one batch, validation shares the training mask RNG

- Kind: issue
- State: closed (completed)
- Author: ChuaCheowHuan
- Opened: 2026-11-07T08:47:51Z
- Closed: 2026-11-09T04:22:04Z
- Labels: bug, S4-minor, agent
- Original: https://github.com/ChuaCheowHuan/cda_jepa/issues/12

## Description

## Findings (by reading `cda_jepa/pretrain/pretrain.py`)

1. `--log-every 0` raises `ZeroDivisionError` at `step % log_every`. `steps`, `batch_size` and `lr` are not validated either.
2. `report.train_loss` records only the most recent batch's `predict_loss`, while `validation_loss` is a mean over the held-out set, so the two curves are not comparable.
3. `_evaluate` draws masks from the same per-encoder generator as training, so changing `log_every` changes the training masks and therefore the result.
4. `_evaluate` runs in train mode, so with `dropout > 0` validation is measured with dropout on.
5. Each step also runs the full policy pass (trunk with private token, then pool), whose output is discarded: about a third more compute than the objective needs.

## Suggested fix

Validate the CLI arguments. Average the training loss over the logging interval. Give validation its own seeded mask generator (and disable dropout there). Optionally add a forward path that runs only the objective.

## Discussion

### Comment by ChuaCheowHuan, 2026-11-09T04:22:04Z

Fixed in 4a14c46b3981ceefc9ba8210b945f2d4b2bb67ee. Pretrain arguments are validated, 	rain_loss is averaged over the logging interval, validation has its own seeded mask stream with dropout off, and an objective-only forward path skips the discarded policy pass.
