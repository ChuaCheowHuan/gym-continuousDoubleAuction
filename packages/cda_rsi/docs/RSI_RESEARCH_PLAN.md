# Research plan: recursive self-improvement for order-book trading agents

Status: draft for review, 2026-11-30. Scope: research, not live trading.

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
| **L0 Policy** | network weights | PPO, inside a league | gym-CDA `train`, league callback | PPO; AlphaStar league |
| **L1 Curriculum** | opponent pool, market regimes, information process | a population/curriculum manager | gym-CDA league, `market_variety` | PSRO, POET, PAIRED, MAESTRO |
| **L2 Learner** | loss, update rule, optimiser, hyperparameters, plasticity | meta-learning / PBT | cda_disco_rl, cda_cbp | LPG, DiscoRL, OPEN, PBT, CBP |
| **L3 Code** | features, encoder, reward shaping, extensions, and the improver's own prompts and selection rules | an LLM-driven evolutionary coder | gym-CDA extension API, cda_jepa | AlphaEvolve, Darwin Gödel Machine, Huxley-Gödel Machine, ADAS, STOP |

L3 editing its own proposer is the recursive step. L0 to L2 are self-improvement in the weaker,
well-studied sense, and they are the baselines L3 must beat.

**Why order books.** A limit order book gives a dense, structured, adversarial signal (queue
position, depth, flow) where small edges compound, outcomes are measurable to the cent (gym-CDA
checks NAV conservation every episode), and opponents adapt. That makes it a good test of whether
improvement is real or only relative to a weak field.

## 3. Research questions

- **RQ1 Baseline dynamics.** Against a fixed held-out panel, does today's league improve
  monotonically, plateau or cycle? (Needed to know what "improvement" means before automating it.)
- **RQ2 Open-ended curriculum.** Does generating markets and opponents (L1) produce agents that
  do better on *held-out* regimes and on replayed real order-book data than a fixed league?
- **RQ3 Learned learners.** Can a learner tuned or meta-learned in this domain (L2) beat PPO plus
  the best cda_disco_rl components per unit of compute?
- **RQ4 Code self-modification.** Can an LLM code-evolution loop (L3) find feature, encoder and
  reward changes that beat L0 to L2, and does letting it edit its own search procedure raise the
  *rate* of improvement, not only the level?
- **RQ5 Failure modes.** Where does the loop cheat (evaluator hacking, passivity, exploiting a
  simulator bug, overfitting the panel), and which safeguards are necessary and sufficient?
- **RQ6 Representation and plasticity.** Do JEPA order-book representations and Continual Backprop
  keep a long-lived population learning across many generations?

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
| **P3 L2 learner** | PBT over PPO and cda_disco_rl/cda_cbp switches; then a learned optimiser or in-domain meta-learned update rule | RQ3: best learner vs tuned PPO at equal compute |
| **P4 L3 code evolution** | LLM proposer that writes extension diffs (features, encoders, reward shaping), AlphaEvolve-style islands with an archive; then let it edit its own prompts, mutation operators and parent selection (DGM / HGM) | RQ4: improvement level and rate, with and without self-editing |
| **P5 Stress and transfer** | Red-team the loop (RQ5); test the best agents on replayed real order books and unseen regimes | Failure-mode catalogue; transfer results; what to publish |

Indicative effort for one researcher with agent help: P0 2 weeks, P1 3 to 4 weeks, P2 4 weeks,
P3 4 weeks, P4 6 weeks, P5 3 weeks. P1 can run in parallel with P0.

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
  real data. Nothing in this plan places live orders.

## 10. Compute

gym-CDA samples at about 90 to 110 env steps per second per CPU core, and sampling is over 90% of
training time ([00](https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction/blob/master/docs/00_getting_started.md)).
So the loop is CPU-bound, and the plan is built around a cheap screen and a small config:

| Tier | Config | Rough cost per candidate per seed |
|---|---|---|
| Screen | probe harness on a frozen encoder, or 4 agents, 512-step episodes, a few iterations | minutes |
| Standard | 4 agents, 512-step episodes, 30 iterations (the cda_disco_rl comparison size, about 61k steps) | about 10 core-minutes (estimate) |
| Full | 8 agents, 4,096-step episodes, 16+ iterations (the shipped default) | about 45 core-minutes |

Successive halving moves only the top candidates up a tier. If the budget allows only one
workstation, P4's population stays small (tens of candidates per generation). A JAX port of the
book (as JAX-LOB does on GPU) would raise throughput by orders of magnitude, but it is a large,
separate project; it is listed as an option, not a dependency.

## 11. Assumptions (please confirm or correct)

1. **Compute:** one multi-core workstation or a few cloud CPU machines; a GPU is optional.
2. **LLMs in the loop:** yes, from P4 only, through an API (for example Claude), with a cost cap
   per generation. P0 to P3 need no LLM, so the plan stands if the answer is no.
3. **Data:** synthetic market first; real data only as free samples (LOBSTER sample files, public
   crypto feeds) for replay and probes.
4. **Goal:** research findings and a reusable loop, not a production strategy.

## 12. Risks

| Risk | Mitigation |
|---|---|
| Gains are within seed noise (as in cda_disco_rl's 30-iteration comparison) | P0 measures the noise floor first; spend compute on seeds before candidates |
| The loop learns to exploit the simulator, not to trade | Invariants, red-teaming in P5, replay data as an outside check |
| Synthetic markets do not transfer to real books | Information process (P1) and replay mode; report transfer honestly, including when it fails |
| L3 cost grows without gains | Fixed budget per generation; stop rule when rating-per-compute stops rising for N generations |
| Too slow to iterate | Multi-fidelity screening; probe harness as a reward-free proxy; optional JAX port |

## 13. Key references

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
