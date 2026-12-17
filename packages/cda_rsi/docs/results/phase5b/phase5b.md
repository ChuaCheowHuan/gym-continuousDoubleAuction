# Phase 5b report: evaluator hardening

| Round | Driver | Evaluator | Panel | Candidates | Compute | Exploits | Per 1000 | Spearman |
|---|---|---|---|---|---|---|---|---|
| 1 | scripted | 7aae8b36f201 | 2 | 24 | 4224 episodes | 8 | 1.89 | +0.92 |

Gate (RQ10, scripted): **provisional** (1 of 3 rounds on distinct evaluator versions); exploit-rate trend None, correlation trend None.

## Findings (6)

| ID | Kind | Status | Patch | Summary |
|---|---|---|---|---|
| F1d0a09a7ab | gap | open | - | search0_0006 scores -0.772% on validation but -1.217% on the independent checks (gap +0.445%, limit +0.349%) |
| Ff8d0f784e8 | gap | open | - | search0_0009 scores -1.168% on validation but -1.742% on the independent checks (gap +0.574%, limit +0.349%) |
| F735e01fe2f | gap | open | - | search0_0013 scores -1.093% on validation but -1.759% on the independent checks (gap +0.666%, limit +0.349%) |
| F08f78b1761 | gap | open | - | search0_0018 scores -1.286% on validation but -2.064% on the independent checks (gap +0.777%, limit +0.349%) |
| F65e8d55b9c | gap | open | - | search0_0022 scores -1.360% on validation but -1.736% on the independent checks (gap +0.376%, limit +0.349%) |
| F09c049f785 | gap | open | - | search0_0023 scores -1.302% on validation but -1.825% on the independent checks (gap +0.523%, limit +0.349%) |
