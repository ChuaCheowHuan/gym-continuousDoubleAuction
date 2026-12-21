# Stage 1c · Can voluntary trading pay for both sides?

20 December 2026 · **Both contracts failed. Keep training paused.** [Registration](Protocol.md) · [Settings](../../../runs/archive/research/Stage%201c/plan.json) · [Design](../archive/superseded-plans/Self-play%20RSI%20v2%20design.md) · [Build plan](../archive/superseded-plans/Self-play%20RSI%20v2%20build%20plan.md)

Neither tested contract supported all participants under the fixed trading rules at retail fees. A trader who treated a noisy observation as fair value traded frequently and paid heavily. Both suppliers benefited from that behavior. When that trader had no information and abstained, the suppliers lost on average after inventory risk. The most useful next experiment is to improve the script's price estimate before drawing a conclusion about the market itself.

## Registered decision

Two competing suppliers quoted ±16 ticks with exposure capped at ±20 lots. One dedicated signal seat could trade on its information. Five other seats independently drew customer needs with probability ½. The controls rotated these roles across indices. No random orders, PPO updates, optimizer steps or model selection. All 176 batches finished, covering 11,264 episodes and 5,767,168 market steps across both contracts. Regression fixtures are separate. The two primary comparisons used identical market draws within each split. Challenge keys were separate from development and from the project's sealed population.

A block passed only if **each** supplier earned positive net wealth and utility on average, mean customer surplus including abstainers was positive, median customer lots exceeded zero and average total participation surplus was positive. Seven of eight blocks had to pass in each split. Counts below are positive blocks out of eight.

| Split and contract | Supplier 1 net / utility | Supplier 2 net / utility | Customers | Volume | Total surplus | Joint |
|---|---:|---:|---:|---:|---:|---:|
| Development · legacy | 8 / 6 | 8 / 6 | 8 | 8 | 0 | **0** |
| Development · v2 | 8 / 8 | 8 / 8 | 0 | 8 | 0 | **0** |
| Challenge · legacy | 8 / 6 | 8 / 5 | 8 | 8 | 0 | **0** |
| Challenge · v2 | 8 / 8 | 8 / 8 | 0 | 8 | 0 | **0** |

## What each participant earned

Ticks per episode relative to doing nothing. Supplier means average the two suppliers. Customer means weight blocks equally. Market surplus sums all eight seats. Financial P&L is marked at common value with fees deducted. Utility also counts the private benefit or avoided legacy penalties and subtracts inventory costs. A legacy customer can have positive surplus while losing money because staying flat incurs penalties.

| Split and contract | Supplier net | Supplier utility | Customer surplus | Signal seat utility | Market surplus | Total fees |
|---|---:|---:|---:|---:|---:|---:|
| Development · legacy | +1,262 | +275 | +1,814 | −7,230 | −2,278 | 4,869 |
| Development · v2 | +1,403 | +692 | −573 | −8,147 | −8,142 | 5,369 |
| Challenge · legacy | +1,125 | +137 | +2,107 | −7,552 | −2,044 | 5,021 |
| Challenge · v2 | +1,274 | +508 | −489 | −8,255 | −8,452 | 5,451 |

The v2 minus legacy difference in market surplus was negative in all 16 paired blocks. Mean differences were −5,864 ticks in development and −6,408 in challenge, with descriptive standard errors of 134 and 224 across the eight paired blocks respectively. These are different preferences and outside options. The numerical difference is sensitive to the price assigned to private need. It does not establish which contract a real customer would prefer.

**Accounting explains the gap.** For legacy in development, 8,288 ticks of avoided idle penalties less deadline misses, 5,696 of inventory cost and 4,869 of fees give roughly −2,278 after rounding. V2 generated 1,380 ticks of terminal benefit against 4,152 of risk and 5,369 of fees. Trading gains transfer between seats and cancel. In pooled development customer episodes, legacy net wealth averaged −674 and v2 −402. Legacy customers gained utility because avoiding a miss was valuable. All four v2 benefit groups lost average utility, including −424 ticks at the largest 48-tick benefit. The two utility scales cannot be substituted for the financial edge judge.

