# Phase 3: the L2 learner

Plan §7 P3 and §2.1: the level above the curriculum chooses the *learning method* L0 trains with.
The gate is RQ3: does the best method on the menu beat tuned PPO at equal compute?

Status, 2026-11-30: **built and smoke-tested; no comparison has been run.** This page describes
the machinery and how to run it. Results will be added as a new section.

## What gym-CDA needed (gym-CDA 2.4, PR #385)

- An `algorithm` config key, default `ppo`, so existing configs and checkpoints behave as before.
  `appo` and `impala` build RLlib's `APPOConfig` / `IMPALAConfig` with gym-CDA's own Learners
  (`train/model/vtrace_learner.py`): the same MoE loss and the same `_policy_value_loss` seam, so
  extensions keep working. Per-algorithm settings go in `algorithm_settings.<name>` and are
  checked against the algorithm's own `training()` signature.
- `init_weights_from`: start a fresh run from another run's module weights. A restore keeps the
  checkpoint's config, so this is how PBT gives a child its parent's weights with new settings,
  and how the mixed league trains each arm on from its own weights.
- An extension declares the algorithms it supports (`Extension.algorithms`, default PPO only);
  gym-CDA refuses an extension under an algorithm it does not list. `rsi_curriculum` and
  cda_cbp list all three (cda_cbp PR #36); cda_disco_rl, written for PPO, stays PPO-only.
- The checkpoint fingerprint includes the algorithm, so an APPO checkpoint does not restore as
  PPO.

gym-CDA's docs/32_algorithms.md is the reference for these.

## The menu (`cda_rsi/learner/menu.py`)

`python -m cda_rsi.phase3 menu` lists it. Every arm trains in Phase 1's exogenous market,
settled at the fundamental, with the same batch size.

| Arm | Method | Tuned |
|---|---|---|
| `ppo` | gym-CDA's PPO, the baseline | lr, entropy, epochs |
| `appo` | APPO: V-trace, target network, RLlib's default circular buffer | lr, entropy, clip |
| `appo_replay` | APPO reusing more old data (32 batches × 4 passes): the off-policy entry | lr, entropy, buffer size and passes |
| `impala` | IMPALA: V-trace actor-critic | lr, entropy, value coefficient |
| `ppo_discorl` | PPO with cda_disco_rl's target policy, advantage EMA and value normalisation | lr, entropy |
| `disco103` | DeepMind's frozen meta-learned rule (cda_disco_rl, experimental) | lr |
| `ppo_cbp`, `appo_cbp` | PPO / APPO with Continual Backprop (cda_cbp) | lr, entropy, replacement rate |
| `learned_rule` | PPO with a policy objective meta-trained in this market | lr, entropy |
| `sac` | gym-CDA's hybrid-action SAC (gym-CDA 2.5): a 100k-step replay buffer, twin critics | lr, tau, alpha lr |

Arms whose package is not installed, or whose algorithm the installed gym-CDA lacks, are
refused by name. **The off-policy entries:** `appo_replay` reuses recent batches with V-trace;
`sac` is a true replay method. RLlib's own SAC and DQN do not take gym-CDA's action space (a
continuous `size` head next to discrete ones), so gym-CDA 2.5 adds a hybrid-action SAC
(gym-CDA PR #387): straight-through Gumbel-softmax for the discrete heads, a squashed Gaussian
for `size`. The `sac` arm starts from gym-CDA's shipped `algorithm_settings.sac` block, so its
multi-agent replay buffer is kept when a trial sets `tau` or `alpha_lr`.

## Equal compute (`learner/budget.py`)

Methods sample different amounts per iteration and run at different speeds, so iterations are
not a fair unit. Every run is trained in chunks, restored between them, until it has sampled
`--env-steps` and, if given, trained `--wall-s` seconds, with a checkpoint every iteration.
`score` takes each run's last checkpoint within each budget, so the report compares arms at
equal env steps and at equal wall-clock. Wall-clock is the sum of `time_this_iter_s`, which
leaves out start-up and restores. Each checkpoint also records the module steps trained so far:
`tune` never picks a trial that trained on nothing, PBT ranks such a generation as unfit so
exploit never copies it, and the report lists, per budget, the runs
scored on their initial weights. Tuning is equal too: `tune` gives every arm the same number
of random-search trials, trial 0 being its defaults.

## Searching the menu

- **PBT (`learner/pbt.py`).** A population of lineages over the menu, each trained for a
  generation and scored by the frozen evaluator. The bottom quarter copies a top-quarter
  lineage's method and weights (`init_weights_from`) and perturbs its settings (×1.2 or ÷1.2, or
  a neighbouring choice), or resamples them. A child always takes its parent's method, so weights
  are never copied across algorithms. The report shows each method's share of the population by
  generation.
- **The learned rule (`learner/learned_rule.py`, `learner/meta.py`).** A gym-CDA extension that
  replaces PPO's policy term with a weighted sum of six features of the ratio and advantage
  (`ratio_adv`, `clipped_adv`, `ppo`, `log_ratio_adv`, `trust_region`, `log_ratio_sq`). Weights
  `[0, 0, 1, 0, 0, 0]` are PPO's objective exactly. `meta` meta-trains the weights with
  OpenAI-ES (antithetic pairs, centred ranks), starting at PPO; a candidate's fitness is the
  frozen evaluator's score of agents trained with it for a short lifetime. A candidate that
  breaks an invariant ranks lowest. This is the CPU-sized end of RQ3's learned rule; a learned
  optimiser is cloud-GPU work (plan §10).

## Mixed-method leagues (`learner/league.py`)

1. `league build`: the final modules of every arm's comparison runs form one population and play
   Phase 2's meta-game against each other. The member matrix is averaged into a method-by-method
   matrix, and its max-entropy Nash says which method's agents hold up against the others.
2. `league train`: each arm trains on from its own weights with the `rsi_curriculum` extension,
   its opponent seats drawn from the mixed population by the member Nash. Phase 2's wrapper
   already loads any run's module as a frozen opponent, which is the "snapshot as an opponent"
   the plan asked of gym-CDA; it needed no further change.

## Running it

```bash
python -m cda_rsi.phase3 menu
python -m cda_rsi.phase3 tune   --arms ppo appo appo_replay impala --trials 8 --out runs/p3
python -m cda_rsi.phase3 meta   --out runs/p3
python -m cda_rsi.phase3 run    --arms ppo appo appo_replay impala learned_rule \
    --seeds 0 1 2 3 --env-steps 61440 --wall-s 900 --out runs/p3
python -m cda_rsi.phase3 score  --out runs/p3 --workers 4
python -m cda_rsi.phase3 pbt    --arms ppo appo appo_replay impala --out runs/p3
python -m cda_rsi.phase3 league build --out runs/p3 --workers 4
python -m cda_rsi.phase3 league train --out runs/p3
python -m cda_rsi.phase3 report --out runs/p3
```

Without `--arms`, a command takes the default menu (plan §7.2, 2026-12-04): `ppo`, `ppo_cbp`,
`ppo_discorl` and `sac`, those installed. APPO, `appo_replay`, `appo_cbp` and IMPALA left the
default because APPO's learner lagged its sampler in short runs; `disco103` and `learned_rule`
wait until L0 beats passive. Named on the command line, every arm still runs, as above.

Every step resumes where it stopped. `pbt` and `meta` take `--set KEY=VALUE` (their `DEFAULTS`).
`run` uses each arm's best tuning trial and the meta-trained weights in `runs/p3/meta/theta.json`
if they exist. The report pairs every arm with PPO by seed at each budget and applies
`stats.accept`, corrected for the number of arms.

## What the report can and cannot say yet

- **The noise floor comes from a report file**, as in Phase 2 (`report --noise-floor`, also in
  Phase 3b). Without it the report quotes Phase 0's σ = 2.1 points per seed, labelled
  provisional. The re-measure under the current evaluator is pending ([phase1.md](phase1.md),
  issue #30); until then no arm is accepted on this report.
- **Nothing is chosen on training return.** Tuning, PBT and the ES fitness all use the frozen
  evaluator's validation score; the test split stays sealed until the gate.
- **The learned rule's lifetimes are short.** A rule that helps in 20k-step lifetimes may not
  help over a full run; the comparison trains it at the full budget like every other arm.

## Smoke run (2026-11-30)

Paused at Huan's request part-way through; the rest is pending. At the screen tier (4 agents,
512-step episodes, one iteration of 2,048 env steps per run), in this cloud container (4 cores):

- **Done:** `tune` (ppo and appo, 2 trials each, every trial trained and scored), `meta` (one
  generation, one antithetic pair, both candidates trained with the learned rule and scored),
  `run` (ppo, appo and learned_rule, seed 0, two chunks each, restored between them) and
  `score` (all six modules at the env-steps budget, none rejected). Each training chunk took
  10 to 16 s of iteration time; scoring took about 2 core-minutes per module, as in Phase 2.
- **Stopped part-way:** `pbt` (population 2, 2 generations).
- **Not yet run:** `league build`, `league train` and `report` on real runs (the report is
  covered by unit tests on known rows).
- **To check when the smoke run resumes:** the two APPO tuning trials scored exactly the same
  (to every digit) despite different settings. A likely cause is that a one-iteration APPO run
  has not applied an update yet, so both trials score their identical initial weights; it has not
  been confirmed.

These numbers check the pipeline, nothing else.

## Smoke run, resumed (2026-11-30)

The rest of the pipeline at the same screen tier, plus SAC; checked end to end, exit 0:

- **`run` and `score`** for ppo, appo, learned_rule and sac (seed 0, 4,096 env steps). Module
  steps trained: ppo and learned_rule 33,280, sac 167,936 (replay reuses each sample), appo 0
  after 2,900 env steps. SAC's two chunks took 79 s of iteration time against PPO's 26 s.
- **The APPO question is answered:** the trials scored the same because APPO had applied no
  update; the two checkpoints' weights are identical. The report now prints
  "Untrained at this budget (scored on initial weights): appo/seed0".
- **`pbt`** (population 2, 2 generations): one method switch, an APPO lineage replacing PPO.
  That APPO lineage had not trained either, so the switch was on initial weights; PBT does not
  yet skip untrained members the way `tune` does. At full budgets APPO trains, but a short PBT
  generation would need the same check. (Added the same day: PBT now ranks an untrained generation as unfit.)
- **`league build` and `league train`**: a 2-arm matrix (ppo, appo) with a Nash mix, then a
  league-trained run of each arm, scored.
- **`report`** renders every section on real rows: equal-steps table and tests, tuning, PBT
  shares, learned-rule weights, the mixed-league matrix.

These numbers check the pipeline, nothing else.

## Limits

- **APPO's replay is a small step off-policy.** It reuses recent batches with V-trace
  corrections; `sac` is the arm with a full replay buffer.
- **APPO's learner lags its sampler.** On a short budget an APPO or IMPALA run can be scored
  before it has applied any update; the report flags such runs as untrained.
- **PBT copies weights within a method only.** A lineage cannot switch methods and keep its
  weights; switches happen when a lineage of one method replaces one of another.
- **The learned rule changes only the policy term.** The value loss, entropy bonus and
  advantage estimation stay PPO's.
- **cda_disco_rl arms** need cda_disco_rl installed, and run under PPO only.
