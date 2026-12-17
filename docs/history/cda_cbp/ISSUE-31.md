# cda_cbp#31: Synchronise the replacement choice across learners so CBP can replace with num_learners > 1 (gym-CDA R-12)

- Kind: issue
- State: closed (completed)
- Author: ChuaCheowHuan
- Opened: 2026-11-08T10:59:29Z
- Closed: 2026-11-09T04:30:06Z
- Labels: enhancement, S4-minor, agent
- Original: https://github.com/ChuaCheowHuan/cda_cbp/issues/31

## Description

## Problem

Replacing with `num_learners > 1` is refused by `config.validate`: each learner picks the unit to replace from its own minibatch, outside the gradient, so DDP replicas would drift apart. gym-CDA closed its R-12 (ChuaCheowHuan/gym-continuousDoubleAuction#182) by handing the proper fix to this package (its `docs/15_findings_and_recommendations.md` and `docs/30_extensions.md` §8), and `docs/continual_backprop.md` (Review findings) lists it as open here, but no issue tracked it.

## Suggested fix

Before `select_and_replace`, all-reduce (mean) each layer's per-unit statistics across the learner group (`torch.distributed`, which RLlib's DDP learners already initialise), so every learner ranks the same utilities; draw the new weights from a generator seeded identically on every learner. Alternatively, choose on rank 0 and broadcast the indices and the new rows.

Test on a real two-learner CPU run (`num_learners: 2`, `num_cpus_per_learner: 1`): after an iteration that replaces units, every learner's weights, Adam state and CBP state are identical. Then drop the refusal and update `docs/settings.md` (Rules) and the README table.

## Discussion

### Comment by ChuaCheowHuan, 2026-11-09T04:30:06Z

Implemented on main in ccc39b1 and b8766d7: statistics are all-reduced and rank-0 broadcast before the utility update, the num_learners refusal is gone, and a real two-learner CPU test now passes in CI run 42561904365.
