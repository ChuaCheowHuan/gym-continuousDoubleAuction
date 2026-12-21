# Self-play RSI v2 design

[Local workspace and reproduction paths](../../Research%20workspace.md)

20 December 2026 · Proposed research specification · Training paused

[Build plan](Self-play%20RSI%20v2%20build%20plan.md) · [Economic evidence](../../RSI%20v2%20evidence/Feasibility.md) · [Original design and principles](Self-play%20RSI%20design.md) · [Original decisions](Self-play%20RSI%20build%20plan.md) | [Stage 1c closeout](../../Stage%201c%20closeout.md)

## Decision

**Final Stage 1c behavioral diagnostic - 20 December 2026.** [Selective informed participation and fixed-volume demand flow](../../Stage%201c%20informed/Informed%20results.md) demonstrated a major reduction in informed turnover and direct costs. Natural v2 market surplus approached zero and delayed release in balanced v2 markets produced positive challenge aggregate surplus, but neither supplier covered its costs. Legacy aggregate surplus was positive and supplier viability still failed under filtered information. Independent release controls separate some timing effects from pairing. Every joint filtered gate failed. The [paper v3 design](../../Stage%201c%20informed/V3%20proposal.md) proposes independently justified external customer commitments, a backup service, delivery and ownership transfer. Keep both contracts as controls, retain fees and acceptance criteria, and keep training paused.

**Economic feasibility review · 20 December 2026.** [Exact demand balancing](../../Stage%201c%20economic/Economic%20results.md) improved legacy supplier inventory costs and allowed a positive matched idle control. With either filtered information quality, both suppliers still lost under both contracts. V2 matched customers passed their component consistently, but fees and all inventory charges exceeded aggregate private benefits. The review retains the original contract controls and tests private benefit and settlement assumptions through fixed-fill accounting and exit stresses. Define a concrete service motive, economically justified benefit and delivery/settlement horizon before registering a revised contract. Training remains paused.

**Customer comparison · 20 December 2026.** [Filtering plus waiting](../../Stage%201c%20customer/Customer%20results.md) brought mean v2 customer surplus near zero while reducing completion. Even with these changes, fees and inventory charges exceeded aggregate private benefits in every filtered v2 block. Legacy had positive aggregate surplus but both suppliers lost. Keep training paused. Review the economic assumptions and separate the effect of unmatched demand from intermediation costs before revisiting policy design.

**Corrected supplier comparison · 20 December 2026.** The [fresh paired rerun](../../Stage%201c%20corrected/Corrected%20results.md) passed all price checks. Combined public updates and inventory skew reduced average challenge losses but neither supplier cleared the surplus gate in any filtered block. V2 customer and market surplus failed throughout, even with the signal trader idle. Test customer valuation and timing separately before proposing new economic terms. No training is authorized.

**Supplier follow-up · 20 December 2026.** The [four-rule comparison](../../Stage%201c%20supplier/Supplier%20results.md) failed both contracts. Public price updates reduced adverse selection losses but both suppliers still lost after inventory cost in every filtered block. Repeated inventory skew caused price drift, including nonpositive quotes. Require stable quotes under unchanged public information and valid prices and fees before interpreting a corrected comparison. V2 customers still lost under the fixed and public-update controls. Training remains paused.

**Signal follow-up · 20 December 2026.** The [matched signal experiment](../../Stage%201c%20signal/Signal%20results.md) isolated the effect of reacting to noisy observations. Filtering reduced reversals to about two per episode. Both suppliers then lost money after fees in every filtered block across both contracts. With the dedicated trader idle, neither contract covered the suppliers' inventory costs on average. The supplier follow-up separated exposure control from public price updates. The filter is a scripted control only. Keep pure RL and the financial judge unchanged.

**Stage 1c update · 20 December 2026.** The [registered economic comparison](../../Stage%201c/Stage%201c%20results.md) failed under both contracts in all eight development blocks and all eight challenge blocks. The legacy contract remains the baseline for diagnosis. V2 is an experimental comparator. Neither is approved for learning.

In the first comparison the dedicated trader acted on a fresh noisy estimate. At low signal quality its mean utility was −17,958 ticks under legacy and −20,208 under v2. Suppliers earned positive average utility in those markets and lost with an idle or high-quality signal trader. The follow-up added a check against persistent signal trader losses by quality and preserved the original scorecard. A useful market must withstand participants choosing to abstain when their estimates are unreliable.

**Keep the exchange and the research objective. Redesign the terms on which the traders meet.** A useful market must give someone a reason to trade even after paying the spread and fees. A second person must be willing to carry the inventory until another order arrives. A third trader with no privileged information must then show that it can earn a repeatable financial return against unfamiliar, adapting opponents. Each proposition can fail independently.

