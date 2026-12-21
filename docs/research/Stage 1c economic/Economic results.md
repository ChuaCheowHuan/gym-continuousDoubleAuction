# Stage 1c economic feasibility review

20 December 2026 · **Neither contract qualified. Keep training paused.**

[Registration](Protocol.md) · [Economic assumptions and settlement](Economic%20interpretation.md) · [Scorecards](Scorecards.md) · [V2 customer accounts](Customers.md) · [Paired differences](../../../runs/archive/research/Stage%201c%20economic/differences.csv) · [Reproduction](Reproduction.md)

Exact balance in requested customer inventory substantially reduced residual exposure. Legacy suppliers could profit with the dedicated informed trader idle, but remained unprofitable with either filtered signal quality. V2 customers under D passed the customer gate in every matched block, but suppliers lost money and aggregate surplus remained negative. This identifies distinct economic barriers that better customer timing alone cannot resolve.

## Registered comparison

Both suppliers used corrected D. Customer A repeated the original decision rule, and D combined filtering with the option to wait. Each faced natural and exactly matched requested demand under both unchanged contracts, with idle, filtered low and filtered high dedicated-trader controls. A matched target vector minimizes the absolute requested imbalance by choosing directions, then removes the residual from the largest excess-side request. All 512 markets per cell, including zero-demand markets and customers whose requests were trimmed, remained in the analysis. Deadlines and private information stayed paired. Actual execution timing and fills remained voluntary.

The primary requirements were unchanged. Each supplier needs positive mean net wealth and participation surplus, customers and the aggregate market need positive mean participation surplus, median executed customer lots must be positive, and the dedicated trader needs nonnegative mean surplus. All must hold jointly in at least seven of eight blocks independently for each split and filtered signal quality. The 40/80 bps retail fees, original mark, inventory charges, benefit tiers, and 16/32 tick liquidation stresses were retained.

## Challenge outcomes

Mean supplier surplus in ticks per supplier per market. Each filtered cell qualified in 0 of 8 blocks, in development and challenge. Idle is a diagnostic control.

| Contract and rule | Natural idle | Matched idle | Natural low | Matched low | Natural high | Matched high |
|---|---:|---:|---:|---:|---:|---:|
| Legacy A | -579 | +109 | -1,030 | -540 | -1,045 | -578 |
| Legacy D | -563 | +64 | -1,022 | -575 | -1,043 | -622 |
| V2 A | +78 | -85 | -611 | -620 | -632 | -649 |
| V2 D | -83 | -239 | -566 | -609 | -628 | -664 |

The legacy A matched idle control jointly passed all eight development and all eight challenge blocks. Its average supplier surplus stayed positive at +53 in the challenge 32-tick exit stress. Legacy D matched idle scored 8/8 in development and 6/8 on challenge. The filter-enabled dedicated trader eliminated every joint pass under both quality levels. The supplier wealth and surplus criteria separately failed in every filtered block, as did the v2 market criterion. All filtered blocks retained positive median customer volume.

Customer D, challenge, by dedicated trader quality. Customer surplus is per original target holder, market is the sum over all eight agents.

| Contract | Dedicated trader | Natural customer | Matched customer | Natural market | Matched market |
|---|---|---:|---:|---:|---:|
| Legacy | Low | +1,994 | +1,615 | +3,026 | +2,939 |
| Legacy | High | +1,991 | +1,614 | +3,003 | +2,893 |
| V2 | Low | +38 | +103 | -925 | -884 |
| V2 | High | +29 | +91 | -982 | -922 |

V2 D natural passed the customer criterion in six development blocks and five challenge blocks per signal quality. Matched D passed it in eight of eight in both splits and both qualities. The full joint criterion still passed zero. Legacy customers and aggregate markets passed their components throughout. The original joint screen, before adding the signal-trader safeguard, also failed in every filtered block.

## Demand, inventory and intermediation

Challenge request gross fell from 61.43 to 49.45 lots per market under matching (19.5% removed). The mean absolute net request fell from 34.39 to zero. Zero-request markets increased from about 4% to 18%, and about 6% of original target holders had their matched request trimmed to zero. These are features of the intervention. The results identify the effect of the whole balance transformation, including the change in requested volume.

| D, low-precision challenge | Legacy natural | Legacy matched | V2 natural | V2 matched |
|---|---:|---:|---:|---:|
| Executed customer lots per market | 46.7 | 40.5 | 40.7 | 37.7 |
| Completion of assigned request | 76% | 82% | 66% | 76% |
| Mean absolute executed imbalance | 24.3 | 4.5 | 21.6 | 6.0 |
| Mean fill step out of 512 | 9.8 | 6.4 | 363.5 | 357.8 |
| Supplier net wealth | -416 | -353 | -341 | -409 |
| Supplier inventory charge | 606 | 223 | 225 | 201 |
| Supplier surplus | -1,022 | -575 | -566 | -609 |

