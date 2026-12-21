# Self-play RSI design and implementation plan

[Local workspace and reproduction paths](Research%20workspace.md) | [Research archive and artifact index](archive/README.md)

**20 December 2026 · Stage 1c closed · Training paused · V3 is a paper proposal**

Can a trader with no private signal or customer obligation earn repeatable financial returns after retail fees against unfamiliar, adapting opponents? The project tests that question in a simulated continuous double auction. Recursive self-improvement (RSI) enters only when the system can distinguish a genuine improvement from noise.

**Current decision.** Both existing contracts failed economic feasibility. Every active filtered comparison in the final diagnostic passed **0 of 8 blocks**, against a requirement of seven. Stop behavioral searches under legacy and v2. Preserve both as controls. The next deliverable is a defensible specification of a customer service and its settlement terms. No v3 implementation, simulation, training or sealed evaluation is authorized.

| Where to go | What it answers |
|---|---|
| [1. Evidence and decision](#1-evidence-and-decision) | Why learning is paused and what remains unresolved |
| [2. Market and accounting](#2-market-and-accounting) | What is fixed, what traders know and how to measure outcomes |
| [3. V3 service proposal](#3-v3-service-proposal) | What must be justified before writing code |
| [4. Implementation and acceptance](#4-implementation-and-acceptance) | What to build, test and register if approved |
| [5. Learning and financial evaluation](#5-learning-and-financial-evaluation) | What a passing contract would unlock for review |
| [6. Research controls](#6-research-controls) | Who can change what, how to reproduce results and when to stop |

## 1. Evidence and decision

Three questions determine the order of work. Can participants benefit from trading voluntarily? Can reinforcement learning discover and sustain those behaviors? Can an unprivileged candidate earn after fees under independent evaluation? Each question requires its own evidence. A healthy market is a prerequisite for testing financial edge.

### Why the project returned to feasibility

Stages [0](../../.worktree/wt-option-b/packages/cda_selfplay/docs/stage0.md), [1a](../../.worktree/wt-option-b/packages/cda_selfplay/docs/stage1a.md) and [1b](../../.worktree/wt-option-b/packages/cda_selfplay/docs/stage1b.md) established the evaluation design, simulator choice, market checks and instruments. The original [Stage 2 experiments](../../.worktree/wt-option-b/packages/cda_selfplay/docs/stage2.md) failed. G remains the learning reference and H the strongest diagnostic. Five H seeds reached retail evaluation. Mean completion fell from 91.22% with random orders to 57.96% without them. None of 320 unsupported retail markets had a qualifying maker.

In [frozen replays](RSI%20v2%20evidence/Feasibility.md), suppressing one uninformed trader's market orders while retaining its quotes improved its utility at all 21 H exits. Wide quotes improved execution but exposed suppliers to losses. The team therefore tested voluntary participation with scripts before funding another learning run. The replay cannot identify the training cause or prove that every possible policy fails.

### What Stage 1c established

Each study below used its own A–D labels. The final comparison fixed **supplier D** (public updates and corrected inventory skew) and **customer D** (filtering and waiting) while varying the informed trader and demand flow.

| Study | Episodes | Finding that determines the next decision |
|---|---:|---|
| [Baseline](Stage%201c/Stage%201c%20results.md) | 11,264 | Supplier gains depended on a trader making costly mistakes with noisy observations. |
| [Signal](Stage%201c%20signal/Signal%20results.md) | 10,240 | Causal filtering reduced reversals and exposed supplier losses. |
| [Supplier](Stage%201c%20supplier/Supplier%20results.md) | 24,576 | Reapplying skew to the suppliers' own midpoint caused price drift. Exclude B and D from economic conclusions. |
| [Corrected supplier](Stage%201c%20corrected/Corrected%20results.md) | 24,576 | A separate public anchor and one adjustment per quote fixed the defect. Both suppliers still failed. |
| [Customer](Stage%201c%20customer/Customer%20results.md) | 24,576 | Waiting and filtering reduced v2 holding costs but also reduced completion. |
| [Economic review](Stage%201c%20economic/Economic%20results.md) | 24,576 | Exact matching trimmed gross requested volume by 19.5%, confounding the effect of balance. |
| [Informed participation and flow](Stage%201c%20informed/Informed%20results.md) | 73,728 | Selective informed trading and fixed-volume demand controls improved welfare. Suppliers still lost with active informed trading. |

The [closeout](Stage%201c%20closeout.md) records 193,536 episodes and 99,090,432 steps, including the compromised panel. Scenarios repeat across paired treatments. The final study audited 1,152 batches and reported 77 passing tests.

### What still prevents advancement

The [final scorecards](Stage%201c%20informed/Scorecards.md) compare informed A (filtered), B (also considers waiting), C (also accounts for exit costs) and D (both). Selected low-precision challenge means below are ticks per episode. Supplier and customer columns are per supplier and per original target holder. Market surplus sums all eight seats.

| Contract and demand | Informed rule | Supplier surplus | Customer surplus | Market surplus |
|---|---|---:|---:|---:|
| Legacy, natural | D | −701 | +1,911 | +3,755 |
| Legacy, minimum imbalance | D | −252 | +2,098 | +5,029 |
| V2, natural | A | −548 | +75 | −880 |
| V2, natural | D | −294 | +83 | −22 |
| V2, minimum imbalance | D | −390 | +200 | −12 |
| V2, coordinated release | D | −328 | +225 | +155 |
| V2, independent release | D | −323 | +225 | +165 |

**Legacy distributes gains unevenly.** At fixed gross quantity, reducing imbalance cut supplier inventory cost from 736 to 256 ticks. The remaining loss blocked participation. A legacy control with coordinated demand, customer A and an idle informed trader passed both splits. It establishes conditional feasibility only.

**V2 remains sensitive to timing and settlement.** Under natural demand, informed D reduced turnover from 43.25 to 6.64 lots and direct costs from 910 to 88 ticks. Customers passed seven blocks per precision in each split, yet joint passes stayed at zero. Delaying release helped even when counterparties released independently. In the coordinated example, market surplus fell from +155 to −1,916 and −2,241 under the two exit stresses. This is why the next design decision concerns who ultimately takes the inventory and bears its risk.

## 2. Market and accounting

### Reference implementation

Use the [JAX core](../../.worktree/wt-option-b/packages/cda_selfplay/cda_selfplay) in the gym-CDA repository on the WSL2 GPU. Retain gym-CDA and RLlib as the matching reference and fallback. Reuse the existing runner, experiment ledger and sealed-access log through their interfaces. Keep diagnostic adapters and old run directories reproducible.

| Component | Reference specification |
|---|---|
| Auction | Eight trading seats, price-time priority, one-tick grid, starting common value 1,000, hidden random walk with jumps, 512 steps. Random orders off in decisive markets. |
| Costs and size | Maker 40 bps, taker 80 bps. Position cap 50 lots. Five-lot quotes. The proposed learning interface can take up to 20 lots. Registered scripts take up to five at displayed best depth and bound supplier exposure at 20. |
| Information | Reference draws are 40% no signal, 40% low and 20% high. Noise standard deviations are 40 and 8 ticks. The diagnostic fixes a dedicated trader's quality and rotates roles across seats. |
| Scripted proof of feasibility | Two competing suppliers, one dedicated informed seat and up to five customers. Include abstainers and zero-demand markets. Suppliers have no private signal. No scripts supply liquidity to the learned market. |
| Actor observations | Public book, tape, spread and clock, own orders, inventory, cash, cap, fees, risk, signal and applicable private terms. Mask missing fields. Exclude hidden value, future draws, identities, other private traits, evaluator labels and privileged reward history. |

### Four quantities to reconcile

1. **Financial wealth** at a common mark is `W = cash + q × V`, where cash includes fees once. Report change in ticks and relative to starting capital. At flat initialization, closed exchange inventory sums to zero and total wealth change equals negative fees. Reconcile external flows separately if the contract introduces them.
2. **Private benefit** measures service or preference value relative to the outside option. Keep it out of cash, collateral and financial rankings.
3. **Inventory cost** accumulates on actual exposure under each contract. Report signed and absolute holdings, duration, bound occupancy, drawdown and the worst 5% alongside means.
4. **Participation surplus** compares financial change plus private value less risk cost with abstention. Apply the outside option once. Verify that a customer doing nothing earns zero incremental surplus. Report each supplier separately and attribute gains and losses by counterparty.

For each **exit sensitivity**, clone the final book, cancel the focal seat's orders, consume available opposite depth and charge taker fees. Price residual lots at the worse of the adverse executable distance and the specified 16- or 32-tick stress, plus fees. With no depth use the stress distance. Each seat gets its own book copy. These results estimate exposure to liquidation and cannot represent simultaneous exits.

### Frozen economic controls

| | Legacy deadline obligation | V2 terminal preference |
|---|---|---|
| Customer motive | Avoid a missed target and deviation from it before the deadline. | Retain desired inventory at settlement. |
| Private terms | Signed target, staggered deadline, miss charge 0.05 reward units or 50 ticks per missed lot. Progress bonus off. | For signed direction `s` and size `Q`, benefit is `b × min(Q, max(0, s × q))`. Illustrative premiums are 12, 24, 32 or 48 ticks. |
| Exposure | Quadratic distance to target through the deadline, then quadratic distance to flat. Account for the cost of doing nothing. | Quadratic exposure to flat over the full holding period. At 512 steps use the inherited per-step risk draw. |
| Interpretation | Avoided penalties can raise welfare while financial returns remain negative. | Wrong-side and excess lots earn no extra benefit. Ownership-dependent value may be lost on liquidation. |

Preserve the original draws, code and scores. The [settlement analysis](Stage%201c%20economic/Economic%20interpretation.md) explains why observed break-even values cannot calibrate a new private benefit or holding horizon.

## 3. V3 service proposal

**Next deliverable — a reviewable contract specification.** Choose one fungible asset and a customer procurement or disposal commitment that exists before auction participation. Customers can use a backup service for any shortfall. A successful exchange transaction can save the incremental cost of that service. A supplier or unprivileged financial candidate has no delivery obligation.

The [paper proposal](Stage%201c%20informed/V3%20proposal.md) leaves the following inputs open. Record a source or a declared synthetic assumption, units, uncertainty and rationale for every choice. A synthetic scenario supports conclusions conditional on those assumptions.

| Decision to document | Evidence needed before registration |
|---|---|
| Service and outside option | Asset, customer, signed quantity distribution, arrival and deadline, backup provider, cost of complete abstention and treatment of partial fulfillment. |
| Marginal benefit | Incremental backup cost per lot above the benchmark value. Separate it from ordinary asset value. Justify it independently of previous deficits. |
| Delivery and price | Recipient or source, benchmark, publication time, settlement lag, collateral, processing cost and any additional exchange fees. |
| Exposure and welfare | Ownership and risk before and after transfer, residual positions, resource costs, external account and the treatment of failures or late delivery. |

### Settlement event to specify and test

Let `Q` be the signed obligation, `q` the position just before delivery, and `Vτ` the independent benchmark at deadline `τ`. A positive obligation means the customer procures for a recipient. A negative one means it disposes of goods from an outside source.

~~~text
x = sign(Q) × min(abs(Q), max(0, sign(Q) × q))
remaining obligation = abs(Q) − abs(x)
position after delivery = q − x
cash or receivable after delivery = cash + x × Vτ − processing cost
service credit = sum of marginal backup costs for lots 1 through abs(x)
~~~

Record opposite asset and benchmark cash flows in the service account and reconcile processing costs. The backup service handles the remaining obligation. Credit each eligible lot once. A reversal, overshoot or wrong-side position cannot create a second benefit. At the benchmark, a transfer preserves wealth before processing costs. Keep the avoided cost separate from the financial transfer.

For example, a customer owing ten lots and holding six delivers six, returns to flat and uses backup for four. A customer owing ten and holding twelve delivers ten and remains exposed on two. A seller with obligation −10 and position −6 receives six outside lots to cover the short and books a payment of six times the benchmark before costs.

Specify the order of fills, risk accrual, transfer and observation at the deadline. Accrue risk through the actual transfer and retain it on every residual position. If the benchmark is hidden, segregate pending receivables so the balance, buying power and recurrent state cannot reveal it. A publicly observable benchmark would change the information design and requires separate registration.

## 4. Implementation and acceptance

Only the paper specification is the current planning priority. The sequence below describes conditional work. A registration records the experiment to be run and the decision to take if it fails.

| Order | Deliverable | Completion and stop rule |
|---|---|---|
| 1. Specify | One service scenario and a complete ledger for buyer, seller, provider and abstainer. | Resolve the open terms in section 3. If the service, premium or transfer lacks a defensible basis, stop here. |
| 2. Register | Versioned contract, owner approval, assigned builder, frozen arms, controls, keys, budgets, gates and failure actions. | Keep legacy and v2 intact. Reserve fresh paired development and challenge draws. Explicitly identify the primary scripted rules. |
| 3. Implement | Isolated contract configuration, service ledger and deadline event, masked observations, reporting and restoration support. | Keep exchange matching and fee logic shared. Reproduce both old controls before comparing new outcomes. |
| 4. Verify | Independent scalar examples, simulator regression tests and end-to-end accounting checks. | Any leak, invalid price, capacity error, duplicated credit or unreconciled transfer blocks the run. |
| 5. Evaluate | Scripted natural-demand panel, paired controls, settlement stresses and per-group scorecards. | Apply the joint rule below. Publish every failed block and all external costs. Preserve artifacts even on failure. |
| 6. Decide | Signed assessment of viability, welfare distribution, settlement sensitivity and scope of the execution claim. | A defensible pass permits a separate request for Stage 2a. Failure keeps learning paused. |

**Regression coverage.** Include no orders, backup only, partial and exact service on both sides, overshoot, wrong side, expiration, reversal, simultaneous obligations and delayed receivables. Test cash and lot conservation across all accounts, fee reconstruction, positive prices, price-time priority, partial fills, cancel/replace, capacity after fills, risk timing, benchmark wealth continuity, one-time benefits and residual exit arithmetic. Verify independent random streams, observation isolation, repeatability and checkpoint recovery. Include a feasible arithmetic example and a deliberately infeasible control.

### Joint economic gate

Keep the established design of eight blocks of 64 markets per split and information quality. Use natural demand with the dedicated trader active at low and high precision. In **the same block** require all of the following.

- Each supplier separately has strictly positive mean financial wealth change after fees **and** strictly positive mean participation surplus.
- Mean customer surplus is positive over all original target holders, including abstainers.
- Mean total surplus across the eight trading seats is positive and median executed customer lots per market exceeds zero.
- Mean dedicated informed trader surplus is nonnegative.

Require **at least seven of eight joint passes in each of four cells** — development low, development high, challenge low and challenge high. Never pool conditions or substitute idle, balanced or timed releases. Maintain the hard invariants throughout. Report external-account welfare separately and investigate any apparent gain funded by unpriced external losses. Freeze treatment of settlement concerns before running. The exit stresses remain sensitivities.

Report requested and executed imbalance, fill timing by episode third, coverage, completion, fees, financial returns, private credits, inventory costs, loss incidence, tail outcomes, markouts, counterparties and residuals. Break out customer results by signal and benefit tier. Show block-level paired changes and uncertainty. A scripted pass establishes a feasible example only.

## 5. Learning and financial evaluation

**Conditional roadmap.** The following settings and thresholds are proposals inherited from the v2 plan. Register them against the chosen contract before use. The original [Stage 2 criteria](../../.worktree/wt-option-b/packages/cda_selfplay/docs/stage2_plan.json) remain binding for any claim about the original deadline task. Decide before training whether that claim is a prerequisite for Stage 3. Passing a service test cannot establish deadline execution.

### Reference learner

Start from scratch with a shared PPO actor, local critic, simple MLP and concatenated inputs. Sample traits and shuffle seats. Market making and execution roles must emerge. Exclude imitation, target labels, script actions, warm starts, checkpoint reuse, offline pretraining and external price predictors. Self-supervised models using the learner's own experience require a separately approved design change.

Separate signed market quantity (every integer from −20 to +20) from independent bid and ask choices (off or offsets of 1, 2, 3, 5 or 16 ticks). Cancel prior quotes on each turn. Zero quantity must remain zero after earlier fills. Recheck capacity at submission and after each fill, classify fees by actual execution, and log proposed and accepted quantities. Retaining queue priority is a separate experiment.

For terminal-preference accounting, the proposed per-step reward is `0.001 × (ΔW + ΔB − risk charge)`. With observable time and discount 1, total reward must equal scaled terminal utility relative to the outside option. Bootstrap across rollout cuts and terminate at settlement. Verify the equivalent terminal-only private credit. Test discount 0.99 separately. V3 requires the delivery and backup ledger to pass this reconciliation before training.

### Stages 2a–2c

| Stage | Experiment | Proposed decision |
|---|---|---|
| **2a · Voluntary learning** | One shared network, eight seats, 64 parallel markets, 512 steps, 128-step rollouts, four PPO epochs, eight minibatches. Eight seeds, at most 1,000 iterations each. Evaluate every 50 iterations on 16 development markets. Score the fixed final checkpoint on 64 fresh greedy markets per seed with a matched sampling sensitivity. | Require seven of eight seeds jointly positive for customer and market surplus, positive supplier cohort P&L and surplus, median activity ≥1 fill per active seat per 50 steps and positive median fills in each episode third. Missing suppliers fail. |
| **2b · Independent learning** | Compare shared weights with two networks of four seats, then eight independent networks only when informative. Match transitions, scenario keys, epochs and reuse. Rotate seats and swap half-populations in both directions. | Require a powered, preregistered improvement in paired cross-play surplus per seat while retaining 2a protections. Keep the simpler topology on an inconclusive result. A diagnosed synchronization failure may justify a separate 2b test. |
| **2c · Robustness** | Eight fresh seeds with 64 markets each. Evaluate native and mixed populations at retail fees and zero random orders. Vary signal, demand, tick, volatility, horizon and opponent mix individually. | Require seven of eight seeds jointly passing 2a, all five [market statistic bands](../../.worktree/wt-option-b/packages/cda_selfplay/docs/instruments.md) and ≥80% presence for each applicable behavior in eligible markets. Missing categories fail. Stop before candidate optimization on failure. |

Define the supplier cohort on a separate 64-market characterization panel by policy and observable trait strata quoting both sides at least half the time with more passive than aggressive lots. Freeze membership before scoring and retain idle outcomes. Report agreement, role concentration, inventory tails and self-play versus cross-play deterioration. Report cost and samples per network separately. A 2a iteration represents 8,192 market steps and 65,536 seat decisions. Stop on invariant failure. A registered futility stop can end an arm after two failed seeds. Identify unrun seeds.

In 2c, compare 512 and 1,024 steps at equal total steps, separating fixed and scaled deadlines, normalized and per-step risk, and discount effects. Use 2% and 10% random orders only as sensitivities. Report the one-time comparison with recorded markets after passage for descriptive realism. Recorded data never determine financial edge.

### Stages 3–6

Before Stage 3, validate known-value, planted-signal, null and need-only controls. Check information ordering, leaks and marking artifacts. Keep residual rule P&L below 10% of absolute edge. A nonpositive informed benchmark blocks a fractional target. Start the power analysis at one quarter of positive informed return and freeze the share, minimum effect and sample sizes before candidate work.

| Stage | Question and proposed release rule |
|---|---|
| **3 · Candidate** | Rotate a zero-signal, zero-preference seat. Compare after-fee return on starting capital with paired abstention, random and incumbent controls. Require a statistically positive floor, five positive results among the first six seeds and the frozen informed share on unfamiliar populations. |
| **4 · League** | Compare with matched training without history. Snapshot complete policy bundles every 20 iterations, retain the latest 20, and sample current or uniform history with equal probability per seat while keeping at least two current seats. Update current actors only. Require paired improvement, healthy markets and ≥70% retention of positive edge against a fresh exploiter trained for 25% of candidate steps. |
| **5 · Refinement** | Search only on validation opponents. Require the registered improvement margin against the best previous version. Refresh a saturated comparison panel only when it improves ranking against unchanged known-truth anchors without weakening leak tests. |
| **6 · Sealed decision** | Freeze everything. With explicit typed approval, apply the Stage 3 bar, challenge and integrity checks once to the untouched population and two sealed variants. Log access. Failure ends the claim. |

Keep at least three training, two validation, two held-out and one sealed population plus two sealed variants separate from all public development runs. Exclude any population inspected for design decisions. Increase the allocation before testing if power is inadequate. Average paired outcomes across matched populations per training seed. Report population sensitivity and uncertainty. Seats and episodes do not count as independent trained agents.

The proposed Stage 3 schedule uses a three-seed futility check, a five-seed report without promotion and one eight-seed decision at one-sided α = 0.025, alongside the first-six sign rule. Later paired comparisons propose looks at three, five and eight seeds with futility first and α = 0.025 at each possible success look. Resolve these choices in the registration using the [statistical protocol](../../.worktree/wt-option-b/packages/cda_selfplay/docs/statistics.md) and [financial judge](../../.worktree/wt-option-b/packages/cda_selfplay/docs/judge.md). Stage 1c and Stage 2 pass counts are engineering screens.

## 6. Research controls

Stages specify when work may begin. The improvement loops specify what may change inside an approved stage.

| Level | Allowed change and safeguard |
|---|---|
| L0 | Learn actor and critic weights from own online experience. Keep the simulator, score and intervention budget fixed for each comparison. |
| L1 | Vary approved market sampling and training opponents. Add historical populations and fresh exploiters at their registered stages. Preserve unassisted evaluation. |
| L2 | Diagnose one limitation, compare one counted change with its control and retain it only on independent improvement. One counted search can address an undiscriminating judge. |
| Judge | Training opponents may evolve. Refresh scoring panels between reviews against fixed anchors. Use the registered evidence process for selection. The sealed split never guides changes. |
| L3 | Research a new architecture or algorithm only after simpler controls isolate a bottleneck. Obtain owner approval and a choice of coding agent before implementation. Autonomous code generation and selection remain locked. |

Learning-only loops may run within their authorized budgets. Selection by financial edge waits until the judge can discriminate variants and the core earns after fees against passive and random controls in the known-truth setting. Keep the financial judge independent of training rewards.

**Before a run**, record the question, owner approval, builder, code and configuration hashes, primary test, changed components, keys, cost ceiling, stop rules and artifact paths. Count each arm and retain internal search trials. Separate value, traits, order priority, action sampling and initialization streams. Record deviations, failures, seed outcomes, hardware, costs, checkpoints, optimizer state, randomness and progress. Preserve failed trials and issue a signed decision.

**On interruption**, resume only from a validated checkpoint under active authorization. A pause overrides automatic recovery. Never substitute a best checkpoint, tune against challenge results, silently change a contract or start a subsequent stage automatically. Simulation only. No live orders or credentials in the research loop.

### Document ownership and source record

Use this document for current design and sequencing. Update it when a decision changes. Preserve experiment registrations, scorecards, run ledgers and original reports as dated evidence. A frozen registration governs its own historical result. Proposed settings here cannot retroactively change it.

The [original design](archive/superseded-plans/Self-play%20RSI%20design.md) and [build plan](archive/superseded-plans/Self-play%20RSI%20build%20plan.md) retain the principles, numbered decisions and rationale. The [v2 design](archive/superseded-plans/Self-play%20RSI%20v2%20design.md) and [v2 build plan](archive/superseded-plans/Self-play%20RSI%20v2%20build%20plan.md) retain literature notes and successive handoffs. The [Stage 1c closeout](Stage%201c%20closeout.md), [final registration](Stage%201c%20informed/Protocol.md) and [reproduction record](Stage%201c%20informed/Reproduction.md) establish the current evidence boundary. Earlier next-step suggestions are historical.