Option B in this review means a fresh economic specification on the existing infrastructure. The earlier experiment also called B changed the inventory penalty. That experiment, its 0.05 charge and all later runs stay reproducible in the legacy configuration. The proposed v2 contract changes the economic question and needs its own approval, controls and scorecard. No v2 training result exists.

## What the failures tell us

The [legacy report](../../../../.worktree/wt-option-b/packages/cda_selfplay/docs/stage2.md) records the progression. Mean early completion over the first 150 iterations rose from 24.25% in PR #450 to 40.61% with target-relative risk, 42.93% with the extra progress reward, 53.74% with gap and time observations, 59.12% with relative action scoring, 63.77% with quote protection, 77.04% with auxiliary supervision and 98.34% with a paired quote. These comparisons cover the early curriculum. They say little about retail viability.

G reached the retail test once. H reached it five times. H completion averaged 91.22% with random orders and 57.96% without. None of its 320 random-off retail episodes had a qualifying maker. The [frozen experiments](../../RSI%20v2%20evidence/Feasibility.md) explain why increasing activity can mislead.

| Observation | Design consequence |
|---|---|
| Target holders lost relative to abstention on every H seed at medium and full fees on average | Give every trader a measurable outside option. Test demand-side welfare explicitly. |
| Suppressing one uninformed seat's market orders while retaining its learned quotes improved that seat's utility at all 21 H exits | Separate taking from quoting and make zero quantity available after every partial fill. |
| A wide supplier almost completed exposed targets but lost utility in all five H retail seeds. A second supplier eroded financial returns. | Measure inventory carrying cost, competition and both sides' benefits. |
| A five-lot bound made that H supplier lose money. The single G checkpoint behaved differently. | Avoid hard-coding a maker or a universal cap as the cure. Test across opponents. |
| Removing target traders eliminated nearly all volume | Trace earnings to an economically defensible source of demand. |
| H used one jointly trained network throughout | Shared-policy failure alone cannot identify the effect of sharing. Use controlled cross-play. |

The evidence supports a local improvement to the action interface. It leaves open whether optimal agents could sustain the old market. A minimal legacy control can overturn the case for replacing the contract. The [build plan](Self-play%20RSI%20v2%20build%20plan.md) specifies that decision point.

## First principles

### Financial accounting

All positions start flat. Let q be signed inventory, c cumulative trading cash net of both fees, V the hidden common value and W = c + qV. Self-financing fills conserve inventory. At any common mark the sum of all W equals the negative fee ledger. A private signal lets a trader redistribute wealth. A signal creates no additional cash. A closed population cannot all earn positive financial returns after positive fees.

Report four ledgers per seat and per counterparty group.

1. **Financial return** uses change in W, expressed in ticks and as a fraction of starting capital. Fees enter once. Attribute reference-price transfers, changes in marks and residual rules. Reconcile to cash and fills independently.
2. **Private benefit** records the value a participant attaches to holding inventory. It never enters cash, collateral, financial rankings or the candidate's edge.
3. **Risk cost** records exposure over time. Report gross and signed positions, cap occupancy, duration, drawdown and the worst 5% of episode outcomes alongside the average.
4. **Participation surplus** equals financial return plus private benefit less risk cost, relative to staying flat. Compare against a simple alternative execution strategy too. Profitable passive fills can coexist with losses on subsequent taking and inventory.

Separate fair-value P&L from the cost of getting out. The exchange ends at a common settlement value for the primary ledger. For a liquidation stress, clone the terminal book for each focal seat, cancel its own orders, execute against available depth with taker fees and report the unfilled residual. Charge residual lots the worse of the last executable adverse distance and the frozen stress distance, plus fees. With no depth use the stress distance. Show 16 and 32 ticks separately. These are counterfactual estimates, never simultaneous trades or extra rewards. An edge dependent on the settlement rule is unsafe to promote.

### A minimal market with voluntary demand

Proposed reference settings keep eight simultaneous learning seats, price-time priority, one-tick prices, initial value 1,000, 512 steps, a 50-lot cap, 5-lot posted orders, up to 20 lots taken and the existing hidden random walk with jumps. Use the inherited signal mix of 40% none, 40% low, 20% high, with noise standard deviations 40 and 8 ticks. Keep 40/80 basis points for maker/taker in the primary market. These are simulator assumptions. Zero and half fees are controls. Random orders are off in the primary training and evaluation populations. There is no scripted liquidity backstop.

**Legacy control.** Keep signed deadlines, B's quadratic distance cost through the deadline and flat reference afterwards, 0.05 per lot missed, progress bonus disabled. Evaluate the saved weights as they are. For an eventual clean retraining control, use identical voluntary actions and pure PPO on both contracts. Record older target-specific action restrictions as separate ablations. This distinguishes economic changes from algorithm and interface changes.

