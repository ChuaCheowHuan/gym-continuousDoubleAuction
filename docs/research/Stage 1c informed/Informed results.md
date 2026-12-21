# Stage 1c informed participation and demand-flow results

20 December 2026 · **Neither existing contract qualified. Training remains paused.**

[Registration](Protocol.md) | [Scorecards](Scorecards.md) | [Paired effects](../../../runs/archive/research/Stage%201c%20informed/differences.csv) | [V2 customer accounts](Customers.md) | [V3 contract proposal](V3%20proposal.md) | [Reproduction](Reproduction.md)

Economically selective informed trading substantially reduced turnover and increased the informed trader's participation surplus. Under v2, it almost eliminated the aggregate deficit in natural markets and produced positive mean aggregate surplus with staged customer-order availability. The supplier gate still failed. Fixed-volume demand balancing improved legacy supplier inventory costs, while time-coordinated release offered an additional improvement. Neither contract achieved a single joint pass with an active filtered signal trader.

## Registered comparison

Both contracts were retained with 40/80 basis point retail fees, inventory costs, targets, private benefits, terminal mark and independent 16/32 tick exit stresses. The corrected supplier D and customer D remained fixed in the primary panel. The four informed strategies were A (existing filtered), B (waiting comparison), C (expected exit cost within the marginal decision), and D (B plus C). The waiting rule uses a five-step future hypothetical touch based on the current public reference and current private estimate. Its information is causal. The exit-cost allowance affects the voluntary trading decision only and leaves the actual financial and welfare ledgers unchanged.

The flow comparison crossed each strategy with natural demand, minimum achievable absolute signed imbalance at fixed individual requested magnitudes, and coordinated release of opposing requested lots. All original holders counted. A supplemental independent-release control uses the same signed requests, pair horizons and marginal release-time distributions. It preserves the buy release draws and independently draws the sell release times. Coordinated and independent release gate when quantities become eligible; the original targets, costs and deadlines remain in force. Fills remain voluntary. Additional A-customer controls reproduce the earlier natural and exact-trimmed reference. Idle informed traders are diagnostic controls.

Each market cell uses 512 episodes in eight blocks per split, with paired development and fresh challenge draws. The unchanged primary gate requires positive mean net wealth and surplus separately for both suppliers, positive mean customer and aggregate market surplus, positive median customer volume and nonnegative mean dedicated-trader surplus jointly in at least seven of eight blocks, separately for both filtered qualities on development and challenge. All primary natural, minimum and coordinated cells scored **0/8** at each split and quality. Independent and natural customer-A diagnostic cells with active information also scored zero. The original joint gate before adding the dedicated trader safeguard likewise failed throughout. Every filtered block retained positive median customer volume.

## 1. Informed participation

Natural demand, challenge, low/high precision respectively. Informed lots are per market, surplus in ticks per market per informed trader, and supplier surplus per supplier.

| Contract | Informed rule | Lots low/high | Informed surplus low/high | Supplier surplus low/high | Market surplus low/high |
|---|---|---:|---:|---:|---:|
| Legacy | A | 44.9 / 43.9 | 0 / 41 | -989 / -1,012 | 2,817 / 2,811 |
| Legacy | B | 11.5 / 11.4 | 338 / 338 | -669 / -670 | 3,791 / 3,791 |
| Legacy | C | 35.4 / 34.7 | 460 / 473 | -1,083 / -1,082 | 3,054 / 3,071 |
| Legacy | D | 9.3 / 9.0 | 391 / 397 | -701 / -702 | 3,755 / 3,762 |
| V2 | A | 43.3 / 43.9 | 27 / 128 | -548 / -586 | -880 / -904 |
| V2 | B | 12.0 / 12.7 | 352 / 367 | -329 / -336 | -96 / -108 |
| V2 | C | 26.9 / 27.2 | 353 / 390 | -512 / -549 | -551 / -582 |
| V2 | D | 6.6 / 7.2 | 355 / 371 | -294 / -301 | -22 / -30 |

Every B and D filtered block met the dedicated trader's nonnegative-surplus component, across both contracts and all applicable flow arms and splits. Waiting was the principal turnover reduction. Informed D naturally abstained entirely in approximately 34% of v2 natural low-quality challenge markets. It reduced trading volume by 84.6%, from 43.25 to 6.64 lots per episode, with positive paired gains in surplus in all eight challenge blocks (+328 ticks, descriptive standard error 36). Supplier surplus improved by 254 ticks (standard error 50), and full-market surplus by 858 (standard error 59), both positive in all eight. Customer traded volume fell from 41.60 to 34.38 lots, so improved economics came with less executed service. Positive mean financial-plus-participation surplus did not survive independent terminal liquidation stress for the informed trader under v2 even with its exit-aware decision.

