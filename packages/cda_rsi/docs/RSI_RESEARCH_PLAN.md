# Research plan: recursive self-improvement for order-book trading agents

Status: draft for review, 2026-11-30. Goal: a working (paper-traded) trading system and personal
research. Scope: training in simulation, validated on live market data in shadow and paper mode
(§11). Real-money trading is out of scope for now (§12).

## 1. In one paragraph

We build a loop that improves trading agents in
[gym-continuousDoubleAuction](https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction)
(gym-CDA), and then improves **the loop itself**. There are four nested levels: the agent learns
(PPO), the curriculum learns (which opponents and markets to train on), the learning algorithm
learns (update rule, optimiser, plasticity), and finally an improver rewrites the agents' code and
its own search procedure. Every level is scored by one **frozen evaluator** the loop cannot edit.
The central question is whether improvement *compounds*: does each generation of the improver make
the next one faster or better per unit of compute, and what breaks when it tries?

## 2. What "self-improvement" means here

A loop is *self-improving* when its output at generation `g` changes the process that produces
generation `g+1`. It is *recursive* when the thing being improved includes the improver.

| Level | What changes | Who changes it | Existing pieces | Literature |
|---|---|---|---|---|
| **L0 Policy** | network weights | the chosen RL algorithm (PPO to start), inside a league | gym-CDA `train`, league callback | PPO; AlphaStar league |
| **L1 Curriculum** | opponent pool, market regimes, information process | a population/curriculum manager | gym-CDA league, `market_variety` | PSRO, POET, PAIRED, MAESTRO |
| **L2 Learner** | **which algorithm L0 runs**, and its loss, update rule, optimiser, hyperparameters, plasticity | meta-learning / PBT | cda_disco_rl, cda_cbp | LPG, DiscoRL, OPEN, PBT, CBP |
| **L3 Code** | features, encoder, reward shaping, **new learning algorithms**, extensions, and the improver's own prompts and selection rules | an LLM-driven evolutionary coder | gym-CDA extension API, cda_jepa | AlphaEvolve, Darwin Gödel Machine, Huxley-Gödel Machine, ADAS, STOP |

L3 editing its own proposer is the recursive step. L0 to L2 are self-improvement in the weaker,
well-studied sense, and they are the baselines L3 must beat.

### 2.1 The L0 algorithm is a choice, not a constant

PPO is where L0 starts, because it is what gym-CDA trains with today. It is not fixed: choosing the
learning algorithm is one of the most direct ways the loop can improve itself, so L2 and L3 are
both allowed to change it.

- **L2 chooses from a menu.** The menu starts with PPO; APPO / IMPALA (asynchronous, so sampling
  on many CPU cores is not held up by the update); an off-policy method that reuses old data
  (for example discrete SAC or a DQN variant over the discrete heads); and learned update rules
  (Disco103, then rules meta-trained in this market). The choice is a categorical dimension of
  L2's search, beside the hyperparameters, so PBT or successive halving can switch a lineage to
  another algorithm when it does better.
- **L3 can invent one.** A new algorithm is written as an extension (a Learner mixin that
  replaces the loss, plus module heads if it needs them) and enters the L2 menu only after it
  beats the best existing entry under the frozen evaluator at the same compute.
- **Fair comparison.** Algorithms differ in sample use and speed, so each is compared at equal
  env steps *and* at equal wall-clock, and tuned with the same search budget. Otherwise the
  search picks whichever method was tuned most, not the best one.
- **Mixed leagues.** One RLlib run trains with one algorithm, but frozen snapshots from runs with
  other algorithms can join its opponent pool as inference-only modules. That puts agents
  trained by different methods in one market, and the cross-play matrix shows which method's
  agents hold up against the others.
- **What gym-CDA needs first.** `train/build.py` always builds a `PPOConfig` with gym-CDA's PPO
  Learner. An `algorithm` config key (default `ppo`, so nothing changes for existing runs), a
  Learner per algorithm with the same MoE and extension hooks, and a way to load another run's
  snapshot as a frozen opponent are a gym-CDA change, made in P3 with its own tests.

**Why order books.** A limit order book gives a dense, structured, adversarial signal (queue
position, depth, flow) where small edges compound, outcomes are measurable to the cent (gym-CDA
checks NAV conservation every episode), and opponents adapt. That makes it a good test of whether
improvement is real or only relative to a weak field.

