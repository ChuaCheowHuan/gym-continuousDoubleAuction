# Stage 1c closeout — economic feasibility and next-stage decision

[Local workspace and reproduction paths](Research%20workspace.md)

20 December 2026 | Final behavioral diagnostic complete | Training paused

[Latest informed participation results](Stage%201c%20informed/Informed%20results.md) | [Detailed scorecards](Stage%201c%20informed/Scorecards.md) | [V3 paper proposal](Stage%201c%20informed/V3%20proposal.md) | [Build plan](archive/superseded-plans/Self-play%20RSI%20v2%20build%20plan.md) | [Research design](archive/superseded-plans/Self-play%20RSI%20v2%20design.md)

## 1. Decision

**Legacy and v2 both failed the Stage 1c joint economic feasibility gate. Close the behavioral diagnostic sequence under these two contracts and keep Stage 2 closed.**

The final diagnostic confirms that economically selective informed trading, better customer valuation and timing, and better balancing of demand can materially improve market welfare. However, no tested active filtered condition provided positive financial and participation outcomes for both suppliers while meeting the other registered conditions. The strongest v2 cases were also sensitive to terminal settlement. The next research question is whether an independently justified customer service commitment and its settlement mechanism can support natural demand in a competitive market at the existing fees.

Retain legacy and v2 as immutable experimental controls. V3 remains a paper proposal. Its private benefits, delivery horizon, benchmark, processing costs and ownership transfer require independent justification before implementation and registration. No training or follow-up simulation is underway.

## 2. Experimental record

Stage 1c used the existing continuous double auction, two competing scripted liquidity suppliers, a dedicated informed trader and up to five customer target holders. Roles rotated across seats and no random orders were used in primary conditions. The original legacy target-deviation and deadline-penalty economics remained the reference. V2 credited a private terminal-inventory benefit of 12, 24, 32 or 48 ticks per desired lot, with inventory risk through the episode. The original 40/80 bps maker/taker fees, 512-step horizon and market invariants were retained throughout the primary comparisons.

| Diagnostic | Markets | Result and principal finding |
|---|---:|---|
| [Original feasibility](Stage%201c/Stage%201c%20results.md) | 11,264 | Both contracts failed. Suppliers benefited from severe losses made by a trader reacting to raw noisy information. |
| [Signal filtering](Stage%201c%20signal/Signal%20results.md) | 10,240 | Causal filtering removed most reversals and greatly improved informed welfare. Suppliers lost against the filtered trader. |
| [Supplier comparison](Stage%201c%20supplier/Supplier%20results.md) | 24,576 | Public price updating improved supplier outcomes. Recursive inventory skew produced invalid quoted prices in B/D and compromised their results. |
| [Corrected supplier comparison](Stage%201c%20corrected/Corrected%20results.md) | 24,576 | Corrected D combined a stable price reference and single inventory adjustment. Losses declined, but neither contract qualified. |
| [Customer comparison](Stage%201c%20customer/Customer%20results.md) | 24,576 | Customer D combined private-signal filtering with waiting and brought v2 customer surplus near zero. Supplier and aggregate v2 deficits persisted. |
| [Economic feasibility review](Stage%201c%20economic/Economic%20results.md) | 24,576 | Exact balance reduced residual inventory but trimmed requested demand by about 19.5%. Matched v2 D met the customer component in all filtered blocks; joint gate still failed. |
| [Final informed participation and demand-flow diagnostic](Stage%201c%20informed/Informed%20results.md) | 73,728 | Selective informed participation reduced costs; fixed-volume imbalance and staged release isolated further effects. Every filtered joint cell scored 0/8 under both contracts. |
| **Total simulated episodes** | **193,536** | **99,090,432 market steps, including the historical skew-defect panel.** Paired scenario draws recur across intervention cells. |

All final-diagnostic results use the repaired supplier adapter. The earlier skew-defect arrays and conclusions are retained for provenance. The source exchange checkout remained unchanged. The final panel audited 1,152 saved batches, and all 77 Stage 1c regression and evidence tests passed. The [reproduction record](Stage%201c%20informed/Reproduction.md) identifies the simulator revision, run digest and archived arrays.

## 3. Final results

The final registered experiment crossed four informed rules (A existing filtered, B wait, C expected exit cost, D both) with natural demand, fixed-gross minimum imbalance and coordinated release. An independent release control distinguished pairing of opportunities from delaying availability. Corrected supplier D and customer D stayed fixed in the primary comparison; previous controls remained diagnostic. Results below are low-precision challenge means in ticks. Supplier and customer surplus are per supplier and per original target holder respectively. The market sum covers all eight seats.

### Informed behavior under natural v2 demand

