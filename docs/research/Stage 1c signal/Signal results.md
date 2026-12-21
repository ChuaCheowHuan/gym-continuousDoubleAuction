# Stage 1c follow-up · What happens when traders filter noisy information?

20 December 2026 · **Neither contract passed. Training remains paused.**

[Protocol](Protocol.md) · [Reproduction and tests](Reproduction.md) · [Block results](../../../runs/archive/research/Stage%201c%20signal/blocks.csv) · [Summary](../../../runs/archive/research/Stage%201c%20signal/summary.csv) · [Paired differences](../../../runs/archive/research/Stage%201c%20signal/differences.csv) · [Prior comparison](../Stage%201c/Stage%201c%20results.md)

## Decision

A trader reacting to each noisy observation repeatedly changed direction and paid the spread and fees. Smoothing those observations removed most of the churn. The trader's financial result improved substantially and the two fixed-price suppliers lost their main source of profit. Under both contracts each supplier lost money on average in **every filtered block**, even before charging inventory risk.

Keep the legacy contract with its 0.05 deadline penalty as the diagnostic reference. Keep the proposed terminal-preference contract as a comparator. No network training, league experiment or longer episode is justified by this result.

## What was isolated

Only the designated signal trader changed. It abstained, traded on each raw low- or high-quality observation, or applied one fixed causal Kalman filter at each quality. The filter combines the previous estimate and current observation using the configured uncertainty. It has no future price access. This diagnostic script does not train or supply labels to a learner.

The remaining seven seats used unchanged rules. The experiment paired customer traits, private signal draws, hidden paths and priority keys across treatments. Public quotes and subsequent customer decisions could respond to trades. Two suppliers quoted ±16 with a 20-lot bound at 40/80 basis points. Five potential customers drew their own needs. Random orders stayed disabled.

Each of two independent splits used eight blocks of 64 markets per contract and condition. The 160 batches covered 10,240 episodes of 512 steps, or 5,242,880 market steps. The same 1,024 scenarios recur across treatments. These are simulation draws, not independent training runs. No sealed population was opened.

## What changed on the independent challenge

The table reports means per episode. Flips count direction changes between successive nonzero fills. Financial units are ticks. Surplus measures utility relative to abstaining, including inventory risk. Supplier figures average both suppliers. Customer figures average target holders including abstainers, with equal weight per block.

| Contract | Dedicated trader | Lots taken | Flips | Trader fees | Trader surplus | Supplier net P&L | Supplier surplus | Customer surplus | Market surplus |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Legacy | Idle | 0 | 0 | 0 | 0 | +262 | −762 | +1,882 | +3,138 |
| Legacy | Raw low | 875 | 137.9 | 7,010 | −18,624 | +3,147 | +2,255 | +1,920 | −9,355 |
| Legacy | Filtered low | 53 | 2.0 | 423 | +51 | −807 | −1,878 | +1,891 | +980 |
| Legacy | Raw high | 70 | 4.8 | 559 | −331 | −765 | −1,841 | +1,891 | +672 |
| Legacy | Filtered high | 52 | 1.9 | 420 | +81 | −810 | −1,892 | +1,887 | +973 |
| V2 | Idle | 0 | 0 | 0 | 0 | −43 | −695 | −401 | −2,375 |
| V2 | Raw low | 971 | 149.5 | 7,782 | −20,583 | +3,790 | +2,993 | −530 | −15,905 |
| V2 | Filtered low | 55 | 2.1 | 442 | +101 | −913 | −1,823 | −479 | −4,727 |
| V2 | Raw high | 77 | 5.2 | 612 | −342 | −863 | −1,782 | −485 | −5,101 |
| V2 | Filtered high | 55 | 2.1 | 440 | +140 | −932 | −1,845 | −483 | −4,739 |

**Noise response.** The low-quality estimate's mean episode RMSE fell from 40.03 to 13.16 ticks. The high-quality estimate improved from 8.01 to 5.30. For low quality the signal trader's surplus improved in every challenge block, by +18,675 ticks under legacy and +20,684 under v2. Paired standard errors were 197 and 329. Supplier surplus fell by 4,133 and 4,815 ticks respectively, with standard errors of 86 and 139. The corresponding high-quality improvements for the trader were only +411 and +482 ticks. The raw high-quality trader was already trading selectively.

