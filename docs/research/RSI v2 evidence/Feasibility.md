# Can both sides afford to trade?

20 December 2026 · Exploratory diagnostics for the [v2 design](../archive/superseded-plans/Self-play%20RSI%20v2%20design.md) and [build plan](../archive/superseded-plans/Self-play%20RSI%20v2%20build%20plan.md). No optimizer updates, new training seeds, holdout access or revised historical scores.

**Verdict.** H has profitable selective opportunities for an uninformed seat. The tested ways to supply enough liquidity consistently failed to make both the supplier and its customers better off under H's full objective. A stable voluntary market is still unproven. The evidence supports testing the market contract before launching another learner.

## Matched experiment

I loaded every saved A and B exit from H (seeds 0–7, including B stalls), every H retail exit (1, 2, 3, 5, 7) and G's only retail checkpoint (1). Each checkpoint faced the same 64 original evaluation keys for each intervention, with greedy actions and random orders disabled. The other seats reacted to the changed book with frozen weights. There were 126 batches of 64 episodes, or 8,064 episode replays of 512 steps. The two bounded cases were follow-ups after inspecting the first 114 batches. Repeated scenarios and seats are dependent. The five H survivors and single G survivor cannot establish a population effect.

For each group, average seats within seed then give seeds equal weight. Rate is the average of seed medians across 64 markets. Financial units below are ticks of total wealth per seat per episode. Net P&L marks closing inventory at the simulator's hidden value with fees already deducted. It assumes no closing spread. Utility is the undiscounted sum of rewards divided by 0.001. It includes inventory costs and deadline losses. PPO uses γ = 0.99, so these welfare comparisons cannot reconstruct its action preferences.

For a target Q and deadline D, abstaining from flat costs (risk × Q² × D + 0.05 × |Q|) / 0.001 ticks. Example with Q = 20, D = 320 and risk = 0.00001 gives 2,280 ticks. After D the reference jumps to flat. Holding 20 lots for the following 192 steps costs another 768 ticks if left unchanged. For a seat without a target the idle result is zero. Target benefit below is utility minus that seat's exact flat alternative. A separate run silenced every target and reproduced the idle calculation within 0.02 ticks. Its effect on other traders is a market intervention.

## What changed across H exits?

| Exit | Seeds | Completion | Exact at deadline | Fills per seat per 50 | Target benefit | Small corrections as share of market lots | First eligible seat's utility change with market orders off |
|---|---:|---:|---:|---:|---:|---:|---:|
| A | 8 | 86.0% | 82.5% | 7.726 | +777 | 56.8% | +1,772 |
| B | 8 | 69.9% | 64.0% | 0.423 | −299 | 39.1% | +182 |
| C | 5 | 58.0% | 51.2% | 0.194 | −272 | 28.2% | +88 |

The target group beat abstention on every A seed and lost to it on every B and C seed on average. These are different checkpoints, signal mixes, fees and selected survivors. This table cannot isolate a fee effect. A and B scores here are random-off exit replays, separate from the curriculum evaluations.

A five-lot fill can leave a seat between the ten-lot choices. We inspected inventory **at submission**, including earlier fills in that step. H retail seats were off grid on 12.0% of turns. They made 6.58 nonzero off-grid requests of at most five lots per episode, of which 12.5% got any fill. Their share of filled market lots was material. We cannot infer which corrections were unwanted. Suppressing just these requests for everyone reduced fees per seat from 170 to 160, changed completion from 58.0% to 57.6% and reduced exact matches from 51.2% to 42.0%. Disabling every market request left 0.6% completion. Crossing limit orders remained possible. **Allow an explicit zero request and retain precise corrections.**

## Which supplier can cover its costs?

Select the first seat by index with neither signal nor target, before any trades. This gives 249 of 320 H retail markets. Its 943 target-bearing counterpart seats are the exposed group. The interventions apply for the entire episode. All other markets retain the baseline. The script uses public reference prices. The researcher selects eligibility using traits. No policy sees another seat's traits.

