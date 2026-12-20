# Economic interpretation and settlement

## Private benefits

Both contracts need an external motive for customer trading. Legacy's avoided deadline and target-deviation charges can be interpreted as a cost of missed delivery only when the deadline and penalty describe a real obligation. With the inherited coefficient, a missed lot at the deadline costs 50 ticks, plus the saved quadratic deviation charge. These values create substantial utility and encourage early fills. They remain modeling assumptions.

V2's preference premium should represent consumption, procurement or disposal value **in excess of the common financial value** of acquiring or disposing of the asset. The 12, 24, 32 and 48 tick tiers are illustrative, as established in the [original static frontier](../RSI%20v2%20evidence/Feasibility.md). They currently have no independent calibration to a specified use case.

At a common value of 1,000, a supplier buying at 984 and selling at 1,016 has a 24-tick round-trip financial gain after its 40 bps maker fees. The two customers incur 24.128 and 23.872 ticks each after their 80 bps taker fees. The following idealized calculation assumes immediate opposite fills through the same intermediary, unchanged common value and zero inventory duration.

| V2 premium per customer lot | Buyer surplus | Seller surplus | Supplier P&L | Total surplus per pair |
|---:|---:|---:|---:|---:|
| 12 | -12.128 | -11.872 | 24 | 0 |
| 24 | -0.128 | 0.128 | 24 | 24 |
| 32 | 7.872 | 8.128 | 24 | 40 |
| 48 | 23.872 | 24.128 | 24 | 72 |

The two lower tiers are difficult at the registered spread even before risk. The upper tiers permit a feasible friction-only example. Two competing suppliers need separate profitable inventory cycles, and the signal trader may capture part of the execution margin. An ideal pair demonstrates feasibility under its narrow conditions and supplies no evidence of repeated joint viability in the stochastic market.

## Settlement and risk duration

The v2 primary ledger marks residual holdings at the final hidden value and credits desired retained lots. This is economic wealth under a mark-to-value convention. An actual exit can consume additional spread and taker fees. If the preference is conditional on continued ownership, full cash liquidation also removes the ownership premium. If a customer already delivered or consumed the asset, the service benefit may persist, but the accounting must identify any external transfer of inventory and cash explicitly.

The inherited inventory-risk range is 0 to 0.02 ticks per squared lot per step. At its midpoint, holding 20 lots for 512 steps charges 2,048 ticks, or 102.4 per lot. For 20 lots purchased at a 24-tick all-in premium, a 32-tick private benefit supports roughly 40 steps of average inventory exposure before its residual margin is exhausted. The last marginal lot has less room under quadratic costs. A terminal preference with no earlier service requirement rationally favors late accumulation. Replacing that objective with early completion would change the economic question and requires a service deadline justified by the intended use.

A future revised contract should define the customer's outside procurement/disposal alternative, an independently specified distribution of service premium and delivery deadline, who takes or supplies the physical inventory, and which party bears exposure until delivery. An external delivery settlement must conserve lots and cash across the expanded ledger and apply the agreed transaction costs. Participation rewards and financial edge must stay separate. Reversal or repeated delivery cannot award the same private benefit twice. The original market mark and both exit stresses remain controls. Shorter risk exposure is justified only by a real transfer of risk or an explicitly specified instrument. No revised contract is registered in this review, since the existing simulator provides no independent basis for selecting new benefit levels or a new settlement horizon.
