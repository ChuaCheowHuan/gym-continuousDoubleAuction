# Phase 3b: architecture search

Plan §7.1.1 (RQ8): does a searched encoder beat gym-CDA's default MLP, under the best Phase 3
method, at equal env steps and at equal wall-clock? The search runs inside Phase 3's PBT budget.

Status, 2026-12-01: **built and unit-tested; smoke-checked only.** A tiny search (64-step
episodes, two trials at the bottom rung: the default MLP and a `lob_cnn`) trained both for real
and scored them through the frozen evaluator in 2.5 minutes. Neither the search at the standard
tier, the seeded PBT nor the gate has run, so there is no result yet.

## The space

`cda_rsi/learner/arch.py`, a bounded `SPACE` like `curriculum/regimes.py`. An architecture is
`{"type", "params"}`; `python -m cda_rsi.phase3b space` prints it.

| Type | Searched keys | Source |
|---|---|---|
| `mlp` | `fcnet_hiddens` (64x64 to 512x512, 3 layers), `fcnet_activation`, `vf_share_layers` | gym-CDA's default |
| `transformer` | `d_model`, `num_layers`, `num_heads`, `ff_dim`, `tokenization`, `pool`, `vf_share_layers` | gym-CDA |
| `lstm` | `d_model`, `hidden_dim`, `num_layers`, `max_seq_len`, `vf_share_layers` | gym-CDA |
| `moe_transformer` | `d_model`, `num_layers`, `num_heads`, `ff_dim`, `num_experts`, `top_k`, `aux_loss_coeff`, `vf_share_layers` | gym-CDA |
| `lob_cnn` | `channels`, `num_layers`, `level_kernel`, `time_kernel`, `out_dim`, `vf_share_layers` | this package |
| `jepa` | `d_model`, `num_layers`, `num_heads`, `mask_ratio`, `aux_loss_coeff`, `vf_share_layers`; `--pretrained DIR` starts it from a pretrained encoder | cda_jepa (only if installed) |

A spec block is merged over gym-CDA's own defaults for the type, so an unsearched key keeps its
shipped value. The learning rate is the method's (`lr` is in every arm's space), not the encoder
block's, so PBT still tunes it. The observation (`n_hist`, `book_mode`) is fixed by the
evaluator's protocol. Whether a pair is allowed is gym-CDA's own config check
(`arch.incompatibility`): SAC takes only the MLP, and `lob_cnn` runs under PPO, APPO and IMPALA.

**`lob_cnn`** (`cda_rsi/learner/lob_cnn.py`) is a DeepLOB-style encoder, registered through
gym-CDA's `gym_cda.encoders` entry point and enabled by the `rsi_lob_cnn` extension. Each (snapshot,
level) cell, as gym-CDA's `both` tokenisation gives it, is projected and layer-normalised; then
convolutions along the level axis, one along time, and a flatten that keeps every level's
position, joined with the market scalars and the private block. The plan expected a LOB
convolution to arrive through P4's LLM; it is hand-written here so the search can size it now.
An encoder P4 writes still joins the space the same way (a new type with its own entry point).

## The loop

