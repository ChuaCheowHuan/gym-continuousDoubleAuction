| seed | module | score | sem | at the mark | pass | status |
|---|---|---|---|---|---|---|
| 0 | policy_0 | -0.2632% | 0.0344% | -0.0859% | 0.00 | ok |
| 0 | policy_1 | -0.1134% | 0.0240% | -0.0125% | 0.00 | ok |
| 1 | policy_0 | -0.0811% | 0.0187% | -0.0017% | 0.00 | ok |
| 1 | policy_1 | -0.4525% | 0.0935% | +0.0370% | 0.00 | ok |
| 2 | policy_0 | -0.0519% | 0.0090% | -0.0113% | 0.00 | ok |
| 2 | policy_1 | -0.0112% | 0.0040% | +0.0017% | 0.00 | ok |

runs: 3  (rejected modules: 0)
run score (mean of trainable modules): mean -0.1622%, sd across seeds +0.1198%
evaluation noise of one checkpoint (mean sem): +0.0306%
at the mark instead (gym-CDA's NAV): mean -0.0121%, sd +0.0340%

| gap to detect | gap / sd | candidates tried | seeds per arm |
|---|---|---|---|
| +1.0000% | 8.35 | 1 | 2 |
| +2.0000% | 16.69 | 1 | 2 |
| +5.0000% | 41.74 | 1 | 2 |
| +0.0599% | 0.50 | 1 | 63 |
| +0.1198% | 1.00 | 1 | 16 |
| +1.0000% | 8.35 | 10 | 2 |
| +2.0000% | 16.69 | 10 | 2 |
| +5.0000% | 41.74 | 10 | 2 |
| +0.0599% | 0.50 | 10 | 107 |
| +0.1198% | 1.00 | 10 | 27 |

| seeds per arm | candidates tried | smallest detectable gap |
|---|---|---|
| 3 | 1 | +0.2740% |
| 5 | 1 | +0.2123% |
| 8 | 1 | +0.1678% |
| 10 | 1 | +0.1501% |
| 3 | 10 | +0.3569% |
| 5 | 10 | +0.2765% |
| 8 | 10 | +0.2186% |
| 10 | 10 | +0.1955% |

Two-sided test at alpha 0.05, power 0.8, normal approximation; 'candidates tried' divides alpha (Bonferroni, Holm's worst case).