**Proposed contract.** At reset independently sample a private inventory preference for half the seats. Draw direction s uniformly from {−1,+1} and capacity Q uniformly from {10,20,30,40}. Other seats have Q = 0. Give a positive marginal benefit b for each desired lot held at settlement up to Q. The first diagnostic grid uses b ∈ {0,12,24,32,48} ticks in separate markets. The initial heterogeneous proposal draws uniformly from {12,24,32,48} for preference holders. Freeze a single distribution before confirmatory use. Reject a distribution that works only with exceptionally generous benefits. No trader observes other seats' preferences.

- B(q) = b × min(Q, max(0, s × q)). An extra lot beyond Q has zero added benefit. A wrong-side position has no private benefit.
- R = sum over steps of λ × q² / T, using end-of-step q. For the 512-step comparison draw λ = 512 × risk / 0.001 from the legacy risk distribution. Preserve the same λ when T changes in the normalized comparison. Also show fixed per-step risk when isolating longer exposure.
- U = W_final − W_initial + B(q_final) − R. The flat alternative earns zero. Net private benefit can justify a financial loss for a customer. The eventual candidate always has b = Q = 0, no signal and the same fees.
- Per-step reward is 0.001 × (ΔW + ΔB − λq²/T). Reference γ = 1 for a finite episode with time observable. Bootstrap across rollout cuts only. At true settlement terminate and zero bootstrap. With γ = 1 the increments telescope exactly. Buying and undoing a position cannot repeatedly earn benefits. Test the terminal-only version for equality of total returns. Keep γ = 0.99 as a separate sensitivity, since discounting changes that identity for policy optimization.

This is a proposed terminal holding preference. It removes the automatic reversal of the inventory objective partway through an episode. It deliberately narrows the first question to coexistence of voluntary demand and supply. Time-specific execution matters for the original mandate. Reintroduce staggered deadlines separately with the legacy contract and a dedicated service test. Never claim that success under terminal preferences proves deadline execution.

At value 1,000 an immediate purchase at 1,016 costs 24.128 ticks above value after fees. A 12-tick preference alone cannot justify that price. A 32-tick preference leaves 7.872 before risk. Inventory, timing, direct matching and asymmetric information change the calculation. The [static frontier](../../../../runs/archive/research/RSI%20v2%20evidence/frontier.csv) shows how limited balanced demand can be. Report results by b, risk, side, demand imbalance and signal quality. The question is whether gains survive ordinary variation and competition.

**Risk can dominate the illustrative gains.** At the midpoint legacy risk draw, λ = 5.12. Carrying five lots for a full episode costs 128 ticks, or 25.6 per lot. The buyer in the 32-tick example can afford only about 31% of the episode at that exposure if price does not move. This creates a concrete risk of trading only near settlement. Measure front, middle and final thirds separately. A late burst of matching would support an execution experiment while leaving the continuous market objective unresolved.

### Decisions, information and learning

Each actor sees the public depth, recent tape, spread, elapsed and remaining time, its own orders, inventory, cash, cap, fee schedule, risk, signal and private preference. Include signed distance and time for deadline variants. Provide explicit masks for missing signals. Hidden value, counterparty identity and traits, other actions, future randomness, evaluator labels and privileged rewards are unavailable to the actor. Audit recurrent inputs for leakage. Use a local critic first. Shuffle seat assignment and execution order with separately keyed randomness.

Use a signed market quantity chosen independently of two quote choices. Provide zero and every integer through ±20, constrained at submission by current capacity. A zero request remains zero when an earlier order fills. The baseline cancels previous quotes on its turn. Zero plus no quotes withdraws. Zero plus quotes supplies liquidity. Neither preserves queue priority. Retaining an existing order is a distinct future experiment requiring queue tests. Provide independent bid and ask offsets off, 1, 2, 3, 5 and 16 ticks. A joint ±16 shortcut is an ablation. Recheck caps after every fill, classify crossing limits by actual execution, record requested versus accepted quantities and fee side. No automatic market correction or deadline trading.

Keep from-scratch PPO, the JAX exchange, vectorized rollouts, checkpoint recovery and instrumented accounting. The reference excludes G's auxiliary target label, imitation, warm starts, externally pretrained predictors and replay-based pretraining. Keep the gap observation where meaningful. An action scored directly from the correct target or forcibly clipped to it would confound a voluntary-choice test. Count each changed component. Scripts and oracle access belong exclusively to diagnostics. Never feed their decisions to training.

### Diversity, adaptation and RSI

