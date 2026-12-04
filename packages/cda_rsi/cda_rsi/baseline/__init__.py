"""Priority 1: non-RL baselines for the exogenous market (docs/baseline.md).

Is there a public-information edge at all? L0's PPO agents converge to not trading and never
beat passive (docs/sanity_gate.md). Before more RL, these scripted seats ask whether anything
can, under the evaluator's own scoring:

- `oracle`: reads the hidden fundamental (the ceiling: the most a strategy could earn);
- `large_print`: follows the signed volume of prints above a size threshold, the hypothesis
  that informed background orders are larger than noise orders (plan option B);
- `predictor`: a ridge model of the mispricing (expected settlement minus mid) from public
  features, traded with a threshold rule (plan option A).

`large_print` and `predictor` read only public data: the book, the tape, the clock and their
own account (`public.PublicView`); a test plays them through a guard that refuses anything
else. Scores here are unofficial: they use the evaluator's panel cells and episode player, but
a baseline is not a seat the evaluator knows (Approval 1 in the priorities plan, not given).
"""
