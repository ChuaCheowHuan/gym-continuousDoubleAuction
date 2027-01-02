# Independent economic evaluation

[economic.py](../evaluation/economic.py) computes episode measures from supplied observations.
The [synthetic cases](../tests/fixtures/economic_evaluator/cases.json) use currency units and
quantity units consistently. No training reward enters the calculations. Inputs have a positive
starting equity, cumulative net deposits and time-ordered points containing cash, signed position,
current bid and ask depth, quote freshness, normalized cash and order-release state. The evaluator
reads normalized_cash, which already includes trade fees; raw ledger cash is not normalized cash.
For gym-CDA inputs, normalize_ledger_point accepts cash, cash_on_hold, net position as position,
cost_basis and borrowed basis in consistent currency units. Convert integer money units to currency
before calling. It computes normalized_cash as cash + cash_on_hold - borrowed, adding twice the cost
basis for a short. This reproduces the ledger mark cash + cash_on_hold + position_val at the same
midpoint. Missing fields yield unknown normalized cash, and the input mapping is preserved. The
caller must explicitly indicate whether all resting orders have been cancelled and escrow released.
Liquidation is unknown until orders_released is true. Trades separately report nonnegative absolute
quantity, price and fee. Deposits are positive and withdrawals negative.

The midpoint is the average of the best current bid and ask. For the executable exit, a long sells
into bids and a short buys from asks in book order. The caller supplies fresh, externally executable
depth with the trader’s own orders excluded. This static close-out assumes the displayed quantities
are available and does not model latency or a responsive book. An explicit fractional liquidation fee rate is
applied once to exit notional. Cash already reflects recorded trade fees. Return equals ending equity
less starting equity and cumulative net deposits, divided by starting equity. Partial depth leaves
signed residual inventory and an unknown liquidation equity and return. No depth or stale quotes
leave exit values unknown. A flat position needs no exit quote.

Peak exposure is the maximum absolute midpoint-valued position across the supplied path. Drawdown
uses cumulative-flow-adjusted midpoint equity and the starting equity as the initial high-water mark.
Zero or negative equity remains observable and drawdown can exceed 100%; it is not capped.
Missing path observations propagate to the corresponding path statistic. Turnover is traded
notional, fees are separately reported, and activity is copied from observed counts. Final versus
opening price is a diagnostic. price_diagnostics accepts explicit low, high and outside-share
limits and uses a strict greater-than hold boundary. Missing observations leave the decision unknown.

summarize_development requires caller-declared development split IDs and rows with purpose, split,
source ID, policy/simulator/controller digests, benchmark, evaluator, metric version and units. Each
system group must have compatible identities and units. Protected purposes, undeclared splits and
missing or mixed identities are rejected. Fill attribution accepts numeric spread_capture,
signed_price_move, inventory_revaluation and costs fields only. Research outcomes use the allowed
status vocabulary in the code. This check does not authenticate caller declarations.

The function produces separate trading, simulator and research summaries. It reports
mean fully liquidated return and worst observed drawdown; supplied fidelity distance, uncertainty
and coverage; and proposal outcomes and all supplied costs including failures. Missing entries make
the related aggregate unknown. These summaries consume development observations supplied by the
caller. They do not select candidates, establish independence or authenticate provenance.

evaluation_record wraps metrics in the versioned [research schema](36_research_record_contract.md)
for the [registry](37_research_registry.md). The caller supplies metadata, purpose and provenance.
The evaluator does not reconstruct a path from the baseline terminal score, and its fixture outputs
are not experimental results. Scripted controls, price attribution and confirmation decisions remain
part 3 of #621.