Direct informed costs in the low-quality natural v2 challenge markets are as follows. Associated maker fees equal half the dedicated taker fee under the constant fee schedule. The fee accounting was independently reconciled.

| Cost per market | A | D |
|---|---:|---:|
| Informed taker fees | 344 | 52 |
| Associated supplier maker fees | 172 | 26 |
| Informed inventory risk | 394 | 9 |
| **Informed direct costs** | **910** | **88** |
| Market surplus | -880 | -22 |

The direct cost reduction of 822 ticks accounts for a large share of the simultaneous 858-tick market improvement. The strategies also change quotes, transfers, customer trading and inventory paths. The cost ledger alone does not identify these causal contributions. This supports the planner's informed-participation hypothesis. It also shows that an almost eliminated speculative-turnover deficit is insufficient for simultaneous viability.

## 2. Fixed-volume imbalance and timing

Across challenge markets, original gross requested quantity was 62.62 lots per market under every primary flow. The fixed-volume minimum transformation reduced mean absolute signed demand from 35.12 to 12.89 lots. Exact zero balance can be impossible with the given individual quantities. The remaining residual was retained in every primary comparison. The prior trimmed reference was analyzed separately. No target holders disappeared in the three primary flows.

D informed, low-quality challenge. Inventory charges and net/surplus are ticks per supplier. Customer and informed surplus are per original customer and per dedicated trader respectively. Requested-release opportunities do not impose trades.

| Metric | Legacy natural | Legacy minimum | Legacy coordinated | V2 natural | V2 minimum | V2 coordinated |
|---|---:|---:|---:|---:|---:|---:|
| Gross requested lots | 62.6 | 62.6 | 62.6 | 62.6 | 62.6 | 62.6 |
| Absolute net request | 35.1 | 12.9 | 12.9 | 35.1 | 12.9 | 12.9 |
| Executed customer lots | 45.4 | 49.6 | 43.7 | 34.4 | 41.5 | 41.7 |
| Absolute executed imbalance | 22.9 | 11.3 | 9.0 | 16.5 | 12.2 | 11.7 |
| Mean customer fill step | 8.6 | 7.8 | 112.6 | 357.9 | 359.0 | 388.5 |
| Supplier net wealth | +35 | +4 | -94 | -169 | -274 | -256 |
| Supplier inventory charge | 736 | 256 | 97 | 124 | 117 | 72 |
| Supplier surplus | -701 | -252 | -192 | -294 | -390 | -328 |
| Customer surplus | +1,911 | +2,098 | +1,546 | +83 | +200 | +225 |
| Informed surplus | +391 | +306 | +415 | +355 | +272 | +252 |
| Aggregate market surplus | +3,755 | +5,029 | +3,888 | -22 | -12 | +155 |

For legacy D low, fixed-gross minimization improved each supplier's average surplus by 449 ticks (paired standard error 63, all eight blocks improved), reducing mean supplier risk charge by 480. The aggregate gain was 1,274 ticks (standard error 104). Coordinated release further reduced supplier inventory charges by 159 ticks relative to minimum, but reduced legacy customer surplus by 552 ticks, and aggregate market surplus by 1,141. Delayed availability has a cost under legacy because customers accrue their original target-deviation charge from the start.

For v2 D low, fixed-gross minimization improved customer surplus by 117 ticks (standard error 31) while supplier surplus deteriorated by 97 (standard error 32). The market gain was only 10 ticks (standard error 22). Coordinated release then improved supplier surplus by 62 and aggregate market surplus by 167 ticks relative to minimum (standard errors 13 and 20, gains in all eight blocks). Both customers and aggregate markets were positive in the coordinated low/high challenge averages.

### Control for paired release times

The coordinated flow had 100% of paired requested opposing lots released at identical times. In the v2 independent-release control this was about 0.2%, with average gap 168 steps, while average release timing was nearly identical (251 versus 252). In D low challenge, v2 coordinated market surplus was +155 compared to +165 under independent release (paired difference -10, descriptive standard error 4). The respective supplier surpluses were -328 and -323. Both delayed-availability variants improved on minimum demand in this case. Coordinating the paired times specifically did not outperform the independent timing control in v2.

In legacy D challenge low, coordinated versus independent gave a supplier gain of 31 ticks (standard error 15) and a market gain of 25 (standard error 26). Primary gate failures were identical. Synchronization of opportunity matters less than eliminating directional exposure and changing when inventory is acquired in these tested scripts. Actual fills are subject to individual information, deadlines, price and depth, even when releases coincide.

## 3. Why both contracts still fail

Legacy supplier 0 failed the positive-surplus component in every active filtered block. Supplier 1 passed that component in only three development condition-blocks across the entire active panel. Legacy customer and market components passed throughout. Idle legacy A with the corrected customer D and fixed-volume coordinated requests jointly passed 8/8 in both splits, at average challenge supplier surplus +134, falling to -237 under the independent 32-tick exit stress. Independent release passed 8/8 development and 7/8 challenge. The earlier exact-trimmed customer A idle control reproduced 8/8 in both splits and mean supplier surplus +113 on challenge (+39 under the exit stress). These are useful positive diagnostic controls. With active filtered information all supply rules fail, even after the cost reduction.

