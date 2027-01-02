# 35. gym-CDA master roadmap for recursive self-improvement

**Research design approved for documentation · 2027-01-02 · original baseline `c1f3899`**

Can an agent discover a profitable trading strategy entirely through synthetic self-play and carry
it into an unseen recording of a real market? The first result is an independent offline report.
A negative finding is useful. There is no target date for live trading.

| Level | Work | What unlocks the next decision |
|---|---|---|
| [1. Core implementation](#level-1-core-implementation) | C1–C5 preserve the PPO control and qualify general traders in two synthetic markets | A frozen baseline passes both markets and independent risk checks |
| [2. Advanced research](#level-2-advanced-research) | R1–R8 develop challengers as their inputs become available | Each challenger must clear its own comparison. No branch delays the baseline |
| [3. Real-world transfer](#level-3-real-world-transfer) | T1–T5 cover offline replay, later calibration and conditional deployment | Permit only predeclared, isolated adaptation during A. Lock the complete report before calibration or feedback to RSI |

Levels describe the work. [Trading, Market Simulator and Research RSI](#three-cooperating-rsi-systems)
describe which system proposes a change. Keep three separate incumbents. The independent evaluator
decides whether each change qualifies. See [one integrated generation](#one-integrated-generation)
and the [issue map](#4-delivery-and-resource-plan). Phase numbers retain their original GitHub meaning.

**Shortest path.** Start with #620 and #632. Build #621–#623 and the new study in #652–#653.
In parallel, develop the replay interface (#654) using invented event streams. Join the two paths
at #655. Standalone replay fixtures can proceed without phase 3. Period A requires the phase 3
qualification record from #653 and replay readiness from #654. It need not wait for the remaining
search features of #623, population training (#624), the controller (#625) or a learned world model.

This document authorises no experiment, data purchase, account access or deployment. Keep the
[one-learner plan](../experiments/20261231-closed-staged/plan.md) unchanged. Follow
[the project rules](../AGENTS.md) and [experiment protocol](../.agents/skills/cda-seats/SKILL.md).
A Lead specifies the question and evaluates results. A Maker implements and records them. Each
future experiment needs a new ID, a merged plan and owner approval before each run. A proposal,
a passing score or a merged PR cannot launch a job. The owner separately approves any use of money.

## 1. Starting point and boundaries

The [current configuration](../experiments/20261231-closed-staged/config.json) trains one PPO learner
in a closed two-seat market. It faces a random trader, then a 50/50 mixture of random and its
one frozen champion once promoted. A champion is an opponent. Promotion does not replace the learner.
The first champion is possible at iteration 65. The early activity check is at 25.
Four independent seeds (0–3) each get 256 iterations of 4,096 markets × 64 steps, or 67,108,864
environment steps. The last save is judged against random and the untrained network at the midpoint.
The [runner](../experiments/20261231-closed-staged/run.py) also records final-book scores and price moves.

The plan documents a profitable short strategy that drove the price almost to zero even under
liquidation scoring. That is the first regression case. The earlier three-arm Plan B is historical.
It can supply a hypothesis for a new experiment. Its settings and budget do not govern this runner.

| Decision | Who or what may change it | Boundary |
|---|---|---|
| Action distribution and values | PPO updates within an approved trial | Save parameters, optimiser, counts and random key |
| Next candidate or curriculum | Research controller using development results | Emit a proposal within a versioned search space and resource budget |
| Training code, simulator or search algorithm | Coding agent on an isolated branch | Independent review, tests and owner merge before use |
| Benchmark, hidden data, gates and capital limits | Independent evaluator and owner | Version changes prospectively. Requalify contenders under the same rules |
| Production model and account | Release operator with explicit owner approval | Frozen artefact, independent risk service and revocable access |

Research workers must have no access to broker credentials, sealed data, approval records they can
modify, or production writes. The evaluator consumes data and parameter arrays through a trusted
loader. It never executes arbitrary code supplied by a candidate. New architectures require review
and inclusion in the trusted loader first.

## 2. Components and data flow

The paths below are proposed additions. Introduce them only in the phase that needs them. Keep the
JAX hot path pure and put orchestration outside compiled functions. Use [configuration conventions](18_configuration.md)
for every tunable value. Keep shared defaults in the existing config sources, experiment overrides in
the new experiment's JSON and secrets outside the repo. Never edit the generated package config copy.

| Component | Contract |
|---|---|
| `research/registry` | Import existing artefacts read-only. Store an append-only event log and a rebuildable local SQLite index under ignored `runs/` |
| `research/controller` | Read development summaries and remaining resources. Return a validated proposal, a reason to stop or a request for review |
| `research/worker` | Accept one approved spec, resolve config, launch one isolated process, preserve failures and record actual cost |
| `research/population` | Propose compatible policy transfers and opponent changes. Leave execution and charging to the worker |
| `market_data/calibration` | Fit simulator challengers using permitted windows. Return residuals and coverage to the independent evaluator |
| `evaluation/` | Own opponent suites, market scenarios, split manifests, paired scoring, integrity checks and verdicts |
| `market_data/` | Normalise permitted feeds, reconstruct books and produce timestamped features shared by replay and inference |
| `model_registry/` | Index immutable policy bundles, lineage, evidence and release status. Keep weights and licensed data outside Git |
| `deployment/` | Separate read-only inference, risk checks, order management, broker adapters and monitoring into distinct permission domains |

### Records to implement first

The [versioned record contract](36_research_record_contract.md) provides the phase 1 and
phase 6 fixture interface (#632).

| Record | Required fields |
|---|---|
| Proposal | ID, parent IDs, hypothesis, changed keys and rationale, control, algorithm version, expected effect, falsifier, resource cap |
| Trial | Proposal ID, commit, resolved config digest, dependency lock digest, hardware, seed, split IDs, attempt, approval reference, timestamps and stop reason |
| Snapshot | Trial and iteration, weights digest, observation/action schemas, preprocessing, optimiser policy, champion ancestry, checkpoint format and restart history |
| Component versions | Separate digests for policy, encoder, world model, simulator, controller, benchmark and data. Explicit absence for the baseline |
| Evaluation | Snapshot and evaluator digests, benchmark version, scenario, opponent, seat, episode or session ID, raw outcomes, costs, intervals, flags and verdict |
| Release | Bundle digest, permitted account mode and instruments, risk profile version, evidence links, approver, expiry and rollback target |

Use unique IDs for attempts. Derive random streams from trial, purpose, seed, opponent and episode
identifiers. Share scenario draws only for declared paired comparisons. Keep training, candidate
selection, confirmation and release streams disjoint. Persist resolved inputs before allocating compute.
Write artefacts to temporary paths, verify digests, publish atomically and append a completion event.
A crash between steps must be recoverable without double counting or silently resubmitting a job.

**Research states** progress from proposed to validated, awaiting approval, approved, running,
completed, evaluated, then retained or rejected. Stopped, invalid and failed attempts remain visible.
Changes to approved inputs invalidate approval. A missing file or failed audit cannot yield a pass.
A restart is a recorded attempt subject to the plan's restart allowance.

### Three cooperating RSI systems

Recursive self-improvement (RSI) has three distinct targets. A generation can improve one while
making another worse. Keep three independent incumbents and record which one changed. For example,
a more accurate fill model may reduce simulated profit. Keep the better simulator if it qualifies,
then reconsider the strategy using the corrected fills.

| System | Versioned output | Evidence needed to replace its incumbent | Main issues |
|---|---|---|---|
| Trading RSI | Policy weights, feature and action schemas, training recipe | Independently confirmed net gain at acceptable risk on a fixed market suite | #623, #624, #633, #627 |
| Market Simulator RSI | Market model, calibration parameters, execution model and validity limits | Better fit to unseen permitted market observations with economic and accounting checks intact | #626, #635, #636, #637 |
| Research RSI | Controller policy, diagnosis rules and proposal operators | More independently confirmed improvements at equal total budget on unfamiliar tasks | #625, #645–#651 |

The independent evaluator (#621–#622) owns the score definitions and pass criteria. The registry
(#632) records the evidence. Only #623 can dispatch an approved attempt. These are shared services,
not three separate schedulers. Until phase 6 supplies a qualified simulator, use the pinned synthetic
control and label all findings synthetic. Phase 5 can develop against fixtures without waiting for a feed.

#### Trading RSI — improve the policy and its training recipe

1. **Diagnose.** Break down net returns by spread capture, signed price moves after fills at declared
   horizons, inventory revaluation, actual costs and residual exposure. Show fill rate, turnover,
   tail loss, latency and abstention by regime. Keep reward shaping separate. Flag profits dominated
   by self-induced price changes for independent inspection.
2. **Propose.** Start with one controlled change. Compare causal order-flow and inventory features,
   quote size, cancellation or abstention, reward terms, rollout and optimiser settings, architecture,
   policy ensembles or opponent mix. Specify a cheaper baseline, expected effect, disproof condition
   and execution-time limit. Reject actions or features unavailable at the target venue.
3. **Construct the comparison.** #623 resolves a paired trial against fixed PPO and the incumbent.
   #624 supplies compatible parents, cross-play and opponent coverage. Pin the simulator, cost
   schedule, decision clock and controller. Match exogenous scenario draws across arms and keep
   independent training seeds. Record fresh starts separately from transferred weights.
4. **Select.** Apply phase 2 to returns after achievable fills, fees and unwinding. Compare against
   flat, simple quoting and the incumbent on normal and stressed markets. Keep a rejected model
   and its failure reasons in the archive. A league champion is only a training opponent.
5. **Transfer.** Freeze the selected bundle for replay. Treat a material change in simulator,
   feature availability or execution assumptions as a reason to requalify the bundle. Only the
   separate release process in phases 7–11 can take a candidate beyond offline research.

#### Market Simulator RSI — improve fidelity independently of policy profit

Before the first historical evaluation, select synthetic scenarios for coverage, challenge and
robustness only. Vary participant incentives, information delays, inventory, liquidity and abrupt
regime changes. Keep a separate unseen generator seed bank and opponent families. Score scenario
diversity and discovery of reproducible failure cases. Make no empirical fidelity claim. No real
observations enter fitting, search, normalisation, opponent design or controller memory.
The empirical calibration steps below begin after the first report is locked.

1. **Collect discrepancies.** #635 reconstructs event streams from permitted data using availability
   times. Split chronologically into fitting, development and evaluator-only confirmation windows.
   Keep final trading release periods separate. Report missing coverage by instrument, session,
   volatility and liquidity. Never infer queue position or counterfactual impact from unavailable data.
2. **Define a calibration card.** For each regime list target statistic, units, data source, sample
   minimum, uncertainty method, rejection limit and the parameter family it can identify. #636
   records owner decisions. Freeze cards, reference policy probes and allowed edits before comparing.
3. **Localise error.** Compare spread and depth quantiles, signed flow persistence, trade sizes,
   arrival and cancellation rates, return tails, volatility clustering and recovery after shocks.
   For execution compare fill probability conditional on distance and resting time, partial size,
   delay, cancel races, slippage and post-fill price movement. Separate observed quantities from
   model assumptions. Use authorised order records for execution evidence where available.
4. **Generate a challenger.** Adjust one identifiable family at a time, such as outside order-flow
   intensity, replenishment, latency distribution or queue model. Fit only on fitting windows.
   Retain the old simulator, a simple baseline and the same scripted probes. Exchange rules, tick
   arithmetic, time priority, fees and NAV conservation are protected. Structural changes require
   a separately reviewed branch and a new simulator version.
5. **Evaluate.** For each statistic compute a declared distance between simulated and observed
   distributions. Divide by a positive, predeclared tolerance to compare units. Use frozen weights
   for the aggregate error and enforce separate worst-regime and tail limits. Pair comparisons
   by session block. Require the lower bound on incumbent error minus challenger error to exceed
   the minimum improvement. Reject a hard-limit regression even if average error falls. Missing
   observations leave the affected use unqualified. Model uncertainty with stress ranges.
6. **Publish or revert.** #626 publishes an immutable calibration report and validity domain.
   Include source and split digests, residual errors, uncertainty, expiry and fallback version.
   A newly qualified simulator triggers policy re-evaluation under #627. Trading gains cannot
   rescue a simulator that fails fidelity. Drift can suspend a version without silently refitting it.

#### Research RSI — improve how questions are chosen

1. #645 stores expected versus observed effects, actual cost, censored outcomes, lineage and failure
   reasons separately for trading and simulator tasks. #646 routes each symptom to a minimal
   hypothesis or requests evidence when attribution is ambiguous.
2. #647 passes typed proposals through #623. Use #624 only for population operations. Send simulator
   changes to a versioned calibration adapter owned by #635. #648 coordinates decisions using
   fake adapters first. Each action changes one target and pins the other two.
3. Measure prediction error, repeated failures, exploration coverage and missed opportunities from
   a budgeted development audit of pruned proposals. Challenge the ranking rule, evidence retrieval,
   search family, allocation, mutation or stopping rule. A reviewed operator can generate descendants.
   Novel executable code remains a review proposal.
4. #649 compares a challenger controller against the incumbent and simpler fixed controls on
   disjoint tasks. Match task mix, starting evidence, budget, seed design and confirmation capacity.
   Count a trading success only under phase 2 and a simulator success only under its calibration
   card. Report both rates separately. Use fixed task-family weights and regression limits so a
   controller cannot win by choosing cheap simulator tasks. Count failed and pruned attempts.
   For CPU-only work, compare under an explicit CPU and wall-time budget. Zero GPU time cannot
   create an infinite productivity score or qualify a GPU comparison.
5. Keep one frozen reference controller. A qualified successor can propose changes to its own
   research method in the next offline generation. #650 protects authority, evaluator and data.
   #651 documents evidence and reversal. Unattended real campaigns remain disabled.

#### One integrated generation

Record a manifest with three immutable digests for policy **T**, simulator **S** and controller **R**,
their separate parent IDs, target, benchmark and data versions, split purpose, random streams,
approved spec, attempt, resource reservation and evidence references. A change to any input produces
a new spec. Separate accounts of costs must reconcile to one ledger entry per attempt.

| Step | Handoff | Failure response |
|---|---|---|
| Observe | #621 supplies sanitised development summaries. #645 restores the last accepted versions | Quarantine missing, stale or mixed-version records |
| Decide | #646 picks one target, control, metric, budget and falsifier. #647 requests validation | Abstain on conflicting evidence. Preserve confirmation capacity |
| Authorise | #623 validates the exact attempt. #650 checks isolation and revocation | Wait without dispatch if approval is absent. Reconcile unknown receipts |
| Compare | Independent evaluator holds the other versions fixed and returns a scoped verdict | Keep the last qualified version on ties, missing evidence or regression |
| Record | #648 records the result and #649 tests controller changes separately | Invalidate dependent evidence on rollback. Never rewrite historical scores |
| Review | #627–#631 return permitted aggregate discrepancies from replay, shadow, paper or operations | Open an investigation only. No automatic retraining, model swap or limit change |

When both a strategy and simulator change, fill all four cells below with matched development
scenarios and a fixed controller. Do not choose a simulator by policy return.

| Policy | S0 incumbent simulator | S1 simulator challenger |
|---|---|---|
| T0 incumbent | Reproduce the baseline | Measure the change in assumptions alone |
| T1 challenger | Measure the policy effect on the original market | Check whether the gain survives the revised assumptions |

Compare T1 minus T0 within each column. Report the difference between those two gains as sensitivity
to simulation assumptions. A sign reversal calls for review. If S0 is invalid, retain its column for
diagnosis only. Require fresh independent evidence on the qualified simulator and replay before
advancement. A controller comparison freezes both the market suite and initial policy pool.

**Worked fixture.** Suppose T0 earns 2 and T1 earns 5 basis points on S0. On S1 they earn 1 and
−1 respectively. The policy gain falls by 5 basis points, from +3 to −2.
If S1 better matches observed queue delays and passes its other checks, retain S1, hold T1
and revisit fill sensitivity. Research RSI can then propose earlier queue stress tests. It must show
that this rule improves results on different tasks before replacing R0. These are invented fixture
values, with no claim about real performance.

**Integration exit.** Fixture checks must also cover a less accurate simulator that increases profit,
a genuine strategy gain on both markets, a mixed-version receipt, a controller that wins by omitting
failed costs, a revoked attempt and rollback of one component. Each check must identify the retained
versions, invalidated evidence, next eligible action and total cost. No outcome confers live authority.

## 3. Build sequence

Phases 0–2 establish the control and evaluation. Phases 3–5 use synthetic experience only for the
first study. Develop the phase 6 data interfaces and phase 7 replay engine with fixtures in parallel.
Use their uncalibrated, locked versions for the first historical evaluation. Only then begin empirical
calibration and later qualification. Phases 8–11 retain the frozen production policy requirement.

### Level 1. Core implementation

#### General trading and synthetic qualification

**C1–C2.** Preserve the original one-learner experiment and reproduce its verdict on fixtures.
Use a new experiment ID for this study. Let agents discover when, how and whether to trade under
the same exchange and risk rules. Two-sided market making and completing a prescribed order are
possible specialist benchmarks. Neither behaviour is required. A flat policy is a control.

**C3. Train independently, then test both ways** ([#652](https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction/issues/652)).
The closed population generates all market activity itself. The other population also encounters
synthetic outside traders. Isolate weights, champions, trial histories and training feedback.
Use no historical data for training, feature scaling, scenario design, pretraining or RSI decisions.

| Training market | Fresh closed episodes | Fresh episodes with outside flow |
|---|---|---|
| Closed | Require profitability | Require robustness |
| Synthetic outside flow | Require robustness | Require profitability |

**C4. Matched design** ([#653](https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction/issues/653)).
Vary outside participation alone in the initial comparison. The `realistic` preset also changes
capital, prices and terminal valuation. Use explicit overrides to match those, fees, clock, exposure
limits, action layout and training steps. Keep outside random streams separate. The hidden reference
is unavailable to the policy. Settlement at that reference is an extra diagnostic only where defined.

At iteration 25, flag no new orders, sell share outside 20–80% of new orders or fewer than 0.05
trades per step. With no orders, report sell share as missing. **Warnings alone never stop, penalise
or disqualify a seed in this study.** Keep accounting, capacity, risk and budget stops. Check whether
the evidence is sufficient even for a selective strategy. The historical baseline retains its old stops.

**C5. Freeze candidates and confirm.** Use fresh scenarios, opponent families and seeds. Divide
after-cost equity change net of deposits by starting NAV. Charge fees once and use executable exits
for the primary comparison. Unpriced remaining exposure cannot pass. Show all four cells separately
against flat, scripted and incumbent controls. Opponent losses alone cannot demonstrate profitability.

| Fixed requirement | Proposed test with adjusted 95% intervals for the mean |
|---|---|
| Profitable at home | Lower bound above zero after costs |
| Robust away | Lower bound above −0.10% of starting NAV per 4,096-step episode |
| Independent risk limits in either market | Reject any drawdown or severe-loss breach, even with positive mean return |

For either return test, an upper bound below its floor fails. Touching or crossing the floor is
inconclusive. Only a pass advances. The away limit equals 1,000 on 1,000,000 initial NAV on average.
It is neither an individual loss cap nor a live limit. For example, −0.04% to +0.04% clears the away
test. With the same midpoint, −0.16% to +0.16% leaves qualification pending.

**Set risk limits empirically.** Before reviewing challengers, specify controls, stress families,
estimator, quantiles, minimum independent observations and the uncertainty method. Use synthetic
development episodes only. Proposed controls are fixed quoting and inventory-aware quoting, with
flat as a zero-exposure check. Measure the largest peak-to-trough decline in each episode and the
mean terminal loss in the worst 5% of episodes. Freeze limits by market and stress family before
confirmation. If the tail is too sparse, gather independent development evidence under a separate
approval. Never loosen limits based on confirmation or period A.

Select on development data, then confirm independently. An inconclusive or failed baseline keeps
A sealed. No runner-up retry on the same confirmation cases. At baseline qualification, lock the
roster of independently qualified entrants ready at that cutoff.

### Phase 0 — Preserve the baseline

The [baseline fixture contract](../tests/fixtures/closed_staged/README.md) pins the original
control and supplies synthetic records for phase 1 (#620).

- Pin the current [runner](../experiments/20261231-closed-staged/run.py), configuration, league,
  [checkpoint implementation](../gym_continuousDoubleAuction_jax/train/checkpoint.py) and scoring
  definitions. Document hook dependencies on saving, champion insertion and progress logging.
- Build small synthetic fixtures for a complete seed, early stop, failed retry, interrupted write,
  missing champion and invalid NAV. Do not fabricate performance evidence from fixtures.
- Record the original verdict separately from new evaluation decisions. Distinguish smoke data from
  experiment results. Do not count a smoke test as baseline evidence.

**Exit.** Fixture tests reproduce the original verdict, tag incomplete seeds and refuse smoke
artefacts for promotion. The current runner and experiment files remain unchanged.

### Phase 1 — Build the registry and independent evaluator

The [read-only registry](37_research_registry.md) imports artefacts and rebuilds its index.
The [economic evaluator](38_economic_evaluator.md) computes metrics from supplied trajectories.
The [synthetic controls and paired diagnostics](39_market_controls.md) cover phase 1 fixtures (#621).

1. Import `manifest.json`, per-seed `progress.jsonl`, `times.jsonl`, `early_check.json`, optional
   `stop.json`, saved weights, `score.json` and `score_episodes.npz`. Mark unavailable quantities
   unknown. The importer cannot infer a full drawdown path from a terminal score.
2. Add an independent scoring library. For each episode use
   `(ending equity − starting equity − net deposits) / starting equity`. Include fees once.
   Record midpoint and executable liquidation on the same trajectory, remaining unfilled inventory,
   spread, turnover, fees, peak exposure, drawdown, activity and price displacement.
3. Use the [outside-trader environment](31_exogenous_market.md) for a separate benchmark with a
   hidden reference path. Settlement is available only with exogenous flow. Keep that path hidden
   from the policy. Compare matched scenarios with and without the candidate's actions using
   independent random streams for outside flow. Measure price deviations, reversal after withdrawal
   and the difference between marked and independently valued returns.
4. Retain the existing price warning as a development alarm. If more than 25% of episodes leave
   the 0.9–1.1 final/opening range in a closed-market matchup, hold for review. For moving markets
   compare against the independent path and a matched control. A genuine market move alone is
   insufficient evidence of manipulation.
5. Include a flat policy, random trader, quoting script, frozen incumbent, old champions and a
   scripted price-collapse case. Add tests for no trades, stale marks, empty books, missing sides,
   partial liquidation, a fee-only loss and a genuine externally driven trend.

**Exit.** Re-importing is idempotent. The collapse fixture cannot qualify even when profitable at
both marks. The flat policy earns zero with no costs. A matched external trend is distinguishable
from induced impact. Closed-market scores alone can qualify a research hypothesis only.

### Phase 2 — Establish the comparison protocol

Before spending compute, publish an experiment plan with the decision table below, exact scenario
counts, margins, seed sets, stopping rules, device and total budget. Keep separate development,
confirmation and release data. A comparison with missing thresholds is ineligible.

| Question | Proposed decision rule |
|---|---|
| Is the evidence valid? | Reject audit failures, impossible fills, leakage, non-finite values or changed inputs. Mark insufficient observations inconclusive |
| Did the challenger improve? | For replacement, compare paired net returns to the incumbent against a predeclared useful gain. Never require the baseline to beat itself |
| Can a strategy enter period A? | Apply C3–C5. Require positive native returns and bounded losses away. A home win cannot compensate for a failed transfer check |
| Is risk acceptable? | Enforce independent ceilings on drawdown, tail loss, inventory, impact and turnover, plus allowed deterioration by regime |
| Which eligible model wins? | Rank by the worst required regime's lower bound, then lower turnover, then lower inference cost. Retain the incumbent on a tie |
| Does it generalise? | Freeze the selected bundle and confirm once on fresh cases. Failure or uncertainty retains the incumbent, possibly cash |

Use 95% intervals as the initial proposal. Average seat-level differences within an episode first.
Report independent training seeds separately. For synthetic comparisons resample training seeds
and then paired episodes within seed. Four seeds are exploratory evidence. Plan confirmation size
from a prespecified detectable effect and development variance. For market data use contiguous
session blocks, preserving dependence across instruments and overlapping positions. Freeze the
block length, number of looks and multiple-comparison correction before confirmation. Keep all
attempts in the trial count, including discarded searches. Never optimise against sealed results.

**Exit.** Hand-worked fixtures cover ties, mixed results across seeds, positive relative but negative
absolute returns, hidden-split contamination and failed confirmation. The baseline can be retained
even if every challenger fails.

### Phase 3 — Start Trading RSI with bounded configuration search

Implement a proposal-only mode first. It must work from fixture summaries with no subprocess,
network, GPU or trading access. Return ranked configuration differences, expected cost, uncertainty,
why the result could falsify the hypothesis and the next approval needed. An explicit stop is valid.

| Search family | Candidate changes | Implementation boundary |
|---|---|---|
| PPO | Learning rate, entropy schedule, gamma, lambda, clipping, KL target, epochs, value loss weight | Validate domains and measure value error, explained variance, KL, entropy and gradient clipping |
| Throughput | Environments, rollout length, minibatch, device memory, checkpoint frequency | Compare at equal steps and equal total cost. Separate compilation from steady-state time |
| Reward | Order and trade charges, passive bonus, inventory, turnover, drawdown, terminal value | Preserve actual fees, accounting and independent economic scores |
| League | Opponent mixture, promotion interval, store size and gate episodes | Keep historical and unseen opponents outside the training pool |
| Curriculum | Liquidity, spreads, volatility, fees, latency, shocks, horizon and number of traders | Preserve a fixed evaluation distribution and mandatory stress scenarios |

Begin with the C4 matched comparison. A later ablation can remove all three small reward terms,
then compare lambda 0.99 with 0.95 under that change. An additional arm with the original terms
and 0.95 would complete the factorial comparison. Keep all other settings fixed.

Add random search as a reproducible baseline. Then compare successive halving and Bayesian search
using the same total cost. Give later budgets only to candidates with valid evidence. The existing
iteration-25 check measures activity. A budget ending before iteration 65 cannot assess champion
play. Require actual completed champion games for claims about self-play. Never let pruning conceal
failed seeds. Validate survivors from scratch with the full protocol.

**Exit.** Tests reject unknown keys, invalid parameter combinations, accidental default changes,
duplicate proposals and exhausted budgets. Identical inputs produce the same proposal sequence.
Only a separately approved worker can consume a proposal.

### Level 2. Advanced research

The following branches are optional for period A. Use synthetic inputs only before its report is
locked. Preserve negative findings and compare every candidate with a simpler control. The issue
map gives entry conditions. Work on independent interfaces can proceed with fixtures.

**R1 · Populations and game theory.** Extend phase 4 with a cross-play matrix and held-out responses.
Include a cycle where A beats B, B beats C and C beats A. Compare mixtures with single champions.
Add agents that hedge, provide liquidity, consume liquidity or have execution targets. Keep the
primary trader free to choose its strategy. Track specialisation, concentration and forgetting.

**R2 · Evolving challenges.** Vary delay, liquidity shocks, information, inventory and opponent
incentives in each permitted market family. Retain distinct, reproducible counterexamples. Challenge
seat ordering, reset timing, tick-to-price scaling, feature clipping and favourable fills.
Keep unseen generators outside the curriculum and report coverage separately from profitability.

**R3 · Symbolic regression.** Start with spread and imbalance changes in the [probe](23_probe_harness.md)
at 1, 5 and 20 steps. Compare simple formulas, ridge, sparse regression and symbolic search. Use a
reviewed expression tree with explicit units and safe arithmetic. Depth in square-root volume units
is distinct from raw lots. Preserve missing sides. Reject future data and invalid domains. Never
execute generated source. Archive all attempts, including equivalent formulas, and count duplicates
only once as discoveries. Recover a known fixture equation and reject a spurious one on unseen
episodes. Later compare neural residuals, symbolic policy distillation and learning rules.

**R4 · Execution and information.** Compare event arrival and queue models, sparse dynamics and
learned predictors. Model time to first fill, partial size, cancellation and expiry separately.
An order still open at observation end has an unknown eventual fill. Check conditional calibration
by distance, latency and queue uncertainty. Test the added value of history with conditional
information measures and ablations. Predictive association alone cannot establish causation.

**R5 · Representation learning.** Form causal sequences before the PPO update flattens trajectories.
Carry state across rollout cuts and reset it at episode or identity changes. Keep each private target
within one trader and episode, even if the public probe switches its lead agent. Mask padding and
future targets. Compare raw inputs and untrained and trained encoders from [model discovery](#model-and-algorithm-discovery).
A joint embedding predictive architecture (JEPA) predicts future representations from earlier context.
Compare it with direct prediction and contrastive learning. Test frozen versus joint training,
constant representations, effective rank, probe quality and transfer to after-cost decisions.

**R6 · Action-conditioned world models.** From one exchange state branch into abstain, quote,
cancel and aggressive alternatives. Match external events while permitting other agents to respond.
Test fill probability, inventory, cost and returns by horizon. Reject a good observational predictor
that cannot distinguish interventions. Separate inherent randomness from unfamiliar-state uncertainty.
Fall back to a simpler policy or abstain when uncertainty is high.

Compare short-horizon planning with reactive and constrained predictive controllers after latency.
Record imagined trajectories separately. Never mix them into ordinary on-policy PPO samples.
An imagined gain that vanishes on the authoritative exchange fails. A learned market generator
may submit orders through exchange rules. It cannot change matching, fees or accounts.

**R7 · Architecture and learning-rule discovery.** Use the controlled comparisons below. Include
specialist ensembles, hierarchical decisions and distillation. Measure lost fidelity against the
teacher and the cost of inference alongside performance. Require ablations and independent replication.

**R8 · Recursive research.** Follow phase 5 and #645–#651. Start with a deterministic strategy
and scripted verdicts. A three-generation fixture must retain a policy, change the next proposal
through a qualified controller, reject a weaker successor and recover from an interruption without
double charging. A search that skips failed attempts or shifts work outside the budget cannot win.

Research precedents include [symbolic regression](https://arxiv.org/abs/2305.01582),
[JEPA](https://arxiv.org/abs/2301.08243), [action-conditioned prediction](https://arxiv.org/abs/2506.09985)
and [RL evaluation under uncertainty](https://arxiv.org/abs/2108.13264). None establishes a trading gain here.

### Phase 4 — Add population training and adaptive opponents

Build reusable parameter transfer following [issue #610](https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction/issues/610).
Separate exact learner restoration from using a snapshot as initial weights. Check architecture,
input feature order, scaling, action heads and size distribution. New trials reset optimiser,
KL state, counters and exploration schedule. Record precisely which state moves at a replacement.
Ordinary checkpoints restart markets. Never claim identical subsequent trajectories after a restart.

Implement [population based training](https://arxiv.org/abs/1711.09846) across independent trial
slots. A population of configurations differs from the traders sharing a market.

1. Start with a diverse set of compatible configurations, keeping an untouched fixed control.
   On a single GPU, time-slice at checkpoint boundaries and account for restart effects in both arms.
2. At equal training-step milestones evaluate on fresh development scenarios against the same
   opponent panel. Exclude invalid candidates. If evidence is weak, collect more within budget or defer.
3. Preserve elites and a diversity reserve. Copy a qualified parent's weights into a weak slot,
   perturb one allowed parameter and record the old and new values. Reset child optimiser state,
   carry the slot's elapsed step budget and schedule position, and log the new lineage.
4. Track lineage concentration, action disagreement on shared observations, cross-play results and
   regression against historical policies. Cap descendants per parent. Add fresh starts if diversity falls.
5. Increase exposure to opponents and regimes where performance is weak. Retain random, scripted,
   informed, market-making and historical policies. Advance difficulty only after passing the previous
   level on fresh scenarios. Revisit old levels to test forgetting.

**Exit.** Synthetic ranking tests cover no eligible parent, a tied population and interrupted replacement.
Two children can diverge without changing the parent. A later approved comparison must show benefit
over fixed PPO and budget-matched random search before making population training the default.

### Phase 5 — Implement Research RSI across both task families

Create an evidence table connecting symptoms to testable proposals. The coding agent receives
sanitised development summaries. It produces a hypothesis, minimal patch, predicted failure mode,
tests, compute estimate and reversal procedure. A separate reviewer checks the patch. Build and
evaluate it in isolation with no secrets or production write access.

| Evidence | Proposed branch | Evidence needed to retain it |
|---|---|---|
| High value error or weak long-horizon credit | Longer rollout, recurrent policy or separate critic | Better held-out scores after charging memory and latency |
| Collapse to inactivity or excessive turnover | Reward decomposition and controlled ablations | Improvement after actual costs with acceptable exposure |
| Dependence on unavailable features | Causal feature redesign using book imbalance, queue estimates or order history | Replay and online feature parity with timestamp tests |
| Poor execution quality | Revise order sizes, cancellation choices or abstention action | Valid order mapping and better net fills under pessimistic assumptions |
| Regime-specific losses | GRU, temporal convolution, attention, ensemble or regime specialist | Improvement over a simpler MLP at matched cost and latency |
| PPO plateaus across independent seeds | Alternative optimiser or learning algorithm | Matched inputs, budget and evaluation with a fixed PPO control |
| Search spends heavily on repeated failures | Change proposal ranking, pruning or search strategy | More independently confirmed gains per GPU hour on new research tasks |

Keep a fixed controller as a control. Compare controller versions on disjoint development tasks
with equal budgets. Count failed trials, evaluator cost, researcher time and regressions. Retire a
search strategy that fails to outperform the simpler control. Any change to the benchmark creates
a new version and requires rescoring the incumbent. Prevent self-approval or modification of the
review system, hidden tests, accounting, resource enforcement and deployment permissions.

**Exit.** A reviewer can trace an accepted or rejected proposal back to its observations, reproduce
its configuration and revert to the previous controller. New code remains dormant pending approval.

#### Model and algorithm discovery

Keep the MLP and PPO as reproducible controls. Compare strict endogenous self-play, where all order
flow comes from agents, separately from self-play with synthetic outside information or flow. Neither
track uses historical prices, fitted parameters or real-market feedback. Do not pool their results.

1. **Define replaceable interfaces.** In `train/model/` expose initial state, causal observation
   encoding, action distribution, value estimates and next state. Preserve action masks and supported
   heads. Isolate trajectory preparation, loss, target construction and update state behind a learner
   interface alongside `train/ppo.py`. Preserve the existing default and checkpoint refusal checks.
2. **Search architectures.** Compare an MLP, a GRU, a causal temporal convolution and a small
   attention model. Then search typed graphs combining book and inventory encoders, memory, gates
   and shared or separate actor and critic heads. Enforce parameter, compilation, inference-time
   and memory budgets. Preserve recurrent state across rollout cuts and clear it on episode end.
3. **Search learning rules.** First compare known baselines such as PPO and a simple advantage
   actor–critic. Then generate candidate loss or update graphs from reviewed primitives for returns,
   advantages, probabilities, value errors, clipping, stopped gradients and auxiliary predictions.
   A later branch can meta-learn an update rule across synthetic markets. Require compatible data
   collection and action distributions. Never reuse on-policy trajectories as if a new policy made them.
4. **Turn a finding into a research claim.** Example hypothesis: a memory gate using time since
   the last fill can improve inventory control under delayed acknowledgements. Compare against a
   parameter-matched GRU, remove the gate, shuffle the timing feature and test unseen delay regimes.
   Hold the update rule fixed first. For a new rule, hold the model fixed. Cross the winning changes
   only after their individual effects are measured.
5. **Validate and archive.** Reject invalid shapes, future inputs, non-finite gradients and broken
   masks. Save the graph, equations, search parents, failed variants, seeds, costs and ablations.
   Replicate from scratch on new seeds and opponent families against matched controls. Review prior
   work before claiming novelty. A generated variant is a research candidate until independently
   reproduced. Novel executable primitives require review under #625.

**Synthetic qualification.** Before seeing historical outcomes, predeclare seed counts, minimum
effect, risk and latency ceilings, price-impact checks and stress coverage. Apply phase 2 on unseen
synthetic scenarios with frozen opponents, conservative unwinds and no accounting or capacity failures.
Lock the primary baseline by the declared development ranking. If both populations produce
qualified bundles, report both separately. A secondary entrant cannot replace a failed primary.
Apply the C5 cutoff to all additional arms before revealing results.

**Research precedents.** [Neural architecture search](https://arxiv.org/abs/1611.01578) illustrates
model generation. [Evolving RL Algorithms](https://arxiv.org/abs/2101.03958) searches loss graphs.
[DiscoRL](https://www.nature.com/articles/s41586-025-09761-x) demonstrates discovery of an update rule.
These studies motivate experiments. They provide no evidence of trading profitability.

### Level 3. Real-world transfer

**T1–T2.** The fixture adapter [#654](https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction/issues/654)
can start after #632. [#655](https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction/issues/655)
joins it to #653. Full #626 calibration is required for the later #627 release review only.
Reconstruct each entrant’s private observations from its own simulated orders, balances, inventory
and the locked clock. Never supply another trader’s inventory or the future state of a queue.

#### First historical evaluation

**Admission check.** At #655, verify the #653 primary bundle digest, independent home and away
verdicts, risk checks and locked roster against the #654 replay contract. A phase 2 score alone,
a missing record, a digest mismatch or an unqualified primary keeps A sealed. Test both refusal
and admission on invented timelines. A qualified primary can proceed alone once replay readiness,
data rights and separate run approval are documented. A fixture result grants no access.

This milestone uses the phase 6 adapter and phase 7 execution model offline, without broker access.
Before accessing data, establish permissions and choose a venue and data contract. Predeclare the
clock, fees, fill assumptions, stress ranges, comparisons and limits from specifications and synthetic
fixtures. If the feed cannot support a required observation, report incompatibility. Never fit a fix
on the test period and call the retry zero-shot.

| Partition in chronological order | Permitted use |
|---|---|
| A — first transfer | One locked comparison of synthetic-only entrants. No development access or selection by A |
| B — later development | After the A report, calibrate the simulator, develop adaptations or study historical training |
| C — validation | Independently compare later recipes on fresh periods |
| D — sealed qualification | One preselected release candidate under phase 7. No tuning or repeated selection |

F is required. At the baseline qualification cutoff, include all ready, independently qualified
challengers. If none qualifies in time, F proceeds alone after separate approval. Do not count
the same frozen bundle twice. Late entrants require a different unseen period.

Use non-overlapping periods with the phase 7 gaps. If splitting one history, A comes first to avoid
adapting on later dates before a purported earlier test. Keep all streams and model copies isolated.
Lock initial weights, preprocessing, architecture, update code, reset policy, random seeds and numeric
limits for every arm. Finish all declared A arms and lock the complete report before showing results to RSI.

**Learning during A.** Only U, R, W and J may change parameters, each in its own disposable copy
under its locked rule. F and M retain fixed weights. S and N retain fixed rules and parameters.
No update may cross arms, modify the original bundle or persist into B or deployment. W updates
its internal dynamics model. J also updates its policy. The replay engine and fill assumptions stay fixed.
Never use A for offline fitting, simulator calibration, tuning or selection. Begin development
on B only after the report is locked.

| Arm | What changes during one chronological pass | Question |
|---|---|---|
| F — primary frozen transfer | Only causal inputs, book, account and declared policy state. No fitting, running normaliser updates or parameter changes | How well does the synthetic winner transfer as delivered? |
| M — memory adaptation | Recurrent state or causal context incorporates past actions, fills and available rewards. Network weights stay fixed | Can a policy trained to adapt in self-play use history effectively? |
| U — self-supervised test-time training | A small adapter shared with the policy updates from past inputs and matured prediction targets | Does adapting to order flow improve later decisions? |
| R — continual RL | A bounded learner updates from its own past simulated executions and available rewards | Can online learning improve after-cost performance during replay? |
| W — adaptive world model | Update dynamics only, holding the trading policy fixed | Does adaptation improve planning versus frozen dynamics? |
| J — joint adaptation | Both dynamics and policy may update | Does joint learning add value over the frozen and single-component controls? |
| S — symbolic | Use frozen mathematical decision rules | Can a compact equation outperform simpler fixed formulas? |
| N — hybrid | Freeze both symbolic and neural components | Does adding an equation improve on the matched neural policy? |

F may already use memory. For M, compare the same memory model with context retained versus reset
under a prespecified schedule. For U and R, include an update-disabled clone of the identical initial
bundle. Hold data, execution rules and cost assumptions fixed. Each arm maintains its own actions,
positions and fills. Only F is the primary zero-shot result. Report adaptation separately, including
when it begins and the cost of learning. Never pick the best A arm and label it independently confirmed.

**Suggested implementation order.** Start with F and M. Train a recurrent agent across synthetic
regime switches with the previous action, fill and observable reward in context. Next add U with a
short-horizon order-flow prediction loss. Keep its policy head fixed and verify the adapter can
affect later actions. Add R last. Collect trajectories from the arm's own current policy, log
behaviour probabilities, and update only after feedback is available. Never treat recorded market
participants' trades as the agent's on-policy samples. Fix the learning rule and hyperparameters
before A. An arm missing that deadline must use a new, unseen period.

**Causal replay contract.** At each decision expose only information already received. Log the action
and model version before simulating execution. Score each outcome once when observable. Update only
for later decisions. For example, a five-second prediction made at 10:00:00 cannot supply a target
before 10:00:05 plus feed delay. Exclude unresolved targets from learning. No rewind, whole-period
normalisation, retrospective best checkpoint or access to other arms. Charge inference and update
latency. The market clock continues during computation. Predeclare skipped decisions, update cadence,
drift limits and rollback. Log failures and retain losses incurred before rollback.

**Evidence.** Report cold-start results, cumulative net return, paired session differences, drawdown,
turnover, adaptation speed, forgetting when a regime recurs and latency. Use independent session
resets and persistent cross-session learning as separate protocols. Preserve temporal dependence
when estimating uncertainty. Verify that U rejects an early target, accepts it after arrival for
later decisions only and leaves every other arm unchanged. Test that changing a future event cannot affect prior actions or
updates, F and M weight digests never change, and disabling U or R reproduces its clone. Treat fills
as simulated because [recorded markets cannot respond to new orders](https://arxiv.org/abs/1906.12010).
Adaptive research arms have no automatic path to live execution.

**Research precedents.** [RL²](https://arxiv.org/abs/1611.02779) and
[Algorithm Distillation](https://arxiv.org/abs/2210.14215) motivate fixed-weight adaptation.
[Test-time training](https://proceedings.mlr.press/v119/sun20b.html) motivates self-supervised
updates. [Real-time continual evaluation](https://arxiv.org/abs/2302.01047) motivates charging
for computation while the stream advances.

**T3.** After the complete A report is locked, fit only on B. Use separate development windows
within B. Keep C independent and reserve D for one preselected frozen release.

### Phase 6 — Select a target market and implement Market Simulator RSI

Choose one market, instrument universe, trading session, decision horizon, account type and broker
with the owner. Document jurisdiction, permitted data use, venue rules, borrow availability, order
types, tick and lot sizes, trading halts and fee schedule. Confirm whether the feed supports the
observation and queue assumptions. Downgrade features or stop if it does not. No broker is assumed.

- Build a versioned event schema with source sequence number, exchange time, receive time, local
  availability time, instrument, event type, price in ticks and quantity in lots. Preserve raw data,
  vendor corrections, session calendars and corporate actions with provenance and access restrictions.
- Reconstruct books from snapshots and deltas. Quarantine sequence gaps, duplicates, crossed or
  stale data under explicit venue rules. Make feature availability depend on receive time.
- Freeze chronological splits before first access. Only after A, use B to fit scaling, spreads, depth, order arrival,
  cancellation, impact, latency and volatility distributions using the training period only.
  Compare distributions and tail behaviour on separate development periods.
- Implement a common observation builder and action translator. Map simulated price, size, position,
  cash and time units explicitly. Reject unsupported actions. Verify feature ordering and rounding
  at the tick and lot boundaries.

**Exit.** Golden event sequences yield identical replay and streaming observations. Injecting a
future event cannot change an earlier decision. Publish calibration tolerances and observed
differences by regime. Unsupported assumptions block progression for that market.

### Phase 7 — Historical replay and qualification

For A use the locked first-transfer protocol above. For subsequent research and qualification,
use rolling chronological train, validation and forward-test windows. Purge overlapping outcomes
and leave a gap covering the relevant lookback and holding periods. Preserve point-in-time universe
membership and delistings. Reserve a final untouched period with an independent evaluator.

Model data delay, inference, outbound latency, acknowledgements, cancel races, queue priority,
partial fills, fees, spread, funding, borrow, market impact and conservative end-of-session exits.
Never assume a fill merely because a quote touches the order price. Historical events cannot react
to hypothetical orders. Bound participation, vary fill assumptions and compare with interactive
simulation. Exclude strategies whose apparent advantage depends on unsupported volume or priority.

Compare flat, simple quoting, a relevant passive benchmark and the incumbent on identical windows.
Report net P&L, drawdown, expected shortfall, inventory, turnover, slippage, exposure, fill rates,
tail latency and capacity by session and regime. Stress widening spreads, thin books, missing feeds,
halts, delayed cancels and higher costs. Distinguish the performance of the training recipe across
seeds from that of the exact frozen model selected on development data.

**Exit.** Lock one bundle before confirmation. Pass phase 2 on independent windows and the sealed
period under the approved risk and execution assumptions. A failed release returns to development.
Retire the exposed holdout and acquire genuinely fresh evidence before another release decision.

**T4.** Use the frozen release qualified on D. Adaptive research arms grant no permission
to change production weights or active market assumptions.

### Phase 8 — Build the release bundle and shadow service

Package the weights, architecture, normalisation, feature schema, decision clock, action decoding,
randomness policy, dependency versions, approved instruments, evidence and expiry as a single
immutable release. Verify all digests and the approved identity before loading. Test that a changed
feature order, wrong account mode, expired approval or unknown version prevents activation.

Operate shadow inference only with separately approved read-only data access. The service records
intent, input timestamps, feature digest, predicted orders, model latency and simulated fills.
There is no order endpoint in this mode. Replay captured inputs to compare offline and online
decisions. Track missing data, drift and performance across market conditions.

**Exit.** Demonstrate decision parity within documented numerical tolerance, zero order submissions,
complete decision logs, acceptable tail latency and coverage of the approved session and regime
matrix. A backtest that fails to reproduce in shadow returns to phase 6 or 7.

### Phase 9 — Paper execution and independent risk controls

Build and fault-test a fake broker before any authorised paper connection. Give the paper adapter
only a paper account allowlist. Keep live credentials inaccessible. Route each proposed order through
an independent service which can reject or reduce it. Never let the model call the broker directly.

| Control | Required behaviour and test |
|---|---|
| Pre-trade | Check data freshness, instrument, session, lot, price collar, buying power, short permissions, position, outstanding orders, gross and net exposure. Reserve exposure atomically across pending orders |
| Order lifecycle | Persist unique client IDs before sending. Handle rejected, partial, filled, cancel-pending, cancelled and unknown states. Deduplicate executions and reconcile late fills |
| Connection loss | Stop new risk. Query broker positions, cash, orders and executions on reconnect. An ambiguous acknowledgement must never cause a blind retry |
| Loss and conduct limits | Enforce independent loss, drawdown, concentration, order-rate, cancel-rate and self-trade controls. Escalate anomalous activity and retain the event trail |
| Emergency stop | Block new risk, request cancellation, verify remaining orders and exposure, and alert the operator. Allow only pre-authorised risk reduction under the incident policy |
| Recovery | Start halted after a crash. Rebuild state from the journal and broker. Require reconciliation and operator acknowledgement before re-enabling |

Paper fills can be optimistic. For example, [IBKR documents simulator limitations](https://www.interactivebrokers.com/support/faq/content/limitations-paper-trading-account-35807733).
Compare latency, rejects and fills to replay assumptions. Record differences and repeat qualification
when the execution model changes materially.

**Exit.** Demonstrate zero unexplained reconciliation differences, zero duplicate orders in fault
tests and fail-closed handling of every injected risk breach. Complete an operator-observed stop
and restart drill and the predeclared number of sessions. A paper profit alone cannot authorise live access.

**T5.** Pilot and ongoing review are conditional. Evidence can support remaining halted indefinitely.

### Phase 10 — Decide whether to permit a limited live pilot

A named operator must verify applicable broker, venue, account, tax, regulatory and data obligations
for the chosen jurisdiction, with qualified advice where needed. [FINRA Notice 15-09](https://www.finra.org/rules-guidance/notices/15-09)
is a reference for engineering controls in the US securities context. Applicability depends on the
actual activity and entity.

The owner signs off on one bundle digest, account, instruments, trading window, supervision, maximum
capital at risk, risk limits, escalation contacts, expiry, emergency procedure and rollback target.
Leave live access disabled if any field is missing. Use dedicated least-privilege access, disable
withdrawal permissions where available and separate live and paper endpoints. Verify account identity
on startup and reconnect. No automated transition from paper to live is allowed.

Start only under a separate explicit instruction with the smallest approved exposure and a present
operator. Compare actual fills, slippage, impact, fees, errors and risk usage to the frozen forecast.
Stop at expiry or any hard breach. Record incidents and reconcile independently. If positions remain,
follow the approved exposure-management procedure before resuming or switching models. A software
rollback cannot reverse fills.

**Exit.** Operator and owner review actual execution against the predeclared tolerances. Decisions
are retire, investigate, repeat at the existing limit or separately approve a specific increase.
There is no automatic increase in size. An unprofitable or operationally unsuitable candidate can
be retired permanently.

### Phase 11 — Ongoing operation and offline improvement

- Monitor feed health, latency, policy drift, inventory, realised and unrealised P&L, risk usage,
  execution quality and reconciliation. Define alert ownership and response deadlines before release.
- Feed only sanitised, permitted observations back to research. Drift opens an investigation.
  It cannot trigger live weight updates, risk changes, automatic retraining or a model swap.
- Keep a frozen incumbent, an inactive previous bundle and a halt option. A challenger passes
  the same independent evaluation, shadow, paper and release review. Revalidate after material
  broker, instrument, data, model or execution changes.
- Exercise disconnect, stale-price, loss-limit, unexpected position and rollback drills periodically.
  Record incident timelines, corrective actions and evidence required for reactivation.

**Exit for each review cycle.** Publish a signed decision to retain, replace, suspend or retire.
Expired approval, missing evidence or an unresolved incident leaves trading halted.

## 4. Delivery and resource plan

Keep each change independently reviewable. The first three PRs need synthetic fixtures only.
No phase requires a new service or paid dependency until local files demonstrably fall short.

| Package | GitHub work and entry condition | Evidence for review |
|---|---|---|
| C1 | [#620](https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction/issues/620) → [#632](https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction/issues/632) | Complete, interrupted, smoke and corrupt fixtures with explicit provenance |
| C2 | [#621](https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction/issues/621) after [#620](https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction/issues/620) | Read-only importer and a false price-collapse gain rejected |
| C3 | [#622](https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction/issues/622) with [#652](https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction/issues/652) after [#621](https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction/issues/621) | Four independent cell decisions and fixed risk calibration record |
| C4–C5 | [#623](https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction/issues/623) with [#653](https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction/issues/653) after [#622](https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction/issues/622) | Matched study spec, approval checks, cost ledger and frozen eligibility roster |
| R1 | [#610](https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction/issues/610), [#623](https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction/issues/623) → [#624](https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction/issues/624) with [#633](https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction/issues/633)–634 | Transfer guards, diverse population, equal-budget evidence and owner decision |
| R2 | [#656](https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction/issues/656) after [#621](https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction/issues/621) | Challenges and protected holdouts remain separate |
| R3–R5 | [#657](https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction/issues/657), [#658](https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction/issues/658) and [#659](https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction/issues/659) after [#621](https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction/issues/621) | Formula controls, censored fills and same-trader sequences |
| R6 | [#660](https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction/issues/660) after [#659](https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction/issues/659) | Matched interventions and short-horizon planning checks |
| R7 | [#661](https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction/issues/661) after [#623](https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction/issues/623) | Reviewed graphs, ablations and evidence of reproducibility |
| R8 | [#625](https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction/issues/625) after [#624](https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction/issues/624). [#645](https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction/issues/645) → [#646](https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction/issues/646) → [#647](https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction/issues/647) → [#648](https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction/issues/648) → ([#649](https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction/issues/649) and [#650](https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction/issues/650)) → [#651](https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction/issues/651) | Replay, diagnosis, adapters, fake loop, controller comparison, isolation and handoff |
| T1 | [#654](https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction/issues/654) after [#632](https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction/issues/632), shared with [#635](https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction/issues/635) and [#637](https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction/issues/637) | Golden events, delayed inputs, independent accounts and no historical fitting |
| T2 | [#655](https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction/issues/655) after [#653](https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction/issues/653) and [#654](https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction/issues/654) | Qualified frozen primary, locked roster and isolated adaptive comparisons. Separate rights and run approval required |
| T3 | [#626](https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction/issues/626) with [#635](https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction/issues/635)–636, then [#627](https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction/issues/627) with [#637](https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction/issues/637)–638 | Fit on B only after A. Validate on C and seal D for one release |
| T4 | [#628](https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction/issues/628)–629 with [#639](https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction/issues/639)–642 | Shadow parity, paper isolation, reconciliation and observed recovery |
| T5 | [#630](https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction/issues/630)–631 with [#643](https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction/issues/643)–644 | Explicit pilot decision, protected access and recurring operator review |

**Budget accounting.** At the existing size, two four-seed tracks would require 536,870,912 training
steps before confirmation, opponents and optional research. This illustrates scale only. The
one-learner plan estimates 1.4 GPU hours for four seeds before champion matches. Outside flow
requires its own estimate. These figures allocate no resources.
Measure compilation, evaluation, storage and peak memory separately when authorised. Cap wall
time, GPU time, trials, retries, disk and paid usage in each plan. Reserve confirmation capacity
before search. Charge failed attempts. Stop proposing work when the next trial would exceed any cap.

**Decisions still open.** Before the first comparison, choose its compute ceiling, detectable gain,
seed count and test suite. Before data acquisition, choose the market, universe, horizon, data rights
and execution assumptions. Before live consideration, name the operator and approve numeric limits,
minimum evidence windows, outage handling and jurisdiction-specific review. No missing value defaults
to unlimited access or zero cost.

**First deliverable.** Implement the read-only importer and fixture tests. The first useful output
is a table explaining which baseline results are trustworthy, missing or ineligible, with links to
their source records. It should be possible to review that table without starting the trainer.
