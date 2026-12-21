# Stage 1c · Can better customer decisions sustain the market?

20 December 2026 · **Keep training paused. Neither contract qualified.**

[Registration](Protocol.md) · [Complete scorecards](Scorecards.md) · [V2 customer accounts](Customers.md) · [Paired differences](../../../runs/archive/research/Stage%201c%20customer/differences.csv) · [Reproduction and tests](Reproduction.md)

Filtering private observations and allowing customers to wait brought average v2 customer surplus close to zero. That improvement did not reliably clear the customer gate. The market still lost money in aggregate with the dedicated trader active. Neither supplier covered its costs in a single filtered block under either contract.

## Comparison

Only customer decisions varied. Both suppliers always used [corrected supplier D](../Stage%201c%20corrected/Corrected%20results.md). Customers with no private signal kept the public reference. In B and D each informed customer filtered its own observations. In C and D each customer compared immediate execution with a hypothetical later opportunity at the normal half-width. Waiting reserved enough five-lot turns to reach the target if full depth appeared. Later fills were never guaranteed.

Mean customer surplus in ticks per target holder, including abstainers, on the independent challenge split. Low and high denote the dedicated trader's filtered signal quality. Idle is the abstention control. Scores weight all eight blocks equally.

| Customer rule | Legacy idle | Legacy low | Legacy high | V2 idle | V2 low | V2 high |
|---|---:|---:|---:|---:|---:|---:|
| A · Existing | 1,842 | 1,754 | 1,758 | −727 | −747 | −750 |
| B · Filter | 1,918 | 1,848 | 1,843 | −247 | −162 | −171 |
| C · Consider waiting | 1,845 | 1,763 | 1,762 | −451 | −570 | −583 |
| D · Both | 1,925 | 1,861 | 1,858 | 24 | 11 | 1 |

**Every filtered comparison scored zero joint passes out of eight**, on both development and challenge. The required minimum was seven per split and precision separately. Both suppliers individually failed the positive surplus test in every filtered block. All filtered blocks cleared the customer volume floor. Legacy customers and the legacy market cleared their respective gates throughout, aided by avoided target penalties. V2 market surplus cleared zero filtered blocks. The original screen failed even before adding the dedicated trader safeguard.

D cleared the v2 customer component in seven of eight development blocks per quality, then only five of eight challenge blocks per quality. The 32-tick exit stress reduced its challenge customer surplus to −520 and −514 in low and high. This is an independent exit sensitivity, not the primary terminal mark.

## What changed for customers?

In v2 low challenge, filtering alone gained 585 ticks against A, timing alone gained 177 and D gained 758. All three changes were positive in every paired block. Descriptive standard errors were 19, 17 and 22 ticks. The interaction was −4 ticks with standard error 9. Filtering accounted for most of the gain. Timing added 174 ticks over B.

| V2 low challenge | A | B | C | D |
|---|---:|---:|---:|---:|
| Customers receiving a fill | 90.9% | 89.7% | 90.7% | 90.0% |
| Requested lots completed | 80.7% | 70.3% | 78.8% | 68.5% |
| Average fill step out of 512 | 253 | 323 | 281 | 370 |
| Volume in final 51 steps | 21.0% | 33.5% | 30.2% | 49.2% |
| Mean absolute inventory | 10.40 | 6.60 | 9.04 | 4.84 |
| Inventory charge per customer | 743 | 305 | 620 | 177 |

D served almost as many customers while filling fewer lots later. Under legacy, A and D filled around steps nine and ten, respectively. Waiting had little effect there because acting early avoids target deviation costs.

Pooling v2 low challenge target holders under D, customers with low-quality observations improved from −1,418 under A to +92, while those without a signal still averaged −106. Grouping by private benefit, the 12, 24, 32 and 48 tick tiers averaged −80, −148, −1 and +272 respectively. The overall median was zero. These pooled means weight holders directly and can differ slightly from the registered block averages. The gains do not generalize to every customer group.

## Why the market still fails

D's average challenge results per episode in ticks. The supplier column is per supplier. The market column sums all eight participants.

| Contract | Dedicated trader | Supplier | Signal trader | Market |
|---|---|---:|---:|---:|
| Legacy | Low | −851 | +168 | +3,220 |
| Legacy | High | −875 | +205 | +3,199 |
| V2 | Low | −529 | +85 | −947 |
| V2 | High | −568 | +177 | −959 |
| V2 | Idle | −6 | 0 | +48 |

In v2 low, 1,445 ticks of private benefit faced 1,061 in fees, 449 in customer inventory charges, 460 in supplier inventory charges and 422 in signal trader inventory charges. Totals use unrounded data. Even fees and customer inventory costs alone exceeded the realized benefit. Redistributing trading profits cannot make every group profitable at those fills and costs. This accounting does not establish what a different order flow could achieve. With the dedicated trader idle, participation and prices also change, so the idle comparison cannot identify a direct causal cost of that trader.

Legacy has a different problem. Aggregate surplus was positive, but under D low each supplier lost 314 ticks before inventory costs and paid another 537 for inventory. The avoided penalties that drive legacy customer utility are not financial profits.

## Next decision

1. Keep customer D as a diagnostic reference and A as the control. Preserve the retail fees, both contract baselines, stress checks and joint gates. Keep Stage 2 closed.
2. Before another policy experiment, review the economic assumptions. Specify what customers acquire, when the benefit accrues and why the acquired position carries inventory risk through settlement. Establish a defensible benefit range and holding horizon independently of the passing threshold. Do not fit benefits to the observed deficit.
3. Use those assumptions for a registered, scripted feasibility check. Separate the cost of unmatched customer demand from the cost of repeated intermediation by comparing matched opposite customer arrivals with natural arrivals, retaining the idle and both filtered trader controls. Report surplus per group, execution timing, completion and exit stress. Treat any new settlement terms as a separate contract. No further experiment is running.

## Verification

24,576 episodes, 12,582,912 market steps and 384 paired batches used fresh development and challenge keys. No optimizer, checkpoint or sealed evaluation was used. The 40/80 basis point schedule, private benefit tiers, inventory charges, target penalty and acceptance tests were unchanged. All [price and fee checks](../../../runs/archive/research/Stage%201c%20customer/price_audit.csv) passed. Submitted prices ranged from 452 to 1,727 ticks. The 42 historical tests and 13 customer tests passed, including the independent control comparison, timing and capacity tests, signal isolation, fee reconstruction, exposure accounting, paired effects and gate recounts. Source formatting and lint checks passed for the new research folder.
