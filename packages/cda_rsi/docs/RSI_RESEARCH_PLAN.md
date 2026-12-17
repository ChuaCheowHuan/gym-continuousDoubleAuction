# Research plan: recursive self-improvement for order-book trading agents

Status: draft for review, 2026-11-30; five more loops added 2026-12-01 (§7.1); order of work
2026-12-04 (§7.2); where the work stands on 2026-12-13 (§7.3), later decisions (§12). Goal: a working
(paper-traded) trading system and personal research. Scope: training in simulation, validated on
live market data in shadow and paper mode (§11). Real-money trading is out of scope for now (§12).

## 1. In one paragraph

We build a loop that improves trading agents in
[gym-continuousDoubleAuction](https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction)
(gym-CDA), and then improves **the loop itself**. There are four nested levels: the agent learns
(PPO), the curriculum learns (which opponents and markets to train on), the learning algorithm
learns (update rule, optimiser, plasticity), and finally an improver rewrites the agents' code and
its own search procedure. Every level is scored by one **frozen evaluator** the loop cannot edit.
The central question is whether improvement *compounds*: does each generation of the improver make
the next one faster or better per unit of compute, and what breaks when it tries? Five more loops
(§7.1) search the network's architecture, calibrate the simulator to real books, harden the
evaluator, feed live results back into the curriculum, and tune risk and execution.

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

### 2.2 Loops beside the levels

The four levels improve the agent and the process that trains it. Five more loops (§7.1) improve
what surrounds that process:

| Loop | Level | What it improves |
|---|---|---|
| Architecture search | L2 | the network's type and size, searched inside Phase 3's budget |
| Simulator calibration | L1 | the market: background traders fitted to recorded books |
| Evaluator hardening | the scorer | the evaluator, from the loop's own exploits; a person approves every change |
| Live feedback | L1 | the training distribution, from the market states where live results fall short |
| Risk and execution | beside L0 | sizing, limits and order placement, tuned apart from the alpha |

Since 2026-12-04 (§7.2) three of these are folded into other work: architecture search is the
encoder dimension of P3's menu, live feedback is P1b's calibration run on shadow windows, and
evaluator hardening is maintenance of the scorer rather than a self-improvement loop. Their
code and results stay where they are.

**Why order books.** A limit order book gives a dense, structured, adversarial signal (queue
position, depth, flow) where small edges compound, outcomes are measurable to the cent (gym-CDA
checks NAV conservation every episode), and opponents adapt. That makes it a good test of whether
improvement is real or only relative to a weak field.

### 2.3 How the levels and loops fit together

Read the diagram from the inside out. L0 trades in the market and learns from it. Each level above
it changes how the level below learns, and L3 can also rewrite its own proposer. The levels are
the blue boxes. The five loops are the orange dashed boxes labelled "Loop 1" to "Loop 5", grouped
in their own box, and they feed in from the side. Nothing is kept on training return: the frozen
evaluator scores every candidate, and its scores go to the archive that every proposer reads.

```mermaid
flowchart TB
    subgraph LEVELS["The four levels (each changes how the level below learns)"]
        direction TB
        L3["<b>L3 Code</b><br/>LLM coder: features, encoder, reward,<br/>new algorithms, its own prompts"]
        L2["<b>L2 Learner</b><br/>algorithm, loss, optimiser,<br/>hyperparameters, plasticity"]
        L1["<b>L1 Curriculum</b><br/>opponent pool, market regimes,<br/>information process"]
        L0["<b>L0 Policy</b><br/>network weights,<br/>trained by RL in a league"]
        L3 -->|"a new algorithm joins the menu"| L2
        L3 -->|"new features, encoder, reward"| L0
        L3 -.->|"edits its own proposer<br/>(the recursive step)"| L3
        L2 -->|"how L0 learns"| L0
        L1 -->|"who and what L0 trades against"| L0
    end

    subgraph SCORE["Scoring (outside the editable tree)"]
        EVAL["<b>Frozen evaluator</b><br/>held-out panel and regimes,<br/>scores at liquidation value"]
        ARC[("archive<br/>every candidate and its score")]
        EVAL --> ARC
    end

    L0 -->|"trained candidate"| EVAL
    ARC -->|"scores pick the next proposals"| L1
    ARC --> L2
    ARC --> L3

    subgraph LOOPS["The five loops (orange, dashed)"]
        direction LR
        ARCH["<b>Loop 1: Architecture search</b> (P3b)<br/>network type and size"]:::loop
        CAL["<b>Loop 2: Simulator calibration</b> (P1b)<br/>background traders fitted<br/>to recorded books"]:::loop
        HARD["<b>Loop 3: Evaluator hardening</b> (P5b)<br/>patches from the loop's<br/>own exploits"]:::loop
        LIVE["<b>Loop 4: Live feedback</b> (P6b)<br/>market states where<br/>live results fall short"]:::loop
        RISK["<b>Loop 5: Risk and execution</b> (P5c)<br/>sizing, limits,<br/>order placement"]:::loop
    end

    ARCH -->|"part of L2's search"| L2
    CAL -->|"a more realistic market"| L1
    LIVE -->|"capped extra regimes"| L1
    HARD -->|"a person approves<br/>every re-freeze"| EVAL
    L0 -->|"the alpha"| RISK
    RISK -->|"orders"| MKT["Live market<br/>(shadow, then paper)"]
    MKT -->|"recordings"| CAL
    MKT -->|"closed, scored windows"| LIVE
    EVAL -.->|"exploits it missed"| HARD

    subgraph KEY["Key"]
        direction LR
        KL["level"]:::level
        KO["loop"]:::loop
        KS["scoring"]:::score
        KM["outside world"]:::world
    end

    class L0,L1,L2,L3 level
    class EVAL,ARC score
    class MKT world
    classDef level fill:#e3f0ff,stroke:#2b6cb0,stroke-width:2px
    classDef loop fill:#fff1d6,stroke:#c05621,stroke-width:2px,stroke-dasharray:6 3
    classDef score fill:#e6f6ea,stroke:#2f855a
    classDef world fill:#f2f2f2,stroke:#666
    style LOOPS fill:#fffaf0,stroke:#c05621,stroke-dasharray:6 3
```

