# Self-play RSI v2 build plan

[Local workspace and reproduction paths](../../Research%20workspace.md)

20 December 2026 · **Stage 1c completed and failed. Training remains paused.**

[Design](Self-play%20RSI%20v2%20design.md) · [Results and reproduction](../../RSI%20v2%20evidence/Feasibility.md) · [Legacy plan](Self-play%20RSI%20build%20plan.md) · [Frozen Stage 2 criteria](../../../../.worktree/wt-option-b/packages/cda_selfplay/docs/stage2_plan.json) | [Stage 1c closeout](../../Stage%201c%20closeout.md)

## Decision record

| Item | Status | Consequence |
|---|---|---|
| Original Stages 0, 1a and 1b | Completed for v1 | Reuse the book, checks, throughput measurements and runner. Revalidate changed interfaces. |
| Original Stage 2, PR #450 through H | Failed | G remains the reference. H is the richest diagnostic. Stages 3–6 stay closed. |
| First-principles review | Completed | Separate a trader's private gain from financial P&L. Verify the outside option on both sides. |
| Frozen feasibility replay | Completed | 126 matched batches, 8,064 episode replays. No joint evidence of robust customer and supplier gains from continuous wide quotes in H. |
| Static economic frontier | Completed | Balanced intermediation has limited coverage. Profitable examples exist under explicit assumptions. |
| Stage 1c dynamic feasibility | **Completed in Codex. Both contracts failed.** | [11,264 episodes and the registered results](../../Stage%201c/Stage%201c%20results.md). No PPO training. |
| Stage 1c signal follow-up | **Completed in Codex. Both contracts failed.** | [10,240 episodes](../../Stage%201c%20signal/Signal%20results.md). Fixed quotes lost money against filtered traders. |
| Stage 1c supplier diagnostic | **Completed. Both contracts failed.** | [24,576 episodes](../../Stage%201c%20supplier/Supplier%20results.md). Price drift compromises B and D. |
| Corrected Stage 1c supplier comparison | **Completed. Both contracts failed.** | [24,576 fresh markets](../../Stage%201c%20corrected/Corrected%20results.md). Pricing checks passed. Neither supplier covered costs in any filtered block. |
| Stage 1c customer diagnostic | **Completed. Both contracts failed.** | [24,576 fresh markets](../../Stage%201c%20customer/Customer%20results.md). Customer D nearly broke even under v2. Both suppliers still lost. |
| Stage 1c economic feasibility review | **Completed. Both contracts failed.** | [24,576 fresh markets](../../Stage%201c%20economic/Economic%20results.md). Balanced demand improved legacy inventory exposure and v2 customer welfare, but failed every filtered joint gate. |
| Stage 1c informed participation and demand-flow | **Completed. Both contracts failed.** | [73,728 fresh markets](../../Stage%201c%20informed/Informed%20results.md). Selective informed trading reduced costs and improved aggregate welfare, but no active filtered cell passed. |
| All later work | Proposed | Every threshold below is a draft until registered before its experiment. No automatic release of training. |

**Decision after Stage 1c.** Keep Stage 2a closed. Neither contract cleared any of the eight blocks on either split under the registered scripts. The fixed supplier, customer and signal rules are a limited test of feasibility. This result leaves open the possibility of other voluntary strategies. The sections below preserve the plan used for that decision.

### How to read the scores

The original A and B curriculum required 90% mean completion and the activity floor in all 16 evaluation markets three times consecutively. The original C test required each of six conditions on at least seven of eight training seeds, with stalls counted as failures. It used 95% completion, falling slippage, bounded inventory, median activity of at least one fill per seat per 50 steps, all five facts inside bands and 80% eligible-market presence of each role. The [official record](../../../../.worktree/wt-option-b/packages/cda_selfplay/docs/stage2.md) stands. H advanced eight through A and five through B. All five failed the retail test.