`cda_rsi/learner/archsearch.py`. Two stages share one budget: the env steps PBT spends alone
(`population x generations x steps_per_gen`, 491,520 at PBT's defaults).

1. **Search** (`phase3b search`). ASHA with `eta` 3 over (method, architecture) pairs, each
   trained from scratch at the standard tier, rungs at 1/9, 1/3 and all of `max_env_steps`
   (6,827, 20,480 and 61,440 env steps). A trial at rung r is promoted when it ranks in the top
   third of the trials scored at r; promotions go first. Trial 0 is the first arm with gym-CDA's
   MLP. The next `evolve_after` (6) trials are random; after that each new trial is a mutation of
   a tournament winner among the 12 newest (regularised evolution): one architecture key, the
   method's settings, or now and then the method or the encoder type. The search stops when the
   next step would pass `search_share` (a third) of the budget.
2. **PBT** (`phase3b pbt`). The best `survivors` (4) replace that many of PBT's random lineages
   (each arm keeps its default lineage), and `steps_per_gen` is cut so search plus PBT spend the
   total. Seeded lineages start from scratch like the rest. An architecture is structural in
   gym-CDA, so exploit copies it with the weights, and explore perturbs only the method's
   settings: architectures compete between lineages, never within one. The report shows the share
   of lineages per encoder type, generation by generation.

Fitness is the evaluator's validation score; a run that broke an invariant or trained on nothing
is unfit and never promoted. Each trial records its parameter count and seconds per iteration
beside its score, so a win bought with compute shows.

## The gate (RQ8)

`phase3b gate --method M` trains gym-CDA's MLP and the best searched architecture that runs under
`M` (`--finalists` for more) on fresh seeds, until each has `--env-steps` and `--wall-s`.
`phase3b score` scores every run at its last checkpoint within each budget, and `phase3b report`
tests each finalist against the MLP with `stats.accept`, corrected for **every pair the search
tried** (the finalist was selected from them on the same validation split). The gate passes only
if it passes at both budgets. The MLP takes Phase 3's tuned settings (`--tune-dir`); a finalist
found under `M` keeps its own.

Not built: the secondary question, whether cda_jepa's probe score predicts which architectures
win.

## Commands

```bash
python -m cda_rsi.phase3b search --arms ppo appo --out runs/p3b --workers 4
python -m cda_rsi.phase3b pbt    --out runs/p3b --workers 4
python -m cda_rsi.phase3b gate   --method ppo --seeds 0 1 2 3 --out runs/p3b --wall-s 900
python -m cda_rsi.phase3b score  --out runs/p3b --workers 4
python -m cda_rsi.phase3b report --out runs/p3b
```

`--set KEY=VALUE` changes the search (`eta`, `rungs`, `max_env_steps`, `search_share`,
`evolve_after`, `tournament`, `aging_window`, `survivors`, `max_trials`, ...); `--pbt-set` changes
the PBT settings the budget is taken from. Every step resumes from its state file.

## Cost (estimate)

At the defaults the search spends 163,840 env steps, about 2.7 standard-tier runs of training,
plus about 2 core-minutes of scoring per module per rung visit (roughly 12 to 16 visits). A
transformer or MoE costs several times an MLP per step; the plan puts those on a local GPU
(§10). Run it as a long run (project rule: in the cloud overnight).

## Run at size, without LSTM (2026-12-02)

The search ran on Huan's PC at the default budget, on evaluator digest 7aae8b36, with
`--types mlp transformer lob_cnn moe_transformer`. LSTM was left out because the evaluator could
not score a stateful module (gym-CDA issue #401, fixed in gym-CDA PR #402; cda_rsi's evaluator
seat still has to pass the recurrent state). The run took 15:21 to 23:15 UTC; one Ray worker hung
at start-up in trial T9 and the search was restarted at 19:25, resuming at T9. The report is
[results/phase3b/phase3b.md](results/phase3b/phase3b.md) ([json](results/phase3b/phase3b.json)).

- **Search:** 10 trials, 158,402 of 163,840 env steps. At the bottom rung the MLP led
  (-1.50% mean over 3 trials), ahead of lob_cnn (-1.81%), transformer (-2.18%) and MoE transformer
  (-3.18%). The transformers and the MoE cost 30 to 100 s per iteration, against 8 s for the MLP.
  The appo transformer (T5) could not be ranked.
- **PBT:** by generation 3 every lineage was an MLP; the best lineage was appo mlp(default),
  -1.25%.
- **Gate (RQ8, ppo, 4 seeds, corrected for 10 pairs, alpha 0.005):** not passed. The finalist,
  lob_cnn T3, scored -0.77 points against the MLP at equal env steps (2/4 wins, p 0.54) and -2.04
  points at equal wall-clock (0/4 wins, p 0.17), being about 2.5 times slower per iteration.

So in this market, at this budget, no architecture beat the plain MLP. The report uses the
placeholder noise floor σ 2.1%. LSTM and JEPA are not in this result.
