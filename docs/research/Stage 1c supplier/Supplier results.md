# Stage 1c supplier diagnostic

20 December 2026 · **Keep training paused. No rule passed either contract.**

[Protocol](Protocol.md) · [Scorecards for both splits](Scorecards.md) · [Reproduction](Reproduction.md) · [Paired changes](../../../runs/archive/research/Stage%201c%20supplier/differences.csv) · [Price audit](../../../runs/archive/research/Stage%201c%20supplier/price_audit.csv)

Each supplier separately failed the surplus test in every filtered block. The original joint screen and the additional signal safeguard gave the same verdict. All filtered blocks cleared the customer volume floor. Legacy customers had positive mean surplus throughout, including avoided penalties. V2 customers and the v2 market had negative mean surplus throughout. More continuous quoting did not solve either problem.

## Challenge outcomes

Mean surplus per supplier in ticks per episode, after fees and inventory cost. Idle means the designated trader abstained. Low and high refer to filtered estimates. B and D are shown as recorded and have a price defect discussed below.

| Supplier rule | Legacy idle | Legacy low | Legacy high | V2 idle | V2 low | V2 high |
|---|---:|---:|---:|---:|---:|---:|
| A · Fixed | −716 | −1,995 | −2,011 | −681 | −1,955 | −1,978 |
| B · Inventory skew | −574 | −2,720 | −2,682 | +478 | −1,359 | −1,369 |
| C · Public price update | −601 | −1,108 | −1,133 | +55 | −785 | −832 |
| D · Both | −488 | −1,807 | −1,816 | +896 | −513 | −561 |

**C provides the clearest evidence of improved pricing.** At low precision, C improved supplier surplus over A in all eight challenge blocks per contract. Mean paired gains were 887 ticks under legacy and 1,170 under v2, with descriptive standard errors of 45 each. Five-step net supplier markouts improved from −16.88 to −3.59 ticks per lot and from −20.34 to −5.13 respectively. Final-third two-sided coverage rose from 63% to 82% and from 56% to 89%. C still lost 214 and 270 ticks after fees before inventory costs. The 32-tick exit stress took its surplus to −1,562 and −1,233. Even idle v2 C went from +55 to −722 under stress.

**Exposure fell, but the skew results are unreliable.** In legacy low, B cut the inventory charge from 1,069 to 114 while net trading losses rose from 925 to 2,605. D showed the smallest v2 loss, but customer surplus fell from −507 under A to −748 under D. The low-quality interaction D − B − C + A was +26 ticks under legacy and −324 under v2 (standard errors 54 and 87). These are descriptions of the implemented rules only.

## Price defect discovered after simulation

The inventory offset is applied repeatedly to a midpoint set by the suppliers themselves. With both holding ten lots, each refresh can lower the midpoint by four ticks without a trade. Starting at 1,000, 246 such updates produce a zero bid. A net short position can instead drive the price upward. The passive order check prevents crossing but does not enforce a valid price range.

Across both splits, B and D ended 250 of 12,288 markets with nonpositive resting prices (244 idle and six legacy filtered). In 28 v2 idle markets at least one seat had negative cumulative fees. The configured rates stayed at 40/80 basis points, but applying a percentage to negative notional can produce a credit. Treat the apparent idle gains and the B/D rankings as unreliable. No such closing prices or negative cumulative fees appeared in A or C. The saved arrays do not identify every intrastep excursion. These counts are lower bounds. No markets were removed or gates changed.

## Decision and next work

The design used 24,576 episodes in 384 matched batches of 64, or 12,582,912 steps. Each rule needed all conditions jointly in seven of eight blocks for each split and each filtered quality. Every combination scored zero of eight. Scripted results do not rule out other market designs.

1. Keep A and C as controls. Before another comparison, anchor inventory skew to an unskewed public estimate that does not accumulate its own previous offset. Test long and short inventories through 512 quiet steps, one-sided books, and resumption after a trade. Reject nonpositive submitted and executed prices and negative fee increments. Log intrastep extremes.
2. Register a fresh paired rerun of corrected B and D with the same controls, fees, customer rules, exit stresses and gates. Keep this run as evidence of the failure. Do not promote D based on its recorded mean.
3. Separately audit customer value, execution cost and the cost of holding through settlement against abstention. V2 already fails customers under A and C. Legacy depends on avoided target penalties. Establish a plausible source of joint surplus before funding learning. No rerun or training has been launched.