| First seat intervention | Passive lots | Taken lots | Net P&L | Utility | Mean absolute inventory | Exposed completion | Exposed target benefit |
|---|---:|---:|---:|---:|---:|---:|---:|
| Learned H | 7.3 | 4.3 | +137 | +52 | 1.28 | 57.6% | −276 |
| Abstain | 0 | 0 | 0 | 0 | 0 | 58.8% | −260 |
| Learned quotes, suppress market requests | 7.6 | 0 | +268 | +141 | 1.96 | 57.2% | −276 |
| Quote ±5, suppress market requests | 402.1 | 0.02 | −3,233 | −6,879 | 18.28 | 98.1% | +30 |
| Quote ±16, suppress market requests | 238.6 | 0 | +718 | −1,608 | 12.71 | 99.9% | −482 |
| Quote ±16, keep learned market requests | 354.9 | 184.7 | −4,025 | −5,837 | 10.20 | 99.5% | −391 |
| Quote ±16, suppress market requests, stay within ±5 lots | 87.7 | 0 | −210 | −265 | 2.05 | 75.3% | −519 |

**Selective quotes.** Suppression improved the first eligible seat's mean utility on all 21 H exits. In C the improvement ranged from +16 to +152 across seeds. Only 42.4% of these seats earned strictly positive P&L, with a mean of within-seed medians of +7.3. Market-wide completion was 57.6% and activity 0.197. This intervention scarcely increased supply. A replay that removes all taking cannot tell us which individual actions to keep.

**Continuous wide quotes.** Across all 320 markets, including 71 without an eligible supplier, completion reached 89.5%, activity 0.685 and fees 489 per seat. The supplier's passive capture relative to the submission reference after maker fees averaged +2,909. Its five-step markout averaged +618 per episode and its closing P&L +718. These measure the same trades at different marks and cannot be added. Mean absolute final inventory was 20.36 lots. The 2,326-tick inventory charge erased the financial gain in utility. Keeping the aggressive action produced +4,380 in net passive capture and −4,322 on aggressive trades at reference, followed by substantial marking losses. These interventions change subsequent states and fills, so the difference in P&L cannot be attributed entirely to fees. Restricting inventory changed the selection of fills. Five-step net markout per passive lot fell from +2.59 to −2.41 and P&L was negative in all five seeds.

**Competition.** Restrict both arms to the 148 identical markets with two eligible seats. Quoting ±16 alone earned the first supplier +619 net and −1,517 utility. Adding an identical second supplier reduced the first to +142 net and −1,218 utility on 120 passive lots versus 215. The second earned +70 net and −1,275 utility. Each had positive mean P&L on three of five seeds and positive mean utility on zero. With the five-lot bound the two earned −278 and −250 net. This tests one competing rule against frozen opponents. No equilibrium claim follows.

**Who pays?** At baseline H target seats lost 656 net on average, while seats without targets earned 309. All eight seats together lost the fee bill. Silencing target holders reduced passive volume from 14.44 to 0.16 lots per seat and non-target P&L to −3.59. High-signal seats without a target fell from +494 to +3.15. This subgroup differs from all high-signal seats in the legacy judge. More activity can deepen harm to the very participants generating the opportunity. Even the +30 target benefit at ±5 was positive on only two seeds.

**G sensitivity.** G seed 1 reached 72.33% completion. The first eligible wide supplier in 50 markets earned +10,631 net and +5,641 utility, while exposed target benefit fell from +517 to −6,397. Limiting inventory to five gave +421 net and +301 utility, with target benefit +136 and exposed completion 80.6%. A second bounded supplier took exposed benefit to −851. The favorable single-supplier result deserves a reproducibility test. One seed cannot settle it.

## A static check on the proposed contract

Consider an intermediary buying one lot at 984 and selling one at 1,016, with common value 1,000 throughout. At 40/80 basis points, the maker keeps 24 ticks across both fills. The buyer pays 24.128 above value including fees and the seller gives up 23.872. Combined financial P&L is −24. If each customer values execution at 24, the buyer would decline. At 32 both gain utility, respectively 7.872 and 8.128. Joint surplus is 40. A delayed second fill, adverse price move, inventory charge or unmatched order can consume this surplus.