Two rules keep the picture honest. Only a person changes the evaluator (evaluator
hardening drafts, a person re-freezes), and live data only shapes training (live feedback,
calibration); it never ranks or accepts a candidate (§11.1).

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
- **RQ8 Architecture.** Does a structured search over encoder type and size find a network that
  beats gym-CDA's default MLP at equal compute, and does it beat the encoders the L3 LLM writes?
- **RQ9 Calibration.** Does fitting the simulator's background traders to recorded books make the
  agents trained in it do better on replayed real books?
- **RQ10 Evaluator robustness.** Can the loop's own exploits be turned into a stronger evaluator,
  round after round, until searching for a gap stops paying?
- **RQ11 Live feedback.** Does feeding the market states where live results fall short of
  simulation back into the curriculum raise the sim-to-live correlation over successive windows,
  without using any live window as a test twice?
- **RQ12 Risk and execution.** Does tuning sizing, limits and order placement apart from the
  alpha improve risk-adjusted results, and does a setting tuned in simulation hold on replay?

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
| **P1b Sim calibration** (§7.1.2) | Fit the exogenous market's parameters to recorded books; give P2's regime generator a real-looking centre | RQ9: held-out statistics closer than gym-CDA's defaults; agents trained in the calibrated market score higher on replay |
| **P2 L1 curriculum** | PSRO-style league (best response to a meta-Nash mix) and a regime generator (POET/MAESTRO: propose markets that are neither solved nor impossible) | RQ1 and RQ2 answered: fixed league vs open-ended curriculum on held-out regimes |
| **P3 L2 learner** | gym-CDA `algorithm` key (§2.1); PBT over the algorithm menu, PPO settings and cda_disco_rl/cda_cbp switches; then a learned optimiser or in-domain meta-learned update rule; mixed-method leagues | RQ3: best learner vs tuned PPO at equal compute |
| **P3b Architecture search** (§7.1.1) | Successive halving over (method, encoder) pairs, the survivors seeding PBT, inside Phase 3's budget | RQ8: best architecture vs the default MLP at equal compute |
| **P4 L3 code evolution** | LLM proposer that writes extension diffs (features, encoders, reward shaping, new learning algorithms), AlphaEvolve-style islands with an archive; then let it edit its own prompts, mutation operators and parent selection (DGM / HGM) | RQ4: improvement level and rate, with and without self-editing |
| **P5 Stress and transfer** | Red-team the loop (RQ5); test the best agents on replayed real order books and unseen regimes | Failure-mode catalogue; transfer results on recorded data |
| **P5b Evaluator hardening** (§7.1.3) | P5's findings become regression cases and proposed evaluator patches that a person approves; an adversarial search for score gaps | RQ10: fewer exploits found per unit of compute; the evaluator agrees more with independent checks |
| **P5c Risk and execution** (§7.1.5) | A parametric overlay (sizing, inventory, placement, limits) tuned with the alpha frozen, validated on V0 replay | RQ12: tuned overlay vs hand-set limits, in simulation and on V0 replay |
| **P6 Live validation** | Shadow trading on crypto feeds, then the IBKR paper account (§11) | RQ7: sim-to-live rank correlation; a live report per frozen candidate |
| **P6b Live feedback** (§7.1.4) | Closed V1 windows' short-falling market states become capped regimes in P2's generator, against a control arm | RQ11: the feedback arm's sim-to-live correlation and live margin rise faster than the control's |
| **P7 Trading system** | The best validated agent, with its risk manager, monitoring and retraining schedule, running continuously on the IBKR paper account (§11.7) | A paper-traded system that runs unattended for a month within its limits; a written go/no-go for any later real-money plan |

Indicative effort for one researcher with agent help: P0 2 weeks, P1 3 to 4 weeks, P2 4 weeks,
P3 4 weeks, P4 6 weeks, P5 3 weeks, P6 at least 8 weeks of calendar time (live windows cannot be
sped up), P7 4 weeks to build and then a month of running. P1 can run in parallel with P0. Live-feed recording (§11.3) starts in P0, so months of
real order-book data exist by P5. The added loops: P1b 2 weeks (then a refit when recordings
grow), P3b 2 weeks, P5b 2 weeks plus a review each round, P5c 2 weeks, P6b 2 weeks to build and
then one round per V1 window.

