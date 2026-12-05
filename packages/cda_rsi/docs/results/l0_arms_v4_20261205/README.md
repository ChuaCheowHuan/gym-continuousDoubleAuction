# L0 arms A3 and A4 under panel version 4 (2026-12-05, Huan's PC)

Evaluator `c5caa23d`. Each arm: 3 seeds x 1M env steps (489 iterations), three seeds at once with
`--speed`, the default GPU learner. `sanity_gate curve --every 1` scored the three kept checkpoints
(392, 441, 489) of `policy_0` and `policy_1`. Look 1 uses iteration 489 (the mean edge score of the
two modules). `curve.md`, `seeds.json` and `seedplan.json` per arm; the per-seed `curve.jsonl` and
`curve.png` stayed on the PC (`rsi_runs\out\p_20261205\l0\`). The A4 warm start cloned the panel
market maker on the GPU: 16,384 steps, category accuracy 0.686 against 0.474 for the majority action.

## A5 (added 2026-12-05)

A5 is A4 plus `step_charge` (gym-CDA 2.7 `step_valuation: "liquidation"` in the no-fundamental
markets). It warm-starts from A4's cloned module, so the per-step charge is the only change from A4.
It ran from gym-CDA 7443119 (PR #408) and cda_rsi e762e6c (PR #51). Seed 1 stopped once at
iteration 154 on a sub-cent NAV conservation gap in an exogenous market (gym-CDA issue #409) and
was resumed from iteration 147. Only `A5/curve.md` is copied here. `seeds.json`, `seedplan.json`,
the per-seed `curve.jsonl` and the cell table `diag\A5_s2_p1.*` stayed on the PC.

Look 1: **fail**. 0 of 3 seeds pass the gate (2 needed). The edge-score mean is +0.0042% (sd
0.0050%; t-test p 0.138). Seed scores at iteration 489: -0.0014%, +0.0079%, +0.0062%.

