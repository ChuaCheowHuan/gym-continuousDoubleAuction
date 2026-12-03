# Phase 3b report: architecture search

Noise floor: sigma 2.1% (Phase 0, closed market (placeholder, as Phase 3)).

## Budget

Total 491,520 env steps (PBT's alone); search share 163,840, spent 158,402; rungs at 6,827, 20,480, 61,440; PBT left 6,939 env steps per lineage-generation.

## Trials

| Trial | Method | Architecture | Origin | Rung | Score per rung | Params | s/iter |
|---|---|---|---|---|---|---|---|
| 0 | ppo | mlp(default) | default | 1 | -1.659% / -4.013% | 259,102 | 7.9 |
| 1 | ppo | transformer(d_model=32,ff_dim=128,num_heads=4,num_layers=2,pool=attention,tokenization=level,vf_share_layers=False) | random | 0 | -1.926% | 65,310 | 29.8 |
| 2 | ppo | moe_transformer(aux_loss_coeff=0.04338242525736739,d_model=32,ff_dim=64,num_experts=8,num_heads=4,num_layers=2,top_k=2,vf_share_layers=False) | random | 0 | -3.177% | 167,262 | 100.3 |
| 3 | ppo | lob_cnn(channels=64,level_kernel=5,num_layers=3,out_dim=256,time_kernel=4,vf_share_layers=False) | random | 2 | -1.425% / -1.770% / -2.329% | 886,942 | 20.0 |
| 4 | ppo | transformer(d_model=64,ff_dim=256,num_heads=2,num_layers=2,pool=attention,tokenization=both,vf_share_layers=False) | random | 0 | -2.427% | 245,662 | 102.5 |
| 5 | appo | transformer(d_model=128,ff_dim=256,num_heads=2,num_layers=3,pool=attention,tokenization=both,vf_share_layers=False) | random | 0 | n/a | 951,838 | 10.3 |
| 6 | ppo | mlp(fcnet_activation=relu) | mutation of 0 | 1 | -1.486% / -2.059% | 259,102 | 8.0 |
| 7 | ppo | lob_cnn(channels=64,level_kernel=3,num_layers=1,out_dim=128,time_kernel=1,vf_share_layers=False) | mutation of 6 | 0 | -2.312% | 1,431,198 | 16.1 |
| 8 | ppo | lob_cnn(channels=64,level_kernel=5,num_layers=2,out_dim=256,time_kernel=4,vf_share_layers=False) | mutation of 3 | 0 | -1.700% | 845,854 | 14.4 |
| 9 | ppo | mlp(fcnet_activation=relu) | mutation of 0 | 0 | -1.346% | 259,102 | 8.1 |

## Bottom rung by encoder type

| Type | Mean | SEM | Trials |
|---|---|---|---|
| lob_cnn | -1.812% | +0.262% | 3 |
| mlp | -1.497% | +0.090% | 3 |
| moe_transformer | -3.177% | n/a | 1 |
| transformer | -2.176% | +0.251% | 2 |

## Survivors (seed PBT)

- T3: ppo lob_cnn(channels=64,level_kernel=5,num_layers=3,out_dim=256,time_kernel=4,vf_share_layers=False), rung 2, -2.329%
- T6: ppo mlp(fcnet_activation=relu), rung 1, -2.059%
- T0: ppo mlp(default), rung 1, -4.013%
- T8: ppo lob_cnn(channels=64,level_kernel=5,num_layers=2,out_dim=256,time_kernel=4,vf_share_layers=False), rung 0, -1.700%

## PBT: share of lineages per encoder type

- gen 0: lob_cnn 25%, mlp 75%
- gen 1: lob_cnn 12%, mlp 88%
- gen 2: lob_cnn 12%, mlp 88%
- gen 3: mlp 100%
- gen 4: mlp 100%
- gen 5: mlp 100%

Best lineage: appo mlp(default), -1.251%

## Gate (RQ8) under ppo: passed False

Candidates: mlp = mlp(default); T3 = lob_cnn(channels=64,level_kernel=5,num_layers=3,out_dim=256,time_kernel=4,vf_share_layers=False)
Acceptance corrected for 10 pairs tried.

### At equal env steps

| Candidate | Mean | SEM | Seeds |
|---|---|---|---|
| T3 | -2.927% | +1.091% | 4 |
| mlp | -2.156% | +0.282% | 4 |

| Test | Diff | Wins | p | Accepted |
|---|---|---|---|---|
| T3-mlp | -0.771% | 2/4 | 0.538 | False |

### At equal wall s

| Candidate | Mean | SEM | Seeds |
|---|---|---|---|
| T3 | -3.733% | +1.120% | 4 |
| mlp | -1.694% | +0.532% | 4 |

| Test | Diff | Wins | p | Accepted |
|---|---|---|---|---|
| T3-mlp | -2.040% | 0/4 | 0.170 | False |