**Who funded the supplier?** Only suppliers post orders. The mean financial transfer per supplier from the signal seat is minus half that seat's pre-fee marked wealth. This is an average across the two suppliers. The audit reconciles both groups to the fee ledger.

| Challenge, low quality | From signal seat | From customers | Supplier fees | Supplier inventory cost | Supplier surplus |
|---|---:|---:|---:|---:|---:|
| Legacy raw | +4,570 | +431 | 1,854 | 892 | +2,255 |
| Legacy filtered | −1,050 | +450 | 207 | 1,071 | −1,878 |
| V2 raw | +5,559 | +271 | 2,039 | 798 | +2,993 |
| V2 filtered | −921 | +201 | 193 | 909 | −1,823 |

**Two separate supplier problems.** Even with the signal seat idle, a legacy supplier made +262 after fees but incurred 1,024 in inventory costs. With the filtered trader active, the supplier also suffered adverse selection. The legacy signal trader's five-step net markout per lot moved from −18.39 to +34.67, and v2 moved from −19.42 to +27.83. A better-informed trader could choose when to trade against a quote centered on the public reference. A supplier response should address both stale pricing and exposure.

**The trader's gains are fragile.** At filtered low quality, challenge net P&L was +1,678 under legacy and +1,400 under v2. After risk the averages were only +51 and +101. Under the separate 32-tick residual liquidation stress those surpluses fell to −3,575 and −2,924. This stress individually closes positions against available depth. It is a sensitivity analysis, not the primary settlement. Positive marked P&L cannot establish deployable edge.

## Registered gates

Each entry counts qualifying blocks out of eight. Both suppliers separately had to have positive average net wealth and surplus, customers and the market positive average surplus, positive median customer volume, and the signal seat nonnegative average surplus. All had to coincide in seven blocks per quality in each split.

| Split | Contract | Filtered quality | Each supplier net / surplus | Customers | Market | Volume | Signal | Joint |
|---|---|---|---:|---:|---:|---:|---:|---:|
| Development | Legacy | Low | 0 / 0 | 8 | 8 | 8 | 3 | **0** |
| Development | Legacy | High | 0 / 0 | 8 | 8 | 8 | 3 | **0** |
| Development | V2 | Low | 0 / 0 | 0 | 0 | 8 | 6 | **0** |
| Development | V2 | High | 0 / 0 | 0 | 0 | 8 | 6 | **0** |
| Challenge | Legacy | Low | 0 / 0 | 8 | 6 | 8 | 6 | **0** |
| Challenge | Legacy | High | 0 / 0 | 8 | 6 | 8 | 5 | **0** |
| Challenge | V2 | Low | 0 / 0 | 0 | 0 | 8 | 6 | **0** |
| Challenge | V2 | High | 0 / 0 | 0 | 0 | 8 | 5 | **0** |

Both the old and strengthened joint screens failed. The additional safeguard did not cause the verdict. The legacy contract's large penalties make the outside option expensive. Its positive customer surplus cannot be interpreted as financial profit or proof that this contract is economically realistic.

## Recommended next experiment

**Authorize a supplier-only feasibility diagnostic before any training.** Retain both contracts and the registered protections. Keep the filtered low, filtered high and idle traders fixed. Use fresh paired challenge keys. Compare four supply rules in a two-by-two design.

1. Original fixed quotes.
2. Inventory skew alone, moving both quotes to encourage unwinding using only own position.
3. Public-price protection alone, updating or withdrawing stale quotes using only the public book and tape.
4. Both changes together to check interaction.

Freeze one rule per treatment before running. Measure markouts, time at the exposure bound, spread paid, customer service, realized and stressed surplus, and both suppliers separately. Guard against an apparent fix achieved by ceasing to quote. Retain the volume gate and report coverage by episode third. If exposure falls but marked supplier profit remains negative, focus on pricing. If pricing improves but positions remain costly, examine inventory transfer and the settlement horizon. If no treatment works, revisit the economic assumptions before funding a learned market. A supplier fix alone cannot resolve the negative v2 customer surplus observed even in the idle control.

This diagnosis applies to the tested scripted rules. It does not prove impossibility for all policies. No further experiment has been started.
