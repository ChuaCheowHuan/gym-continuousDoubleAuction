# 35. Recursive improvement from self-play to a live trading pilot

**Proposed implementation roadmap · 2027-01-01 · baseline `c1f3899`**

The goal is to find out whether a repeatable research process can produce a policy that improves
after costs, holds up in unseen markets and can be operated safely. An acceptable outcome is to
retain the incumbent or stay out of the market. There is no target date for a live release.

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
| `evaluation/` | Own opponent suites, market scenarios, split manifests, paired scoring, integrity checks and verdicts |
| `market_data/` | Normalise permitted feeds, reconstruct books and produce timestamped features shared by replay and inference |
| `model_registry/` | Index immutable policy bundles, lineage, evidence and release status. Keep weights and licensed data outside Git |
| `deployment/` | Separate read-only inference, risk checks, order management, broker adapters and monitoring into distinct permission domains |

### Records to implement first

| Record | Required fields |
|---|---|
| Proposal | ID, parent IDs, hypothesis, changed keys and rationale, control, algorithm version, expected effect, falsifier, resource cap |
| Trial | Proposal ID, commit, resolved config digest, dependency lock digest, hardware, seed, split IDs, attempt, approval reference, timestamps and stop reason |
| Snapshot | Trial and iteration, weights digest, observation/action schemas, preprocessing, optimiser policy, champion ancestry, checkpoint format and restart history |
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

## 3. Build sequence

Phases 0–2 establish a baseline and protect the evaluation before adaptive search. Phases 3–5
improve the research process. Data work in phase 6 can proceed once the schema in phase 1 is stable.
Phases 7–11 qualify a specific frozen candidate. Each exit condition needs recorded evidence.

### Phase 0 — Preserve the baseline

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
| Did the candidate improve? | Compare paired candidate minus incumbent net returns after costs. Require the lower confidence bound to exceed the predeclared minimum useful gain |
| Is there an economic gain? | Also require a positive lower bound on absolute net returns against the flat alternative on the target benchmark |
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

### Phase 3 — Start with bounded configuration search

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

Begin with a fixed control and one-factor changes. A useful first proposal compares the current
reward terms with all three small terms zero, then compares lambda 0.99 and 0.95 with those terms
zero. Keep all other current settings fixed. This cannot identify interactions. A fourth arm with
the original terms and 0.95 would complete the factorial comparison.

Add random search as a reproducible baseline. Then compare successive halving and Bayesian search
using the same total cost. Give later budgets only to candidates with valid evidence. The existing
iteration-25 check measures activity. A budget ending before iteration 65 cannot assess champion
play. Require actual completed champion games for claims about self-play. Never let pruning conceal
failed seeds. Validate survivors from scratch with the full protocol.

**Exit.** Tests reject unknown keys, invalid parameter combinations, accidental default changes,
duplicate proposals and exhausted budgets. Identical inputs produce the same proposal sequence.
Only a separately approved worker can consume a proposal.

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

### Phase 5 — Improve the research process itself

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

### Phase 6 — Select a target market and calibrate the simulator

Choose one market, instrument universe, trading session, decision horizon, account type and broker
with the owner. Document jurisdiction, permitted data use, venue rules, borrow availability, order
types, tick and lot sizes, trading halts and fee schedule. Confirm whether the feed supports the
observation and queue assumptions. Downgrade features or stop if it does not. No broker is assumed.

- Build a versioned event schema with source sequence number, exchange time, receive time, local
  availability time, instrument, event type, price in ticks and quantity in lots. Preserve raw data,
  vendor corrections, session calendars and corporate actions with provenance and access restrictions.
- Reconstruct books from snapshots and deltas. Quarantine sequence gaps, duplicates, crossed or
  stale data under explicit venue rules. Make feature availability depend on receive time.
- Freeze chronological splits before calibration. Fit scaling, spreads, depth, order arrival,
  cancellation, impact, latency and volatility distributions using the training period only.
  Compare distributions and tail behaviour on separate development periods.
- Implement a common observation builder and action translator. Map simulated price, size, position,
  cash and time units explicitly. Reject unsupported actions. Verify feature ordering and rounding
  at the tick and lot boundaries.

**Exit.** Golden event sequences yield identical replay and streaming observations. Injecting a
future event cannot change an earlier decision. Publish calibration tolerances and observed
differences by regime. Unsupported assumptions block progression for that market.

### Phase 7 — Historical replay and qualification

Use rolling chronological train, validation and forward-test windows. Purge overlapping outcomes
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

| Order | Proposed PR | Evidence for review |
|---|---|---|
| 1 | Typed artefact schemas and read-only importer | Idempotence, corruption, missing files, stopped attempts and smoke exclusion |
| 2 | Independent economic scores and scripted controls | Exact cash arithmetic, fee accounting, collapse and trend counterexamples |
| 3 | Verdict engine and proposal-only controller | Deterministic examples, leakage checks, exhausted budget and no execution capability |
| 4 | Approved worker and resource ledger | Fake-worker cancellation, duplicate prevention, partial writes and restart recovery |
| 5 | Checkpoint transfer and population scheduling as separate changes | Shape guards, state transfer, diversity and equal-budget tests |
| 6 | Curriculum, strategy archive and isolated research proposals | Cross-play regressions, lineage and permission tests |
| 7 | Data contracts, calibration and replay in successive changes | Golden streams, time ordering, fill sensitivity and sealed split audit |
| 8 | Frozen inference, shadow capture and paper adapter | Parity, isolation, fault injection and reconciliation |
| 9 | Independent risk service, release controls and incident runbook | Operator drills and documented approval. Live activation stays separate |

**Budget accounting.** The existing plan estimates 1.4 GPU hours of training for four seeds,
up to about 6.1 hours including repeated champion matches, excluding compilation and scoring.
Three full configurations at those rates would be about 4.2 hours of training or up to about
18.3 hours with matches, before overhead. This is a planning estimate, not an allocation.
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