V2 separates economic feasibility, learnability and robustness. **2a, 2b and 2c below are new experiments.** They do not correspond to the old fee phases. A customer can rationally decline an expensive fill under a private preference. Use participation surplus to judge that voluntary choice. The original deadline score stays mandatory for any claim that v1's execution task is solved. Publish both scorecards. If strict execution remains a prerequisite for the project, keep Stage 3 closed until the deadline scorecard also passes. Approve that scope decision before any training.

## Stage 0v2 · Freeze the test before spending GPU time

1. Record the economic question, user approval, assigned agent, code and config hashes, changed components, seed lists, primary test, maximum budget, failure action and artifact paths. Log these exploratory probes separately from confirmatory arms. Retain all failed trials. Count a search as one arm with an internal trial ledger.
2. Preserve the original worktree, run folders and evaluation keys. Reserve 0–7 for paired development comparisons. Freeze fresh independent confirmation seeds and scenario keys before opening results. Use disjoint random streams for value, private traits, order priority, action sampling and policy initialization. A reused H market is development evidence.
3. Keep the anchor fixed. Lock the later opponent split before candidate work. The original minimum allocation is three training, two validation, two held-out and one sealed population plus two sealed variants. For v2, generate these **separately** from the eight public development runs. Exclude every population inspected for design choices. Store access logs and hashes. If inference requires more populations, allocate them before testing.
4. Retain the [statistical protocol](../../../../.worktree/wt-option-b/packages/cda_selfplay/docs/statistics.md) and [judge](../../../../.worktree/wt-option-b/packages/cda_selfplay/docs/judge.md) except for explicitly versioned changes. Freeze one compound primary decision per stage, paired comparisons, failure treatment and reporting. Stage 2 thresholds are engineering screens. They do not provide a confidence level.

## Stage 1c · Can voluntary trades benefit both sides?

**Purpose.** Disprove a bad contract cheaply. Establish a reachable trade with independent willingness on both sides, competitors, real inventory exposure and normal fees. Passing shows that the market can support the behavior under tested rules. Learning remains a separate question.

### Build and test without optimization

- Add a versioned diagnostic adapter using the existing book, matching, cash and fee calls. Keep v1 defaults immutable. Implement the private-benefit function and the audit ledgers in the [design](Self-play%20RSI%20v2%20design.md). Cross-check small books with a direct scalar calculation.
- Test no orders, cancellation after partial fills, inventory between bins, zero market quantity, signed quantities at both caps, crossing limits, execution sequence, both fee sides, exact customer payment, settlement, zero demand, overshoot, reversal, timeouts and resume. Check that a round trip at fixed value only loses fees at the same price, private rewards telescope and an idle customer receives its analytic alternative. Verify the actor cannot infer hidden value or other traits through logs or observations.
- Reproduce the G/H reference keys with the old path. Check every step for cash, position and fee reconciliation, and test the terminal-depth stress on empty, one-sided and deep books. Reject accounting failures immediately.
- Measure requested buy and sell volume, matched volume, residual inventory required, and best achievable service in a frictionless capacity calculation. For a common deadline let D be net signed desired inventory and C the aggregate spare capacity of unconstrained seats. At least max(0, |D| − C) lots must remain unmet if preference seats cannot overshoot. Report staggered deadlines separately. Validate tiny cases by enumeration. This is an optimistic feasibility bound.

### Predeclare one diagnostic policy pair

Use only each seat's own information and the public book. For the initial positive control give two diagnostic seats no preference or signal. Have each quote five lots at ±16 around the public reference, withdrawing only the side increasing exposure at 20 lots. Clip at 20, permit the reducing side and send no market corrections. Rotate seat indices. Other seats may trade, wait or abstain. For the first pricing test set signals off, then restore normal information. A customer takes at most five lots in the desired direction only when the displayed all-in cost relative to its own value estimate plus incremental remaining risk is below its incremental benefit. Use the public reference without a signal. For v1 compute that benefit from the avoided deviation and deadline cost for the same hold-to-deadline path, including subsequent inventory cost. For v2 use marginal terminal benefit. Include bid and ask direction tests. This rule is a simple feasible witness with imperfect information. It can fail even when better policies exist.