[The computed frontier](../../../runs/archive/research/RSI%20v2%20evidence/frontier.csv) tests ±5 and ±16 with private benefits 0, 12, 24, 32 and 48. For ±16 and 32, the 320 H draws contain 32,180 requested lots and 9,180 opposing pairs within markets. Immediate balanced intermediation could serve 18,360 lots, **57.1% by volume** (52.8–60.2% across seeds). This assumes perfect pairing, no timing friction and a flat intermediary after each pair. It is neither the legacy per-seat completion statistic nor a ceiling with risk-bearing inventories, staggered deadlines or direct trades. The numerical resemblance to 57.96% does not identify its cause. The point is to measure residual demand explicitly before imposing a universal completion goal. These benefit levels are sensitivity inputs, with no empirical calibration.

## Audit and reproduction

[Seed rows](../../../runs/archive/research/RSI%20v2%20evidence/seeds.csv) and [equal-seed summaries](../../../runs/archive/research/RSI%20v2%20evidence/means.csv) include every intervention. Group all includes all eight seats, first selects one eligible seat, pair selects that same first seat when two exist, second selects the next, exposed selects targets with a supplier candidate, free means no target, high means high signal without target, none means no signal without target, other excludes the first in eligible markets. Rate and floor count always cover the full batch. Undefined ratios are NaN. Benefit fractions use a 0.02-tick numerical tolerance. Mark5 includes the fill step and four further steps capped at episode end. Exact and gap use deadline inventory. Legacy completion clips signed progress to [0,1]. Group sizes count seat episodes within each case.

Use the original self-play checkout at commit 73f7cfeb2f067088ddbcea0656f3a860ddcc414f, its WSL JAX environment and archived G/H run folders. Run from .worktree/wt-option-b/packages/cda_selfplay in Bash. Use an empty destination for a fresh replay. The replay skips existing arrays to resume. The two analysis scripts also work directly on the supplied arrays with NumPy and the original H execution CSV in docs.

The local research root is the primary `gym-continuousDoubleAuction` checkout. The registered sources and result tables are in `runs/archive/research`, raw batches in `runs`, and the pinned worktree in `.worktree/wt-option-b`. See the [workspace and verification guide](../Research%20workspace.md). In WSL the package working directory is prepared by:

```bash
REPO="/mnt/c/Users/User/Documents/Code/GitHub/gym_CDA/gym-continuousDoubleAuction"
cd "$REPO/.worktree/wt-option-b/packages/cda_selfplay"
source ~/venvs/jaxbench/bin/activate
```

The relative paths in the original commands resolve from that working directory. The read-only verifier is `python "$REPO/runs/research/verify_reproduction.py"`; add `--tests` for saved-evidence regression checks. Training remains paused.

```bash
D="../../../runs/research/RSI v2 evidence"
OUT="../../../runs/v2-feasibility"
python "$D/replay.py" --runs ../../../runs --out "$OUT"
python "$D/analyse.py" "$OUT"
python "$D/frontier.py" "$OUT"
```

[Replay](../../../runs/archive/research/RSI%20v2%20evidence/replay.py) wraps order submission in memory and calls the original engine. G receives the extra price only for scripted quotes. [Analysis](../../../runs/archive/research/RSI%20v2%20evidence/analyse.py) checks all 21 H baseline completion and rate values against the archived CSV. All six G/H retail completions matched the original summaries. The replay checks caps, accounting, equal maker and taker lots, identical value paths, true abstention and reference transfers. Analysis checks identical initial traits and reconciliation of closing wealth plus fees within 0.5 ticks per market. [Frontier calculation](../../../runs/archive/research/RSI%20v2%20evidence/frontier.py) checks the two-fill identity. [Array hashes](../../../runs/archive/research/RSI%20v2%20evidence/arrays.sha256) identify this output set. Recomputing on different hardware may change numerical ties. These evaluations reuse development data. No formal significance or independent replication is claimed.