V2 natural D passed the customer component in 7/8 blocks at each quality in both splits and the informed component in 8/8. The market component passed 2/8 development and 4/8 challenge for each quality. V2 coordinated D passed the customer and informed components in all blocks, and the market component in 6/8 development and 8/8 challenge for each quality. Independent D passed market surplus in 7/8 development and 8/8 challenge, with customer and informed components 8/8 at both qualities. In all these cells both suppliers failed net wealth and surplus in every block. The natural contract was not jointly viable.

The v2 coordinated D low challenge ledger demonstrates that a surplus-generation improvement alone does not establish viable intermediation.

| Market ledger, ticks | Existing informed A | Selective informed D |
|---|---:|---:|
| Private benefit | 1,508 | 1,347 |
| Transaction fees | -1,040 | -565 |
| Customer inventory charges | -465 | -471 |
| Supplier inventory charges | -321 | -144 |
| Informed inventory charges | -281 | -13 |
| Aggregate market surplus | -598 | +155 |
| Supplier mean surplus | -491 | -328 |
| Customer mean surplus | +132 | +225 |
| Informed surplus | +55 | +252 |

The positive aggregate market surplus under selective informed trading and delayed availability is shared unevenly. Supplier D coordinated low had -256 ticks mean financial wealth before inventory risk in v2. It transferred gross value of about 154 ticks to the informed trader per supplier and another 8 to customers, before maker fees. Supplier spread and inventory management remain economically insufficient in this setting. The positive aggregate figures in v2 are also sensitive to settlement.

| V2 D coordinated, low challenge | Primary surplus | Exit 16 | Exit 32 |
|---|---:|---:|---:|
| Customer | +225 | -345 | -439 |
| Supplier | -328 | -465 | -510 |
| Informed trader | +252 | -131 | -132 |
| Aggregate market | +155 | -1,916 | -2,241 |

Independent liquidation stresses use the final book and residual distances for individual participants; they are not simultaneous executions. The expected exit allowance used in the informed decision is a marginal estimated cost and does not guarantee sufficient final book liquidity. Positive terminal-mark surplus therefore remains an economically weak witness. Within the coordinated v2 low challenge D customer group pooled by individual holder, 42% still lost money; the 12- and 24-tick tiers averaged roughly +4 and +5 ticks, while 32 and 48 averaged +287 and +616. A future economic contract must justify its service benefit and risk transfer independently of the observed deficit.

## 4. V3 on paper and next decision

This concludes the registered behavioral diagnostics under the two existing contracts. Both remain useful controls. The [v3 paper proposal](V3%20proposal.md) specifies a stylized external procurement/disposal obligation, a backup service as the abstention alternative, a service premium grounded in avoided incremental backup cost, an explicit delivery deadline and an external inventory/cash ledger to account for ownership and risk transfer. Completed service value is separated from financial wealth and credited once. It preserves the fee schedule for auction fills and retains independent exit stresses on residual positions. The benchmark, service premium, deadlines, transfer costs and external counterparty exposure still need independent justification. No v3 parameters have been fitted to the observed losses and no v3 simulation is part of this review.

1. Close further scripted-strategy searches under the two existing contracts. Retain the selective informed rule D and the fixed-volume/independent timing controls as diagnostic references in any future contract comparison. Keep Stage 2 closed.
2. Agree on an intended service example and the external backup quote, delivery benchmark, timing, risk transfer and explicit cost assumptions. Register a versioned v3 contract only after those inputs are justified.
3. If a v3 diagnostic is authorized, test conservation, abstention, delivery, cost and information invariants first, then compare legacy, v2 and v3 on fresh paired natural markets with the same filtered qualities, retail charges and original joint acceptance gate. Report expanded-ledger welfare and liquidation sensitivities. Do not promote an idle-only or artificially balanced result.
4. Reopen Stage 2 only after a defensible economic contract passes the registered natural-demand gate and settlement review, followed by separate authorization to train. Learned financial edge remains a separate research objective.

## Verification

The registered panel contains 73,728 scripted markets, 37,748,736 market steps and 1,152 saved batches. All 1,152 batches completed and passed the paired-input, settlement accounting, release quantity, fee, position and intrastep price checks. Submitted prices ranged from 542 to 1,582 ticks. No optimizer or policy checkpoint was used. The original simulator and historical evidence remain intact. The v3 proposal is a paper design; training remains paused. All 77 Stage 1c regression and evidence tests passed, including 11 new informed and demand-flow tests. New source files passed lint and formatting checks.
