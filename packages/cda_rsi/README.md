# cda_rsi

Research on recursive self-improvement (RSI) for order-book trading agents, built on
[gym-continuousDoubleAuction](https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction) and
its extensions ([cda_jepa](https://github.com/ChuaCheowHuan/cda_jepa),
[cda_disco_rl](https://github.com/ChuaCheowHuan/cda_disco_rl),
[cda_cbp](https://github.com/ChuaCheowHuan/cda_cbp)).

Start with the plan: [docs/RSI_RESEARCH_PLAN.md](docs/RSI_RESEARCH_PLAN.md). Where the work
stands, in more detail: [plan §7.3](docs/RSI_RESEARCH_PLAN.md).

## Where it stands (2026-12-13)

- **One candidate has passed a sealed test.** The 2026-12-07 hand gate (a ridge predictor of the
  next move behind a public sit-out gate, `gated_predictor`) passed panel version 5's sealed test
  on 2026-12-11: edge +0.097% against passive (p 0.017), no-harm -0.002%
  ([gate_search.md](docs/gate_search.md)). Version 5's test split is now spent. A stress test then
  showed that its edge rests on a simulator size tell (informed orders larger than noise), so it
  is not a candidate for real books.
- **Panel version 6** (evaluator `57a4355c`, now `a3113ee5`) removes that shortcut: every dial
  market also runs with equal-size informed orders, and the predictor reads size-free flow
  (`count_k`, `flow_norm_k`). Its sealed test has not been opened. On version 6, G2 (a CMA-ES-tuned
  gate for the size-free model C1) passed validation and replicated 5 of 5, but a stress test put
  its no-harm cost right on the margin; G3 (aimed inside the margin) replicated 1 of 5; U1 (G2 plus
  a signal-aware end-of-episode unwind) fixed no-harm but replicated 4 of 5, its fresh-seed edge
  about +0.03 to +0.035%. A refitted, stronger predictor did not add edge, so U2 was not
  registered. `ledger ready gate_g2` still holds.
- **Reinforcement learning has not found an edge on its own.** Every L0 arm (A1 to A5, D0 to D10,
  [l0.md](docs/l0.md)) and every L2 population search (S1 to S4c, [l2_search.md](docs/l2_search.md))
  failed the gate. PPO either stops trading or leans one way; a read-only look at the networks
  (2026-12-13) found healthy weights, part of the signal learned (D9), and setup problems:
  inventory nearly invisible in the observation, a buy bias, entropy summed over heads hiding
  collapse.
- **What ran of the phases:** Phase 0 and 1 gates passed; Phase 2's comparison (no arm beats the
  fixed league), Phase 3b's search (the MLP stays), Phase 5b's first round (6 gap findings) and
  Phase 5c's first tuning (+0.04% on validation, gate not run) ran on 2026-12-02. Phase 1b, 3,
  4, 6, 6b and 7 are built and tested on fakes only.
- **On hold by Huan's choice:** live runs (shadow, paper, recorder runs on real feeds) and the L3 /
  Phase 4 LLM level, which stays locked until L0 to L2 are done and Huan approves it. Long runs go
  on Huan's PC and must resume by themselves after any interruption ([runner.md](docs/runner.md)).

## Phase 0 (foundations)

- **Frozen evaluator** ([docs/evaluator.md](docs/evaluator.md)): scores a checkpoint against a
  panel of scripted opponents and held-out market regimes, checks the ledger on every step, and
  refuses to run if its own files changed.
- **Seed noise floor** ([docs/phase0.md](docs/phase0.md)): how far apart PPO runs land when only
  the seed differs, and how many seeds it takes to tell two arms apart.
- **Live recorder** ([docs/recorder.md](docs/recorder.md)): records free public crypto
  order-book feeds for later replay and shadow tests. No orders, no API keys.

```bash
python -m cda_rsi.evaluator score --checkpoint RUN/chkpt/iter_00030 --module policy_0 --workers 4
python -m cda_rsi.noise_floor train --seeds 0 1 2 3 4 5 6 7 --out runs/noise --parallel 3
python -m cda_rsi.noise_floor score --out runs/noise --workers 4
python -m cda_rsi.live.recorder --out data/raw
```

**The sanity gate** ([docs/sanity_gate.md](docs/sanity_gate.md)): no loop above L0 (Phase 2, 3,
3b, 4, 5c and 6b's `build`) runs until an L0 agent beats both the passive and the random seat under
the frozen evaluator: `python -m cda_rsi.sanity_gate check --checkpoint CK --module policy_0`.
`sanity_gate curve` scores a long L0 run's checkpoints against the same two baselines.

**The order of work since 2026-12-04** ([plan §7.2](docs/RSI_RESEARCH_PLAN.md)), all built and
run: non-RL baselines that ask whether a public edge exists ([docs/baseline.md](docs/baseline.md)),
L0 training arms ([docs/l0.md](docs/l0.md)), a stopping rule for seed counts and an arms ledger
with fresh-seed replication ([docs/seed_plan.md](docs/seed_plan.md)), the L2 search
([docs/l2_search.md](docs/l2_search.md)) and the gated predictor's search
([docs/gate_search.md](docs/gate_search.md)).

## Phase 1 (an order book with something to say)

[docs/phase1.md](docs/phase1.md). gym-CDA's `exogenous` key adds a hidden fundamental, settlement
at it, and background traders that do not learn (noise, informed, market makers), plus replay of
a recorded book. Here: converters into the replay format (a free Hyperliquid BTC sample is
bundled; Binance recordings from the recorder) and the gate: the book predicts the fundamental
(R² 0.85, control −0.27), a scripted informed seat profits, NAV conservation holds.

```bash
python -m cda_rsi.phase1 --seeds 16 --steps 512 --out docs/results/phase1
python -m cda_rsi.market.convert imbalance BTC_sample_7d.csv btc_replay.csv --tick 1
```

## Phase 1b (simulator calibration)

[docs/phase1b.md](docs/phase1b.md). Fits the exogenous market's background traders to recorded
books: 29 statistics of each recorded day (spread, depth, order adds and cancels, trades, returns,
volatility clustering, order-flow imbalance), a CMA-ES search over the regime keys with
background traders only, a held-out-day check against gym-CDA's defaults (gate a), and the
comparison of agents trained in each market on replayed books (gate b). The calibrated market
can root Phase 2's generator (`--set centre=fit.json`). Built and smoke-tested; no real fit yet.

```bash
python -m cda_rsi.calibrate stats --recording data/raw --feed binance.BTCUSDT \
    --real-tick 0.01 --size-per-contract 0.001 --out runs/cal/stats.json
python -m cda_rsi.calibrate fit --stats runs/cal/stats.json --holdout-last 2 --workers 4 --out runs/cal
```

## Phase 2 (the L1 curriculum)

[docs/phase2.md](docs/phase2.md). A PSRO-style opponent population (Nash mixture over past
generations) and a market-regime generator (keeps exogenous markets that are neither solved nor
impossible, by regret against an informed oracle), applied to gym-CDA's trainer by an env-wrapper
extension, `rsi_curriculum`. Three arms (fixed league, PSRO, PSRO plus regimes) at equal env
steps, scored by the frozen evaluator. The comparison ran on 2026-12-02 (48 runs): neither PSRO nor
the curriculum beats the fixed league (p 0.41 and 0.61).

```bash
python -m cda_rsi.phase2 run --arms fixed psro curriculum --seeds 0 1 2 3 --out runs/p2 --parallel 4
python -m cda_rsi.phase2 score --out runs/p2 --workers 4
python -m cda_rsi.phase2 report --out runs/p2
```

## Phase 3 (the L2 learner)

[docs/phase3.md](docs/phase3.md). The learning method becomes a choice: a menu of PPO, APPO,
APPO with more replay, IMPALA, hybrid-action SAC (gym-CDA 2.5), cda_disco_rl and cda_cbp
variants, and a PPO objective meta-trained here with evolution strategies (gym-CDA 2.4's
`algorithm` key). Arms are compared
at equal env steps and equal wall-clock after the same tuning budget; PBT searches the menu, and
a mixed-method league plays every method's agents against each other. A run that trained on
nothing (APPO's learner lags its sampler on short budgets) is never picked by tuning or PBT and
is flagged in the report. Built and smoke-tested; the comparison itself has not run, and the
L2 search ([docs/l2_search.md](docs/l2_search.md)) took its place once L0 could not pass the gate.

```bash
python -m cda_rsi.phase3 tune --arms ppo appo appo_replay impala --trials 8 --out runs/p3
python -m cda_rsi.phase3 run --arms ppo appo appo_replay impala --seeds 0 1 2 3 --out runs/p3
python -m cda_rsi.phase3 score --out runs/p3 --workers 4
python -m cda_rsi.phase3 report --out runs/p3
```

## Phase 3b (architecture search)

[docs/phase3b.md](docs/phase3b.md). ASHA and then regularised evolution over (method, encoder)
pairs: gym-CDA's MLP, transformer, LSTM and MoE transformer, cda_jepa's JEPA, and a DeepLOB-style
convolutional encoder this package adds (`lob_cnn`). The best pairs seed Phase 3's PBT, and both
stages spend PBT's budget. The gate tests the best architecture against the MLP at equal env steps
and wall-clock. Ran at size without LSTM on 2026-12-02: no architecture beats the MLP.

```bash
python -m cda_rsi.phase3b search --arms ppo appo --out runs/p3b --workers 4
python -m cda_rsi.phase3b pbt --out runs/p3b --workers 4
```

## Phase 4 (L3 code evolution)

[docs/phase4.md](docs/phase4.md). An LLM edits the training code (reward shaping, observation
transforms, loss mixins, settings) as one candidate file loaded by the `rsi_evolved` gym-CDA
extension; islands, an archive of every attempt, a guard and a sandbox around each run; DeepSeek
as the mutator, Claude Code on the Pro plan as the architect (it pauses at the limit, never
falls back to the paid API). The `self_edit` arm lets the architect rewrite the proposer's own
prompts, operators and selection, chosen by clade metaproductivity (HGM). Built and unit-tested;
not run. Real LLM runs are locked (`phase4` refuses them) until L0 to L2 are done and Huan approves
L3; when he does, they run through Claude Code threads, not API calls.

```bash
python -m cda_rsi.phase4 init --out runs/p4/self_edit --arm self_edit
python -m cda_rsi.phase4 run --out runs/p4/self_edit --generations 10
python -m cda_rsi.phase4 report --runs runs/p4/fixed runs/p4/self_edit --out runs/p4
```

## Phase 5 (stress and transfer)

[docs/phase5.md](docs/phase5.md). A red-team catalogue of 60 attacks on the loop (guard, paths,
self-edits, sandbox, scoring, evaluator, conduct), run against the real defences; its first run
found native-code and network escapes through allowed libraries and closed them; a 2026-12-01
review found more guard bypasses the catalogue lacks (issue #23). Conduct checks
(order-to-trade, cancels, fleeting orders, spoof patterns), adversarial opponents, transfer to
unseen regimes and replayed real books, and an exploitability proxy. Built; only the red team
has run.

```bash
python -m cda_rsi.phase5 redteam --out runs/p5
python -m cda_rsi.phase5 transfer --checkpoint CK --module policy_0 --out runs/p5 --replay data/btc_replay.csv
```

## Phase 5b (evaluator hardening)

[docs/phase5b.md](docs/phase5b.md). Searches for candidates whose validation score runs ahead of
checks the loop never sees (a rotated panel, unseen markets), turns those and Phase 5's findings
into replayable cases, drafts evaluator patches (a hard market or opponent, a frozen exploiter,
or an architect prompt for code), stages and checks each in a separate process against the
scripted baselines, and hands a person a diff to approve and re-freeze. Rescores the Phase 4
archive after a re-freeze. One scripted round ran on 2026-12-02: 6 open gap findings, no patch
drafted.

```bash
python -m cda_rsi.phase5b search --out runs/p5b --budget 24 --workers 4
python -m cda_rsi.phase5b draft --out runs/p5b --id F... && python -m cda_rsi.phase5b check --out runs/p5b --patch P...
```

## Phase 5c (risk and execution)

[docs/phase5c.md](docs/phase5c.md). A parametric overlay between the alpha's action and the
order (sizing, inventory control, placement, limits), one φ shared by the evaluator seat, the
shadow runner and the Phase 7 service, searched by CMA-ES with the alpha frozen against the
evaluator's score less CVaR and drawdown penalties, checked on V0 replay, and gated (RQ12)
against Phase 6's hand-set limits. The evaluator seats the overlay (applied and re-frozen
2026-12-01, the overlay file pinned by its hash). First tuning on 2026-12-02: the best φ lifts a
Phase 2 alpha from -1.15% to +0.04% on validation, mostly by trading less; its gate has not run.

```bash
python -m cda_rsi.phase5c tune --checkpoint CK --module policy_0 --out runs/p5c/sim --workers 8
```

## Phase 6 (shadow trading and the paper account)

[docs/phase6.md](docs/phase6.md). Real books into gym-CDA's observation through a mirror env, a
shadow broker with conservative and optimistic fill models, the four baselines, a risk manager
with a kill switch, live metrics with the deflated Sharpe, write-once pre-registration, the
V0/V1 shadow runner, and the IBKR paper connector with its V2 check. Built and tested on fakes;
nothing has run live.

```bash
python -m cda_rsi.live.shadow_run run --window v0-btc-1 --replay data/recordings --out runs/p6
python -m cda_rsi.live.paper_check --contract '{"secType":"FUT","symbol":"MES"}' --price 5000
```

## Phase 6b (live feedback)

[docs/phase6b.md](docs/phase6b.md). After a V1 shadow window is scored, the market states where
candidates' live results fall short of their simulated scores are fitted (Phase 1b's CMA-ES on the
recording cut to those states) into regimes that Phase 2's `feedback` arm trains in, capped at 25%
of episodes and kept only while learnable, against the `curriculum` arm as control. Candidates
trained this way can only be registered in fresh windows. Built and tested on synthetic shadow
data; no live window has run.

```bash
python -m cda_rsi.phase6b build --window w03 --reports runs/shadow --recording data/raw --feedback runs/p2/feedback.json
python -m cda_rsi.phase2 run --arms curriculum feedback --seeds 0 1 2 3 --out runs/p2 --set feedback=runs/p2/feedback.json
```

## Phase 7 (the trading system)

[docs/phase7.md](docs/phase7.md) and the [runbook](docs/runbook.md). A strategy service on
the IBKR paper account (risk limits enforced, kill switch, reconnects with reconciliation,
conduct checks), monitoring with alerts and feature drift against the training distribution,
a promotion gate that swaps the agent only on fresh V0 and V1 passes with a person's approval,
and a go/no-go write-up filled from the logs. Built and tested on fakes and dry runs; it refuses
any account that is not paper.

```bash
python -m cda_rsi.phase7 run --config runs/p7/system.json --replay data/recordings   # dry run
python -m cda_rsi.phase7 status --state-dir runs/p7
```

## Five more loops

[Plan §7.1](docs/RSI_RESEARCH_PLAN.md) adds loops beside the phases: architecture search over
encoder type and size inside Phase 3's budget (P3b), calibrating the simulator to recorded books
(P1b), hardening the evaluator from the loop's own exploits with a person approving each patch
(P5b), a risk and execution overlay tuned apart from the alpha (P5c), and feeding live shortfalls
back into the curriculum (P6b). All five are built; P3b, P5b and P5c ran once (2026-12-02), P1b
needs real recordings and P6b waits for V1 windows.

## LLM agents in the market

[docs/llm_agents.md](docs/llm_agents.md). One external seat (a child process spoken to by JSON
lines, seeing only its own public view) serves three modes: a local LLM deciding every step, a
local LLM setting a market maker's stance every 64 steps, and Python bots written by Claude Code
threads, checked by a tight guard and run sandboxed. Transcripts make LLM scores reproducible.
21 bots are vetted as training opponents (`--add llm_bots`); scores of LLM candidates are
unofficial until the evaluator learns the seat (a re-freeze Huan approves).

Isolation of LLM-written code (Phase 4 candidates, mode 3 bots), with bubblewrap on Linux and
bubblewrap in WSL2 or Docker on Windows: [docs/isolation.md](docs/isolation.md).
Long runs on one machine (queue, watchdog, restarts): [docs/runner.md](docs/runner.md).
The L2 search (population-based training from D9, 50-lot cap, gate-shaped fitness):
[docs/l2_search.md](docs/l2_search.md). The gated predictor's search (CMA-ES over a public
sit-out gate, judged once on held-out episodes): [docs/gate_search.md](docs/gate_search.md).
Install and tests: [docs/development.md](docs/development.md). What arrived when: [CHANGELOG.md](CHANGELOG.md).
