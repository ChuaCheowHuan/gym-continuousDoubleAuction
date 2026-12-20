# Dynamic MARL and RSI: design notes

Dec 18, 2026 · @Chua Cheow Huan

Answers to six questions about the [Clean-slate plan](superseded-plans/Self-play%20RSI%20design.md), under one principle: every part of the design, the RL and the RSI included, should be as dynamic as possible, and concepts from the [top-cited papers](Top-cited%20papers%20by%20design%20domain.md) may be split and recombined rather than used whole. Marks: (read) = from the repository, the plans or the paper list; (inferred) = my reasoning, to be checked.

**In brief.** Edge cannot come from market makers alone. Someone must lose, and among identical profit seekers no one does. But the outside input can shrink to almost nothing: spread information across the agents instead of handing it out, and make need a sampled trait of each agent instead of a scripted trader. RL agents can learn market making, given limit-order actions, someone who crosses the spread, and inventory risk. Nothing requires agents to share an algorithm, network, config or action design. Each of these can be a gene in a per-lineage genome that the RSI loops evolve. Today's code allows only part of that: one run trains one algorithm and one encoder. The RSI levels are nested loops on different time scales, so they can run at the same time. The plans switch them on in sequence only because an outer loop judged on noise fits luck. Section 6 recombines the 19 research fields into twelve designs. The judge may evolve too, but only against ground truth that does not move (see the Clean-slate plan, Appendix A, question 1).

---

## 1. Can the edge come from market-making agents instead of the environment?

**Not entirely, and here is why.** A market maker earns the spread from whoever crosses it. If every agent wants only profit, shares the same information and knows the others do too, then any trade one agent offers tells the other it is a bad deal. This is the no-trade theorem (Milgrom and Stokey). Learners in that market end up quiet, as cda_rsi's S2 population did at about 1 trade per episode (read). Market makers can still trade with each other, but what one gains another loses. Fees make the total negative, so a market of makers alone carries no lasting edge. The price also has nothing to anchor it: with no value anywhere, it becomes a guess about the other agents' guesses. Reading others' intent is still worth learning; the Clean-slate plan, Appendix A, question 2, keeps it with an anchor.

Edge needs two things, and they are separate:

| Ingredient | What it does | Must it come from outside the agents? |
|---|---|---|
| **Information**: someone knows more than someone else about what the asset is worth | Creates informed flow, which makers must price in (Glosten-Milgrom) and which the tape leaks (Kyle) | Some randomness must be drawn by the environment, but no agent needs to be "the informed one" (below) |
| **Need**: someone must trade for reasons other than profit | Pays makers and informed traders; keeps the market from going quiet | It can be a sampled trait of each learning agent rather than a scripted trader |

**How far the outside input can shrink.** The Clean-slate plan already removes scripted traders. It keeps a scripted hidden value that agents see through signals of sampled quality (read, decision 1). Three steps take it further, and each one is still pure RL:

1. **Dispersed common value instead of a central signal.** The asset settles at the sum, or average, of private draws that each agent gets at reset. Nobody sees the value; each agent holds one piece. This comes from mechanism design (linked and common values, field 15) and from Kyle's model (field 6). Information now exists only inside the agents, and the edge goes to whoever reads the others' pieces from the book and the tape. The environment still draws random numbers, but it plays no informed trader and favours no seat. (inferred)
2. **Need as agent traits.** Each agent samples a risk aversion, an inventory limit, a horizon, a cash need and a target position by a deadline. These live in its own reward or constraints. Field 9's distributional critic with a CVaR objective makes risk appetite a real preference, not a penalty. Agents with different risk appetites have reasons to trade with each other even when they agree on value. (inferred)
3. **Edge from skill differences.** A league always holds agents at different skill levels: snapshots, newcomers, exploiters. The stronger agents take edge from the weaker ones. This edge is real but temporary: it shrinks as the weaker agents learn, while information and liquidity edges persist (Clean-slate plan, Appendix A, question 3). It is useful for training and must not be counted as the candidate's edge. That is why the plan judges against held-out populations. (read, plan section 3)

What cannot be removed: some exogenous randomness, either a value to discover or a need to be met. Without it, no agent can earn after fees in the long run, whatever its algorithm. In return, the edge stops depending on traders the designer wrote. It depends only on how much random information and need the environment draws, which is one setting to vary and hold out.

