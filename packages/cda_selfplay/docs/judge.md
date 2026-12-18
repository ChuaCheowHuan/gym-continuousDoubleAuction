# The judge

Stage 0 specification, written 2026-12-18 before any code. The judge decides whether an edge is real (P4). It is complete from the first run, and it is never simplified (P6). It has three layers (decision 11):

| Layer | What it is | Does it change? |
| --- | --- | --- |
| Training opponents | Snapshots, the exploiter, the learning population | All the time |
| Scoring panel | Held-out populations, a fresh exploiter, the no-league control | Only through the panel refresh (section 9) |
| Anchor | Profit accounting, known-truth markets, the sealed test | Never |

Marks: (read) = checked in this repository or a cited page; (inferred) = reasoning to be checked; (provisional) = a number Stage 1b or Stage 2 must measure before it is frozen (see [stage0.md](stage0.md)).

## 1. Profit accounting

**Conservation, every episode.** gym-CDA already guarantees `sum(NAV) + fees_collected == starting cash` (read, CLAUDE.md). The market adds the random agents and the settlement at the hidden value, so it checks a wider identity at the end of each episode:

    sum over all agents (learners, random agents, exploiters) of (final NAV - starting NAV) + fees collected = 0

Settlement happens at the hidden value. A breach above one tick of rounding per trade fails the run at once. It is a bug, never a result.

**Attribution, for every scored episode.** The candidate's after-fee return splits into three parts:

| Part | What it is |
| --- | --- |
| **Trading P&L** | For every fill, (settlement value - fill price) × signed quantity, summed |
| **Fees** | Paid at the retail-like schedule |
| **Rule P&L** | Anything left: marking, liquidation, end-of-episode flattening |

Rule P&L must stay below 10% of the candidate's absolute edge (provisional). This guards against a profit that comes from a simulator rule, as the Phase 0 mark exploit did (read, cda_rsi's notes).

Trading P&L is also split by counterparty class:

- need-driven agents;
- better-informed agents;
- worse-informed agents;
- random agents;
- makers.

The class is set from the census (see [instruments.md](instruments.md)). The share taken from random agents is reported separately: an edge that rests on random agents does not pass (section 6).

## 2. Known-truth markets

These are markets where the right answer is known in advance. They anchor the judge and check the market itself.

| Market | Set-up | What must hold |
| --- | --- | --- |
| **K1 Told value** | One seat sees the hidden value; the rest are the core population | The told seat earns more than any learner, after fees. Its mean return is the **oracle edge**, the ceiling used to scale the bar |
| **K2 Planted signal** | One seat gets a signal of known quality, from none to perfect | The planted seat's return rises with its signal quality. A judge that cannot rank these seats correctly is broken |
| **K3 Null** | No information (every signal is noise) and no need (no targets, no inventory penalty) | No learner earns after fees beyond chance. A candidate that "earns" here shows a false positive or a simulator leak |
| **K4 Need only** | Need-driven agents and makers, no information | Makers earn the spread; nobody earns an informational edge |

K1 and K2 run in Stage 1b (the market's own checks) and again at every scoring. K3 and K4 run once per stage as controls.

**Fee-to-edge rule (a market design requirement).** At retail fees (0.40% resting, 0.80% taking), the oracle's mean edge per episode in K1 must be at least five times one round-trip fee (provisional). Otherwise no learner can earn after fees, and the stage tests nothing. The value process's volatility and the signal qualities are set in Stage 1b to meet this rule, before any learner trains.

## 3. The anchor set

The anchor is what a refreshed panel is checked against. It never changes during the research:

- profit accounting (section 1);
- the K1 oracle edge and the K2 ranking of planted signals (section 2);
- the sealed split (section 8).

## 4. Populations and the split

Stage 2 trains **8 population seeds** of the core market (provisional: the power calculation in [statistics.md](statistics.md) may ask for more). Each population is the full set of learning seats, trained together from scratch. They are split before any candidate trains:

| Use | Populations | Used for |
| --- | --- | --- |
| Training | 3 | The candidate's opponents in Stages 3 to 5 |
| Validation | 2 | Every choice made during a stage (tuning, choosing candidates, the gate search) |
| Held-out | 2 | The stage's one primary test, scored once per stage |
| Sealed | 1, plus 2 held-out market variants | The final test (Stage 6) only |

Market variants are the core market's rule settings (tick size, fees, signal-quality mix, random share) outside the training ranges. They are fixed in Stage 2 and stored with the sealed populations.

## 5. Cross-play scoring

A candidate is scored by putting it into a population **in place of one seat**, chosen by a fixed rule (each seat in turn), across a fixed set of evaluation market seeds. Scoring is **paired**:

- the same market seeds, the same population, the same seat;
- once with the candidate in the seat, and once with each baseline:
  - **passive**: never trades;
  - **random**: a random agent;
  - **the population's own agent** for that seat.

The candidate's **edge** is its after-fee return in percent of starting NAV, minus passive's, averaged over the evaluation seeds. The **unit of analysis** is the population seed: one edge per held-out population per training seed of the candidate.

Edge is also reported against random share, at 0%, 2% and 10%. The bars are judged at 0 to 2% (decision 2). If the edge falls to zero as random share falls to zero, the candidate fails, whatever its edge at higher random share.

## 6. The pass bar (decision 19)

A candidate passes a scored test when both of these hold:

1. **Floor.** Its edge against passive is above zero, by the stage's primary test (see [statistics.md](statistics.md)), on the held-out populations, at random share 0 to 2%.
2. **Share.** Its mean edge is at least a set share of **E_inf**, the mean after-fee return of the population's best-informed agents in the same markets. The share starts at **one quarter**. Stage 2 measures E_inf and its spread, and the power calculation then sets the share. Once set before Stage 3, it is frozen.

It must also pass four conditions:

- rule P&L under its limit (section 1);
- no gain in K3;
- an edge that does not rest on random agents (section 5);
- from Stage 4 on, the exploiter test (section 7).

## 7. The exploiter test

From Stage 4:

1. A fresh PPO agent with the core design trains against the frozen candidate for a fixed budget: **25% of the env steps** the candidate trained for (provisional).
2. The candidate is then rescored with the exploiter in the population.
3. It must keep at least **70%** of its edge.

The exploiter that takes the most is kept: it joins the training pool (loop L1.3) and the next panel.

## 8. The sealed split

- **Storage.** The sealed population and the sealed market variants are stored in Stage 2, with their sha-256 digests recorded in the arms ledger.
- **Access.** They are opened once, in Stage 6, and only on the owner's typed OK. The access is logged through cda_rsi's sealed-split access log (read: cda_rsi `docs/seed_plan.md` and the PC runner).
- **Opening early** for any other purpose spends the sealed split. It is then replaced by a new sealed population trained on fresh seeds, before Stage 6 can run.

## 9. The panel refresh (loop J.1)

**Trigger: the panel has saturated.** On the last three candidates scored, either of these holds:

- the panel's ranking disagrees with the anchor's: Kendall's tau below 0.5 against their K1 and K2 ranking (provisional);
- every candidate beats every panel population by more than the bar.

**The new panel** is drawn from:

- newer snapshots;
- the strongest exploiters;
- a freshly trained validation population.

**Adoption.** The new panel is adopted only if three things hold:

1. Its ranking of the stored candidates agrees with the anchor's ranking more closely than the old panel's does.
2. A person has reviewed it, under cda_rsi's re-freeze rule (read, cda_rsi CLAUDE.md).
3. It is recorded in the ledger as a new panel version. Later replications use that version's alpha.

The anchor is never part of a refresh.
