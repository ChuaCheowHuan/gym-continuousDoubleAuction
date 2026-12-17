# PPO network inspection (2026-12-13, PC, read-only)

Run by the PC session at Huan's request (23:39 UTC 12 Dec). Files on the PC:
rsi_runs\out\weights_inspect (inspect_weights.py, side_bias.py, output.txt sha 6baf5b75...,
output_side_bias.txt bbbe689c...). Modules: S4c g8 m1, S2 g9 m2, D9 s0 p0 392, D10 s2 p0 489,
D5 s0 p1 489 (reference). Nets: separate actor/critic, 281 -> 256 -> 256 tanh, 29 outputs.

- Weights healthy: no NaN/inf, max |w| 0.32, norms moved 32-102% from init, no dead units
  (0%), saturation <= 0.4%, no rank collapse.
- The information reaches the network (layer-2 ridge R2 vs next move ~0.25, same as raw obs).
  In the actions, corr(P(buy)-P(sell), next move) is only 0.01-0.08 vs D5 (clone-anchored) 0.31.
  CORRECTION (PC, later message): on the raw logits (buy minus sell) the correlation with the
  next move / fundamental-mid is D5 +0.42/+0.40, D9 +0.25/+0.30, S4c +0.14/+0.03, S2
  +0.09/+0.05, D10 -0.01/+0.01. So D9 learned part of the signal, but a constant buy lean
  (P(buy) 0.73, P(sell) 0.04) swamps it in the actions; only D10 and S2 show next to nothing.
- Two failure modes: never trade (S2 99.9% pass; S4 12/12 modules ~100% pass) or one-sided
  (D10 buys 92% of steps, 1,200 lots; several S3/S4c modules buy, never sell; S4c: 4 of 12 lean to buying >= 10%). D3/D4/D5 buy and sell 2-4% each way.
- Logged entropy hid S2's collapse (7.36 summed over heads while passing 99.8%).
- Value head: explained variance ~0.05 on fresh episodes (0.74-0.97 in training logs);
  settlement dominates reward.
- Inventory nearly invisible: position enters as tanh(pos/1500): 20 lots = 0.013.
- No obs normalisation; 77-96 of 281 features constant.

Suggested for the next RL arm: buy/sell mirror symmetry; smaller action set (target position);
position_scale ~50-100; log category entropy, P(buy), P(sell), direction correlation per
iteration and stop early if it stays < 0.1.