### 7.1 Five more loops (added 2026-12-01)

The phases above improve the agent and the loop that trains it. These five improve what surrounds
them. Each is placed in a phase (the `b` and `c` rows of the table), with a gate, a compute
estimate and the code it hooks into. Built so far: P1b (`cda_rsi/calibrate/`,
[phase1b.md](phase1b.md)), not yet run on real recordings; P5b (`cda_rsi/stress/harden.py`,
`stress/gap.py`, [phase5b.md](phase5b.md)), smoke-tested only; P3b (`cda_rsi/learner/arch.py`,
`learner/archsearch.py`, `learner/lob_cnn.py`, [phase3b.md](phase3b.md)), smoke-tested only;
P5c (`cda_rsi/execution/`, [phase5c.md](phase5c.md)), smoke-tested only, its evaluator change
(the overlay seat) approved and re-frozen on 2026-12-01; P6b (`cda_rsi/curriculum/feedback.py`,
`live/states.py`, `phase6b.py`, Phase 2's `feedback` arm, [phase6b.md](phase6b.md)), tested on
synthetic shadow data only, waiting for V1 windows.

| Loop | Phase | Needs first | Gate |
|---|---|---|---|
| Architecture search | P3b | P3's menu, budgets and PBT | RQ8 |
| Simulator calibration | P1b | P1; recordings (§11.3) | RQ9 |
| Evaluator hardening | P5b | P5's red team and stress tests; P4 for the adversarial search | RQ10 |
| Risk and execution | P5c | a trained candidate; P6's V0 replay | RQ12 |
| Live feedback | P6b | P6's V1 windows; P1b | RQ11 |

Two rules hold for all five. None of them edits the frozen evaluator by itself: evaluator
hardening drafts patches, and a person approves and re-freezes each one (§9). And live data still
never scores a candidate twice or ranks candidates for selection (§11.1).

P1b and P3b need no live data and no human step, so they can start first.

### 7.2 Current order of work (2026-12-04)

The 2026-12-03 design review found that no L0 agent beats passive: every loop above L0 tunes
noise until one does. So the sanity gate ([sanity_gate.md](sanity_gate.md)) closes P2, P3, P3b,
P4, P5c and P6b's `build`, and the work runs in this order (the priorities plan of 2026-12-04):

| # | Priority | Code | Status |
|---|---|---|---|
| 1 | Non-RL baseline: is there a public edge? | `cda_rsi/baseline/` ([baseline.md](baseline.md)) | built, not run |
| 2 | Fix L0: smaller orders, longer exploration, the panel's bots, a cloned warm start | `cda_rsi/l0/` ([l0.md](l0.md)) | built, not run |
| 3 | Faster simulator: parallel sampling first, code only where a profile points | `l0/speed.py` | preset and profiler built, not benchmarked |
| 4 | Seed counts: a stopping rule fixed before the runs | `cda_rsi/seedplan.py` ([seed_plan.md](seed_plan.md)) | built |
| 5 | The mispricing as an auxiliary target in the sim (JEPA kept for real books) | `l0/mispricing.py` | built, not run |
| 6 | orderflow_rec converters for IBKR recordings | `market/convert.py` (`orderflow`; [recorder.md](recorder.md)) | book converter built, tested on orderflow_rec's synthetic sessions; the calibration series and real recordings wait for the subscription |
| 7 | Tidy-ups: P3b into P3, P6b into P1b, P5b as maintenance, a smaller default L2 menu | this section; `phase3.DEFAULT_ARMS` | done |

The L2 menu's default (`phase3` without `--arms`) is now `ppo`, `ppo_cbp`, `ppo_discorl` and
`sac`, those installed. APPO, its replay variant, `appo_cbp` and IMPALA are retired from the
default (APPO's learner lagged its sampler and barely updated in short runs); `disco103` and
`learned_rule` wait until L0 passes. Nothing is deleted: every arm runs when named.

Approvals 2 and 3 were given on 2026-12-04 and made (panel version 3, evaluator digest
`eb53188c`): the panel's protocol plays every seat at the training order sizes, and the
observation carries a plain 16-print trade tape (gym-CDA 2.6's `trade_history`), not hand-built
order-flow features. Scores from earlier digests are not compared with later ones; the
baselines are re-scored when their runs happen. Approval 1 was given on 2026-12-04 as well: the
baselines are evaluator seats (`evaluator/baselines.py`, digest `4b997b77`), so their scores are
official; the oracle's record is marked as reading hidden state and never passes the gate.

All seven rows have since been built and, where they had runs, run; §7.3 has the results.

### 7.3 Where the work stands (2026-12-13)

The detailed results are in the pages named in each row; this is the short version. Every
score below is the frozen evaluator's liquidation-value score in the panel version named, judged
by the sanity gate ([sanity_gate.md](sanity_gate.md)): an edge in the edge (dial) markets against
passive and random, and no worse than -0.01% in the no-harm markets. The arms ledger
([seed_plan.md](seed_plan.md)) counts every judged arm per panel version and sets the
fresh-seed replication alpha (0.05 / k).

| Line of work | Panel (digest) | Result |
|---|---|---|
| Hand-designed L0 arms A1 to A5 ([l0.md](l0.md)) | 3 and 4 | All fail but A5 with a 20-lot cap, which passed version 4's validation (+0.0078%, p 0.019) and then failed its sealed test (-0.0725%) |
| Dial-market arms D0 to D10 ([l0.md](l0.md)) | 5 (`25f2d3f7`) | All fail. D5 (predictor clone + RL + an end-of-episode charge) keeps a real edge (+0.091%) but loses on no-harm; the from-scratch D6 to D10 never hold edge and no-harm together, and D10's edge was size |
| L2 population searches S1 to S4c ([l2_search.md](l2_search.md)) | 5 | No candidate in five searches (about 9 of 35 to 40 PC hours spent at S2's end). Closest: S4c, edge +0.0292% with no-harm passed (bar +0.03%). Populations collapse to not trading or lean one way |
| Gated predictor: G1 and the 2026-12-07 hand gate ([gate_search.md](gate_search.md)) | 5 (`e3236fbf`) | G1 misses no-harm by 0.0011%. The hand gate replicates 4 of 5 and **passes the sealed test** (edge +0.097%, p 0.017; no-harm -0.002%), the project's first. Version 5's test split is spent. The stress test then shows the edge rests on the simulator's size tell |
| Size-free predictor and panel version 6 ([gate_search.md](gate_search.md), [evaluator.md](evaluator.md)) | 6 (`57a4355c`, `a3113ee5`) | C1 and C2 fail no-harm; G2 (gate tuned for C1) passes and replicates 5 of 5 but sits on the no-harm margin under stress (pooled -0.0090%); G3 replicates 1 of 5; U1 (G2 + signal-aware unwind) fixes no-harm (-0.004%) and replicates 4 of 5, edge about +0.03%. A stronger refit adds no edge. `ledger ready gate_g2` holds; version 6's sealed test is unopened |
| Phases 2, 3b, 5b, 5c ([phase2.md](phase2.md), [phase3b.md](phase3b.md), [phase5b.md](phase5b.md), [phase5c.md](phase5c.md)) | 2 (`7aae8b36`) | Ran once, 2026-12-02: no curriculum beats the fixed league, no architecture beats the MLP, 6 gap findings, an overlay at +0.04% on validation. All ran before L0 could pass, so they tuned noise |
| Phases 1b, 3, 4, 6, 6b, 7, LLM agents ([llm_agents.md](llm_agents.md)) | | Built and tested on fakes or smoke runs only. Phase 4's real LLMs are locked; live runs are on hold |

What this says so far:

- **A public edge exists in the simulator, and simple tools find it.** A ridge predictor of the
  next move from size-free order flow, behind a gate that sits out quiet markets and an unwind
  that keeps a position only while the signal backs it, earns about +0.03% to +0.05% per
  episode on fresh seeds (the oracle that reads the fundamental: about +0.37%).
- **PPO has not learned it alone.** A read-only inspection of S2, S4c, D9 and D10 networks
  (2026-12-13, [l2_search.md](l2_search.md)) found healthy weights; the signal reaches the
  hidden layers and D9's raw buy-minus-sell logits follow it (+0.25, D5 +0.42), but a constant
  buy lean or a safe pass swamps it in the actions. Setup problems: the position enters as
  tanh(pos / 1500), so 20 lots read 0.013; the logged entropy is summed over heads and hid S2's
  collapse; the value head explains about 5% of fresh returns.
- **The simulator had shortcuts.** Market makers quote a fixed 2-tick spread (a tell for market
  type) and informed orders were larger than noise (the size tell behind the version 5 pass).
  Version 6 closes the second; the first stays a known risk for transfer.

Open choices (Huan's, card of 2026-12-12): residual RL on top of a frozen U1, with U1 as the
control (recommended); behaviour cloning of U1 then RL with a KL anchor; RL from scratch with a
training-only reward at the fundamental and a signal-aware end charge; opening version 6's
sealed test for G2; harder simulated markets. Fixes suggested for any next RL arm: buy/sell
mirror symmetry, a target-position action, a position scale of about 50 to 100, and per-iteration
logs of trade-head entropy, P(buy), P(sell) and the logit-to-move correlation with an early stop.
Real recorded data is set aside for now (2026-12-12).

#### 7.1.1 Architecture search (P3b, RQ8)

**Today.** Phase 3 chooses the learning method; the network stays gym-CDA's default `mlp` (two
256-unit tanh layers, `ppo.fcnet_hiddens`). P4's LLM can write an encoder as a `ModuleMixin`, but
nothing searches architectures systematically.

**Design.**
- **The space** (`cda_rsi/learner/arch.py`, a bounded `SPACE` like `curriculum/regimes.py`):
  `encoder_type` in {`mlp`, `transformer`, `lstm`, `moe_transformer`, `jepa`}, and per type the
  keys of gym-CDA's `encoder_specs.<type>`: the MLP's widths, depth and activation; the
  transformer's `d_model`, `num_layers`, `num_heads`, `ff_dim`, `tokenization`, `pool`; the LSTM's
  `hidden_dim`, `num_layers`, `max_seq_len`; the MoE's `num_experts`, `top_k`,
  `aux_loss_coeff`; JEPA from scratch or from a pretrained encoder (`pretrained_encoder_path`);
  and the per-encoder `lr` and `vf_share_layers`. The observation (`n_hist`, `book_mode`) stays
  fixed, because the evaluator's protocol fixes it. A LOB-specific convolutional encoder
  (DeepLOB-style) is not in gym-CDA's registry; it enters through P4 (below).
- **Architecture is part of a lineage, like the method.** `encoder_type` and `encoder_specs` are
  gym-CDA structural keys: weights do not carry across them. So PBT extends its rule that a
  child takes its parent's method: exploit copies the method, the architecture and the weights;
  explore perturbs only the settings that are not structural (learning rate, entropy and so on).
  Architectures compete between lineages, never within one.
- **Two stages, one budget.** (1) ASHA (asynchronous successive halving, η = 3) over
  (method, architecture) pairs sampled from the menu and the space, trained from scratch at the
  standard tier, with rungs at 1/9, 1/3 and all of the budget. (2) The surviving pairs seed
  Phase 3's PBT population in place of some default-architecture lineages, so the total compute
  equals PBT's. Once a few rounds exist, regularised evolution (mutate the best, retire the
  oldest) replaces random sampling of the space.
- **Fair cost.** Architectures differ in cost per step far more than methods do (a transformer
  with `vf_share_layers: false` builds two trunks). Every pair is cut at equal env steps and at
  equal wall-clock, as `learner/budget.py` already does, and the report shows parameter count and
  seconds per iteration beside the score, so a win that comes only from more compute is visible.
- **With P4.** An encoder the LLM writes that beats the best searched architecture at equal
  compute is packaged as a new `encoder_type` (gym-CDA's `gym_cda.encoders` entry point) and joins
  the space, the same rule §2.1 sets for new algorithms. The LLM invents a family; the search
  sizes it.

**Gate (RQ8).** Does the best searched architecture beat the default MLP under the best Phase 3
method, at equal env steps and at equal wall-clock, beyond the noise floor (`stats.accept`, Holm
over the pairs tried)? Secondary: does cda_jepa's probe score predict which architectures win,
so the probe can screen them before training?

**Compute** (estimate). ASHA over 27 pairs costs about 9 full standard-tier runs: about 3 to 6
core-hours per seed (about 10 core-minutes per MLP run, 2 to 4 times that for attention encoders
on CPU). The final comparison, the top 3 against the MLP on 4 seeds, adds about 4 to 8
core-hours. Local CPU is enough; a local GPU speeds the transformer and MoE updates.

**Hooks.**
- cda_rsi: a new `learner/arch.py` (space, sampling, perturbation, which keys are structural);
  `learner/menu.py` and `learner/pbt.py` carry an architecture with each arm; `learner/tune.py`
  gains the ASHA scheduler; `phase3.py` an `arch` command; the report gains parameter and speed
  columns.
- gym-CDA: `encoder.encoder_type`, `encoder.encoder_specs.*`, `encoder.pretrained_encoder_path`,
  and `init_weights_from` within one architecture. No gym-CDA change is expected; check that
  every searched key passes through cda_rsi's `--set` overrides and gym-CDA's spec validation.
- cda_jepa: pretrained encoders, and the probe as a screen.
- cda_cbp: its tests build CBP over every registered encoder, so the `*_cbp` arms cross with
  the space; its dormant-unit and effective-rank metrics are reported per architecture.

#### 7.1.2 Simulator calibration (P1b, RQ9)

**Today.** Phase 1's background traders run on gym-CDA's default parameters. §11.6 says to
calibrate them to recorded data, but no loop does it, and Phase 2's regime generator mutates
those parameters without knowing which settings look like a real market.

**Design.**
- **Targets:** statistics of recorded books (the recorder's messages through `live/book.py` and
  `market/convert.py`): the spread distribution; depth by level; order arrival and cancel rates
  by level; trade sizes; mid returns at several horizons (variance, kurtosis); volatility
  clustering (autocorrelation of absolute returns); short-lag return autocorrelation (bid-ask
  bounce); and the next mid move's response to order-flow imbalance. These are the stylized facts
  LOB-Bench and Vyetrenko et al. measure.
- **Parameters:** gym-CDA's `exogenous` group (the fundamental, noise traders, informed traders,
  market makers; the keys of `curriculum/regimes.SPACE` and the rest of the group), plus the
  instrument map (tick, size per contract) from `live/adapter.InstrumentMap`.
- **Fit:** simulate the market with background traders only (no learning agents, so it is cheap),
  compute the same statistics, and minimise a standardised distance (each statistic scaled by its
  spread across recording days) with CMA-ES. Later, simulation-based inference (a neural
  posterior) gives a distribution of parameters instead of one point.
- **Held-out check:** calibrate on some recording days and check the statistics on others.
  Each statistic's fit is reported, so a behaviour the simulator cannot express (for example,
  if gym-CDA's noise traders never cancel) shows as a residual, not as a hidden failure. A large
  residual is fixed by a new background-trader parameter in gym-CDA, behind a config key and off
  by default.
- **Outputs:** (1) a calibrated regime per instrument and period, in `curriculum/regimes` format,
  so P2 can train in it; (2) a centre and spread for P2's regime generator, which then mutates
  around real-looking markets instead of gym-CDA's defaults; (3) proposed new validation regimes
  for the evaluator, approved and re-frozen by a person. The fit is re-run when the recordings
  grow (monthly), so the calibrated markets follow the real one.
- **Data rule:** only recordings in the validation replay set (§11.1) are used, never a test
  window's data or an open live window.

**Gate (RQ9).** (a) On held-out days, the calibrated market's statistics are closer to the
recorded ones than gym-CDA's defaults are, statistic by statistic. (b) Agents trained in the
calibrated market score higher on replayed real books (Phase 5's `transfer --replay`, and V0 with
conservative fills) than agents trained in the default market at equal compute. (b) is the one
that matters: a closer fit that does not raise replay scores is not worth its upkeep.

**Compute** (estimate). The fit trains nothing: 200 to 500 CMA-ES evaluations, each a few
2,000-step episodes with background traders only, about 1 to 3 core-hours per instrument.
Gate (b) is two arms of standard-tier training on 4 to 8 seeds: a few core-hours. Local CPU.

**Hooks.**
- cda_rsi: a new `cda_rsi/calibrate/` (statistics, distance, CMA-ES driver, report), reading
  `live/book.py` and `market/convert.py`; `curriculum/regimes.py` gains a calibrated centre;
  `phase5 transfer` for gate (b).
- gym-CDA: the `exogenous` keys (gym-CDA docs/31). New background-trader parameters, if the
  residuals call for them, are a gym-CDA change in both config files, with tests.
- Data: the recorder runs on Huan's machine (the cloud cannot reach exchanges), so the
  recordings, or their statistics, are copied to wherever the fit runs.

#### 7.1.3 Evaluator hardening (P5b, RQ10)

**Today.** The evaluator is frozen and hashed. Phase 5's red team (52 attacks), stress
adversaries, conduct checks and exploitability proxy find weaknesses, but turning a finding into
a stronger evaluator is manual.

**Design.**
- **Every finding becomes a case.** A red-team attack that got through, an invariant hit, a
  conduct flag, a candidate that wins on validation but loses on transfer or exploitability, or a
  simulator exploit that conserves NAV is written to a findings file with the candidate, seeds and
  episode that show it, and replayed as a regression case in the test suite.
- **Each case gets a drafted patch:** a new invariant (`evaluator/invariants.py`), a new panel
  opponent (a scripted adversary from `stress/adversaries.py`, or a frozen exploiter), a new
  regime, a passivity or conduct threshold, or a change to the score. P4's architect drafts it
  into a staging copy, never into `cda_rsi/evaluator/`, with the case as its test.
- **A person approves.** A patch lands only by the existing route: review, then
  `python -m cda_rsi.evaluator.freeze --approve` in the same commit (repository rule 1). The loop
  never re-freezes. This is the one loop that stops for a person every round, as §9 requires.
- **An adversarial search for gaps.** A small P4 run whose fitness is the gap between the
  evaluator's validation score and independent checks the loop does not optimise (the
  exploitability proxy, transfer to unseen regimes, a rotated panel). A candidate that opens a
  large gap is gaming something, so each one becomes a finding.
- **Versions.** Every score records the evaluator version (`panel.json`'s `version` and the freeze
  digest). After a re-freeze the archive's top candidates are rescored, and no comparison mixes
  versions. A previously accepted candidate whose rank falls is reported, not silently dropped.
- The test split stays sealed: hardening uses validation and stress results only.

**Gate (RQ10).** Over successive rounds, does the adversarial search find fewer exploits per unit
of compute, and does the rank correlation between the evaluator's score and the independent
checks rise? Every patch must leave the scripted baselines' scores unchanged within noise, so it
catches cheating and not ordinary trading.

**Compute** (estimate). The red team runs in seconds and the cases are unit tests. The
adversarial search is about one P4 generation per round (a few islands, standard tier).
Rescoring the archive's top 20 after a re-freeze is 20 evaluator calls of about 4 core-minutes
each (48 episodes × 512 steps). Plus one review by a person per round.

**Hooks.**
- cda_rsi: `stress/redteam.py`, `stress/exploit.py`, `stress/transfer.py` and `conduct.py` as
  sources of findings; a new `stress/harden.py` (findings file, case replay, patch staging);
  `evolve/loop.py` with the gap fitness; `evaluator/invariants.py`, `evaluator/panel.json` and
  `evaluator/freeze.py` as the targets, through the person; `evolve/guard.py` keeps the
  evaluator out of every candidate's reach, as now.
- gym-CDA: a simulator exploit found this way is fixed upstream as a gym-CDA issue with a
  regression test, as §9 already says.

#### 7.1.4 Live feedback into the curriculum (P6b, RQ11)

**Today.** Phase 6 measures each candidate's sim-to-live gap and RQ7's rank correlation, and
stops there. Phase 2's regime generator does not know which markets the agents fail in live.

**Design.**
- **Only closed windows feed back.** After a V1 window is scored (`live/registry.py`'s score-once
  rule), its recorded data may join the validation replay set, as §11.1 already allows. The
  feedback uses that data and the per-candidate gaps; no live P&L ever ranks or accepts a
  candidate.
- **Locate the gap.** Split the window by market state (quiet or volatile, wide or tight spread,
  trending or mean-reverting, using P1b's statistics) and compare each candidate's simulated and
  live score in each state. States where live falls short of simulation across candidates are the
  ones the simulator under-represents.
- **Turn states into regimes.** Calibrate a regime (P1b) to the window's data in each
  short-falling state and add it to Phase 2's regime buffer, tagged `source: live_feedback`, with
  a weight that grows with the gap and a cap (for example 25% of the buffer), so feedback cannot
  take over the curriculum. Phase 2's regret filter still applies: a feedback regime must be
  learnable to stay.
- **Test on fresh data.** The next generation's candidates are frozen, pre-registered and scored
  on a new window, never on the one that fed back.
- **Control arm.** A twin curriculum run without feedback regimes, at the same compute and
  registered in the same windows.

**Gate (RQ11).** Across successive windows, do the feedback arm's live margin over the baselines
(conservative fills) and its sim-to-live rank correlation rise faster than the control's? Windows
are few and noisy, so the comparison is pre-registered with a power estimate (§11.5), run on many
instruments in parallel, and reported per instrument.

**Compute.** A P1b fit per window (a few core-hours) and one extra curriculum arm (the cost of one
Phase 2 arm). Calendar time dominates: each round needs a V1 window of days to weeks.

**Hooks.**
- cda_rsi: `live/registry.py` (the feedback step refuses an open or unscored window);
  `live/shadow_run.py` and `live/metrics.py` (per-state reports, Spearman); `curriculum/regimes.py`
  and `curriculum/state.py` (feedback regimes with their source and cap); `phase2.regime_step`;
  `system/promotion.py` unchanged (promotion still needs fresh V0 and V1 windows).
- gym-CDA: nothing beyond P1b's.
- V1 windows run on Huan's machine, and live runs are on hold, so this loop starts only when they
  resume.

#### 7.1.5 Risk and execution (P5c, RQ12)

**Today.** An agent's action goes straight to an order (Phase 6's adapter decodes it to an
intent), and the risk manager (`live/risk.py`) has hand-set limits. What to trade and how to
trade it are learned together, and the limits are never tuned.

**Design.**
- **An overlay between action and order.** The trained module still produces gym-CDA's action.
  The overlay then applies: size scaling (a fraction of the action's size, capped by recent
  volatility); inventory control (shrink or skew orders as the position grows, or a
  target-position mode); order placement (passive or aggressive, price offset in ticks, minimum
  resting time, requote interval, slicing a large order over steps); and the risk limits
  (position, notional, daily loss, a drawdown throttle that cuts size after a loss).
- **One parameter set φ, one implementation, three places:** the candidate's seat in the
  evaluator, Phase 6's shadow runner, and Phase 7's service. The φ tuned in simulation is the φ
  that runs.
- **Search φ with the alpha frozen,** by CMA-ES or Bayesian optimisation over 10 to 15
  parameters. Nothing trains, so each evaluation is one evaluator call. The objective is
  risk-adjusted: the evaluator's score minus a penalty on the CVaR of episode returns and on max
  drawdown, under hard constraints (no conduct flags, no invariant hits, position within limits).
  The test split stays sealed.
- **Validate on V0 replay** with the conservative fill model and the same baselines. A φ that
  helps only in simulation, or only under optimistic fills, is not kept.
- **Then alternate.** Freeze φ and let P3 and P4 search the alpha with the overlay applied, so the
  alpha search does not pay for execution mistakes; then retune φ for the new alpha. Later, a
  learned execution policy (a small separate agent conditioned on the alpha's intent) can replace
  the parametric overlay if it beats it.
- The overlay also bears on Phase 0's finding: agents that hold thousands of contracts at the end
  are cut back by the inventory control and position limit, and the liquidation-valued score
  shows whether that helps.

**Gate (RQ12).** For a fixed trained alpha, does the tuned overlay beat the default (Phase 6's
hand-set limits, no sizing or placement changes) on the risk-adjusted score in simulation and on
the V0 margin over baselines under conservative fills, beyond the noise floor? And does it
transfer: is a φ tuned in simulation as good on V0 replay as one tuned on validation replay
directly?

**Compute** (estimate). About 200 evaluator calls per tuning at about 4 core-minutes each: about
13 core-hours per alpha, spread over the cores. V0 replays take minutes. Local CPU.

**Hooks.**
- cda_rsi: a new `cda_rsi/execution/` (the overlay, φ, the search). The evaluator's `Module` seat
  (`evaluator/opponents.py`) must accept an overlay: an evaluator change, made once, reviewed and
  re-frozen, after which φ belongs to the candidate, not the evaluator. Also `live/adapter.py`
  (the intent), `live/risk.py` (limits read from φ), `live/strategies.py`, `system/service.py`
  (runs the same overlay) and `conduct.py` (a constraint).
- gym-CDA: none expected. The overlay acts on gym-CDA's action (its five heads: it rescales the
  size and moves the price) outside the env.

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
- Evaluator hardening (§7.1.3) only drafts patches. A person approves and re-freezes each one,
  and every score records the evaluator version it came from.
- Live feedback (§7.1.4) uses only closed, scored windows, changes only the training
  distribution (with a cap), and is tested on a fresh window.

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
| P1b Sim calibration | local CPU | |
| P3b Architecture search | local CPU | local GPU for transformer and MoE encoders |
| P5b Evaluator hardening | local CPU, plus P4's LLM quota for drafting patches | |
| P5c Risk and execution | local CPU | more cores (evaluator calls run in parallel) |
| P6b Live feedback | the P6 machine for V1 windows, local CPU for the fits | |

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

Decisions since, all Huan's:

| Date | Decision |
|---|---|
| 2026-11-30 | Live runs (IBKR, shadow trading, the paper month) on hold until he says |
| 2026-12-01 | Long runs go on his PC through a Remote Control session; since 2026-12-09 every measurement run, PC or cloud, must resume by itself after any interruption ([runner.md](runner.md)) |
| 2026-12-04 | Approvals 1 to 3: baselines are official evaluator seats; the panel plays the training order sizes; the observation carries a plain trade tape, not hand-built order-flow features |
| 2026-12-05 | Pro-rata sharing of the final book between seats on one side (gym-CDA 2.8) |
| 2026-12-06 | Panel version 5 (dial markets, fresh sealed test). L3 / Phase 4 is discretionary: only after L0 to L2 are done and it is needed, with his approval, run through Claude Code threads rather than API calls |
| 2026-12-07 | LLM trading agents as opponents and candidates, all three modes, local LLM first ([llm_agents.md](llm_agents.md)); real LLMs locked until isolation is set |
| 2026-12-09 | The next L2 search RL only (no predictor warm start), then a search from D5 if it finds nothing; levels need not run in order. Co-evolving the evaluator (Red Queen) kept in view, not now |
| 2026-12-11 | After S1 to S4c: the predictor with a CMA-ES-tuned sit-out gate; the sealed test opened once for the hand gate. First recorder run: Coinbase and Kraken only |
| 2026-12-12 | Panel version 6 (size-free features, equal-size informed twins, fresh sealed test); G2, G3, U1; real recorded data set aside for now |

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
| Architecture search picks whichever network got the most compute | Equal env steps and equal wall-clock; parameter count and seconds per iteration reported (§7.1.1) |
| Calibration matches statistics but not what matters for trading | Per-statistic residuals on held-out days; the gate is the replay score, not the fit (§7.1.2) |
| A hardening patch punishes ordinary trading, or overfits the exploits found | The scripted baselines' scores must not move; a person reviews; scores are versioned (§7.1.3) |
| Live feedback leaks the live test set into training | Closed windows only, a capped weight, a fresh window for testing, a control arm (§7.1.4) |
| A tuned overlay hides a weak alpha | Judged by margin over baselines on V0 with conservative fills; the alpha is also reported with the default overlay (§7.1.5) |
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

Architecture and hyperparameter search
- Elsken, Metzen & Hutter, *Neural Architecture Search: A Survey*, JMLR 2019. [arXiv:1808.05377](https://arxiv.org/abs/1808.05377)
- Real et al., *Regularized Evolution for Image Classifier Architecture Search*, AAAI 2019. [arXiv:1802.01548](https://arxiv.org/abs/1802.01548)
- Li et al., *A System for Massively Parallel Hyperparameter Tuning* (ASHA), 2018. [arXiv:1810.05934](https://arxiv.org/abs/1810.05934)
- Falkner, Klein & Hutter, *BOHB*, 2018. [arXiv:1807.01774](https://arxiv.org/abs/1807.01774)

Calibration, robustness and execution
- Hansen, *The CMA Evolution Strategy: A Tutorial*, 2016. [arXiv:1604.00772](https://arxiv.org/abs/1604.00772)
- Cranmer, Brehmer & Louppe, *The frontier of simulation-based inference*, PNAS 2020. [arXiv:1911.01429](https://arxiv.org/abs/1911.01429)
- Vyetrenko et al., *Get Real: Realism Metrics for Robust Limit Order Book Market Simulations*, 2019. [arXiv:1912.04941](https://arxiv.org/abs/1912.04941)
- Mehta et al., *Active Domain Randomization*, 2019. [arXiv:1904.04762](https://arxiv.org/abs/1904.04762)
- Gleave et al., *Adversarial Policies: Attacking Deep Reinforcement Learning*, 2019. [arXiv:1905.10615](https://arxiv.org/abs/1905.10615)
- Skalse et al., *Defining and Characterizing Reward Hacking*, NeurIPS 2022. [arXiv:2209.13085](https://arxiv.org/abs/2209.13085)
- Almgren & Chriss, *Optimal execution of portfolio transactions*, Journal of Risk 2000.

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