A shared actor evaluates each seat separately with its own observation and random draw. Shared weights can correlate choices without transmitting anyone's private state. Compare one shared actor, two independently initialized actors controlling four seats each and eight independent actors. Give no group a predefined role. Keep the total number of market steps and transitions fixed. Separately report parameters, samples per network, updates, memory and elapsed time. Rotate seats, compare agreement conditional on traits, and swap policies across independently trained populations. Behavioral variety is useful when it improves survival against new opponents.

| Loop | May change | Evidence required |
|---|---|---|
| L0.1 | Actor and critic from own online experience | Verified simulator, valid actions, approved experiment |
| L1.1 | Training market sampler | Baseline contract frozen, bounded shifts logged, permanent unassisted evaluation |
| L1.2 | Historical opponent mix | Viable populations and measurable edge. Snapshot weights, observation normalization, action schema and config for every policy. |
| L1.3 | Fresh opponent trained to exploit the focal policy | Focal weights frozen, distinct seeds and budget |
| L2.0 | One diagnosed change to a component | Owner decision, causal control, ledger entry and stopping rule |
| L2.1 / L2.2 | Resolve measurement failure, then tune | A discriminating judge before selection, validation-only search, independent confirmation |
| J.1 | Refresh the comparison panel between reviews | Improved ranking on immutable known-truth anchors with no regression on leak tests |
| L3 | New algorithm, model or design implementation | Specific owner approval and chosen coding agent. Automated code writing stays locked. |

A snapshot freezes a whole network or population bundle. It is never selected by the luckiest seat's episode. Opponents can use different historical weights simultaneously. Historical sampling and independently optimizing seats test different hypotheses. Retain a no-league comparison and use the same challenge budget for both.

### Judge and boundaries

The policy of interest earns financial return after fees, with no private benefit or information privilege, versus paired abstention, simple controls and a frozen incumbent. Score by independent population, candidate seed and matched scenario. Require generalization to unfamiliar populations, resilience to a fresh exploiter, clean attribution and one sealed evaluation. Never use private benefit to raise the profit number. The informed benchmark must itself have meaningful positive edge before using a fractional target. Masking this failure with a negative share hurdle would undermine the judge.

Market health, participant surplus and candidate edge answer separate questions. Report failed seeds, no-trade outcomes and both tails. Keep the original maker, informed and executor census and five stylized facts where defined. Validate maker earnings over full episodes, informed responses to signal removal and preference holders' incremental utility. Verify activity when script and random support are both absent. Preserve all P1–P16 governance rules from the [original principles](Self-play%20RSI%20design.md). Recorded market data has one later descriptive use. The work stays in simulation with no live orders or credentials.

## Research reviewed and where it applies

| Primary work | Implication for this design | Limit |
|---|---|---|
| [Welfare Effects of Market Making in Continuous Double Auctions](https://strategicreasoning.org/publications/2016-2-2/welfare-effects-of-market-making-in-continuous-double-auctions/) | Combine private valuations and common value, compare customers' gains with and without intermediation. | Heuristic strategies and equilibrium analysis do not establish that our PPO population will learn them. |
| [Guilbaud and Pham, Optimal High Frequency Trading with limit and market orders](https://arxiv.org/abs/1106.5040) | Distinguish continuously supplying quotes from occasional active inventory management. | Small-agent stochastic assumptions omit adaptation of the entire book. |
| [Spooner et al., Market Making via Reinforcement Learning](https://arxiv.org/abs/1804.04216) | Inspect inventory exposure and full financial outcomes together. | A designated maker solving its task gives no guarantee of spontaneous role emergence. |
| [ABIDES](https://arxiv.org/abs/1904.12066) and [JAX-LOB](https://arxiv.org/abs/2308.13289) | Treat sequencing and latency as experimental variables and reuse batched simulation for matched markets. | Simulator fidelity and throughput cannot validate incentives. |
| [Revisiting Parameter Sharing in Multi-Agent Deep Reinforcement Learning](https://arxiv.org/abs/2005.13625) | Conditioning matters for specialization. Test own economic traits first and compare training topologies. | Agent indication results do not rank these topologies in a trading game. |
| [Lanctot et al., A Unified Game-Theoretic Approach to Multiagent Reinforcement Learning](https://arxiv.org/abs/1711.00832) | Test overfitting through cross-play and responses to mixtures of policies. | Uniform replay of snapshots is simpler than solving for a meta-strategy. |
| [Agarwal et al., Deep Reinforcement Learning at the Edge of the Statistical Precipice](https://arxiv.org/abs/2108.13264) | Publish seed distributions and uncertainty instead of relying on a single surviving run. | Repeated episodes against one checkpoint cannot supply independent training seeds. |

These papers motivate mechanisms and controls. The numerical grid, fees, thresholds and governance choices are local research decisions. No paper establishes a universal completion bar or validates profitability in a live market.