**Exposure and service.** Mean block fractions of requested lots served were 79% and 70% for legacy and v2 in development, then 78% and 69% in challenge. These volume-weighted measures differ from the original Stage 2 seat completion gate. With only the available supplier and signal capacity the optimistic common-time imbalance bound averaged 3.12 unavoidable lots per development market and 3.69 on challenge. The estimate ignores willingness and price. Under the 32-tick residual liquidation stress, mean supplier utility fell to −252 and +203 in development and −384 and +20 on challenge. Each stress closes the focal seat alone against remaining depth. Stress is separate from the primary settlement.

## The strongest diagnostic

The dedicated signal seat received no, low or high quality information. The following are conditional development averages from the primary cases. Other seats kept their own signal draws. The same pattern appeared on the challenge keys.

| Dedicated seat quality | Markets | Legacy / v2 lots taken by that seat | Legacy / v2 utility of that seat | Legacy / v2 supplier utility |
|---|---:|---:|---:|---:|
| None | 213 | 0 / 0 | 0 / 0 | −536 / −447 |
| Low | 206 | 861 / 969 | −17,958 / −20,208 | +2,143 / +3,003 |
| High | 93 | 69 / 82 | −24 / −89 | −2,007 / −1,817 |

The low-quality seat paid 6,872 and 7,758 ticks in taker fees on average. Its net wealth was already negative before fees are counted back out (about −8,290 and −10,728 gross). A 40-tick noise standard deviation is large relative to the 16-tick quote distance. Reacting to every fresh estimate can produce repeated reversals. Volume and costs are measured. The precise reversal rate was not logged. The high-quality seat earned positive financial P&L but inventory risk consumed that gain. Conditional groups use different markets. A matched test varying only the dedicated seat is needed for attribution.

On challenge, supplier utility with no signal was −703 / −577, with low quality +1,992 / +2,722 and with high quality −1,943 / −1,839. Profits depended on the presence of a weak counterparty across both splits. The scripts do not establish what a trained policy would do.

## Controls

Development mean market surplus in ticks. All controls were diagnostic. Only the unchanged primary markets controlled advancement.

| Change | Legacy | V2 | Reading |
|---|---:|---:|---|
| One supplier | −1,404 | −6,752 | Removing competition did not restore joint surplus. |
| ±5 quotes | −3,498 | −9,987 | Narrow quotes reduced supplier net wealth below zero. |
| All signals off | +3,513 | −32 | Legacy suppliers lost 538 each after risk. V2 suppliers lost 8 each. |
| No demand | −6,950 | −6,950 | Both contracts produced identical aggregate results. The signal seat still traded. |
| Balanced pairs | −2,632 | −7,897 | Imbalance alone cannot account for the failures. This control changes customer counts too. |
| No fees | +2,530 | −3,016 | Legacy cleared the arithmetic screen in all eight blocks, while the signal seat still lost 5,931. |
| Half fees | −156 | −5,915 | Legacy cleared three blocks. V2 cleared none. |
| Lower benefits | −2,278 | −8,308 | Legacy duplicate reproduced exactly. |
| Constant common value | −1,801 | −7,298 | Noise and turnover remained costly even without fundamental moves. |

The no-fee legacy result exposes a limitation of the gate. Positive total welfare can conceal a consistently losing subgroup. Before a future run, add a separate comparison of the dedicated signal trader against abstention, stratified by signal quality. Keep the results above unchanged.

## Recommendation · Stage 1c follow-up only

