# The core loops

Stage 0 specification, written 2026-12-18. Every loop of the core has the same six parts:

- what it changes;
- how it proposes a change;
- what it measures;
- its keep rule;
- how often it runs;
- when it may act.

They are fixed here before any code. A loop that is not listed here is not part of the core. It can enter only as an L3 research candidate ([research.md](research.md), decision 24).

Marks: (read), (inferred), (provisional) as in [judge.md](judge.md).

## L0.1 PPO update

- **Changes:** the shared policy and value weights of every learning seat.
- **Settings:** gym-CDA's current PPO defaults in `config/train_config.json`, unchanged, read through `config_loader` (repository rule 1). The only exception is the action and observation of this market.
- **Network:**
  - one shared MLP over a normalized window of book, tape, own position and time to end, with each seat's settings concatenated to its input;
  - categorical heads, a few bins for the target and each quote offset;
  - a per-seat value head.
- **Acts:** every gradient step, always.

## L1.1 Curriculum (a fixed schedule)

Three phases, written in advance. The schedule moves to the next phase when the **learning target** holds on three consecutive evaluations:

- the trade floor holds;
- need-driven agents complete at least 90% of their targets.

| Phase | Signals | Fees |
| --- | --- | --- |
| a | Strong: half the seats get a high-quality signal | None |
| b | The real mix of signal qualities | Half the retail schedule |
| c | The real mix | Retail ([judge.md](judge.md) section 2) |

Stage 2's pass is judged only in phase c. The schedule claims no edge, so it may run from the first market that passes its checks (decision 14).

## L1.2 Snapshot pool

- **Snapshots:** every 20 iterations, a frozen copy of the shared policy joins the pool. The pool holds at most 20 snapshots; the oldest leaves first (provisional).
- **Sampling:**
  - each episode, every seat independently plays its current policy, with probability one half, or a snapshot drawn uniformly from the pool;
  - at least two seats per market are always current, so the market keeps learning.
- **Acts:** once the first snapshot exists.

## L1.3 Exploiter

- **Training:** once per phase from Stage 4, a fresh PPO agent with the core design trains against the frozen candidate. Its budget is 25% of the candidate's env steps ([judge.md](judge.md) section 7).
- **What happens to the exploiters:**
  - the exploiter that takes the most joins the pool and the next panel;
  - the others are discarded.

## L2.0 Trying a candidate

One candidate at a time, from L3 research or from existing code, tried as a counted arm:

1. **Before it runs.** Its pass test is written, and its ledger entry is opened with the diagnosed failure and the question it answers.
2. **The run.** It trains on the training populations, is chosen on the validation populations, and is scored once on the held-out populations ([judge.md](judge.md) section 4).
3. **Keep or drop.** It is kept only if it beats the core by the pre-registered margin. The margin is the larger of these two:
   - the stage's bar;
   - two standard deviations of the core's own seed spread.

   Once kept, it is part of the core for later stages.

## L2.1 Gate search

Run once, only when the candidate fails the gate and Probe 3 points to learning settings. Four variants are tried, each changing one setting from the core:

| Variant | Change |
| --- | --- |
| G1 | Discount closer to 1, so the horizon covers the episode |
| G2 | Train batch doubled |
| G3 | Learning rate divided by 3 |
| G4 | Entropy coefficient tripled |

The first variant to pass the refined gate is kept. The whole search is **one** ledger entry, whatever the outcome.

## L2.2 Population-based tuning of PPO's settings

- **Population:** 4 lineages (provisional; the GPU memory measured in Stage 1a may allow 8). Each lineage is a full learning population with its own PPO settings.
- **Every 10 iterations:**
  - each lineage is scored on the **validation** populations only;
  - an e-value is computed against the current best ([statistics.md](statistics.md) section 4);
  - where the e-value crosses the bar, the worst quarter copies the best quarter's weights and multiplies the learning rate, entropy coefficient and clip by 0.8 or 1.25, at random.
- **Settings searched:** PPO's settings only. Network and algorithm stay the core's.
- **Counting:** the whole run is one ledger entry. Only its final pick is scored on the held-out populations.
- **Acts:** once the refined gate has passed.

## J.1 Panel refresh

Specified in [judge.md](judge.md) section 9.

## L3.R Research and design by hand

The process is in [research.md](research.md). It runs only for a failure the probes have diagnosed that the core's own fixes did not solve. It runs with the owner's approval, and its code is written by Claude Code or Codex, as the owner chooses (P16). The automated L3.1 loop stays locked (P10).

## Budgets and approvals

| Stage | L3 candidates at most | Other counted searches |
| --- | --- | --- |
| 2 | 2 | none |
| 3 | 3 (one may be L2.1) | L2.1 once |
| 4 | 3 | none |
| 5 | 1 research question for a new outer loop | L2.2 |

- **One go per stage.** The owner's typed go for a stage covers the loops and the pre-registered candidates of that stage (decision 18).
- **What comes back to the owner first:**
  - a candidate outside the pre-registered set;
  - a used-up budget;
  - any L3 research question.
- **PC runs** start only on the typed go, and resume on their own after an interruption (P12).
