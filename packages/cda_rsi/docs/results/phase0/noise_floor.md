| seed | module | score | sem | at the mark | pass | status |
|---|---|---|---|---|---|---|
| 0 | policy_0 | -21.4906% | 3.2444% | +41.6056% | 0.06 | ok |
| 0 | policy_1 | -23.1313% | 2.5177% | +44.7299% | 0.04 | ok |
| 1 | policy_0 | +1.1016% | 1.1160% | +7.4451% | 0.16 | ok |
| 1 | policy_1 | -21.7069% | 2.3676% | +45.2444% | 0.05 | ok |
| 2 | policy_0 | -25.5923% | 2.8740% | +47.9441% | 0.10 | ok |
| 2 | policy_1 | -22.2772% | 2.8907% | +49.6554% | 0.05 | ok |
| 3 | policy_0 | -2.0773% | 1.7268% | +8.1978% | 0.15 | ok |
| 3 | policy_1 | -19.1510% | 2.5639% | +49.3143% | 0.13 | ok |
| 4 | policy_0 | -3.0177% | 1.9282% | +8.9178% | 0.09 | ok |
| 4 | policy_1 | -1.5430% | 1.7890% | +9.4587% | 0.13 | ok |
| 5 | policy_0 | -21.4063% | 2.8719% | +55.6481% | 0.06 | ok |
| 5 | policy_1 | -19.0998% | 2.8696% | +56.6949% | 0.04 | ok |
| 6 | policy_0 | -25.5669% | 2.2736% | +39.8092% | 0.06 | ok |
| 6 | policy_1 | -24.7633% | 3.0827% | +51.2710% | 0.04 | ok |
| 7 | policy_0 | -18.8191% | 3.6558% | +44.9425% | 0.06 | ok |
| 7 | policy_1 | -2.3991% | 2.0000% | +9.9903% | 0.12 | ok |

runs: 8  (rejected modules: 0)
run score (mean of trainable modules): mean -15.6838%, sd across seeds +8.3052%
evaluation noise of one checkpoint (mean sem): +2.4857%
at the mark instead (gym-CDA's NAV): mean +35.6793%, sd +15.3515%

| gap to detect | gap / sd | candidates tried | seeds per arm |
|---|---|---|---|
| +1.0000% | 0.12 | 1 | 1083 |
| +2.0000% | 0.24 | 1 | 271 |
| +5.0000% | 0.60 | 1 | 44 |
| +4.1526% | 0.50 | 1 | 63 |
| +8.3052% | 1.00 | 1 | 16 |
| +1.0000% | 0.12 | 10 | 1837 |
| +2.0000% | 0.24 | 10 | 460 |
| +5.0000% | 0.60 | 10 | 74 |
| +4.1526% | 0.50 | 10 | 107 |
| +8.3052% | 1.00 | 10 | 27 |

| seeds per arm | candidates tried | smallest detectable gap |
|---|---|---|
| 3 | 1 | +18.9980% |
| 5 | 1 | +14.7158% |
| 8 | 1 | +11.6339% |
| 10 | 1 | +10.4056% |
| 3 | 10 | +24.7421% |
| 5 | 10 | +19.1652% |
| 8 | 10 | +15.1514% |
| 10 | 10 | +13.5518% |

Two-sided test at alpha 0.05, power 0.8, normal approximation; 'candidates tried' divides alpha (Bonferroni, Holm's worst case).
