# Instruments

Stage 0 specification, written 2026-12-18. An instrument measures and changes nothing, so it can run everywhere without breaking the pure-RL rule (P1).

- **The census** names the roles agents take, and the probes find which part of an agent fails.
- **The alarms** stop a run that has gone wrong.
- **The bands and the floor** say whether the market looks like a market.

Marks: (read), (inferred), (provisional) as in [judge.md](judge.md).

## 1. Behaviour census

**Measures.** For every agent, over its evaluation episodes:

| Measure | Definition |
| --- | --- |
| Two-sided quoting | Share of steps with a resting bid and a resting ask both on the book |
| Spread capture | For its passive fills: (fill price - mid at fill time) × the fill's direction (sold above the mid, bought below it), averaged per contract, in ticks |
| Inventory half-life | Steps for its absolute position to fall by half after a fill, median |
| Fill ratio | Contracts filled / contracts quoted |
| Information alignment | Correlation of its net signed volume per step with (hidden value - mid) |
| Target completion | Share of its target position reached by its deadline (need-driven agents only) |

**Cells.** An agent falls in the first cell it qualifies for:

| Cell | Rule (provisional thresholds) |
| --- | --- |
| **Maker** | Two-sided quoting ≥ 50%, spread capture > 0, inventory half-life ≤ 20 steps |
| **Informed taker** | Information alignment ≥ 0.2 |
| **Need-driven executor** | Has a target, and target completion ≥ 95% |
| **Other** | None of the above |

**When the census passes:** each of the three named cells holds at least one agent in at least 80% of evaluation markets (provisional). A diversity check runs alongside it: the share of agents in the largest cell must stay under 70% through training. It is reported, not gated, until Stage 2 sets a band.

The cells also classify counterparties for profit attribution ([judge.md](judge.md) section 1).

## 2. Probes

A probe is a ridge regression (or logistic regression, for a class) fitted on frozen activations from training episodes and scored on held-out episodes. It is compared with the same probe fitted on shuffled labels. A probe **reads** a target when two things hold:

- its held-out R² (or accuracy above chance) is at least 0.1;
- it beats the shuffled baseline by 3 standard deviations over 5 shuffles (provisional).

**Targets:**

- hidden value minus mid;
- the sign of the value's move over the rest of the episode;
- each opponent seat's signal-quality class;
- each opponent's pressure (does it have a target, and on which side);
- the agent's own remaining target.

| Probe | Fitted on | Question |
| --- | --- | --- |
| **Probe 1** | The raw observation | Is the information in the input at all? |
| **Probe 2** | The shared network's last hidden layer | Does the network carry it? |
| **Probe 3** | Compares the network's probe prediction with the policy's actions | Do the actions use what the network holds? |

Probe 3 reuses Stage 1's two measures (read, cda_rsi `docs/stage1.md`):

- **lean-move:** the correlation of the action's lean with the mid's move 16 steps later;
- **pos-gap:** whether the position follows the mispricing.

Probe 3 fails when Probe 2 reads the value but lean-move is below 0.2, or pos-gap is near zero.

**Intent probe.** Probe 2 aimed at opponents' quality and pressure. It fails when Probe 1 reads them from the tape and Probe 2 does not.

## 3. Plasticity monitors

Logged every iteration, gated only through the diagnostic table in the design:

- **Dormant-unit share.** Per layer, the share of units whose mean absolute activation is below 0.025 of the layer's mean (the ReDo definition, gk).
- **Gradient norm** per layer.
- **Fixed-probe learning test.** Every 50 iterations, a fresh linear head is trained for 200 steps on a fixed held-out regression task: predict the next mid change from the frozen network. Its loss falling more slowly over time is the sign of lost plasticity.

## 4. Alarms

An alarm stops the run, or the candidate, and records why:

| Alarm | Fires when | Effect |
| --- | --- | --- |
| Accounting | The conservation identity fails ([judge.md](judge.md) section 1) | Stop the run; this is a bug |
| Rule P&L | Rule P&L passes its limit | The candidate cannot pass |
| Collapse | For any self-prediction loss that enters later: latent standard deviation below 0.1, or off-diagonal covariance rising (cda_jepa's `jepa_latent_std` and `jepa_offdiag_cov`, read) | Stop that candidate |
| Model exploitation | For any learned market model that enters later: imagined return exceeds real return by more than its own seed spread | Stop that candidate |
| Position | Any seat passes the size cap | Stop the run; this is a bug in the action mapping |

## 5. Stylized facts and bands

The 29 statistics of cda_rsi's calibration (read, cda_rsi `calibrate/stats.py`, `docs/phase1b.md`) are computed on every evaluation market and kept as a dashboard. Five of them are gated, with loose bands (provisional), as the market's realism check:

| Fact | Statistic | Band |
| --- | --- | --- |
| Heavy tails | Excess kurtosis of 1-step mid changes | > 1 |
| Volatility clustering | Autocorrelation of absolute 1-step changes at lag 1 | > 0.05 |
| No predictable drift | Absolute autocorrelation of 10-step changes at lag 1 | < 0.1 |
| Bid-ask bounce | Autocorrelation of 1-step changes at lag 1 | < 0 |
| Order flow moves price | Correlation of the touch's order-flow imbalance with the same step's mid change | > 0.1 |

Stage 2 tightens the bands, by owner decision 21, once the light realism check has compared them with the IBKR and crypto recordings. The check reports and never judges edge.

## 6. The trade floor and target completion

- **Trade floor.** At random share 2% or less, at least one trade per learning seat per 50 steps, on average over an episode (provisional).
- **Target completion.** Need-driven agents reach at least 95% of their targets by their deadlines, at a cost that falls over training. The cost is the price impact paid, against the mid at the start of execution.

## Amended 2026-12-18, after Stage 1b part 2

The Stage 0 text above is kept as written. Building and measuring the instruments changed four things; the reasons are in [stage1b.md](stage1b.md) section 7:

- **Two-sided quoting** counts steps in which a seat posted both a bid and an ask.
- **Information alignment** is the correlation of a seat's position with value − mid.
- **The census passes** only when trained agents fill a cell clearly more often than a random population does.
- **Probes** standardize features, and a held-out score below zero counts as zero.