1. **Fix the diagnostic first.** Retain the legacy contract as the reference, with the 0.05 deadline charge. Keep v2 as a paired comparator. Keep fees, competition, risk, customer rules and the existing activity checks fixed.
2. **Isolate the signal decision.** Replay the same public paths and customer traits with the dedicated seat silent, low quality and high quality. Compare the raw signal rule with one fixed causal estimate that combines past observations and known signal uncertainty. No future or hidden value inputs. Record side flips, inventory, quantity, markouts, fees, P&L and surplus by participant.
3. **Test a supplier response only if warranted.** If the signal rule stops overtrading and suppliers still lose, separately test inventory-sensitive quote skew or withdrawal. Avoid changing both rules in the same comparison. If those results still fail, review the economics of inventory transfer and settlement before another learning run.
4. **Require new approval and registration.** Use fresh challenge keys, require the original joint screen plus a safeguard against persistent signal-seat losses and report liquidation stress. No Stage 2a, independent network comparison, episode extension or league training is justified yet.

## Audit trail

[Block outcomes](../../../runs/archive/research/Stage%201c/blocks.csv) · [Summary](../../../runs/archive/research/Stage%201c/summary.csv) · [Participant groups](../../../runs/archive/research/Stage%201c/groups.csv) · [Array hashes](../../../runs/archive/research/Stage%201c/arrays.sha256) · [Adapter](../../../runs/archive/research/Stage%201c/stage1c.py) · [Analysis](../../../runs/archive/research/Stage%201c/report.py) · [Historical checks](../../../runs/archive/research/Stage%201c/check_reference.py)

The [contract tests](../../../runs/archive/research/Stage%201c/test_stage1c.py), [exchange and path tests](../../../runs/archive/research/Stage%201c/test_audit.py) and [saved-result tests](../../../runs/archive/research/Stage%201c/test_results.py) exercise payment, sign, exposure, reversal, delayed risk, settlement depth, caps, replay, private inputs, matched keys, masks and gate arithmetic. Every simulated step checked cash plus marked inventory against fees, position conservation, caps, maker/taker volume, book overflow, termination, reward arithmetic and finite wealth. Total private increments were reconciled at settlement. The report independently checked matching paths, traits, customer holdings, fee controls and legacy benefits. Two analysis checks were corrected before reporting, to mask noncustomers and match the proper block. Neither changed an order or outcome.

The adapter uses the original exchange and fee routines through a process-local turn hook. It leaves v1 source, optimizer state and checkpoints unchanged. The G/H action interface differs from the scripted contracts. Historical comparison is through the prior frozen replay, with 48 input hashes, 126 array hashes and 22 baseline reset batches rechecked. No G/H training or new evaluation against a learned v2 opponent took place.

Run from .worktree/wt-option-b/packages/cda_selfplay at the registered commit under WSL with the existing JAX 0.12.1 environment. The GPU run used the RTX 4060. The runner skips completed arrays by protocol and code digest. Use a fresh output root for an independent rerun. The tests include integration checks and expect the saved outputs.

The local research root is the primary `gym-continuousDoubleAuction` checkout. The registered sources and result tables are in `runs/archive/research`, raw batches in `runs`, and the pinned worktree in `.worktree/wt-option-b`. See the [workspace and verification guide](../Research%20workspace.md). In WSL the package working directory is prepared by:

```bash
REPO="/mnt/c/Users/User/Documents/Code/GitHub/gym_CDA/gym-continuousDoubleAuction"
cd "$REPO/.worktree/wt-option-b/packages/cda_selfplay"
source ~/venvs/jaxbench/bin/activate
```

The relative paths in the original commands resolve from that working directory. The read-only verifier is `python "$REPO/runs/research/verify_reproduction.py"`; add `--tests` for saved-evidence regression checks. Training remains paused.

```bash
export PYTHONPATH=. XLA_PYTHON_CLIENT_PREALLOCATE=false
D="../../../runs/research/Stage 1c"
python "$D/stage1c.py"
python "$D/report.py"
python -m pytest "$D"/test*.py -q
python "$D/check_reference.py"
```

The historical check additionally requires the original local G/H input files and earlier replay arrays. The Stage 1c evidence archive contains the scripted results and analysis files, with no credentials or policy weights.