Pairing improves legacy supplier surplus by 446 ticks per supplier (paired block standard error 54, improvement in all eight challenge blocks). Around 383 ticks of that gain came from lower inventory charges. The remaining net wealth loss persisted. V2 matching reduced supplier charges by 24 ticks but worsened net wealth by 67, producing a 43-tick loss in surplus (standard error 16, improvement in only two blocks). In v2, supplier gross transfers from customers fell by 144 ticks per supplier and losses transferred to the signal trader fell by 67. Matched demand alone did not preserve enough spread capture at the active-trader cost structure.

V2 D customers gained 65 ticks per holder in the low challenge condition (standard error 15, positive in every paired block), and the aggregate market gained only 41 ticks (standard error 20). The exact requested balance still left six lots of absolute realized customer imbalance on average. The net of all supplier and informed positions offsets it. Temporal mismatch, uneven supplier allocation and voluntary fill eligibility remain possible even under balanced requests.

## Reassessing the private benefits and settlement

V2 D low challenge market totals per episode. Financial wealth transfers cancel across all seats. Only the private benefit adds total participation welfare, while fees and inventory charges remove it.

| Ledger | Natural | Matched |
|---|---:|---:|
| Realized private benefits | +1,347 | +1,211 |
| Fees | -1,019 | -961 |
| Customer inventory charge | -419 | -432 |
| Supplier inventory charge | -450 | -401 |
| Dedicated trader inventory charge | -384 | -301 |
| **Market surplus** | **-925** | **-884** |

Under matched D, customers themselves earned about 32.1 ticks of credit per filled lot and required 25.4 to cover their own realized costs. The market would need approximately 56 ticks per executed customer lot to cover all observed fees and inventory costs at these fixed fills. That exceeds even the 48-tick upper tier in the registered benefit distribution. This is an accounting threshold for the observed allocation. Raising the benefit to meet it would be an unjustified calibration and would change subsequent behavior. Even removing the entire customer inventory charge at fixed fills leaves a matched market deficit of 452 ticks per episode. Changing only customer holding duration therefore cannot reconcile the observed market accounts.

By private benefit tier, the pooled matched D customers in the low challenge condition earned mean surplus of +62, -50, +22 and +362 ticks at 12, 24, 32 and 48 respectively. With their individual signals, selected profitable trades and revaluation may contribute to these returns. The 48-tick group still captures the largest benefit, and 39% of all original holders lose in the matched condition.

## Settlement sensitivity

| V2 D, low challenge | Natural | Matched |
|---|---:|---:|
| Customer primary surplus | +38 | +103 |
| Customer 32-tick exit stress | -462 | -430 |
| Supplier primary surplus | -566 | -609 |
| Supplier 32-tick exit stress | -913 | -926 |
| Aggregate 32-tick exit stress | -4,101 | -3,601 |

The stress charges an independent exit cost for each participant and retains the private benefit. If v2 instead requires continued ownership for the benefit, selling upon exit forfeits the credit. On the observed fills, pooled matched D customer surplus in that stricter accounting falls to -920 ticks under the 32-tick stress. A contract based on delivery may retain earned private service benefit after transferring the asset, but then needs a defined external recipient and financial settlement ledger. The present common-value mark and the stressed exit remain diagnostic controls.

The [economic interpretation](Economic%20interpretation.md) explains why the 12/24/32/48 tick tiers and 512-step holding risk have no independent service calibration. It includes a friction-only positive control at the registered fees. A revision should define a concrete customer's procurement/disposal or delivery need, the incremental service value relative to its outside alternative, the time of delivery, and who carries the asset and risk thereafter. An externally justified premium or holding horizon should be registered separately before simulation. The existing data cannot determine these inputs by themselves.

## Recommended decision

1. Keep Stage 2 and all learning paused. Retain both natural contracts as baselines and A/D as scripted customer controls. Matched legacy idle A is a useful positive control for supplier intermediation.
2. Specify the intended customer use case and independently justify the private premium, service deadline and settlement transfer before proposing a separately versioned contract. Preserve the 40/80 bps fees, financial ledger, exit sensitivities and joint gate.
3. Register an additional demand-flow diagnostic that holds gross customer quantity fixed while minimizing sign imbalance and separately varies the timing of opposite opportunities. This can distinguish the observed volume reduction from inventory matching and the cost of timing under competition. The filtered informed trader must remain in the main decision cells.
4. Challenge any separately revised economics under natural demand on fresh markets. Require at least seven joint passes in every existing filtered decision cell. If the assumptions lack independent justification or the gate still fails, keep the stage closed and reconsider the task economics before another policy search.

## Verification

The registered panel completed 24,576 scripted markets, 12,582,912 market steps and 384 batches. All saved batches passed accounting, price and fee checks, input pairing and stress calculation. Submitted prices ranged from 523 to 1,506 ticks. The original simulator checkout and prior evidence stayed intact. The review uses a fixed-fill accounting sensitivity and unchanged contracts in the market experiment. Training and sealed evaluation were not accessed. All 66 Stage 1c regression and evidence tests passed, including 11 new economic-review tests. Source lint and formatting checks passed for the new folder.
