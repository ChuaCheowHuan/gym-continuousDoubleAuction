# Independent economic evaluation

[economic.py](../evaluation/economic.py) computes episode measures from supplied observations.
The [synthetic cases](../tests/fixtures/economic_evaluator/cases.json) use currency units and
quantity units consistently. No training reward enters the calculations. Inputs have a positive
starting equity, cumulative net deposits and time-ordered points containing cash, signed position,
current bid and ask depth, and quote freshness. Cash already includes trade fees. Trades separately
report nonnegative absolute quantity, price and fee. Deposits are positive and withdrawals negative.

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
Missing path observations propagate to the corresponding path statistic. Turnover is traded
notional, fees are separately reported, and activity is copied from observed counts. Final versus
opening price is a diagnostic. price_diagnostics accepts explicit low, high and outside-share
limits and uses a strict greater-than hold boundary. Missing observations leave the decision unknown.

summarize_development produces separate trading, simulator and research summaries. It reports
mean fully liquidated return and worst observed drawdown; supplied fidelity distance, uncertainty
and coverage; and proposal outcomes and all supplied costs including failures. Missing entries make
the related aggregate unknown. These summaries consume development observations supplied by the
caller. They do not select candidates, establish independence or authenticate provenance.

evaluation_record wraps metrics in the versioned [research schema](36_research_record_contract.md)
for the [registry](37_research_registry.md). The caller supplies metadata, purpose and provenance.
The evaluator does not reconstruct a path from the baseline terminal score, and its fixture outputs
are not experimental results. Scripted controls, price attribution and confirmation decisions remain
part 3 of #621.