For normal-information controls, add a diagnostic signal trader in a separate seat who takes at most five lots when its private estimate exceeds the all-in price by the remaining incremental risk cost, symmetrically for sales. Freeze the order of signal and preference decisions for overlapping traits. Compare the same customers against one and two quoters, with matched draws and unused diagnostic seats idle. Never train on these traces or deploy a scripted seat in learned evaluation.

| Batch | Conditions | Decision use |
|---|---|---|
| Arithmetic controls | Flat value, zero benefit, positive balanced example, same-price round trip | Exact expected transfers and signs. A failed identity blocks all subsequent work. |
| Primary | Legacy versus proposed mixed benefits, two competing suppliers, natural demand imbalance, normal signals, 40/80 fees, zero random orders | Measure simultaneous viability on each contract. |
| Counterfactuals | One change at a time from primary. One supplier, ±5 quotes, no signal, no need, balanced demand, zero fees, 20/40 fees, lower benefit mix, fixed G/H opponents where interfaces permit | Locate dependence on subsidy, risk, information or a single opponent. No selection on these outcomes. |
| Challenge | Repeat the fixed policy on unseen keys with both fees and competition intact | Detect sensitivity to market draws before spending a training budget. |

Use eight blocks of 64 markets per condition, 512 steps, with paired keys. Predeclare at most 24 conditions including controls per development block and two confirmation conditions. Maximum 13,312 episodes, 6,815,744 market steps. Log the actual count. No learning, search or automatic retry with wider spreads.

**Primary feasibility screen.** On at least seven of eight blocks in both primary and challenge, require all of the following jointly for a contract. Both suppliers separately have positive average net P&L and positive average participation surplus. Customers including abstainers have positive average surplus versus flat. Median voluntary executed customer volume per market is positive. The full-market sum of participation surplus is positive. All hard accounting, position and privacy checks must pass in every market. Include inactive seats and zero-fill outcomes in denominators. Report outcomes by risk and benefit group, the fraction worse off, residual exposure, liquidation sensitivity and interval estimates. If a group finances gains by persistent losses, investigate before promotion. The seven-block rule is a proposed repeatability screen inherited from the eight-seed convention. Market blocks measure scenario variation only.

| Result | Action |
|---|---|
| Legacy passes | Prefer the smaller change. Test voluntary actions under legacy economics first. |
| Only v2 passes | Request approval for the versioned private-preference task and its separate scorecard. |
| Neither passes | Keep training paused. Inspect costs, capacity, price formation and the witness policy. No impossibility claim from one failed rule. |
| Gains require random flow, a generous tail alone or favorable settlement | Reject the mechanism as a basis for training until independently justified. |

## Stage 2a · Can learners choose to trade?

Start only after a signed contract choice and a separate training go. One shared actor and critic, eight seats, 64 parallel markets, no random orders, 512 steps per episode, 128 steps per rollout, four epochs and eight minibatches. Each iteration covers 8,192 market steps, 65,536 seat decisions and 16 episode equivalents. Continue through rollout boundaries. Use the same order interface for all seats. Keep scripts, target labels, replay pretraining and frozen G/H weights outside learning.

**Budget.** One registered reference, eight seeds, 1,000 iterations per seed maximum. Evaluate every 50 iterations on 16 development markets. Use the fixed final checkpoint on 64 fresh greedy markets per seed and a matched sampled-policy sensitivity. Stop the entire arm on a broken invariant. A predeclared futility stop is allowed when two completed seeds make seven joint passes impossible. Mark unrun seeds explicitly. Never substitute a best checkpoint or present survivors as the full cohort.

**Primary screen.** Require seven of eight seeds jointly to have positive mean customer surplus over flat, positive mean full-market surplus, and median activity ≥1 fill per active seat per 50 steps. Require positive average full-episode P&L and surplus for the supplier cohort. Define the cohort on a separate 64-market characterization panel, by policies and observable trait strata supplying both sides at least half of steps and more passive than aggressive lots. Freeze membership before scoring. Report all seats in those strata on test markets including idle outcomes. Missing suppliers fail. Any invariant failure blocks promotion. Record the old census, exact completion, gap, costs, inventory tails and who funds each gain. A learner that abstains rationally in every market fails the activity test.

