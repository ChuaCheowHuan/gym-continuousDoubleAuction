# cda_jepa#13: Mask RNG is not part of the checkpoint, so a resumed run draws different masks

- Kind: issue
- State: closed (completed)
- Author: ChuaCheowHuan
- Opened: 2026-11-07T08:47:54Z
- Closed: 2026-11-09T05:51:03Z
- Labels: bug, S4-minor, agent
- Original: https://github.com/ChuaCheowHuan/cda_jepa/issues/13

## Description

## What is wrong (by reading)

`TorchJEPAEncoder._mask_rng` creates `_mask_generator` lazily from `torch.initial_seed()` plus the process-global counter `_MASK_STREAMS`, and the generator is not saved in the module state. As a result:

- A run restored from a checkpoint replays mask draws from the start of the stream rather than continuing it, so it is not equivalent to an uninterrupted run.
- The masks depend on how many encoders the process built before this one (env runners, champions, tests), not only on the seed.

## Suggested fix

Store the generator state (`get_state()` / `set_state()`) in the module or learner state. Derive the stream index from something stable, such as the module id, rather than from a process counter.

## Discussion

### Comment by ChuaCheowHuan, 2026-11-09T05:51:02Z

Fixed in f0e43c8595089648aa805c48fcb0386619199e72: the mask stream is seeded from a digest of the encoder's structural settings instead of a process-wide counter, and `_mask_state` still carries the generator state through the checkpoint. Resume continues the stream and build order no longer changes it.
