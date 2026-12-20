# Stage 1c v3 economic contract proposal

20 December 2026 · Paper design for review · Training paused

[Existing contract design](../archive/superseded-plans/Self-play%20RSI%20v2%20design.md) · [Economic feasibility review](../Stage%201c%20economic/Economic%20results.md) · [Informed participation protocol](Protocol.md)

## Intended service

Use a stylized market for a transferable fungible asset with an external procurement or disposal commitment. A buyer customer has a pre-existing obligation to deliver acquired units to an outside recipient. A seller customer has a pre-existing obligation to dispose of units received from an outside source. Either can use an independently specified backup service if the exchange does not provide the required quantity by its deadline. Liquidity suppliers and the dedicated information trader have no such commitment. A zero-preference, zero-information candidate remains able to trade solely for financial return.

The economic reason customers pay a premium is the incremental cost of the backup procurement or disposal service relative to the benchmark value of the goods. The premium represents a saved external service cost, recorded as private participation value. It must be justified by the intended asset and service scenario. The legacy 50-tick miss penalty and v2 12/24/32/48 tick preference grid are useful sensitivity controls and have no independent calibration to this service. No new numerical premium, deadline or risk coefficient is selected from Stage 1c's observed deficits.

## Contract terms

For customer i, let signed obligation Q_i describe the direction and maximum service lots, tau_i the service deadline, and b_i(k) the independently specified nonnegative marginal backup cost of the kth lot. The customer begins with zero exchange inventory. External committed goods and obligations live in a separate service ledger, including the seller's outside source. The customer can choose to abstain, trade partially or fill the obligation; the explicit backup service handles all unserved lots.

At tau_i, service delivery quantity is

`x_i = sign(Q_i) * min(abs(Q_i), max(0, sign(Q_i) * q_i))`.

For a buyer, x_i is positive and the customer delivers exchange inventory to the outside recipient. For a seller, x_i is negative and the customer receives goods from the outside source, covering its exchange position. No wrong-side or overshoot lot earns a service credit. A later trade or reversal cannot earn the same credit again. The remaining obligation is serviced by the backup alternative. Customer private participation credit relative to abstention is `B_i = sum(b_i(k), k=1..abs(x_i))`. The baseline service cost is defined for both abstainers and participants, so this credit is zero if no exchange-supported service occurs.

An independent settlement benchmark `V_tau` determines the physical delivery's cash-equivalent financial transfer. The customer held q_i exchange lots and cash c_i before delivery. A single settlement event changes exchange inventory to `q_i - x_i` and financial cash or receivable to `c_i + x_i * V_tau - cost_i`. The service clearing account records opposite inventory and cash movements and any explicit service processing cost. The benchmark portion is financial wealth, while B_i is incremental avoided external service cost. Each remains in its own ledger. At the benchmark, the transfer itself preserves financial wealth before the specified processing cost. The backup service covers residual obligation outside the exchange, with its real resource cost reflected through the abstention alternative. The service account cannot act as a free liquidity backstop.

The 40/80 bps charges apply to every CDA maker/taker fill. The delivery mechanism's own nonnegative processing or transfer cost must be justified independently and registered in advance. If delivery requires an additional market transaction, apply its normal exchange fees. If direct physical fulfillment is the service, record that transfer explicitly. Do not treat internal delivery as a second costless exchange trade.

## Settlement, inventory risk and information

The service event transfers ownership and associated risk for the delivered lots. Quadratic trading-inventory exposure accrues on the actual exchange position until the transfer. Unfulfilled, wrong-side, overshoot, supplier and informed-trader positions remain exposed afterward until closed or marked at the horizon. Formalize end-of-step ordering so each lot incurs the prescribed risk charge up to its transfer time. The expanded service ledger identifies the recipient/source and any remaining risk or processing cost outside the eight trading seats. Account for that external economic cost in a separate welfare reconciliation; a seemingly viable exchange cannot rely on an unpriced service-account loss.

For an initial simulation witness, the independent benchmark can use the model's common value at the delivery event, held in a pending settlement ledger until the episode end. Define collateral and observation rules that keep the undisclosed benchmark or cash-equivalent receipt from revealing hidden value to trading agents. If an intended asset has a publicly observable external benchmark, specify its availability to all agents and register the changed information structure separately. The customer's private information is limited to its own obligation, backup cost, deadline, eligibility and its existing signal. Other agents receive the same public book information as before.

At the horizon mark all remaining exchange holdings at the common financial value, apply independent 16- and 32-tick exit stresses to undelivered holdings, and record already completed service exactly once. A completed service credit survives later financial exit because ownership has already transferred. A position still awaiting delivery earns no completed-service credit. The candidate's financial ranking uses actual financial wealth only, plus documented pending settlement receivables where relevant, with fees deducted once. It receives no private service value.

## Pre-registration requirements

Before implementation or simulation, choose an intended asset/service example and document the empirical, contractual or independently elicited basis for the following parameters.

| Parameter | Required justification |
|---|---|
| Customer arrival, side and quantity | Exogenous service obligations and actual opportunities to match opposing demand |
| Backup service cost distribution | Incremental procurement/disposal cost versus benchmark; no calibration to an observed viability deficit |
| Service deadline and horizon | When external delivery is required and the period during which the customer or supplier carries price risk |
| Delivery benchmark and processing cost | A defined counterparty, transfer ledger, externally meaningful mark and fee treatment |
| Post-delivery exposure | Which outside party holds any residual units, its funding/risk and whether full-service welfare is positive |

A synthetic example may use declared scenario assumptions, but its conclusions remain conditional on them. Freeze one candidate contract and independent scenario draws before comparing the revised economics. The existing legacy and v2 contracts remain the controls. Retain their retail fees, original participation and volume gates and hard accounting invariants. Natural demand under both filtered information qualities must qualify on fresh development and challenge panels. Matched and coordinated flows, alternate benefit tiers and horizon sensitivities remain diagnostics. Report per-group distributional results and expanded-ledger welfare, and require that a service counterparty does not systematically finance private gains through unaccounted losses. Advancement still requires separate authorization and evaluation of learned financial edge.

## Implementation and regression checklist for a future authorized v3 test

- Arithmetic witnesses for no trade, partial service, exactly satisfied buy and sell obligations, wrong-side inventory, capped overshoot, no service at expiry and the backup-only outside option.
- Conservation of exchange and service-account inventory and cash through delivery; wealth continuity at the benchmark before costs; fee reconstruction, service-cost reconciliation and private benefit telescope without repeated credits.
- Exact timing tests for exposure before and after transfer, deadline boundary, terminal exits, undelivered inventory and delayed settlement receivables. Confirm no observation leaks the benchmark or another trader's service commitment.
- Independent scalar and simulator checks for delivery at different times, opposing and residual external obligations, price movement, market capacity and partial fills; restore identical legacy/v2 results under original controls.
- Evaluate feasible positive controls with explicit assumptions, then apply the unchanged joint Stage 1c gate in natural markets with active filtered signal traders. Freeze all parameters and acceptance criteria first. No learning or sealed data until the gate is passed and the next stage is authorized.

## Decision rule for the current review

This is a draft specification. The informed participation and demand-flow study is the final behavioral diagnostic under legacy and v2. If neither control achieves joint natural viability, independently justify the service parameters and register a separately versioned v3 feasibility test. If an existing contract achieves the registered natural gate, review its stress results and welfare distribution before choosing whether any contract redesign is necessary. In either case, training stays paused during the review.