Report fills, quote availability, surplus and inventory by episode third. Require a positive median fill count in each third across the evaluation markets in each passing seed to rule out settlement-only activity. If the diagnostic pair passes but learners fail, isolate representation, action use and credit assignment on frozen policies. If independent action sampling restores liquidity only at evaluation, investigate coordination. If customers overtrade, measure repeated crossings, post-fill regret and counterparty losses. Do not automatically raise penalties or extend training.

## Stage 2b · Does separate learning improve robustness?

Run only when the 2a policy is viable or a registered failure diagnosis specifically implicates synchronized choices. One shared network is the low-cost control. Compare two groups of four seats, then eight independent learners only if the result can change the decision. Each network has its own initialization, optimizer and critic. Shuffle group membership at reset and balance trait exposure. Never allocate an economic role to a network.

Match total transitions, scenario keys, iterations, PPO epochs and per-transition reuse. A one-network arm receives eight times the transitions per network of an eight-network arm. Report that asymmetry and compute separately. In cross-play, replace half the seats with an independently trained population, reverse who supplies each half and rotate seat mappings. Fix pairings and previously unseen scenario keys before scoring.

**Primary comparison.** Compare paired cross-play surplus per seat at retail fees with 2a guardrails intact. Predeclare a minimum improvement and statistical power using development dispersion before launching a challenger. No improvement or inconclusive power keeps the simpler topology. Log action agreement conditional on traits, entropy, role concentration, post-fill losses, self-play versus cross-play deterioration and wall time. A topology failing 2a cannot advance on diversity alone. Cap each authorized challenger at the 2a budget. Test challengers in fixed order and count each.

## Stage 2c · Does the result survive realistic costs and time?

Freeze the chosen topology and contract. Test independently trained populations over eight fresh seeds, 64 fresh evaluation markets each. Primary conditions remain 40/80 fees, 512 steps, normal signal mix and zero random orders. Probe fee relief, weaker signals, demand skew, benefit reduction, randomly permuted opponents, wider ticks and volatility shifts individually. Report 0%, 2% and 10% random share as sensitivities. Zero remains decisive.

Compare 512 and 1,024 steps at equal total market steps. Keep 128-step rollouts, bootstrap on truncation and report the halved number of complete episodes. In a deadline comparison keep absolute deadlines fixed first, then separately scale deadlines. Compare normalized risk with fixed per-step risk. Separate discount sensitivity from the horizon. At γ = 0.99 a payoff 512 steps ahead has weight about 0.0058. This observation alone cannot diagnose learning capacity. A longer horizon needs a registered benefit and an independent training allocation.

**Primary decision.** Require seven of eight seeds jointly passing 2a in native and mixed-population markets, the original five median fact bands, and at least 80% presence for each applicable behavior in eligible markets. Define voluntary service as a preference holder executing positive desired quantity with positive participation surplus. Retain the original maker and informed rules. Report all eligibility counts and fail missing categories. The [instrument definitions](../../../../.worktree/wt-option-b/packages/cda_selfplay/docs/instruments.md) control the five statistics. Require all hard invariants always. Repeat the original six-condition deadline test for the legacy claim. A service result under v2 cannot be entered as an executor pass under v1. If this fails, stop before candidate optimization. After passage run the once-only recorded-data comparison for descriptive realism.

## Stages 3–6 · Demonstrate and challenge financial edge

