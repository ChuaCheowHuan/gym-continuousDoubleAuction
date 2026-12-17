# cda_cbp#22: Implement the chosen optimiser-ownership rule for configure_optimizers_for_module

- Kind: issue
- State: closed (completed)
- Author: ChuaCheowHuan
- Opened: 2026-11-08T08:20:37Z
- Closed: 2026-11-09T05:39:04Z
- Labels: S4-minor, refactor, agent
- Original: https://github.com/ChuaCheowHuan/cda_cbp/issues/22

## Description

Part of [cda_cbp#15](ISSUE-15.md). Blocked on the decision sub-issue of [cda_cbp#15](ISSUE-15.md).

Implement the option chosen there in `cda_cbp/learner.py` (`CBPLearnerMixin.configure_optimizers_for_module`), with a test that a stand-in base Learner registering a second optimiser is handled as decided (documented, wrapped, or refused), and update `docs/development.md` (the gym-CDA contract section).

## Discussion

### Comment by ChuaCheowHuan, 2026-11-09T05:39:03Z

Implemented on main in 5baae2f: a replacing run calls the base configure_optimizers_for_module, requires exactly one default torch.optim.Adam with one param group, removes it and registers CBPAdamGnT; a second optimizer or param group raises. tests/test_optimizer_ownership.py covers both paths. CI run 42568379256 is green.