## 2. Can RL agents learn market making?

**Yes, given four conditions.** Market making learned with RL in simulated order books is well documented (read, field 6). The plan itself expects makers to emerge from training (read).

| Condition | Why | State in gym-CDA today |
|---|---|---|
| Limit-order actions: quote a bid and an ask, with size, and modify and cancel them | A maker posts liquidity; market-order-only agents cannot | gym-CDA has limit, modify and cancel, own-book slots, FIFO and pro-rata matching (read). cda_rsi's `rsi_takeonly` masks limit orders out (read), so a design that wants makers must not use it |
| Someone who crosses the spread | No takers, no spread income | Supplied by need-driven agents and informed takers (section 1) |
| Inventory risk the maker feels | Without it, a maker drifts into the huge one-sided positions seen in Stage 1 (read) | A per-agent risk trait, flat by episode end, or a target-position cap |
| Fees that reward resting orders, optional | Maker rebates speed up the emergence of makers | `maker_fee_bps` and `taker_fee_bps`, also varied per episode through `market_variety` (read) |

**How to tell it emerged** (a census measure, not a reward): the share of time an agent quotes both sides, its spread capture per contract, how fast its inventory reverts to zero, and its fill ratio. A maker that emerged scores high on all four. A good action design helps: a maker action (bid offset, ask offset, size) is easier to learn than nine order categories. Section 3 makes the action design itself a gene.

## 3. Must every agent use the same algorithm, network or config?

**No.** Sameness is a convenience, not a requirement, and diversity is a strength here. A population that varies collapses and cycles less (fields 1 and 7). It is more realistic, since real markets mix many kinds of trader. And it makes the candidate face opponents unlike itself.

Everything below can differ from agent to agent and change over time:

| Gene | Possible values (examples) | Source field |
|---|---|---|
| Algorithm | PPO, MAPPO, IMPALA or APPO, SAC, evolution strategies (CMA-ES), a meta-learned rule (DiscoRL) | 1, 5, 8 |
| Network | MLP, signature features, PatchTST-style patches, a multiscale encoder, a graph network over book levels, a small recurrent core | 2, 10, 18, 19 |
| Plasticity | none, continual backprop, ReDo, Hare and Tortoise resets, EWC | 5 |
| Critic | per-agent, a training-only central critic, a graph critic over agents, a distributional critic | 1, 9, 18 |
| Observation | full book, top of book only, tape on or off, delayed views (latency), signal access | 6, 11 |
| Action design | order categories, maker quotes (bid and ask offsets), target position, take-only | 6 |
| Reward and traits | risk aversion, CVaR weight, deadline, inventory limit, discount | 9, 12 |
| Hyperparameters | learning rate, entropy, batch size, clip | 4 |

**What today's code allows** (read: `docs/32_algorithms.md` §4 and the train config):

- One training run trains with **one algorithm and one encoder** for all its trainable agents.
- Agents from runs with different algorithms or encoders can share a market as **frozen opponents**. cda_rsi's `rsi_curriculum` already does this.
- Inheriting weights (`init_weights_from`) works only within the same module class, so two lineages with different networks cannot simply swap weights.

**Three ways to get learning heterogeneity**, from cheapest to most general:

1. **Rotation:** train one group while the others are frozen, then rotate, as PSRO's best-response step does. It works with today's code, but only one group learns at a time.
2. **One network conditioned on a type vector:** one shared network is told each agent's genes (the Clean-slate plan's choice 2, read). It is cheap, but the genes are inputs rather than real differences in algorithm or architecture.
3. **Separate learners in one loop:** each group has its own update function, all stepping the same batch of markets. This is natural in JAX, where each population's update can be vectorised across many markets. It is the main reason the JAX route matters for this principle. (inferred)

**Crossover between different genomes** needs distillation, not weight copying. Field 5's self-distillation and policy distillation (kickstarting) let a newcomer with a different network learn from a stronger parent's actions, then keep training on its own. (inferred)

## 4. Can the elements be mixed and matched?

Yes. The design move is to treat a lineage's full configuration as a **genome**, and to let the RSI loops search over genomes rather than over one model's settings. Three rules make it work in practice:

- **The search is counted once.** If every gene is free, each combination is a new arm, and the statistics drown. So the whole evolutionary search counts as one arm in the ledger, and only its pre-registered output (the best lineage, picked by a fixed rule) is tested. Field 3 supplies the tools: e-values for valid early stopping, and Benjamini-Yekutieli to choose which lineages to trust.
- **Diversity is kept on purpose.** Quality-diversity search (MAP-Elites, field 7) keeps the best lineage in each behaviour cell, such as maker, informed taker or patient executor, instead of only the best overall. This guarantees role diversity rather than hoping for it, and the behaviour census gives the cells.
- **The judge is not a gene** (section 6, last row).

## 5. The RSI levels and loops, and whether they must run in sequence

**The levels** (read: cda_rsi `docs/RSI_RESEARCH_PLAN.md` §2):

| Level | What changes | How, in the Clean-slate plan | Time scale |
|---|---|---|---|
| L0 Policy | network weights | RL in self-play (Stages 2 to 4) | every gradient step |
| L1 Curriculum | opponent pool, market rules, the information process | snapshot pool, PSRO mixing, regime generator, randomized market rules (Stages 4 and 5) | every episode or every few iterations |
| L2 Learner | the algorithm, its loss, its hyperparameters, its plasticity | population-based tuning (Stage 5); DiscoRL parked | every few dozen iterations |
| L3 Code | features, rewards, new algorithms, and the improver's own rules | an LLM evolutionary coder | **locked** under your rule |

Only L3 is recursive in the strict sense, because it can change the improver itself. L0 to L2 improve the system, but under a fixed judge and fixed improvement rules. Note that the MARL plan numbers the levels differently (it calls population-based training L1), so read the plans side by side with care.

**Must they run in sequence? No.** They are nested loops on different time scales, and they are designed to run at the same time. Population-based training runs while the population trains (that is its point), and a curriculum changes markets while the agents learn. The plans switch the loops on one after another for a different reason: **an outer loop can only optimise what its judge can measure**. Every outer loop so far was judged on edges smaller than the noise (U1 at p 0.013 against 0.01, S4c at +0.0292% against +0.03%, read), so it fitted luck.

**A dynamic alternative.** Run all levels from the start, but let each outer loop act only as fast as its judge can tell variants apart:

- L1 and L2 decisions use anytime-valid tests (e-values, field 3), which say "not yet" when the evidence is thin and allow stopping as soon as it is clear.
- Each loop's rate of change is tied to the judge's power. Slow outer loops and fast inner loops is the standard two-timescale arrangement (inferred).
- Gates stay, but they are triggered by evidence rather than by calendar: a loop speeds up once its judge can see differences.

## 6. Twelve designs recombined from the 19 fields

Each row combines parts of several fields. None uses a concept whole for its own sake.

| # | Design | Parts combined (field) | What it gives |
|---|---|---|---|
| 1 | **Dispersed-information market** | Common and linked values (15) + Kyle (6) + Glosten-Milgrom spread test (6) + zero-intelligence floor (6) | Information exists only inside the agents; edge means aggregating others' pieces from the tape; no designer-written informed trader (section 1) |
| 2 | **Trait-sampled need** | Distributional critic with CVaR (9) + linked private values (15) + Almgren-Chriss deadlines (6) | Reasons to trade come from preferences the agents hold, not from scripted flow |
| 3 | **Genome evolution with valid statistics** | Population-based training (4) + archive parent selection from the Darwin Gödel Machine (4) + Optuna-style pruning (4) + e-values (3) + Benjamini-Yekutieli (3) | Algorithms, networks, rewards and hyperparameters all evolve; the search is counted once |
| 4 | **Quality-diversity league** | MAP-Elites and novelty search (7) + PFSP win-rate sampling + PSRO meta-solver (1) + weight-space embeddings of policies (18) | Guarantees makers, takers and executors coexist; diversity becomes a collapse alarm |
| 5 | **Crossover by distillation** | Self-distillation and policy distillation (5) + genome evolution (row 3) | Lineages with different networks can inherit skill from each other |
| 6 | **Open-ended market generator** | POET and PAIRED (7) + Absolute Zero's proposer paid for learnable difficulty (1) + SFL learnability (7) + automatic domain randomization (7) + mechanism-design rule sets (15) + realism bands as constraints (6, 10) | A proposer agent invents market rules and regimes at the edge of the agents' ability, kept realistic by LOB-Bench and stylized-fact checks |
| 7 | **Plasticity as a gene** | Continual backprop, ReDo, Hare and Tortoise (5) + EWC (5), each an allele | Each lineage gets the plasticity its non-stationary opponents demand, chosen by evolution, not by hand |
| 8 | **Graph central critic** | MAPPO (1) + graph network over agents (18) + a separate baseline per agent type (1) | One critic that handles a changing number and mix of agent types |
| 9 | **Meta-learned adaptation** | DiscoRL and learned update rules (8) + XLand-style sampled rule sets (8) + leave-one-market-type-out split (8) | Agents that adapt within an episode to market rules they never trained on |
| 10 | **Representation menu** | Signatures, jump-aware (10) + PatchTST patching (19) + multiscale encoder (19) + graph over book levels (18) | Several input designs as alleles; the probe ranks them before any long RL run |
| 11 | **GPU population engine** | JAX-LOB and JaxMARL-HFT (11) + Kinetix and XLand procedural environments (7, 8) + vectorised per-population updates | The compute that makes rows 3 to 9 affordable on one PC; WSL2 Docker GPU was verified on the RTX 4060 on 2026-12-18 (read) |
| 12 | **A fixed, layered judge** | Held-out populations + a fresh main exploiter (1, 17) + doubly robust off-policy pre-screen (12) + worst-regime scoring (17) + causal ablations with gym-CDA as known-truth testbed (14) + sparse-autoencoder leak checks (16) + a conformal no-trade rule (3) + profit accounting | Everything above may change; the judge may not, except as a Red Queen refresh validated against fixed ground truth (oracle edge, the sealed test) |