| Metric | A existing | B waiting | C exit aware | D combined |
|---|---:|---:|---:|---:|
| Signal trader lots per market | 43.25 | 12.02 | 26.85 | 6.64 |
| Signal trader direct cost | 910 | 171 | 547 | 88 |
| Signal trader surplus | +27 | +352 | +353 | +355 |
| Supplier surplus | -548 | -329 | -512 | -294 |
| Customer surplus | +75 | +84 | +48 | +83 |
| Aggregate market surplus | -880 | -96 | -551 | -22 |

Signal direct costs include its taker fees, attributable supplier maker fees and its inventory charge. From A to D, informed turnover fell 84.6% and those costs fell approximately 90%. D naturally abstained in approximately 34% of v2 low-quality challenge markets. Informed surplus increased by 328 ticks, supplier surplus improved by 254 ticks and market surplus improved by 858 ticks, all in every paired challenge block. Customer volume fell from 41.60 to 34.38 lots. The changes include interactions with quoting, order flow and price formation.

### Fixed-volume demand structure under informed D

Every primary flow preserved the mean 62.62 gross requested lots per market and each holder's absolute requested size. Minimum imbalance reduced mean absolute net request from 35.12 to 12.89 lots. Coordinated and independent timing shared the minimum-imbalance signed target vector.

| Challenge metric | Legacy natural | Legacy minimum | Legacy coordinated | V2 natural | V2 minimum | V2 coordinated | V2 independent |
|---|---:|---:|---:|---:|---:|---:|---:|
| Executed customer lots | 45.38 | 49.60 | 43.74 | 34.38 | 41.45 | 41.71 | 41.78 |
| Absolute executed imbalance | 22.88 | 11.27 | 9.01 | 16.49 | 12.17 | 11.70 | 11.35 |
| Supplier net wealth | +35 | +4 | -94 | -169 | -274 | -256 | -252 |
| Supplier inventory charge | 736 | 256 | 97 | 124 | 117 | 72 | 71 |
| Supplier surplus | -701 | -252 | -192 | -294 | -390 | -328 | -323 |
| Customer surplus | +1,911 | +2,098 | +1,546 | +83 | +200 | +225 | +225 |
| Aggregate market surplus | +3,755 | +5,029 | +3,888 | -22 | -12 | +155 | +165 |

For legacy, minimizing directional exposure raised supplier surplus by 449 ticks and reduced inventory charge by 480, with gross demand preserved. Coordinated availability improved supply exposure further while lowering customer welfare under the existing early-target cost. Under v2, delaying availability raised aggregate surplus. Paired release coincidence itself added little relative to independently timed release. On v2 D low challenge, coordinated minus independent market surplus was -10 ticks (descriptive paired standard error 4), and supplier surplus differed by -5 ticks (standard error 7). Both schedules left suppliers unprofitable.

### Acceptance and settlement

The unchanged joint gate requires positive mean net wealth and surplus **separately for both suppliers**, positive mean customer and aggregate market surplus, positive median customer executed lots, and nonnegative mean dedicated-informed-trader surplus, all jointly in at least seven of eight blocks in each development/challenge split and precision. The natural flow must qualify for contract advancement.

| V2 informed D structure | Customer component, dev/challenge | Market component, dev/challenge | Signal component, dev/challenge | Joint, dev/challenge |
|---|---:|---:|---:|---:|
| Natural (each precision) | 7/8; 7/8 | 2/8; 4/8 | 8/8; 8/8 | 0/8; 0/8 |
| Coordinated (each precision) | 8/8; 8/8 | 6/8; 8/8 | 8/8; 8/8 | 0/8; 0/8 |
| Independent (each precision) | 8/8; 8/8 | 7/8; 8/8 | 8/8; 8/8 | 0/8; 0/8 |

All active filtered comparisons across both contracts and all applicable flow/rule arms failed the joint gate. Legacy customer and aggregate-market components passed throughout, while supplier 0 failed its surplus component in every filtered block. Idle legacy A with coordinated requests jointly passed all eight blocks in both splits, as did the earlier exact-trimmed customer-A reference. These establish conditional feasibility of scripted intermediation when the dedicated information trader abstains.

The positive aggregate v2 coordinated D result is sensitive to exit pricing. In the low-precision challenge, independent settlement stresses changed the mean market surplus from +155 at the common value mark to -1,916 under the 16-tick stress and -2,241 under the 32-tick stress. Mean customer surplus changed from +225 to -439 and informed surplus from +252 to -132 at 32 ticks. Independent stresses close each focal position against the book separately; they are sensitivities to residual liquidity and settlement rather than a simulated simultaneous exit.

## 4. Findings and implications