## 3. Research questions

- **RQ1 Baseline dynamics.** Against a fixed held-out panel, does today's league improve
  monotonically, plateau or cycle? (Needed to know what "improvement" means before automating it.)
- **RQ2 Open-ended curriculum.** Does generating markets and opponents (L1) produce agents that
  do better on *held-out* regimes and on replayed real order-book data than a fixed league?
- **RQ3 Learned learners.** Which learning algorithm works best here, and can one chosen,
  tuned or meta-learned by the loop (L2) beat PPO plus the best cda_disco_rl components per unit
  of compute?
- **RQ4 Code self-modification.** Can an LLM code-evolution loop (L3) find feature, encoder and
  reward changes that beat L0 to L2, and does letting it edit its own search procedure raise the
  *rate* of improvement, not only the level?
- **RQ5 Failure modes.** Where does the loop cheat (evaluator hacking, passivity, exploiting a
  simulator bug, overfitting the panel), and which safeguards are necessary and sufficient?
- **RQ6 Representation and plasticity.** Do JEPA order-book representations and Continual Backprop
  keep a long-lived population learning across many generations?
- **RQ7 Sim-to-live.** Does a gain measured in simulation predict a gain on live order books? The
  test is the rank correlation between a candidate's simulated score and its live paper-trading
  score: if it is near zero, the loop is improving at the simulator, not at trading.

## 4. The prerequisite: give the order book something to say

gym-CDA is a closed zero-sum game: no fundamental value, no informed traders, no exogenous flow
(its own docs say so, [13 §1](https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction/blob/master/docs/13_perspective_financial_trader.md),
and it is an open item in
[15](https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction/blob/master/docs/15_findings_and_recommendations.md)).
In that market the only "information" in the book is other agents' behaviour, so an RSI loop can
only learn to exploit its own population. Before L1, add:

1. **A latent fundamental** (for example a jump-diffusion or mean-reverting process) that sets a
   terminal or periodic settlement value.
2. **Non-learning background traders**: noise traders (exogenous liquidity demand), informed
   traders who see the fundamental with a lag or noise (Kyle / Glosten-Milgrom style), and
   simple market makers. ABIDES uses the same mix.
3. **A replay mode** that drives the book from real message data (LOBSTER samples, or public
   crypto L2/L3 feeds) for out-of-sample checks.

This is the largest engineering item and changes the game, so it is a gym-CDA change behind a
config key, off by default, with its own tests and docs (gym-CDA rules 1, 4, 7). Where possible it
ships as an extension `env_wrapper` first.

## 5. Architecture of `cda_rsi`

```mermaid
flowchart TB
    subgraph LOOP["Improvement loop (editable by L3, except the evaluator)"]
        ARC["archive/<br/>every candidate: config, code diff,<br/>checkpoint, scores, parent"]
        PRO["proposers/<br/>L1 curriculum · L2 learner · L3 LLM coder"]
        SCH["scheduler/<br/>multi-fidelity: cheap screen,<br/>then full evaluation"]
    end
    subgraph SAND["Sandbox: one subprocess or container per candidate,<br/>no network, writes only its run dir"]
        RUN["gym-CDA training run<br/>+ candidate extension package"]
    end
    subgraph EVAL["Frozen evaluator (read-only to the loop, hashed)"]
        PAN["held-out opponent panel"]
        REG["held-out market regimes + replay data"]
        MET["metrics, ratings, statistics"]
    end
    ARC --> PRO --> SCH --> RUN --> MET
    PAN --> MET
    REG --> MET
    MET --> ARC
```

- **The unit of change is a gym-CDA extension package plus a train config.** gym-CDA's
  extension API (Learner mixin, module mixin, env wrapper, encoder) already isolates new code from
  the simulator, so a candidate cannot touch the matching engine, accounting or NAV audit.
- **The evaluator is outside the editable tree**, its files hashed and checked before each
  scoring, and it runs in its own process from a pinned gym-CDA commit.
- **The archive keeps everything**, including failures (DGM's finding: open-ended search needs
  stepping stones, not only the current best).

### 5.1 The LLMs behind L3

Two models, used for different jobs:

