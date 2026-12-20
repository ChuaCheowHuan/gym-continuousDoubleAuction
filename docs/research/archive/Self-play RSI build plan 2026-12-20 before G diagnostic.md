# Self-play RSI build plan

Dec 16, 2026; restructured and split from the Clean-slate plan on Dec 18, 2026 · @Chua Cheow Huan

This is the build plan for the [self-play RSI design](Self-play%20RSI%20design%202026-12-20%20before%20G%20diagnostic.md). It is described in stages (P15): what gets built when, which of the design's loops each stage switches on, and how each stage is passed. It also holds the risks, what carries over from earlier work, and the decision record. Principles P1 to P16 are in the design's section 1. It is a plan only: nothing is built, nothing runs on the PC, and building any stage waits on your go.

Marks: (read) from the repository or a cited page; (inferred) my own reasoning or arithmetic, to be checked; (gk) from general knowledge.

## 1. The stages

Stages are the build schedule. Each stage builds parts of the core, switches on the loops listed, and closes with one pre-registered primary test, a budget for L3 candidates and a kill rule. Nothing beyond the core is built until L3 research proposes it and you pick it (decision 24). Every PC run resumes on its own after an interruption and starts only on your go.

| Stage | What is built and run | Loops switched on | If it fails | Pass | PC hours (estimate) |
| --- | --- | --- | --- | --- | --- |
| 0. Desk work | Write the principles into tests: profit accounting, known-truth markets and the anchor set, the held-out population protocol, the census, the probes and alarms, the core loops' rules, the research question for each probe failure, the budgets, the e-value pacing rule, the search-counted-once rule, each stage's primary test and a power calculation | None | Not a gate | All written before any code runs | 0 |
| 1a. Profile | Profile one gym-CDA run: where does the time go (book, agent handling and RLlib, or network training)? | None | Speed up the book on CPU (Cython or Numba) if it dominates | A per-sample time and a projected hours-per-stage table | 1 to 2 |
| 1b. Build the core in JAX (decision 25) | The core market in JAX: central-signal value process, trait rewards, random agents, retail fees, the target-plus-quote action, fixed seats, the shared MLP and the PPO loop, all instruments. The JAX book is checked fill for fill against gym-CDA's, which is kept unchanged | L0.1 (tier 0); L2.0 for fixes | Fix before training | Accounting sums to zero; an agent told the value profits; a random agent loses about the fees; the training loop reproduces the told-value agent's earnings | 3 to 6, plus 1 to 2 weeks of building |
| 2. A market that trades | PPO learners from scratch | L0.1; the market sampler; L1.1 fixed curriculum (tiers 1 and 2) | Core fixes (pressure to trade, trait spread, random share), then up to 2 L3 candidates | Agents under pressure finish at least 95% of targets at a falling cost; inventories bounded; trades above the floor; stylized facts in bands; the census finds makers, informed and need-driven traders | 10 to 15 |
| 3. One candidate learns | The candidate trains against frozen populations from Stage 2 | As in Stage 2; L2.1 gate search if Probe 3 points to learning settings; L2.2 once the gate passes | Probes 1 to 3 pick the fix; core fixes first, then up to 3 L3 candidates (#370's encoder comparison if Probe 2 fails and research names encoders) | The refined gate passes; then the candidate earns after fees against held-out populations on 5 of 6 seeds, paired, at the decision 19 bar | 8 to 15 |
| 4. Full league | All agents learn; a snapshot pool; one main exploiter; a no-league control | L1.2 snapshot pool (uniform); L1.3 exploiter; L2.2 across the league | Core fixes (larger pool, more exploiters), then up to 3 L3 candidates | Beats the control against held-out populations; keeps 70% of edge against a fresh exploiter; bands hold; the census still finds all three behaviours | 15 to 25 |
| 5. Improve the league | Longer L2.2 tuning across the population; the first panel refresh if the panel has saturated | L2.2; J.1 (tiers 2 to 4) | L3 research for a new outer loop, only if the core loops stop improving | Beats the best earlier candidate against held-out populations by a pre-registered margin | 8 to 15 |
| 6. Sealed test | One primary test against sealed populations and held-out market variants | None: every loop frozen; only the anchor scores | None | Same bar as Stage 3 | 2 to 4 |

**Total.** About 50 to 80 PC hours if the core passes, and up to about 115 if many L3 candidates enter or the JAX port is triggered (inferred). Stage 1a replaces these estimates.

**The JAX stack (decision 25).** How actively each library is maintained has not been checked yet; that check happens at the trigger.

- **Market:** JaxMARL's API, with JAX-LOB ([paper](https://arxiv.org/abs/2308.13289v1)) and JaxMARL-HFT as references.
- **Training:** a PPO or MAPPO loop in the style of Mava, with market and learner on the GPU.
- **Self-play:** a snapshot pool on the GPU, with PSRO mixing between iterations.
- **Setup:** WSL2 on the PC. Docker GPU passthrough was verified on the RTX 4060 on Dec 18 (read).
- **Checks:**
  - the JAX book matches gym-CDA's fills exactly on test order sequences;
  - the JAX PPO reproduces the told-value agent's earnings before any counted run.

## 2. Risks

| Risk | Why it matters here | Guard |
| --- | --- | --- |
| **Edge that exists only in the simulator** | Self-play is the only data source | Held-out populations, held-out market variants, realism bands, the optional real-data check (P14) |
| **Profit from a simulator rule** | The Phase 0 mark exploit happened (read) | Profit accounting; the candidate's profit must trace to counterparties under pressure or with worse information |
| **Edge only against training partners** | Self-play populations co-adapt | Cross-play against held-out populations |
| **Edge a new opponent removes** | The league may not cover every response | Fresh main exploiter, 70% retention bar |
| **Edge from careless random agents** | Random flow hands out easy profit | Judged at low or zero random share; edge must not vanish as random share goes to zero |
| **A quiet or one-pattern market** | The no-trade theorem; S2 went quiet (read) | Need traits, the census, the trade floor; core fixes, then L3 research |
| **Edge too small to prove** | Every past outer loop failed this way (read) | Power calculation, a bar set relative to the best-informed agents, e-values |
| **Candidates fit luck** | Every candidate tried is another chance to fit noise, and open-ended research can propose without end | Each addition counted; one primary test; ties keep the core; a whole search counted once |
| **Adding the wrong thing** | A failure does not say which part failed | Diagnose before adding (the design's section 4) |
| **Adding too slowly or too fast** | Too slow wastes weeks; too fast loses attribution and power | Per-stage budgets; a report to you when a budget runs out |
| **Not knowing why something worked** | With many genes free, a result cannot explain itself | One addition at a time; ablate any winner's largest additions one at a time |
| **Non-stationarity and cycling** | Every agent's market moves as the others learn | Frozen snapshots for evaluation, PSRO mixing, plasticity monitoring |
| **Loss of plasticity** | Self-play keeps moving the target (Dohare and others, read via the MARL plan) | Dormant-unit monitoring; L3 research on plasticity |
| **Latent-model failures** | Collapse, exploitation of the model, stale imagined opponents | Collapse metrics; the imagined-versus-real alarm; recent-experience training; scoring only in the simulator |
| **Judge drift** | A changing judge can drift with the agents (Goodhart) | A fixed anchor; refresh only when the new panel ranks better against it; a person's review |
| **The gate never passes** | cda_rsi's L0 never passed its gate (read) | Probes to find the bottleneck; one gate search; a report to you |
| **Compute** | gym-CDA runs on CPU; the GPU has 8 GB | Profile first; the JAX trigger; small networks; few heavy lineages |
| **A JAX rebuild** | Weeks of work, and new bugs | Deferred to its trigger; equivalence tests against gym-CDA; reproduce a known result first |
| **Real traders behave differently** | Self-play cannot show this | The optional light realism check; never used to judge edge |
| **The core is too weak to learn** | The minimal core may fail where an advanced item would have worked from the start | The probes show where it fails; L3 research answers that failure within the stage's budget |
| **Generated code that cheats** | New code could read the hidden value or the simulator's internals, or touch the judge | cda_rsi's code guard, your review, tests written first; the judge, anchor, accounting and ledger are off limits |
| **Invented or misread papers** | An LLM can cite papers that do not exist or say what they do not | Cite only papers actually opened, marked (read); everything else marked (gk) |
| **PC crashes in long runs** | It happened in December (read) | Auto-resume and a watchdog (P12) |

## 3. What carries over

- **Findings:**
  - target-position actions removed drift;
  - the power arithmetic;
  - end-of-episode flattening;
  - the size-tell lesson;
  - the S2 collapse to no trading;
  - memory churn in D8 (read).
- **gym-CDA itself,** now the starting simulator: the matching rules (pro-rata, fees), the encoder registry, and the extension seams for cda_jepa and continual backprop.
- **Design references:** the PSRO league and regime generator code.
- **Bookkeeping:** the arms ledger, the sealed-split access log and fresh-seed replication.
- **Running:** the Windows runner, watchdog and auto-resume setup, and the verified WSL2 GPU setup.
- **The crypto and IBKR recorders,** for the optional realism check.

**How this differs from the First-principles plan.** That plan proves one agent against scripted bots and then adds self-play as a robustness test. This plan makes self-play the market itself from the first market that trades. Its early changes (target-position actions, paired evaluation) fit both plans.

## 4. Decision record

| # | Decision | Set | Status |
| --- | --- | --- | --- |
| 1 | Hidden value: scripted, seen through signals of sampled quality | Dec 16 | In force; dispersed value now only as an L3 candidate (24) |
| 2 | Random share sampled from 0 to about 10%; pass bars judged at 0 to 2% (figures to confirm in Stage 2) | Dec 16 | In force |
| 3 | Retail-like fees in training and judging; lower fees only as an early curriculum step | Dec 16 | In force |
| 4 | Simulator decided by the Stage 1a benchmark; JAX expected | Dec 16 | **Revised by 15:** gym-CDA first; JAX on its trigger |
| 5 | Pure RL; self-supervised loss inside RL only | Dec 16 | Extended by 13 |
| 6 | Light realism check on recorded data: off | Dec 16 | **Revised by 21:** on once, as a report after Stage 2 |
| 7 | This plan is the direction | Dec 16 | In force |
| 8 | Dispersed value, trait sampling with risk appetite, target-plus-quote action | Dec 18 | The action is core; the rest only as L3 candidates (24) |
| 9 | Different learners in steps; genome evolution counted once | Dec 18 | Only as L3 candidates (24); PPO-setting differences are core |
| 10 | RSI loops run together, paced by e-values | Dec 18 | In force |
| 11 | Three-layer judge, panel refreshed against a fixed anchor | Dec 18 | In force |
| 12 | The network menu | Dec 18 | Replaced by L3 research (24); the core uses MLP and concatenation |
| 13 | All latent-model options included | Dec 18 | Latent models stay allowed under P1, as L3 candidates only (24). Offline pretraining off (20) |
| 14 | The gate refined into three parts | Dec 18 | In force; replaces the Dec 3 rule for this plan |
| 15 | Start simple; escalate on evidence, one diagnosed and counted step at a time | Dec 18 | In force, at your ask; its four default changes accepted Dec 18 |
| 16 | Fold cda_rsi's L0 track into this plan: #206 becomes Probe 2, #370 and #371 the first encoder-ladder comparison, the Stage 1b choice closed | Dec 18 | In force; the Dec 3 gate now governs nothing |
| 17 | Build in a new `cda_selfplay` package in the gym-CDA repo, importing cda_rsi's ledger, sealed-split log and runner | Dec 18 | In force |
| 18 | One typed go per stage for a pre-registered batch of climbing steps | Dec 18 | In force, now for L3 candidates (24) |
| 19 | Pass bar: a share of the best-informed agents' earnings, with an absolute floor after fees | Dec 18 | In force; the share is set by Stage 0's power calculation |
| 20 | Offline pretraining of latent models stays off; revisit only on evidence | Dec 18 | In force |
| 21 | Light realism check on, once, as a report after Stage 2 | Dec 18 | In force; revises decision 6 |
| 22 | JAX port on evidence: a stage projected at over twice its hours, or different learners training at once | Dec 18 | Superseded by 25 |
| 23 | **A minimal core plus a catalogue.** The core is PPO agents trading through the order book and the tape, with a reason to trade, the judge, the instruments and PPO-only loops (the design's sections 3 and 6). Everything else is a catalogue item: not built, not budgeted, entering one at a time only when a probe shows the core cannot fix the problem | Dec 18 | In force; its catalogue replaced by L3 research (24) |
| 24 | **L3 research instead of a catalogue.** No list of advanced concepts in advance. When a probe shows the core cannot fix a failure, L3 research, with your approval, searches the research papers for that failure or designs something new, starting from nothing, and proposes candidates; new code follows P16 | Dec 18 | **New**, at your ask (option A) |
| 25 | **Port the core to JAX; keep gym-CDA.** After the JAX benchmark (PR 444: 53× gym-CDA's training speed at matched settings), the core market and its loops are built in JAX on the GPU (WSL2). gym-CDA and its RLlib route are preserved unchanged, as the reference implementation, the equivalence oracle for the JAX book, and a fallback | Dec 18 | **New**, at your ask; supersedes 22 and the simulator part of 15 |

Decision 15 changes four earlier defaults, all in the direction of simpler starts, and you accepted all four on Dec 18. None of them removes an option:

- **Simulator:** gym-CDA instead of JAX first.
- **Latent model:** none instead of a temporal JEPA loss.
- **Encoder and settings input:** MLP and concatenation instead of signatures with SimBa and FiLM.
- **Dispersed value and the CVaR critic:** later additions instead of starting defaults.

Decision 23 then went further: everything beyond the core moved to a catalogue. Decision 24 replaced that catalogue with L3 research on demand (the design's section 5).

## 5. Decisions 16 to 22 (settled Dec 18)

These seven were open, each with options weighed against your principles (the design's section 1). You accepted every recommendation on Dec 18; the options are kept here as the record of what was weighed.

### 16. What happens to cda_rsi's current track?

cda_rsi still has an L0 track under the Dec 3 rule:

- the Stage 1b choice between option A and option B;
- issue #206, a test of whether each encoder learns;
- issues #370 and #371, an encoder comparison and its write-up, both after an RL arm passes the old gate.

| Option | Fit with your principles |
| --- | --- |
| A. **Fold it into this plan.** Stop new cda_rsi L0 arms. Turn #206 into this plan's Probe 2, the encoder diagnostic. Retarget #370 and #371 to the first counted comparison on the encoder ladder, and close the Stage 1b choice as superseded | One direction (decision 7); arms counted once (P9); no second PC queue; option A of Stage 1b, a holding charge, conflicts with the target-plus-quote action anyway |
| B. Run both tracks in parallel | Splits PC time and the ledger. Arms on two judges make results hard to compare (P9) |
| C. Finish one last cda_rsi arm first, then fold it in | Delays this plan, for a result judged by a panel the new plan no longer uses |

**Recommendation: A.** The Dec 3 rule then has no remaining work to govern, so decision 14 becomes the only gate.

### 17. Where is it built?

| Option | Fit with your principles |
| --- | --- |
| A. **A new package in the gym-CDA repository** (working name `packages/cda_selfplay`). It uses gym-CDA's extension seams and imports cda_rsi's ledger, sealed-split log and runner rather than copying them | Starts from what exists (P6); reuse without copying (P13); keeps cda_rsi's frozen evaluator untouched, because a new judge inside cda_rsi would force a re-freeze |
| B. Inside cda_rsi | Mixes a new judge into a package whose evaluator is frozen and digest-checked |
| C. A new repository | Loses the monorepo merged on Dec 17, its CI and its local pre-push checks |

**Recommendation: A.** This plan stays in `cda_research` as the design. Stage 0's written tests go into the package's `docs/`, next to the code that implements them.

### 18. Who approves each climbing step (loop L2.0)?

| Option | Fit with your principles |
| --- | --- |
| A. You approve every rung | Safest, but every step waits on you, and a stage can stall for days |
| B. **One typed go per stage for a pre-registered batch.** Stage 0 writes each ladder's rungs, triggers and budget. Your go for a stage covers climbing within that batch, the diagnostic picks the rung, and a run outside the batch, or an exhausted budget, comes back to you | Keeps your typed go for PC runs (P12); every step is pre-registered and counted (P9); climbs only on diagnosed evidence (P6) |
| C. Fully automatic climbing | Breaks P12 and makes P9 harder to audit |

**Recommendation: B.**

### 19. What form does the candidate's pass bar take?

| Option | Fit with your principles |
| --- | --- |
| A. **A share of the best-informed agents' earnings, with an absolute floor.** The candidate must earn significantly above zero after fees against held-out populations, and also reach a set share of what the best-informed agents earn (a quarter to start). Stage 0's power calculation sets the share | A real edge (P4) that scales with how much edge the market holds, so a market with little edge cannot pass a weak candidate |
| B. An absolute return only | Easy to state, but the right number depends on how much edge each market holds |
| C. A rank against the panel only | Relative to the panel, which changes (P7) |

**Recommendation: A.**

### 20. Offline pretraining of latent models on self-play logs?

| Option | Fit with your principles |
| --- | --- |
| A. **Keep it off; revisit only on evidence.** Ask again only if latent families A and B both fail Probe 2 and sample efficiency is the diagnosed bottleneck | Pure RL first (P1); simplest first (P6). In a simulator, data is cheap, so pretraining's main benefit is small |
| B. Allow it as the last rung of the latent ladder | A warm start in the ladder by default, against P1 |
| C. Allow it now | Against P1 and P6 |

**Recommendation: A.**

### 21. The light realism check on recorded data (decision 6, now off)?

| Option | Fit with your principles |
| --- | --- |
| A. Keep it off | Cheapest; nothing checks that agents trade like real markets |
| B. **Turn it on once, as a report after Stage 2.** Compare basic market behaviour (spreads, volatility clustering, the trade-size distribution) with the IBKR and crypto recordings. It reports and never judges edge | Within P14; cheap, since the recorders and cda_rsi's converter exist (read); it catches an unrealistic market before the expensive league stages |
| C. Use real data to judge edge | Against P14 |

**Recommendation: B.**

### 22. When does the JAX port trigger?

| Option | Fit with your principles |
| --- | --- |
| A. **On evidence.** Port when the profile projects any stage at more than twice its PC-hour estimate, or when different learners must train at the same time (tier 3 by groups) | Simplest first (P6); the trigger is a measured fact, not a guess |
| B. Port up front | The Dec 16 expectation; weeks of rebuilding before any result |
| C. Never | Caps the design at tier 2 to 3, against P5 |

**Recommendation: A.**

**Settled:** option A in decisions 16, 17, 19, 20 and 22, and option B in decisions 18 and 21.

## 6. Next step

Stage 0, desk work only, in the new `cda_selfplay` package (decision 17). Write every test, core loop rule, research question, budget and diagnostic in section 1's Stage 0 row before any code. Nothing runs on the PC without your go.

## Sources

See the [design's sources](Self-play%20RSI%20design%202026-12-20%20before%20G%20diagnostic.md#sources). The fee schedule and the JAX references used in section 1 are listed there.
