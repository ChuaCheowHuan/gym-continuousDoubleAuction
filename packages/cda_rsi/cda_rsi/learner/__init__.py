"""Phase 3 (plan §7 P3): the L2 learner level.

- `menu`: the learning methods the loop chooses from, their gym-CDA overrides and search spaces.
- `budget`: equal env steps and equal wall-clock, read from a run's progress log.
- `tune`: the same random-search budget for every method.
- `pbt`: population-based training over the menu; a lineage can switch method by exploiting.
- `learned_rule`: the `rsi_learned_rule` gym-CDA extension, a parametrised PPO objective.
- `meta`: evolution strategies that meta-train that objective in this market.

`cda_rsi.phase3` is the command line. See docs/phase3.md.
"""