| Stage | Primary question and release rule |
|---|---|
| 3 · Candidate | Can a zero-signal, zero-preference seat earn after fees? Rotate the focal seat. Compare paired after-fee return on starting capital against flat, with random and incumbent controls. Require a significant positive floor, five positive results among the first six candidate seeds and the frozen informed share. |
| 4 · League | Does history improve held-out financial edge versus matched no-league training? Freeze weights every 20 iterations, FIFO 20 bundles. Sample current with probability ½ per seat, otherwise a uniform snapshot, enforcing at least two current seats. Update current actors only. Require paired improvement, healthy markets and ≥70% of positive pre-challenge edge against a fresh exploiter trained for 25% of candidate environment steps. |
| 5 · Refinement | Does the selected change exceed the preregistered improvement margin against the best earlier version? Search only on validation opponents. Refresh a saturated panel only after it improves immutable anchor ranking. |
| 6 · Sealed | Freeze everything. With explicit typed approval run the Stage 3 financial bar once on the untouched population and two market variants, with the challenge and integrity checks. Log access. A failed sealed test ends the claim. |

Before Stage 3 revalidate told-value, planted-signal, null and need-only anchors. Check signal quality ordering and absence of exploitable marking artifacts. Keep residual rule P&L below 10% of absolute edge. A nonpositive informed benchmark blocks the share test. Begin the power calculation at one quarter of positive informed return. Freeze share, minimum effect, independent populations and seed count before candidate training. If eight seeds are inadequate, redesign the test before spending held-out data.

Resolve the original five-of-six and sequential-look ambiguity in the registration. Proposed Stage 3 uses the three-seed futility look, a five-seed interim report without promotion and a single eight-seed decision at one-sided α = 0.025, plus the first-six sign rule. Later paired improvement tests retain the three, five and eight seed schedule with the first look for futility and α = 0.025 at each possible success look. Report paired differences per training seed averaged across matched populations, population-wise sensitivity, signed ranks and uncertainty. Do not count seats or episodes as independent trained agents. Use independent additional panels before making a broader claim about unfamiliar populations. Keep sealed access separate from development and tuning.

## Resources, records and stop rules

H used 2 h 24 min 42 s for 16,900 iterations on the local RTX 4060. At that historical rate, 8,000 iterations would take about 69 minutes for a shared arm before new overhead. This extrapolation does not price independent networks, additional evaluations, coding or the diagnostic adapter. Profile those separately before approval. The former 50–80 hour estimate is obsolete for v2. No job is scheduled.

Every run writes its manifest, arms ledger row, checkpoint and optimizer state, RNG state, progress cursor, device versions, seed-level outcomes, intervention costs, aggregate tables, deviations and signed decision. Resume approved interrupted work from a validated checkpoint only while the authorization is active. A pause overrides auto-resume. A changed contract or primary test receives a new version. Never silently discard a seed, retune a gate after looking, start the next stage on a timer, run an unapproved L3 implementation or open the sealed set early.

## Stage 1c signal follow-up · completed

The [first review](../../RSI%20v2%20evidence/Feasibility.md) and [dynamic test](../../Stage%201c/Stage%201c%20results.md) preceded the [signal test](../../Stage%201c%20signal/Signal%20results.md). All 19 combined regression and integration tests passed. The signal test followed these instructions.

1. Preserve legacy as reference, v2 as comparator, normal retail fees, two competing suppliers and the original gate. Freeze the customer estimates, preferences, deadlines and public value paths across treatments.
2. Change only the dedicated trader. Pair abstention, low and high signal quality with the original rule and a causal uncertainty-aware estimate. Log trade reversals, costs and utility separately. Reserve new confirmation keys.
3. Before starting, specify a participation safeguard by signal quality. A group reliably losing to abstention must block advancement even if aggregate surplus is positive. Avoid selecting on the previous challenge results.
4. If the supplier still loses without a weak counterparty, test inventory-aware quoting in a separate approved arm. No training, changes to existing acceptance criteria or automatic follow-up are authorized.

## Stage 1c supplier diagnostic · completed under the following instructions