**Where dynamism stops.** The judge (row 12) stays fixed within a family of experiments, and the sealed test is opened once. A judge that moves with the agents can drift with them, and then it can no longer tell real improvement from an agent learning the judge. If the judge must evolve, a meta-judge decides whether the new judge ranks better against fixed ground truth before it is adopted (field 4's meta-judge idea).

**L3 stays locked.** Under your rule, LLM-proposed code (AlphaEvolve, FunSearch, Eureka for rewards, a written playbook as in ACE) waits until L0 to L2 are done and you approve. It would slot in as the outermost loop of row 3, proposing new genes rather than only recombining old ones.

## 7. Costs and risks of "as dynamic as possible"

- **Attribution.** With every gene free, a result cannot say why it worked. Fix: ablate the winner's largest genes one at a time after the search (field 19's "ablate the largest component"), and test only the search's pre-registered output.
- **Statistical power.** Each free gene widens the search, and the ledger's bar rises with it. Counting the search once (section 4) is the remedy; without it, more dynamism makes a small edge harder, not easier, to prove.
- **Non-stationarity.** Every agent's market changes as everyone else learns, and the outer loops move the target again. Plasticity genes (row 7) and the forgetting guard help, but evaluation must use frozen snapshots.
- **Compute.** A heterogeneous, evolving population is the most expensive design here. On one PC with an 8 GB GPU it is realistic only on the JAX route (row 11), and even then with small populations (inferred).
- **Simulator-only edge.** The more the market is invented (row 6), the more an edge can be a quirk of the inventions. Realism bands as hard constraints on the generator, held-out market variants, and the optional real-data check (now possible from IBKR recordings through cda_rsi's orderflow_rec converter, read) are the guards.

## 8. What this would change in the Clean-slate plan

| Clean-slate plan today | With these notes |
|---|---|
| A scripted hidden value, seen through signals of sampled quality | Option: a dispersed common value (row 1), so information exists only in the agents |
| One shared network told each agent's settings | That remains the cheap default; with JAX, separate learners per group and genome evolution (rows 3 and 5) |
| Population-based tuning and a curriculum in Stage 5 | Genome evolution and the market generator from Stage 2, under anytime-valid judging (section 5) |
| Roles expected to emerge, checked by the census | Roles also maintained by quality-diversity (row 4) |
| Target-position actions for everyone | Action design as a gene: target position for takers, quote actions for makers |
| Stages switched on in sequence | All levels running, each outer loop paced by its judge's power |

These are options, not decisions. Each changes the plan's settled Dec 16 decisions, so each needs your call before any of it is built. On Dec 18 they were folded into the Clean-slate plan and settled as decisions 8 to 15; that plan was then restructured into a design (levels and loops) and a build plan (stages), with a start-simple principle that places each option on a ladder.
