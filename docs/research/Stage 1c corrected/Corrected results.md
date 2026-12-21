# Stage 1c · Corrected inventory skew and v2 customer economics

20 December 2026 · **Keep training paused. No option qualified under either contract.**

[Protocol](Protocol.md) · [Supplier scorecards](Scorecards.md) · [V2 customer accounts](Customers.md) · [Price checks](../../../runs/archive/research/Stage%201c%20corrected/price_audit.csv) · [Reproduction](Reproduction.md)

## What changed

The [first supplier test](../Stage%201c%20supplier/Supplier%20results.md) applied inventory skew to a midpoint that already incorporated it. B and D now retain a public price separately. Without a trade that price stays fixed. After a trade that empties one side it follows the last execution. With both sides available D also updates toward the latest trade. The supplier applies its own position adjustment once at submission. A and C matched the prior code on separate test keys. The correction is in the research adapter. The historical experiment and exchange checkout are unchanged.

All 384 batches completed on fresh paired keys. In 24,576 markets over 12,582,912 steps, submitted limit prices ranged from 447 to 1,626 ticks and fills from 456 to 1,625. No negative fee increment, nonpositive order price, nonpositive execution or supplier crossing was recorded. Fees stayed at 40 bps maker and 80 bps taker. The audit independently reconstructed v2 customer notional and checked taker fees. All 28 historical tests and 14 corrected-comparison tests passed. Two style warnings in the frozen simulation file concern import ordering and dictionary syntax. Its bytes were retained for digest reproducibility.

## Result against the unchanged gates

Challenge surplus per supplier, in ticks per episode, averaged across eight blocks. Low and high describe the filtered trader. Idle is a control. The supplier gate evaluates the two seats separately.

| Rule | Legacy idle | Legacy low | Legacy high | V2 idle | V2 low | V2 high |
|---|---:|---:|---:|---:|---:|---:|
| A · Fixed | −682 | −1,971 | −1,990 | −629 | −1,927 | −1,944 |
| B · Inventory | −596 | −1,923 | −1,942 | −536 | −1,770 | −1,785 |
| C · Public price | −573 | −1,053 | −1,073 | −15 | −825 | −848 |
| D · Both | −478 | −1,013 | −1,037 | +55 | −683 | −715 |

Each rule needed at least seven joint passes out of eight separately for each filtered quality in both splits. Every combination recorded zero. Neither supplier achieved positive mean surplus in any filtered block. Every filtered block cleared customer volume. Legacy customers passed throughout with avoided penalties included. V2 customer and market surplus failed every block, including idle. The signal safeguard did not change the verdict.

**C improved pricing. D reduced exposure further.** On low-quality challenge markets C improved average supplier surplus over A by 918 ticks under legacy and 1,101 under v2. D improved it by 958 and 1,243 ticks, respectively, in all eight paired blocks for each contract. Descriptive standard errors for D minus A were 50 ticks in each. The interaction D − B − C + A was −8 and −15 ticks (standard errors 27 and 24). See [paired differences](../../../runs/archive/research/Stage%201c%20corrected/differences.csv).

Under v2 low, moving from C to D reduced supplier inventory cost from 547 to 377. Five-step net markout worsened from −5.62 to −6.25 per lot and marked net wealth fell from −279 to −306. D maintained two-sided depth for 95% of the final third versus 54% for A. With the signal trader idle, D's +55 became −746 under the independent 32-tick exit stress. The small idle gain does not support deployment.

## What customers receive under v2

The scorecard weights blocks equally. The following accounting pools all target holders, including abstainers. This explains small differences between the two summaries. All figures use the actual observed fills.

| Challenge, filtered low | A | D |
|---|---:|---:|
| Private benefit | 502 | 617 |
| Execution cost relative to common value | 204 | 426 |
| Taker fees | 129 | 160 |
| Subsequent revaluation | +31 | +43 |
| Surplus before inventory cost | +200 | +73 |
| Inventory cost | 690 | 719 |
| **Surplus per customer** | **−490** | **−646** |
| Benefit earned per filled lot | 31.1 | 30.7 |
| Break-even benefit per filled lot | 61.4 | 62.8 |

D raised completion from about 66% to 81% while worsening customer surplus. Even the 48-tick benefit group lost 696 ticks per holder under D in this condition. The 62.8-tick break-even calculation holds trades fixed. Raising benefits changes decisions and exposure, so this is not a recommended parameter setting.

**Customer information matters.** Under D in the same markets, customers with low-quality private observations filled 97% of requested volume, incurred 1,269 ticks of inventory cost and lost 1,157 on average. Customers without signals paid 180 ticks relative to the public reference but 627 relative to true value. They lost 412. High-quality customers lost 7 on average. Across both splits and all conditions, low-quality customer group means ranged from −1,247 to −925. These groups refer to customer information, independently of the dedicated trader. They suggest mechanisms to test, not causal estimates of a different decision rule.

## Recommendation

1. Keep A as baseline, C as a pricing control and D as the exposure comparison. Do not promote any of them. Further inventory tuning alone cannot explain the customer losses.
2. Before changing the contract, test the customer decision rule on fresh paired keys. Compare raw observations with causal filtering and a second factor that allows customers to wait for a later fill. Retain abstention, unchanged benefits, retail fees, holding costs, both signal qualities, coverage reporting and every gate. Report customer outcomes by information quality, fill timing, exposure and benefit tier. Keep hidden value strictly offline.
3. If improving valuation and timing still leaves no joint surplus, review whether the benefit and settlement horizon describe a plausible customer need. Register any new economic assumptions separately. No follow-up simulation or training has started.