The fourth condition was met. Test the original fixed rule, inventory skew, public price protection and their combination in paired scripted markets. Hold customers and the dedicated trader fixed across supply rules. Repeat with abstention and both filtered qualities. Retain the primary 40/80 basis point fees for both contracts, original eligibility checks, signal safeguard and customer-volume floor. Use fresh scenario keys and predeclare rule parameters, coverage and the primary comparison before execution. Track both supplier P&L and risk, adverse markouts, customer costs and terminal liquidation. The v2 customer problem persists even with no signal trader. A supplier gain cannot waive that failure. Training remains paused.


## Original supplier handoff · superseded by corrected comparison

The [supplier diagnostic](../../Stage%201c%20supplier/Supplier%20results.md) failed every filtered block. All 28 Stage 1c tests passed, including a regression reproducing nonpositive bids under repeated inventory skew. Before any new experiment, separate the supplier price estimate from its own inventory adjustment and instrument order prices and fee increments. Retain A and C as controls for a fresh registered comparison. Review v2 customer losses independently. No follow-up run is authorized.


## Corrected supplier handoff · superseded by customer comparison

The [corrected comparison](../../Stage%201c%20corrected/Corrected%20results.md) fixed recursive skew and verified intrastep prices and fees. All 42 tests passed. No treatment cleared any filtered block. [V2 customer accounting](../../Stage%201c%20corrected/Customers.md) shows large inventory charges for low-quality customers and execution losses for those relying on public prices. Next consider a separate customer valuation and timing diagnostic before changing preferences or settlement. No further run is authorized.


## Customer handoff · superseded by economic review

The [customer comparison](../../Stage%201c%20customer/Customer%20results.md) passed 55 regression and evidence tests. No strategy cleared the joint gates. Under v2, D passed the customer component in seven of eight development blocks but five of eight challenge blocks at each filtered quality. Review the economic basis for private benefits and settlement before further policy changes. Consider a scripted comparison of natural versus matched customer arrivals under unchanged baselines. No follow-up experiment or learning is authorized.


## Economic feasibility handoff · superseded by informed participation review

The [Stage 1c economic review](../../Stage%201c%20economic/Economic%20results.md) ran both unchanged contracts with natural and exactly balanced requested demand, retaining A and D customer rules and corrected supplier D. All 24,576 scripted markets completed. Both contracts scored zero joint passes in every filtered decision cell. Legacy A with matched demand and the signal trader idle jointly passed both splits, but neither filtered-quality condition passed. Under v2, matched customer D cleared the customer component in all eight blocks of both splits and qualities, while both suppliers and the market component failed throughout. Matching also reduced requested volume, so a fixed-volume sign-imbalance and timing diagnostic is a useful next comparison.

Before another policy experiment, independently specify the customer service motive, private premium, delivery horizon and settlement accounting. Preserve the original natural contracts, 40/80 bps fees, 16/32 tick exit stresses and joint gate. Register any revised contract and fresh development/challenge keys separately. A matched-only or idle-only result cannot authorize Stage 2. Keep training paused pending a separately authorized follow-up.


## Current handoff - final Stage 1c behavioral diagnostic completed; training paused

The [informed participation and demand-flow diagnostic](../../Stage%201c%20informed/Informed%20results.md) completed 73,728 markets under both existing contracts with all 77 regression and evidence tests passing. Selective informed rules B and D passed the signal participation component in every filtered block. Under natural v2 D, informed turnover dropped by approximately 85% and the aggregate challenge deficit approached zero. Fixed gross demand minimization and matched/independent release timing identified additional inventory and availability effects. V2 D with delayed releases achieved positive aggregate challenge outcomes, but supplier net wealth and surplus failed and the independent exit stresses were unfavorable. Every active filtered cell scored 0/8 jointly. This concludes the behavioral diagnostics under legacy and v2.

The [v3 paper proposal](../../Stage%201c%20informed/V3%20proposal.md) defines a possible external procurement/disposal service, abstention backup, delivery event, benchmark and transfer ledger. Independently justify its inputs and register any revised economics separately before implementation. Both old natural contracts, 40/80 bps fees, joint acceptance criteria and 16/32 tick exit stresses stay as controls. No further behavioral search, revised-contract implementation or training is authorized by this completed review.
