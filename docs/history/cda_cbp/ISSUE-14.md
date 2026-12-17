# cda_cbp#14: Resume is not reproducible: CBP's RNG and update counter are not checkpointed

- Kind: issue
- State: closed (completed)
- Author: ChuaCheowHuan
- Opened: 2026-11-07T08:47:46Z
- Closed: 2026-11-09T04:29:46Z
- Labels: bug, S4-minor, agent
- Original: https://github.com/ChuaCheowHuan/cda_cbp/issues/14

## Description

## Problem

`CBPLearnerMixin.build()` (`cda_cbp/learner.py`) seeds `_cbp_generator` from `config.seed`, and `get_state` saves only the per-layer `CBPLayerState`. After a restore, the generator starts again from the seed, so the units drawn after the resume differ from the ones an uninterrupted run would draw. `_cbp_updates` is not saved either, so the `metrics_every_n_updates` cadence restarts from 0.

This was found by reading the code: `get_state` writes only `state[CBP_STATE] = {module_id: {layer: layer_state.get_state()}}`.

## Suggested fix

Add `self._cbp_generator.get_state()` and `self._cbp_updates` to the `CBP_STATE` block, and restore them in `set_state`. Keep tolerating checkpoints that lack them. Add a test that checks a resumed run picks the same replacement indices as a run that was never interrupted.

## Discussion

### Comment by ChuaCheowHuan, 2026-11-09T04:29:45Z

Fixed on main in ccc39b1: the generator state and update counter ride in CBP_STATE meta and are restored, with a real save/restore test and a resumed-replacement test.