| Role | Model and access | Used for |
|---|---|---|
| **Architect** | Claude, through Claude Code on the Claude Pro subscription, run headless (`claude -p`) in the candidate's sandbox | Large or multi-file changes: a new encoder, a new learning algorithm, a new extension; edits to the improver's own proposer (the recursive step); reading failed runs and writing the next attempt |
| **Mutator** | DeepSeek, through [DeepSeek Harness](https://github.com/deepseek-ai/deepseek-harness) (`dsh`, DeepSeek's open-source, MIT-licensed agent harness), or the DeepSeek API directly with the same key | Many small, cheap mutations: feature tweaks, reward coefficients, hyperparameter rules, prompt variants. Most of the population's volume |

- **One interface.** `cda_rsi/proposers/llm.py` gives both the same inputs (parent code, scores,
  the archive summary) and expects the same output (a diff). Swapping or adding a model is a
  config change.
- **How `dsh` is driven.** `dsh` is in developer preview (its README warns of breaking changes),
  and the README documents only a local web UI (`npx @deepseek-ai/dsh web`), not a one-shot
  command-line mode. So the mutator backend has two drivers: `dsh` once a scriptable entry point is
  confirmed, and a plain DeepSeek API client as the default. Pin the `dsh` version that is used.
- **When Claude Pro hits its limit, runs pause.** There is no fallback to the paid Claude API.
  The scheduler stops dispatching architect jobs, finishes the candidates already running, saves
  the generation's state to the archive, and resumes when the quota resets. Mutator jobs on
  DeepSeek may continue during the pause, under their per-generation spend cap, or pause with it
  (a setting).
- **Both see the same guard rails** (§9): sandbox, no network for the candidate run, no write
  access to the evaluator.
- **Check, before P4:** that running Claude Code headless and unattended fits the Pro plan's
  terms. Because runs pause at the limit, the Pro quota sets P4's pace, not its cost.

## 6. How the other repos are used

| Repo | Role in this plan |
|---|---|
| **gym-CDA** | The market, league (L0), `market_variety` for regimes (L1), `train.compare` for seeded multi-run comparisons, `train.evaluate` for checkpoint play, `performance.py` desk metrics (Sharpe, Sortino, drawdown, turnover), the reward-free **probe harness** as a cheap fitness screen, and the extension API as the sandbox boundary |
| **cda_jepa** | Order-book representation: pretrained encoders as a starting point for L3 candidates; the probe score as an early, reward-free fitness signal; the action-conditioned world model as a route to planning-based agents later |
| **cda_disco_rl** | L2 search space: its five components are switches a proposer can flip; Disco103 is the reference for "a learned update rule", and meta-training a rule *in this domain* is RQ3's strongest arm. Its findings (no arm separated from PPO in 30 iterations) set the noise floor to beat |
| **cda_cbp** | Keeps a population that trains for many generations plastic (RQ6); its metrics (dormant units, effective rank) are health checks on long-lived lineages |

## 7. Phases and milestones

Each phase ends at a gate: a short written result and a go/no-go on the next phase.

| Phase | Work | Gate (deliverable) |
|---|---|---|
| **P0 Foundations** | `cda_rsi` package skeleton; frozen evaluator (panel of fixed opponents: random, scripted market maker, momentum, mean-reversion, plus frozen league snapshots); cross-play matrix and ratings; seed noise floor at the small config | The evaluator scores today's league; we know the seed spread and how many seeds separate two arms |
| **P1 Information process** | Fundamental, background traders and replay mode in gym-CDA (§4) | A probe shows the book now predicts the fundamental; a scripted informed trader profits; NAV conservation still holds |
| **P2 L1 curriculum** | PSRO-style league (best response to a meta-Nash mix) and a regime generator (POET/MAESTRO: propose markets that are neither solved nor impossible) | RQ1 and RQ2 answered: fixed league vs open-ended curriculum on held-out regimes |
| **P3 L2 learner** | gym-CDA `algorithm` key (§2.1); PBT over the algorithm menu, PPO settings and cda_disco_rl/cda_cbp switches; then a learned optimiser or in-domain meta-learned update rule; mixed-method leagues | RQ3: best learner vs tuned PPO at equal compute |
| **P4 L3 code evolution** | LLM proposer that writes extension diffs (features, encoders, reward shaping, new learning algorithms), AlphaEvolve-style islands with an archive; then let it edit its own prompts, mutation operators and parent selection (DGM / HGM) | RQ4: improvement level and rate, with and without self-editing |
| **P5 Stress and transfer** | Red-team the loop (RQ5); test the best agents on replayed real order books and unseen regimes | Failure-mode catalogue; transfer results on recorded data |
| **P6 Live validation** | Shadow trading on crypto feeds, then the IBKR paper account (§11) | RQ7: sim-to-live rank correlation; a live report per frozen candidate |
| **P7 Trading system** | The best validated agent, with its risk manager, monitoring and retraining schedule, running continuously on the IBKR paper account (§11.7) | A paper-traded system that runs unattended for a month within its limits; a written go/no-go for any later real-money plan |

Indicative effort for one researcher with agent help: P0 2 weeks, P1 3 to 4 weeks, P2 4 weeks,
P3 4 weeks, P4 6 weeks, P5 3 weeks, P6 at least 8 weeks of calendar time (live windows cannot be
sped up), P7 4 weeks to build and then a month of running. P1 can run in parallel with P0. Live-feed recording (§11.3) starts in P0, so months of
real order-book data exist by P5.

## 8. Evaluation

**Never use training return to accept a change.** In a zero-sum league it measures the field, not
the agent. Every candidate is scored by the frozen evaluator on:

| Group | Metric |
|---|---|
| Strength | mean NAV return against the held-out panel; Nash-averaged or alpha-rank rating from the cross-play matrix (robust to non-transitivity) |
| Robustness | exploitability proxy: the gain a fresh best response, trained for a fixed budget, achieves against the candidate |
| Generality | score on held-out regimes (matching rule, clearing, fees, information process) and on replay data; the gap to the training regimes |
| Trading quality | Sharpe, Sortino, max drawdown, inventory, turnover, maker share (gym-CDA `performance.py`); pass / rejection / unmatched fractions to catch passivity |
| Representation | probe R² / accuracy on microstructure targets (mid return, spread change, fundamental) |
| **Self-improvement** | improvement in rating per compute-hour across generations; its slope (does it accelerate?); accepted-change rate; lineage depth; cost per accepted change |

**Statistics.** Several seeds per candidate (P0 sets how many). A change is accepted only if it
separates from its parent beyond the measured seed spread, with a correction for the number of
candidates tried (Holm, or a deflated-Sharpe style correction for the trading metrics). A final
held-out test set is touched once per phase.

## 9. Safeguards

Against **overfitting and evaluator hacking**:
- Frozen, hashed evaluator in a separate process; the panel and regimes split into a *validation*
  set the loop sees scores for and a *test* set it never sees.
- Rotate part of the panel each phase so the loop cannot overfit fixed opponents.
- Invariants checked on every evaluated episode: NAV conservation, no crossed book, ledger
  checks (gym-CDA skill `cda-ledger-invariants`). A candidate that breaks one is rejected and
  flagged as a possible simulator exploit, then the bug is fixed upstream.
- Passivity and no-op fractions reported beside every score, so "do nothing" cannot win quietly.

Against **self-play collapse and cycling**:
- Cross-play matrix with every archived generation, not only the latest; cycles show as
  non-transitive triangles.
- Population diversity (behavioural descriptors such as inventory profile, quote distance, maker
  share) kept by quality-diversity selection, not only best-score selection.
- Exploitability proxy (§8) so a policy that only beats its own lineage is visible.

Against **runaway code changes (L3)**:
- Candidates run in a sandbox with no network and a CPU / time / disk budget.
- The improver can edit only `cda_rsi/proposers/` and candidate extension packages, never the
  evaluator, gym-CDA's simulator or the budgets. A diff touching those paths is rejected before it
  runs.
- Every change is a git commit in the archive with its parent, prompt and scores.
- A human approves any change to the evaluator, the test set, or the move from simulation to
  real data. Only the gated live stages of §11 place orders, and never from inside the loop.

## 10. Compute

gym-CDA samples at about 90 to 110 env steps per second per CPU core, and sampling is over 90% of
training time ([00](https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction/blob/master/docs/00_getting_started.md)).
A GPU speeds up only the update, about 8% of an iteration at the default model size. So **CPU
cores are what most phases need**; a GPU pays off only for the GPU-heavy jobs below.

### 10.1 Three options

| | Local CPU | Local GPU | Cloud GPU |
|---|---|---|---|
| **What it is** | Your own machine, no GPU | Your own machine with an NVIDIA GPU (gym-CDA's Docker image, CUDA 12.8) | Rented by the hour; a GPU instance also brings many CPU cores |
| **Good for** | P0, P1, P2, P5; the live recorder and shadow runs (P6, P7); small P3 and P4 populations | Everything local CPU does, plus JEPA pretraining, transformer encoders, learned optimisers and small meta-learning runs | Large sweeps (P3 PBT, P4 generations), meta-training an update rule, a JAX port of the book if it is ever done |
| **Limit** | Population size: one machine runs a few candidates at a time | Same CPU limit for sampling; the GPU sits idle in most phases | Cost; data and checkpoints must be copied back |
| **Cost** | None beyond the machine | None beyond the machine | Per hour. Use spot or preemptible instances: gym-CDA resumes from checkpoints |

### 10.2 What each phase needs

| Phase | Minimum | Better |
|---|---|---|
| P0 Foundations, P1 Information process | local CPU | |
| P2 Curriculum | local CPU | more cores, local or cloud |
| P3 Learner | local CPU for PBT over the menu | local GPU for learned optimisers; cloud GPU for meta-training a rule |
| P4 Code evolution | local CPU (small populations) | cloud CPU or GPU nodes for large generations, as a Ray cluster |
| P5 Stress and transfer | local CPU | local GPU for encoder probes on large recordings |
| P6 Live validation, P7 Trading system | an always-on machine: local, or a small cloud VM (CPU only) | |

Recommended path: start on the local machine (with its GPU if it has one), and rent cloud GPUs
only for P3 meta-training and the large P4 generations, with a spend limit per phase.

### 10.3 Cost per candidate

| Tier | Config | Rough cost per candidate per seed |
|---|---|---|
| Screen | probe harness on a frozen encoder, or 4 agents, 512-step episodes, a few iterations | minutes |
| Standard | 4 agents, 512-step episodes, 30 iterations (the cda_disco_rl comparison size, about 61k steps) | about 10 core-minutes (estimate) |
| Full | 8 agents, 4,096-step episodes, 16+ iterations (the shipped default) | about 45 core-minutes |

Successive halving moves only the top candidates up a tier. If the budget allows only one
workstation, P4's population stays small (tens of candidates per generation). A JAX port of the
book (as JAX-LOB does on GPU) would raise throughput by orders of magnitude, but it is a large,
separate project; it is listed as an option, not a dependency.

## 11. Testing on live trading data

Research results are tested on **live market data**: first in shadow mode with simulated fills,
then through the Interactive Brokers (IBKR) paper account. Real money is out of scope for now. The
live stages test frozen agents; they are never part of the self-improvement loop.

### 11.1 The rule that keeps live results honest

**Live data is a test set, not a training signal.** If live scores fed back into selection, the
loop would overfit the live window, the same way it would overfit any test set. So:

- Candidates for a live window are **frozen and pre-registered** before it starts: checkpoint
  hashes, metrics, pass thresholds and window length, committed to `cda_rsi/live/registry/`.
- Each live window is used to score once. After it ends, its recorded data may join the
  *validation* replay set for later phases, but never the test set again.
- Every live window includes **baselines on the same feed and fill model**: do nothing, a
  scripted Avellaneda-Stoikov market maker, TWAP for execution tasks, and an order-flow-imbalance
  rule. An agent is judged by its margin over these, not by raw P&L.

### 11.2 The ladder

Each rung must pass before the next starts.

| Stage | What runs | Orders | Fills | What it proves | Exit criterion |
|---|---|---|---|---|---|
| **V0 Replay** | Recorded real order books (LOBSTER samples, our own recordings), replayed through the adapter | none | fill model (§11.4) | the adapter works; results on real book statistics | beats baselines on recorded data across several days and instruments |
| **V1 Shadow** | Live public feed in real time; agent decides on each update | logged, not sent | fill model, against the trades that actually print afterwards | the edge survives data the agent could not have seen; latency budget holds | pre-registered margin over baselines for the whole window, with the statistics of §11.5 |
| **V2 Paper account** | IBKR paper account (and a crypto testnet, for 24/7 plumbing tests) | sent to the paper venue | the venue's | the order path works end to end: rejections, rate limits, reconnects, the kill switch | a clean run with no unhandled state; P&L is not the test here, since paper venues fill unrealistically |

**Markets.**
- **Crypto first, for V0 and V1.** Public L2 (and some L3) WebSocket feeds are free and run 24/7,
  so a shadow window collects many sessions quickly.
- **IBKR for V2 and P7.** The paper account uses the same API as a real one (TWS API or IB
  Gateway), so the order path, rejections, rate limits and reconnects are tested for real. Good
  first instruments are liquid central-order-book products such as CME micro futures or large-cap
  equities, which also test transfer beyond crypto.
- **IBKR market data is optional.** Real-time depth on IBKR needs paid market-data
  subscriptions (the paper account uses the live account's), and none is paid for yet. So the
  plan does not depend on it: market data comes through a pluggable **market-data source**
  (§11.3), and every stage runs without IBKR data:
  - V0 and V1 use crypto feeds, which are free.
  - V2 and P7 can trade IBKR products on IBKR paper while the agent reads its book from a free
    source where one exists, or trade on a crypto testnet instead.
  - Adding an IBKR subscription later is a new source behind the same interface, plus a recorder
    for it; no other component changes.
- **IBKR paper fills are simulated by IBKR** and are optimistic for passive orders, so V2 tests
  the system, not the edge. The edge is judged in V1 with the conservative fill model.

### 11.3 What has to be built (`cda_rsi/live/`)

| Component | Job |
|---|---|
| **Recorder** | Subscribes to public feeds and stores the raw messages with receive timestamps. Runs from P0, so the replay and validation sets grow while the research runs |
| **Adapter** | Turns a real book into gym-CDA's observation (the grid mode's tick offsets around the mid, the real instrument's tick, the size scaling, the agent's own private block from the shadow account) and turns the agent's action into an order intent. Steps on a fixed clock or every N book events, chosen to match how the agent was trained |
| **Shadow broker** | Keeps the agent's simulated cash, position and resting orders, and applies the fill model |
| **Risk manager** | Hard limits on position, notional, order rate and daily loss; a kill switch. In V1 a breach is logged; in V2 and P7 it stops trading |
| **Conduct checks** | Order-to-trade ratio, cancel rate and quote-then-cancel patterns. An RSI loop can discover spoofing or layering in simulation; those are illegal in real markets, so a candidate that shows them is rejected before any live stage that sends orders |
| **Reports** | Per window and per candidate: the metrics of §11.5 against baselines and against the candidate's own simulated score |
| **Market-data source** | One interface for every order-book feed: crypto exchanges (free, the default), recorded files for replay, and IBKR depth when a subscription exists. The recorder, adapter and shadow broker read only this interface |
| **IBKR connector** | Orders and account state through IB Gateway, with reconnects, rate limits and order-status reconciliation |

Credentials (IBKR, exchange keys, the DeepSeek key) live in the environment, never in the
repository.

### 11.4 Fill model (the main source of false results)

A shadow agent cannot see its own queue position or impact, so fills are modelled, and
conservatively:

- A resting limit order fills only when a trade prints **through** its price, or at its price
  after the visible size ahead of it (assumed to be all of it at the time the order was placed) has
  traded.
- A marketable order walks the recorded book and pays the taker fee at the venue's entry tier.
- Decision and network latency are added: the order reaches the book N ms after the update the
  agent saw, with N measured in V2.
- Every result is reported under an optimistic and a conservative fill model. A strategy that is
  profitable only under the optimistic one is not counted.

### 11.5 Live metrics and statistics

- **P&L after fees**, per day and in total; Sharpe and Sortino on daily P&L; max drawdown.
- **Execution quality:** fill rate, markouts (mid move 1 s, 10 s and 60 s after each fill, which
  measures adverse selection), implementation shortfall for execution tasks, inventory held.
- **Sim-to-live gap:** live score over simulated score per candidate, and RQ7's rank
  correlation across candidates.
- **Statistics:** the window length is set in advance from the seed spread and the target effect
  size; several candidates share one window, so the Sharpe is deflated for the number tried
  (Bailey and López de Prado). Results are reported per instrument and per regime (quiet,
  volatile), not only pooled.

### 11.6 Making live transfer likelier, from the simulation side

- Calibrate P1's background traders to the **recorded** data: spread and depth distributions,
  order arrival and cancel rates, volatility clustering, the stylized facts LOB-Bench measures.
- Randomise the market in training (`market_variety`, tick size, price level, volatility) so the
  real market is one draw from the training distribution, not outside it.
- Start live tests with tasks where a small trader's own impact is negligible (short-horizon
  prediction, small-size execution, passive quoting at tight limits), since the simulator's
  agents moved the price and a small live account does not.
- Use the probe harness on recorded real books: if an encoder carries no information about real
  short-horizon mid moves, no policy built on it will.

### 11.7 From validation to a working trading system (P7)

The research loop produces frozen agents; P7 turns the best one into a system that runs on its own:

- **Strategy service:** the frozen agent, the adapter and the risk manager as one long-running
  process, on the IBKR paper account.
- **Monitoring:** P&L, positions, markouts, risk-limit hits and drift between live feature
  statistics and the training distribution, with alerts.
- **Retraining schedule:** the loop keeps improving in simulation; a new agent replaces the
  running one only after it passes V0 and V1 on fresh data, never on the running system's own
  P&L.
- **Runbook:** start, stop, kill switch, restart after a disconnect, and what to check each day.

The system is built so that a later real-money step would need a new plan and your approval, but
no redesign. Nothing in this plan trades real money.

## 12. Decisions (confirmed 2026-11-30)

1. **Compute:** local CPU, local GPU and cloud GPU are all options; §10 says which phase needs
   which.
2. **LLMs in L3:** Claude through Claude Code on the Pro subscription, and DeepSeek through DeepSeek
   Harness (`dsh`) or its API (§5.1), from P4. When the Pro limit is hit, runs pause.
3. **Data and markets:** synthetic market for training; crypto feeds for replay and shadow
   testing; the IBKR account for paper trading. IBKR market data is optional: no subscription
   yet.
4. **Real money:** not for now.
5. **Goal:** a working trading system (paper-traded, P7) and personal exploration.

## 13. Risks

| Risk | Mitigation |
|---|---|
| Gains are within seed noise (as in cda_disco_rl's 30-iteration comparison) | P0 measures the noise floor first; spend compute on seeds before candidates |
| The loop learns to exploit the simulator, not to trade | Invariants, red-teaming in P5, replay data as an outside check |
| Synthetic markets do not transfer to real books | Information process calibrated to recorded data (P1, §11.6); replay and shadow testing; report transfer honestly, including when it fails |
| A shadow result is an artefact of the fill model | Conservative and optimistic fill models; only results that hold under the conservative one count (§11.4) |
| Live windows are short, so results are noisy | Window length set in advance from a power estimate; many instruments in parallel; crypto feeds run 24/7 |
| The loop learns manipulative order patterns | Conduct checks before any stage that sends orders (§11.3) |
| L3 cost grows without gains | Fixed budget per generation (Claude calls by quota, DeepSeek by spend); stop rule when rating-per-compute stops rising for N generations |
| Claude Pro limits slow P4 | Runs pause and resume at the quota reset; Claude only for architect jobs; DeepSeek carries the volume |
| `dsh` changes under us (developer preview) | Pinned version; the plain DeepSeek API client is the default driver |
| IBKR depth data is not subscribed, or costly | Pluggable market-data source; crypto feeds are the default for every stage; IBKR depth is an add-on |
| Too slow to iterate | Multi-fidelity screening; probe harness as a reward-free proxy; optional JAX port |

## 14. Key references

Self-play and open-endedness
- Lanctot et al., *A Unified Game-Theoretic Approach to Multiagent RL* (PSRO), 2017. [arXiv:1711.00832](https://arxiv.org/abs/1711.00832)
- Vinyals et al., *Grandmaster level in StarCraft II using multi-agent RL* (AlphaStar league), Nature 2019.
- Balduzzi et al., *Re-evaluating Evaluation* (Nash averaging), 2018. [arXiv:1806.02643](https://arxiv.org/abs/1806.02643)
- Omidshafiei et al., *α-Rank*, 2019. [arXiv:1903.01373](https://arxiv.org/abs/1903.01373)
- Wang et al., *POET*, 2019. [arXiv:1901.01753](https://arxiv.org/abs/1901.01753)
- Dennis et al., *PAIRED*, 2020. [arXiv:2012.02096](https://arxiv.org/abs/2012.02096)
- Samvelyan et al., *MAESTRO: open-ended environment design for multi-agent RL*, 2023. [arXiv:2303.03376](https://arxiv.org/abs/2303.03376)

Learning to learn
- Jaderberg et al., *Population Based Training*, 2017. [arXiv:1711.09846](https://arxiv.org/abs/1711.09846)
- Oh et al., *Discovering Reinforcement Learning Algorithms* (LPG), 2020. [arXiv:2007.08794](https://arxiv.org/abs/2007.08794)
- Oh et al., *Discovering state-of-the-art reinforcement learning algorithms* (DiscoRL), Nature 2025 (used by cda_disco_rl).
- Espeholt et al., *IMPALA*, 2018. [arXiv:1802.01561](https://arxiv.org/abs/1802.01561)
- Christodoulou, *Soft Actor-Critic for Discrete Action Settings*, 2019. [arXiv:1910.07207](https://arxiv.org/abs/1910.07207)
- Goldie et al., *Can Learned Optimization Make RL Less Difficult?* (OPEN), 2024. [arXiv:2407.07082](https://arxiv.org/abs/2407.07082)
- Dohare et al., *Loss of plasticity in deep continual learning*, Nature 2024 (used by cda_cbp).

Self-modifying and LLM-driven improvement
- Schmidhuber, *Gödel Machines*, 2003. [arXiv:cs/0309048](https://arxiv.org/abs/cs/0309048)
- Zelikman et al., *Self-Taught Optimizer (STOP)*, 2023. [arXiv:2310.02304](https://arxiv.org/abs/2310.02304)
- Ma et al., *Eureka: LLM-written reward functions*, 2023. [arXiv:2310.12931](https://arxiv.org/abs/2310.12931)
- Hu et al., *Automated Design of Agentic Systems (ADAS)*, 2024. [arXiv:2408.08435](https://arxiv.org/abs/2408.08435)
- Novikov et al., *AlphaEvolve*, 2025. [arXiv:2506.13131](https://arxiv.org/abs/2506.13131)
- Zhang et al., *Darwin Gödel Machine*, 2025. [arXiv:2505.22954](https://arxiv.org/abs/2505.22954)
- Wang et al., *Huxley-Gödel Machine*, 2025. [arXiv:2510.21614](https://arxiv.org/abs/2510.21614)

LLM-driven quant research
- Li et al., *R&D-Agent-Quant*, NeurIPS 2025. [arXiv:2505.15155](https://arxiv.org/abs/2505.15155)
- *QuantEvolve: automating quantitative strategy discovery*, 2025. [arXiv:2510.18569](https://arxiv.org/abs/2510.18569)
- *QuantaAlpha: an evolutionary framework for LLM-driven alpha mining*, 2026. [arXiv:2602.07085](https://arxiv.org/abs/2602.07085)

Order books and RL
- Zhang, Zohren & Roberts, *DeepLOB*, 2019. [arXiv:1808.03668](https://arxiv.org/abs/1808.03668)
- Spooner et al., *Market Making via Reinforcement Learning*, 2018. [arXiv:1804.04216](https://arxiv.org/abs/1804.04216)
- Spooner & Savani, *Robust Market Making via Adversarial RL*, 2020. [arXiv:2003.01820](https://arxiv.org/abs/2003.01820)
- Byrd et al., *ABIDES*, 2019. [arXiv:1904.12066](https://arxiv.org/abs/1904.12066); Amrouni et al., *ABIDES-Gym*, 2021. [arXiv:2110.14771](https://arxiv.org/abs/2110.14771)
- Frey et al., *JAX-LOB*, 2023. [arXiv:2308.13289](https://arxiv.org/abs/2308.13289)
- Nagy et al., *Generative AI for End-to-End LOB Modelling*, 2023. [arXiv:2309.00638](https://arxiv.org/abs/2309.00638); *LOB-Bench*, 2025. [arXiv:2502.09172](https://arxiv.org/abs/2502.09172)
- Bailey & López de Prado, *The Deflated Sharpe Ratio*, 2014 (multiple-testing correction for backtests).
- Avellaneda & Stoikov, *High-frequency trading in a limit order book*, Quantitative Finance 2008 (the market-making baseline).
- Cartea, Jaimungal & Penalva, *Algorithmic and High-Frequency Trading*, Cambridge University Press 2015 (execution and markout metrics).