1. **Informed behavior matters.** The original raw-noise trader distorted the market through costly reversals. Filtering and later selective execution made informed participation more profitable and reduced speculative turnover. A natural v2 deficit of approximately 880 ticks shrank to 22 in the final comparison. Cost reduction improved welfare without reducing retail fees or imposing a frequency quota.
2. **Inventory imbalance and intermediation remain separate constraints.** Exact trimming in the economic review had changed gross demand. The final fixed-volume comparison controls that confounding change and confirms that reducing directional exposure substantially improves legacy suppliers. Even with near-balanced requests, individual supplier allocations, customer willingness, execution timing and adverse selection can leave residual exposure or negative financial returns.
3. **Aggregate welfare and distribution both matter.** Legacy generated positive aggregate welfare with suppliers persistently negative. V2 initially failed to generate enough aggregate welfare. Selective informed trading and staged availability can produce positive aggregate v2 welfare in some diagnostics, but suppliers still lose and the gains are distributed unevenly. A positive total cannot substitute for each participant's outside option.
4. **Settlement is a material economic dependency.** The current v2 terminal mark values retained financial inventory and credits private desired-lot value. The 16/32-tick stresses reveal significant exposure to exit cost. The intended economic service, timing of delivery and ownership transfer must explain when the customer earns a premium and when that customer's inventory exposure ends. The v2 benefit grid is illustrative and lacks independent service calibration. Historical numerical break-even calculations hold observed fills fixed; they cannot justify tuning new preferences to the observed deficit.
5. **The scope of the conclusion is the tested economics and scripted witnesses.** The paired experiments establish repeated failure of the registered joint gate in the tested configurations. They leave open the performance of other strategies or economic structures. The sequential behavior diagnostics have isolated major mechanisms, and further script optimization is unlikely to resolve the missing economic specification by itself.

## 5. Recommended next research decision

The [v3 paper proposal](Stage%201c%20informed/V3%20proposal.md) describes a transferable fungible asset and an external customer procurement/disposal commitment. A backup service makes abstention meaningful, and successful fulfillment earns an independently specified incremental avoided service cost. Delivery transfers inventory to or from a documented outside counterparty using a defined financial benchmark. Its cash and inventory movements and associated processing costs are explicit. Trading risk accrues until actual transfer; residual positions remain exposed. Financial wealth and the one-time private service benefit are separate ledgers.

| Order | Recommended work | Completion requirement |
|---|---|---|
| 1 | Select the customer service example | Specify the asset, external commitment, applicable quantity/side/deadline distribution and alternative procurement/disposal service. |
| 2 | Justify the v3 economic terms | Independently establish the incremental premium, settlement benchmark, timing, transfer cost and party bearing post-delivery risk. Document assumptions and the external account's welfare. |
| 3 | Freeze and authorize a versioned V3 diagnostic | Preserve legacy and v2 controls, 40/80 bps auction fees, original joint gates, 16/32 residual exit stresses, fresh paired keys and hard accounting/information requirements. |
| 4 | Implement the contract and verify arithmetic invariants | Test no participation, partial/exact/wrong-side service, cash and inventory conservation across the expanded ledger, one-time benefits, fee reconstruction, delivery timing and information isolation. |
| 5 | Run scripted economic feasibility under natural demand | Apply the unchanged 7/8 joint gate for every filtered quality in both fresh splits. Report per-group welfare, external service-account costs and settlement stresses. Keep balanced and coordinated controls diagnostic. |
| 6 | Reassess Stage 2 authorization | Only a defensible qualifying natural-demand economic contract and acceptable settlement evidence justify requesting a separate training decision. Learned repeatable financial edge must still be established by later stages. |

The immediate deliverable is independent specification of the v3 service parameters and approval of its economic registration. Existing behavioral scripts and diagnostics should be retained as reproducibility controls. Stage 2 stays closed and all training remains paused.

## Evidence and reproducibility

- [Final detailed results and findings](Stage%201c%20informed/Informed%20results.md)
- [Registered experiment protocol](Stage%201c%20informed/Protocol.md)
- [Scorecards covering both splits and qualities](Stage%201c%20informed/Scorecards.md)
- [Audited summary and paired differences](../../runs/archive/research/Stage%201c%20informed/summary.csv) and [paired effects](../../runs/archive/research/Stage%201c%20informed/differences.csv)
- [V2 customer account breakdown](Stage%201c%20informed/Customers.md)
- [Reproduction and tests](Stage%201c%20informed/Reproduction.md)
- [Complete latest evidence archive](../../runs/archive/evidence-bundles/Stage%201c%20informed%20evidence.zip) (270 MB, 1,152 raw market batches)
- [V3 paper proposal](Stage%201c%20informed/V3%20proposal.md)
