# MARL self-play with representation learning and RSI: design and build plan

Dec 15, 2026 @Chua Cheow Huan

## Summary

The design is a small league of pure-RL agents in gym-CDA, built mostly from parts gym-cda-rsi already has: its PSRO league and regime generator, the S-series PBT search, continual backprop, the DiscoRL wiring, the panels and the arms ledger. What is new is the piece every earlier run lacked, a per-step position charge with a 200-lot cap, plus signature features, two exploiters, need-driven RL agents and a realism check. Section 0 maps what exists and what it showed; the build plan is seven stages (0 to 6) in roughly 135 to 205 PC hours.

The design in one screen:

- First fix: the pure-RL runs either sat out or took one-sided positions of 1,000 to 2,000 lots (the Dec 13 Stage 1 run, PR 114; D10, PR 85). Nothing else gets a fair test until a per-step position charge and a 200-lot cap are in. Stage 0 builds them and sets the charge with a small counted sweep; Stage 1 reruns the Stage 1 harness with them, as the signature vs encoder test.
- Self-play: reuse the Phase 2 PSRO league and regime generator, which showed no gain (PR 40) only because its agents couldn't yet beat passive. Add a snapshot pool sampled by win rate and two exploiters. Exogenous bots stay at 30 to 50% of order flow, then need-driven RL agents replace them step by step (Stage 4).
- Representation: log-signature features of the snapshot stack (new) plus a small encoder trained only by the RL loss. Keep the MLP, since the architecture search found nothing better (PR 19) and memory made policies churn (D8). JEPA (cda\_jepa) gets one grey, counted Stage 2 arm once its review fixes are in, as you chose.
- RSI: rerun the existing S-series PBT search (PRs 86 to 91) under the new reward, with continual backprop and DiscoRL as counted arms, before the league. L3 stays locked (PR 65).
- Reward: per-step mark-to-mid P&L, the position charge and 200-lot cap, the order penalty ramped from a quarter to full with its ramp kept across restarts, volatility scaling, and common random numbers.
- Proof: the same rules on the existing arms ledger (PR 71): held-out panel, cross-play matrix, exploitability probe, realism dashboard, rising bar, 5-seed replication and a fresh sealed split.
- **Added for later revision: **a learnability curriculum and regularized self-play for the league, plasticity fixes and a SimBa-style network as Stage 2 arms, a Mamba encoder as a later optional arm, MR.Q and DreamerV3 as grey options, a GPU simulator as a separate decision, an HL-Gauss critic as a Stage 2 arm, a league diversity arm in Stage 3, AMAGO and Advantage Alignment parked for later, Eureka and FunSearch beside AlphaEvolve under the locked L3, and from the top-cited papers a Benjamini-Yekutieli FDR rule, a training-only central critic with plain MAPPO as the baseline, an EWC forgetting guard, automatic domain randomization, a later optional Neural CDE arm, Kyle-style and execution agents, more realism checks and zero-intelligence bots as the floor. Then eight further fields: off-policy evaluation, out-of-distribution detection, causal checks, mechanism design, interpretability and robust RL in the stages, graph networks parked, and time-series foundation models excluded, then 29 concepts from those fields' top-cited papers, mostly checks. Stage 1 keeps three arms and the position fix is on in all of them, as you chose on Dec 15. Last, 84 concepts from the past three years' top papers: 59 new, mostly checks and optional or parked items, and 25 folded into what was there. Also on Dec 15, the signature vs encoder test plan and the top-cited papers were merged into this doc: the plan sits in section 6 beside Stage 1, and the papers are section 9.

Decisions are at the end of section 6. On Dec 15 you settled all of them: the position fix on in all arms, three Stage 1 arms, and my suggested picks for the rest, including one counted try at reopening the pure-RL line. Building waits for a separate yes. Section 8 lists all 167 concepts by research field.

Assumptions: what exists comes from gym-cda-rsi's project notes and its Dec 13 design review, not from the code. Where the notes give no result (D6's self-supervised head, cda\_jepa as an RL arm, DiscoRL as a judged arm), I say so. Run times come from past runs and are estimates.

## 0. What exists and what it showed

Most of the machinery is already built in gym-cda-rsi. What the runs showed is one repeated failure: the agents either learn to sit out or learn to hold huge one-sided positions, and every search, league and representation change so far sat on top of that. So this revision fixes the reward first, checks whether the agents can even tell which market they are in, and reuses the rest.

| Element | Built where | What was tried and the result | What it implies, and whether to retry |
| --- | --- | --- | --- |
| Pure-RL single agent | cda\_rsi L0, D6 to D10, the Dec 13 Stage 1 run (PRs 47, 64, 75, 83, 114) | L0 trained to 2.05M steps: 0 of 80 checkpoints beat passive. D8 with memory: edge -0.147%, policy churned. D10: +0.40%, but from about 2,000-lot positions (PR 85). Stage 1 run: 0 of 3 seeds, with about 1,000-lot one-sided positions | The notes blame the reward and PPO, and D10's agent couldn't tell no-information markets from dial markets, so the reward is not the only problem. Retry once with a per-step charge and a 200-lot cap (Stage 1), after a market-type probe (section 6) |
| Position limits | A5 with a 20-lot cap (PRs 55, 56); cap check on D3; D10 end-of-episode charge (PR 83) | The 20-lot cap passed validation, then failed the sealed test in unseen regimes. A cap on D3 cut its edge to +0.034%. The 10x end charge inflated positions everywhere | A tight cap and an end charge both distort learning. A per-step charge with a looser 200-lot cap has not been tried. New in Stage 0 |
| Self-play league | Phase 2 PSRO league plus regime generator; Phase 3 mixed leagues (results in PR 40) | No arm beat the fixed league (not significant), at a time when no agent beat passive | Not a real test of self-play, because there was no learner worth playing against. Reuse in Stage 3 once Stage 1 passes, adding a snapshot pool and two exploiters |
| PBT and L2 searches | S1 to S4c (PRs 86, 88, 89 and 90, 91) | No candidate. S2's population collapsed to about 1 trade per episode. S4c came closest at +0.0292% against a +0.03% bar. The RL-only line ended under its stop rule | A search can't rescue a reward that pays idling. Rerun the same harness under the new reward in Stage 2, only with your yes to reopen the line |
| Continual backprop | cbp repo; in S1's method menu | S1's best member used it with a privileged critic: edge +0.014%, no-harm passed | It didn't hurt, but it can't show value while agents idle. A counted on/off arm in Stage 2, then on by default in the league, where opponents really shift |
| Architecture | Phase 3b search (PR 19); D8 memory | No architecture beat the MLP; LSTM excluded. Memory made the policy churn | Keep the MLP. Signatures change the input, not the network; prefer a fixed window over recurrence |
| Self-supervised head | D6 book-only head (PR 64) | D6-noaux became the base for D8 to D10; the notes I can read don't give the head's own result | Untested under the new reward. Grey under your rule, so it stays out unless you allow the JEPA line |
| JEPA | cda\_jepa repo (review PR 38, latent\_std measured) | Not judged as an RL arm in cda\_rsi, as far as the notes show; review issues still open | Fix the open review issues first, then at most one counted Stage 2 arm, if you allow it |
| DiscoRL | cda\_disco\_rl (PRs 51 and 54, "Use in cda\_rsi") | Wired in; no judged result in the notes | One counted arm in Stage 2. Meta-training a new rule stays out of reach on one PC |
| Gated predictor | Hand gate (PR 99), size-tell test (PR 100), G2 (PR 106) | The hand gate passed the v5 sealed test, but its edge leaned on the size tell. G2 passed v6 and replicated 5 of 5 | Not pure RL, so not a component. It is the reference line a pure-RL agent should match, and it shapes the inputs: keep signed flow size-blind |
| Evaluation | Panels v5 and v6, sanity gate (PR 42), arms ledger with replication (PR 71) | Working; it caught the U1 near miss (p 0.013 against a 0.01 bar) | Reuse as is. Earlier sealed splits are spent, so Stage 6 needs a fresh one |
| Realism | Phase 1b calibration (PR 17); crypto recorder (PR 66) | Built, never run on real data | Use the calibration scorer on simulated books now. The real-data check waits for the recorder, which is on hold until you say |
| LLM agents | 21 LLM bots (PR 67); L3 locked (PR 65) | Built and locked | Stays locked and outside this plan |

Not built anywhere yet, as far as the notes show: path signatures, need-driven RL agents, the per-step position charge with a 200-lot cap, the two exploiters (and win-rate sampling of the snapshot pool, if Phase 2 lacks it), and a realism check on real data. These are the new work in section 6. The plan also fits the Dec 13 design review's roadmap: Stages 0 to 2 sit in its Phases A and B, Stage 3 in Phase C, Stages 4 and 5 in Phase D, and its Phase E (scoring on recorded books) stays on hold with the recorder.

## 1. Self-play setup

Use a small league, not naive self-play: naive self-play cycles and forgets how to beat its own past versions, which DeepMind shows with a rock-paper-scissors loop and why AlphaStar moved to a league ([AlphaStar](https://deepmind.google/blog/alphastar-grandmaster-level-in-starcraft-ii-using-multi-agent-reinforcement-learning/)). Independent learners also overfit to the exact opponents they trained with: in PSRO's laser tag test they lost 34% to 72% of reward against equally trained opponents from other runs ([PSRO](https://ar5iv.labs.arxiv.org/html/1711.00832)).

One point shapes everything below. A market among learning agents is close to zero-sum after fees, so the agents cannot all earn an edge from each other. Edge has to come from the exogenous bots (informed and noise traders) or from weaker agents. That is why the bots stay in, and why progress is measured against fixed opponents, not against the average agent.

Much of this exists already. cda\_rsi's Phase 2 built a PSRO league with a regime generator, and Phase 3 added mixed leagues; in PR 40 no arm beat the fixed league, but that was when no agent could beat passive, so self-play never had a learner to work with. This section reuses that league from Stage 3 on and adds what it lacks: a snapshot pool sampled by win rate (if Phase 2 doesn't already do it), a main exploiter and a league exploiter, and later the need-driven agents.

### League design options

| Option | What it is | Cost on one PC | Verdict |
| --- | --- | --- | --- |
| A. Naive self-play | All seats use the latest policy | Lowest | Avoid: cycles and forgets |
| B. Snapshot pool | Latest policy vs frozen past copies, sampled by win rate | Low | Minimum viable league |
| C. Mini league | B plus 1 main exploiter and 1 league exploiter | About 2x B | **Recommended target** |
| D. PSRO | Grow a policy set; a meta-solver picks the opponent mix | High: payoff table grows with the set | Use its cross-play matrix for measuring, not for training |
| E. Shared policy with types | One network conditioned on agent type (role, risk aversion, size) | Same as B or C | **Recommended inside C** |

Option E follows the JPMorgan OTC market work, where one PPO network per agent class takes the agent's type as input and generalizes across nearby types, and a slower calibrator tunes the type distribution to match target market statistics ([Vadori et al.](https://arxiv.org/pdf/2210.07184)).

### Recommended league (Option C with E)

- **Main agents:** 1 shared-policy network driving 2 to 4 seats with sampled types (taker vs maker lean, risk aversion, size limit). Trains against everyone.
- **Main exploiter:** trains only against the current main, reset to fresh weights every few snapshots. Its job is to find holes. Its win rate is the exploitability probe.
- **League exploiter:** trains against the whole pool, finds strategies no one in the pool handles.
- **Snapshot pool:** freeze the main every N updates. Sample opponents in proportion to how often they still beat the main (prioritized fictitious self-play), with a floor so old snapshots never vanish.
- **Exogenous bots:** informed 20-lot and noise 1 to 10-lot traders from gym-CDA's exogenous market. Keep them at 30 to 50% of order flow until Stage 4 starts swapping them out (assumed configurable).

**A critic that sees the whole market during training (MADDPG, MAPPO).** Each agent's value function sees every trader's inventory and resting orders during training, while the policy still acts only on its own view, so nothing leaks into trading. That makes credit for a trade far less noisy when the price also moved because of others. It is pure RL. The S1 search's best member already used a privileged critic, so this carries the idea into the league. Plain MAPPO, the league with only this critic and none of the extra arms, is the baseline every Stage 3 arm must beat, and the central critic itself is one short counted arm against an own-view critic.

### Need-driven agents (from Stage 4)

Once the league works, replace the scripted bots step by step with pure-RL agents whose rewards are not plain profit. They have outside reasons to trade, so the speculators can earn from them, and the market stops being zero-sum for the speculators. Each type is still pure RL with its own reward.

| Agent type | What it is given | Reward | What it adds |
| --- | --- | --- | --- |
| Liquidity trader | Random targets to buy or sell a set amount by a deadline, like a fund rebalancing | Low trading cost, plus hitting the target by the deadline | Forced flow that must trade even at a loss |
| Hedger | An outside exposure, like inventory from another business | Lower risk on its total position, minus trading cost | Will pay the spread to cut risk |
| Informed trader | A private, noisy hint about future value; quality and lag follow gym-CDA's edge dials | Profit | Learns to trade on news without giving it away |
| Market maker | Quotes both sides | Spread earned minus a charge for inventory | Liquidity that prices in who it trades with |
| Speculator | Nothing extra: the main learners | Profit, under the section 4 reward | The agents this design is trying to improve |

Swap order: liquidity traders replace the noise bots first, then RL informed traders replace the informed bots, then hedgers and makers join. Keep at least a quarter of order flow scripted until Stage 4 passes, so there is a fixed anchor to compare against.

Why it helps: real edge exists because liquidity and hedging needs are forced; mixed motives give mixed order patterns, which serves the realistic-book goal; and an edge that survives needy agents who also learn is less likely to be a simulator quirk.

The main risk: if needy agents learn to hide their needs too well, edge can shrink to nothing. Keep needs random and truly forced, such as hard deadlines and exposures drawn fresh each episode, and keep their target sizes out of their own control.

Two classic models shape the agent types. The RL informed trader follows Kyle (1985): it knows where the price is heading and trades so its flow hides in the noise, and Kyle's lambda, the price impact per unit of signed flow, becomes a number to measure in the simulator. Almgren-Chriss execution agents (2001) must work a large parent order by a deadline, trading off impact cost against price risk, which gives a steadier and more realistic forced flow than random liquidity targets. Both are pure RL with their own rewards, and the execution agents join Stage 4 as one more swap step.

### Avoiding collapse and cycling

- Keep old snapshots in the mix (the pool floor above).
- Check the cross-play matrix each evaluation: newer snapshots should beat older ones. A rock-paper-scissors pattern means cycling.
- Watch for tacit collusion, such as makers all widening spreads. The bots' trading costs reveal it.
- Continual backprop keeps the network able to learn as the pool shifts (section 2).
- **Regularized self-play (Magnetic Mirror Descent, 2023): **a small KL term in the PPO loss pulls each policy toward a reference, the magnet, such as a recent snapshot or a uniform policy. In two-player zero-sum games this makes self-play settle instead of cycle. This market has several players and isn't strictly zero-sum, so here it is a stabilizer to test, not a guarantee: one short counted arm in Stage 3.
- **Diversity in the league (policy-space diversity PSRO, 2023): **when a new policy joins the pool, give a small bonus for behaving unlike the policies already there, so the pool doesn't fill with near-copies of one style. A bonus for being different is not a bonus for being good, so keep it small, apply it to the league exploiter, and judge only by the usual bars. One short counted arm in Stage 3.
- **Forgetting guard (EWC, 2017): **after each snapshot, measure which weights mattered most against older league opponents and add a penalty for moving them, so the main agent keeps its skill against old styles as the league moves on. Synaptic Intelligence is a cheaper online form. It pulls the opposite way from ReDo and resets, which free up weights, so the two are judged separately, not stacked. One short counted arm in Stage 3.

### Keeping the book realistic

Track stylized facts as a dashboard and a stage gate, not as a reward: kurtosis falling with the return interval, near-zero return autocorrelation, slowly decaying autocorrelation of absolute returns, volatility clustering, spread and depth distributions. A CDA market with continually trained PPO makers and takers reproduced these, while untrained agents and a zero-intelligence market did not ([Reinforcement learning in agent-based market simulation](https://ar5iv.labs.arxiv.org/html/2403.19781)). Its fat tails were still much thinner than real data (kurtosis about 10 vs 92 at 1 second), so expect a gap.

The gate also gets microstructure checks from the classic papers. Learned makers should widen spreads as the informed share rises (Glosten-Milgrom). Kyle's lambda and Amihud's illiquidity ratio should sit in plausible ranges. Roll's implicit spread, read from return autocovariance, should roughly match the quoted spread. Falls should raise volatility more than rises (the leverage effect), and volatility should look rough at short scales. Rough volatility and the leverage effect need long series, so they use the long runs in section 6. These are measures on saved runs and cost about an hour.

### Measuring progress

| Measure | What it shows | Use |
| --- | --- | --- |
| Return vs held-out panel (panel v6 plus frozen snapshots never trained against) | Real edge | **Main pass bar** |
| Exploitability probe: a fresh exploiter's return after a fixed budget | How beatable the main is | Should fall over time |
| Cross-play matrix and Elo-style ratings | Progress vs cycling | Monitor |
| Off-diagonal gap across seeds (PSRO's joint-policy correlation) | Overfitting to own opponents | Monitor, gate at Stage 3 |
| Stylized facts | Book realism | Gate |
| Return vs zero-intelligence bots (Gode-Sunder) on the same market | Whether learning adds anything over random budget-limited traders, which already reach efficient prices | Floor: every candidate must beat it, from Stage 1 |

## 2. Representation learning within the pure-RL rule

Start with features that need no extra loss: a log-signature of the snapshot stack plus a small encoder trained only by the RL loss. Self-predictive losses (JEPA and relatives) are the one family that sits on your line, so they are offered as a later, counted option for you to rule on. The network itself stays the MLP, since the Phase 3b search found nothing better (PR 19) and adding memory made the D8 policy churn. A SimBa-style residual MLP gets one counted Stage 2 arm, since it is the version that tends to beat a plain MLP in RL.

### Where each method falls

| Method | What it learns from | Under your pure-RL rule | Recommendation |
| --- | --- | --- | --- |
| Log-signature features (level 2 over 10 snapshots, level 3 over 50) | Nothing: a fixed calculation like a difference | Pure | **Core** |
| Small encoder over the raw stack (temporal conv or attention) | RL loss only | Pure | **Core**, compared head to head in Stage 1 |
| Mamba encoder over the same 50-snapshot window (2023) | RL loss only | Pure | Later optional arm (M), after Stage 1 |
| Neural CDE encoder (2020) | RL loss only | Pure | Later optional arm (N), after Stage 1, if Stage 0 finds event times |
| Signature fed into a small encoder | RL loss only | Pure | Likely winner if Stage 1 shows both help |
| SimBa-style network: residual blocks, layer norm, running input normalization (2024) | RL loss only | Pure | Stage 2 arm against the plain MLP |
| Agent-type conditioning (section 1, Option E) | RL loss only | Pure | **Core** |
| Continual backprop, ReDo, scheduled resets (BBF), shrink and perturb, tuned Adam | Nothing new: keeps the network able to learn | Pure | **Built (cbp); counted arm in Stage 2, then on in the league** |
| Data augmentation or contrastive loss (CURL-style: two views of the same window should map close) | Invariance, no future target | Grey, closer to pure | Optional arm |
| JEPA, SPR, BYOL-style self-prediction (predict your own future embedding, not price) | The agent's own future latent state | Grey: it is a prediction, but of a learned embedding, not a market label | Optional arm, your call |
| MR.Q (2025): model-free RL on features trained to predict the next state's features and the reward | The next latent state and the reward | Grey: like JEPA, but it also predicts reward | Same ruling as JEPA; at most one Stage 2 arm |
| World model (DreamerV3, 2023: predict the next book and train in imagination) | Next observation | Grey, close to a crutch: a predictor of the market, also used for planning | Park |
| Supervised price predictor, warm start from G2, behaviour cloning | Labels or a trained predictor | Crutch | Exclude |

### Signatures and encoders

The channels and window sizes follow the earlier discussion and the [signature vs encoder test plan](https://claude.ai/artifact/Evir8DpY2S21WwzMPRhw5i) (now merged into section 6 as the Stage 1 test plan): mid change, spread, best-level imbalance, total-depth imbalance kept separate, cumulative signed volume, and time. Scale channels to similar size and use cumulative values for flows. In self-play the signature has one more advantage: it cannot drift as opponents change, while a learned encoder can. Keep signed volume size-blind where possible (count orders as well as lots), because the hand gate's edge leaned on the size tell (PR 100), and a feature that reads order size can learn the same shortcut.

Mamba (2023) is a later optional encoder arm, M, moved out of Stage 1 when you kept that test to three arms on Dec 15. It is a selective state-space model that reads long sequences in linear time. It runs only over the same 50-snapshot window, with no hidden state carried between steps, so it is an encoder and not the recurrent memory that made the D8 policy churn. It is trained only by the RL loss, so it is pure. Run after Stage 1, it would take 5 runs, about 4 to 5 hours, and add one variant to the family's bar; these hours are not counted.

A Neural CDE (Kidger et al., 2020) is a second later optional arm, N: a network whose hidden state evolves continuously, driven by the input path, which suits order flow that arrives at irregular times. It ties closely to signatures, since a common way to solve it steps through log-signatures of the path. It is trained only by the RL loss, so it is pure. Its main advantage needs event times in the observation, so if Stage 0 finds gym-CDA gives only evenly spaced snapshots, the arm waits for the recorder's real data. Run after Stage 1, it would take 5 runs, about 5 to 8 hours, since its solver is slower than an MLP; these hours are not counted.

### Continual backprop

Self-play makes the problem non-stationary, and that erodes a network's ability to learn. In Dohare et al.'s Ant test, PPO did well until friction first changed and then steadily got worse, and with constant friction it collapsed after about 3 million steps, with many dormant units ([Loss of plasticity in deep continual learning](https://pmc.ncbi.nlm.nih.gov/articles/PMC11338828/)). Standard Adam made this worse. PPO with L2 or continual backprop largely kept learning.

Continual backprop resets a tiny fraction of low-utility hidden units (around 1 in 100,000 per step), protects young units for a set number of updates, and zeroes reset units' outgoing weights so nothing learned is disturbed. In RL the authors paired it with slight L2, because it was sensitive without it.

Status: this exists already. The cbp repo implements continual backprop, and it was in S1's method menu, where the best member (with a privileged critic) reached edge +0.014% against a +0.03% bar. That run can't say whether it helps, because the agents barely traded. Recommendation: run it as one counted on/off arm in Stage 2 under the new reward, with slight L2 and Adam's second beta matched to its first as the paper suggests, then keep it on by default in the Stage 3 league unless it hurts. Track dormant units and stable rank as health metrics. It is an optimizer change, so it is pure RL.

### Plasticity fixes beside continual backprop

Two simpler fixes target the same loss of learning ability. ReDo (2023) finds dormant units, whose activity has fallen near zero, every so often and reinitializes them. BBF (2023) resets the last layers on a schedule and shrinks and perturbs the rest, which let larger networks keep learning on Atari. Continual backprop is the gentlest of the three and resets are the bluntest, since a badly timed reset can wipe a learned skill. I suggest one counted Stage 2 arm for ReDo or scheduled resets, judged against continual backprop rather than stacked on it, so the ledger shows which one helped.

### A network that tends to scale (SimBa, BRO)

SimBa (2024) is an MLP with running normalization of its inputs, residual blocks and layer normalization; in its tests it kept improving as it grew, where a plain MLP stalled. BRO (2024) gets similar gains from a larger, regularized critic plus optimistic exploration. Its optimism is tied to off-policy SAC, so only its network part carries over to PPO. The Phase 3b search (PR 19) found nothing better than a plain MLP, but it ran under the old reward, when agents barely traded, so a SimBa-style network gets one counted Stage 2 arm against the plain MLP.

### JEPA and its variants

A JEPA has a context encoder, a target encoder that is a slow moving average of the context encoder, and a small predictor that maps the current embedding (plus the action) to the next one. In the one RL study I read, the JEPA loss was added to the PPO losses and trained jointly; it collapsed unless RL gradients also flowed through the encoder or a variance regularizer was added, and was tested only on pixel Cart Pole ([JEPA for RL](https://ar5iv.labs.arxiv.org/html/2504.16591)).

The case for calling it pure: it predicts the agent's own learned features, not prices or returns, uses no labels, and is not a warm start. The case for calling it a crutch: it is still an auxiliary prediction loss that shapes features with a signal other than reward.

Options for you:

1. **Exclude JEPA and all self-predictive losses.** The design stays strictly reward-only.
2. **Allow it as one counted arm at Stage** 2, on top of the Stage 1 winner, using cda\_jepa once its open review issues (PR 38) are fixed, judged by the same held-out bar. **Recommended.** Evidence for JEPA in RL is thin and from toy tasks, so it has to earn its place.
3. **Allow it in the core from Stage 1.** Fastest if it works, but mixes two changes and weakens the clean pure-RL baseline.

## 3. RSI techniques

RSI here means a loop that changes the agents, their training or their markets, scores each change against a fixed bar, and keeps only what passes. Each loop level below is ranked by cost; the anti-overfitting rules at the end apply to all of them and matter more than any single technique.

### The loop levels

| Level | What improves | Technique | Fit for one PC | Recommendation |
| --- | --- | --- | --- | --- |
| L1, inside a run | Hyperparameters and weights | Population-based training: bottom 20% copy weights and settings from the top 20%, then perturb settings by x0.8 or x1.2 | Paper used 20 to 40 members; one PC fits about 4 to 8 | **Reuse the S-series harness (PRs 86 to 91) at Stage 2, small population** |
| L2, across runs | Curriculum, reward weights, architecture, update rule | Counted searches, each variant logged | Fits, if each search is capped | **Reuse the Phase 3 method menu at Stages 2 and 3** |
| L2, environment | The markets themselves | POET-style: mutate market settings, keep those neither too easy nor too hard for the current agents | Fits as a light version | **Light version on top of the Phase 2 regime generator, Stage 3** |
| L2, update rule | How the agent learns | Swap in DiscoRL's released rule as an arm | Fits as an evaluation; meta-learning a new rule does not | **Wired in cda\_disco\_rl; one counted arm at Stage 2** |
| L3 | Code: features, losses, league logic | AlphaEvolve-style: an LLM proposes changes, an automatic scorer judges them, the best seed future proposals | Fits; cost is LLM calls, not PC | **Locked (PR 65); only if L1 and L2 stall and you approve, then you pick Claude Code or Duet** |

Sources: [PBT](https://ar5iv.labs.arxiv.org/html/1711.09846), [POET](https://www.uber.com/us/en/blog/poet-open-ended-deep-learning/), [DiscoRL](https://google-deepmind.github.io/disco_rl), [AlphaEvolve](https://deepmind.google/blog/alphaevolve-a-gemini-powered-coding-agent-for-designing-advanced-algorithms/).

### Automated curriculum with gym-CDA's edge dials

Start where edge is easy to find: informed traders who know little and react late. Tighten the dials as the main agent passes, and mix in pro-rata matching and other market types. POET's rule is the useful part: keep only market settings where the current agent's return sits inside a band, not too easy and not too hard, and periodically test whether an agent from one market does better in another. POET found that hand-designed difficulty ramps missed skills that this transfer found.

### Learnability curriculum (SFL)

"No Regrets" (2024) trains most on levels where the agent succeeds sometimes but not always. It scores each level by p(1 - p), where p is the agent's success rate there, and this beat regret-based curricula in its tests. Here a level is a regime generator setting, and success is beating the passive baseline in an episode. The generator keeps a buffer of high-learnability settings and draws most episodes from it, with a share still drawn at random so rare markets stay in view. It replaces random regime sampling and works beside POET's band: the band decides which settings exist, and SFL decides how often each is trained. It runs as one short counted arm in Stage 3 against random sampling.

### Automatic domain randomization

As OpenAI did for its Rubik's cube hand (2019), each market parameter, such as informed lag, volatility multiple and bot share, has a range that widens once the agent copes at its edge and narrows if it fails there. Coping is judged against the oracle's edge in that setting, not raw return, so widening into plain markets with almost no edge doesn't read as failure. ADR sets how wide the ranges are, POET's band which settings are kept, and SFL how often each is trained. It runs as its own short counted arm in Stage 3.

### DiscoRL (disco\_rl)

DiscoRL is DeepMind's 2025 Nature work in which a meta-network, trained across a large population of agents and environments, defines the RL update rule itself. The agents make extra predictions with no fixed meaning, and the discovered rule decides what they mean. Disco103's meta-parameters and code are released under Apache 2.0. The page reports no compute figures, but meta-training used hundreds of parallel agents, so discovering a new rule on gym-CDA is out of reach for one PC.

What fits is using Disco103 as a drop-in update rule, and cda\_disco\_rl already wires it into cda\_rsi (PR 54, "Use in cda\_rsi"). What's missing is a judged run: one counted arm against PPO in the Stage 2 search, under the new reward. Under your rule it is an optimizer, not a market predictor, and it was meta-learned on games, not trading data, so I'd count it as pure RL. Its extra predictions are part of the rule, which you may see differently.

### L3, LLM-proposed changes

AlphaEvolve works because every proposal is scored automatically. Here that scorer would be the Stage 2 search harness on the training panel only; the held-out panel and sealed test never feed back into proposals. Each proposal counts as a variant in the ledger. L3 is locked in cda\_rsi (PR 65) and runs only if L1 and L2 stall and you approve it.

Two more L3 options, both locked until you approve: **Hyperagents** (Meta, March 2026), which builds on the Darwin Gödel Machine with a meta agent that edits both the task agent and itself, and was tested on robot reward design among other tasks; and **LLM-evolved RL algorithms** (March 2026), where an LLM proposes whole update rules and evolution keeps the best, matching PPO, SAC and DQN on standard benchmarks. The second would be a trading-specific alternative to DiscoRL's released rule. Both need LLM calls, so neither enters the plan unless L1 and L2 stall and you unlock L3.

Eureka (2023) joins AlphaEvolve as a locked L3 option: an LLM writes reward functions and refines them from training results. It would touch your reward rules, so any reward it proposes keeps the order penalty and the position charge as fixed terms and only adds on top, and each proposal counts as a ledger variant.

FunSearch (2023) is the same idea on a smaller scale: an LLM writes and evolves short programs, scored by the automatic test. It joins the locked L3 options. Its programs would be features or curriculum rules for the RL agents; a program that trades by itself would not be RL and stays out under your rule.

### A judge that improves with the agents (Red Queen style)

The Red Queen Gödel Machine (Cambridge, July 2026) improves the agent and its judge together, without an LLM. The judge stays fixed during each search phase, and a stronger judge replaces it only if it scores better on trusted ground-truth cases. Here the judge is the held-out opponent panel plus the exploiters. In Stage 3 it is refreshed in steps: within a search phase it never changes, and at the end of a phase a candidate panel (new frozen snapshots and the latest exploiters) replaces the old one only if it ranks policies more accurately against ground truth that can't move: each policy's share of the oracle edge in edge markets, and, once per family, the sealed test. A refreshed panel is logged in the arms ledger like any variant. This keeps the bar rising as the league gets stronger, without letting agents and judge drift together.

### Checking that rankings hold across seeds and run lengths

"Evolution or Illusion?" (2026) found that judging an evolutionary search on one seed count and one run length can flip which method looks best. So every counted search (the Stage 0 charge sweep, the Stage 2 search, the Stage 3 league phases) reports its ranking at several seed counts and run lengths, for example 3 and 5 seeds at half and full length. Most of this comes from replaying checkpoints and logs already saved, not from new runs. A winner counts only if its ranking holds across those cuts; if the ranking flips, the result is reported as unsettled, not as a pass.

### Anti-overfitting rules for every level

- **Ledger:** reuse the arms ledger (PR 71). Every variant tried, including failures and abandoned runs, is logged with its seed set and result.
- **Rising bar:** the significance bar for a family divides by the number of variants tried in it (for example, 0.01 divided by the count, Bonferroni-style), so the 40th try faces a harder bar than the first.
- **False discovery rate: **within each stage, judge the counted arms together under the Benjamini-Yekutieli rule, which limits the expected share of false wins and stays valid when arms share seeds and markets, as they do here. Rank arms per market type before pooling (a Friedman test with a Nemenyi follow-up, as Demšar recommends), so one easy market can't carry an arm. It costs no PC hours. It is less strict than the divided bar above, so it screens arms within a stage; a final candidate still needs the sealed test and 5-seed replication.
- **Three data splits:** a training panel for search, a held-out panel for selection, a sealed test opened once per candidate family.
- **Replication:** a candidate must pass on 5 fresh seeds, the same standard G2 met.
- **Regime check:** a candidate must hold across market types and edge-dial settings it wasn't selected on.
- **Position check:** no gain may come from breaching the 200-lot cap or from a few huge episodes, which is what the Dec 13 Stage 1 run (PR 114) and D10 (PR 85) showed.
- **Stable ranking:** a winner must keep its rank across seed counts and run lengths (the Evolution or Illusion check above).

## 4. Reward and noise

The training reward is per-step mark-to-mid P&L minus a per-step position charge and the ramped order penalty, under a hard 200-lot cap, scaled by recent volatility. Every comparison runs on common random numbers. That keeps your existing rules (order penalty ramp, no predictor) and adds the position fix the Dec 13 Stage 1 run (PR 114) needed. The order-penalty ramp also keeps its state across restarts, because in that run the charge rarely reached full weight: it reset at each 100k-step restart.

### Reward terms

| Term | Form | Why |
| --- | --- | --- |
| P&L | Change in position marked to mid, each step | Credit lands near the decision that earned it |
| Position charge | A small cost per lot held per step (linear or squared) | Stops the 1,000-lot one-sided bets of the Stage 1 run (PR 114); a tight 20-lot cap alone cut edge and failed the sealed test (PRs 55, 56) |
| Hard cap | Orders that would breach 200 lots are clipped | A safety rail if the charge is set too low |
| Order penalty | Ramped from about a quarter to full weight as edge appears | Your standing rule |
| Volatility scaling | Divide the step reward by a running estimate of volatility | Calm and wild periods count the same |

### Cutting noise in self-play

Paired comparison works differently with learning opponents, because the agent's own trades move the price. Two practical versions:

1. **Common random numbers for evaluation (core):** the exogenous bots, order arrival and episode starts use the same seeds for every policy compared. Swap only the policy under test into the same seat. This is how every pass bar is judged.
2. **Twin-environment baseline for training (optional):** run a frozen reference policy in the same seat of a twin market with the same seeds, and reward the difference. This roughly doubles simulation cost, so use it only if Stage 1 or 3 shows reward variance is still the bottleneck.

A learned critic or a counterfactual baseline (COMA-style, which asks what the agent would have earned with a default action) is the cheap middle route, at the cost of trusting the critic.

### A critic that copes with rare huge rewards (HL-Gauss, symlog)

"Stop Regressing" (2024) trains the critic to classify the return into bins, with each target spread as a small Gaussian over neighbouring bins (HL-Gauss), instead of regressing one number; it was more robust to noisy targets and to non-stationarity than a squared-error critic. DreamerV3's symlog does a similar job by compressing large returns before the critic learns them. Both change only how the critic learns the return it already estimates, so they stay pure RL. They don't replace the position fix: the 1,000-lot runs came from the policy, and the charge and cap are what stop them. What they help with is the fat-tailed P&L that remains, and the 200-lot cap plus volatility scaling bound the return range, which makes the bins easy to set. I suggest an HL-Gauss critic as the first counted Stage 2 arm, about 2 hours.

### Edge and realism are judged separately

The reward never includes a realism term. Realism is a gate (section 1), because rewarding it would let agents trade to make the book look real rather than to earn.

### Where edge comes from, and a bar set against the oracle

Edge exists only where the edge dials give informed traders an advantage. gym-cda-rsi's Dec 6 dial sweep found the oracle earns about +0.01% in the plain market, about +0.22% at 4x volatility with lag 4, and about +0.55% at lag 16. So a pass means the agent learned to read informed flow the simulator was built to contain, not that it found an edge a real market would offer.

That sets how the bar is written. Each pass bar is stated per market as a share of the oracle's edge in that market (for example, at least a quarter of it in dial markets), together with no harm in plain and no-information markets. Stage 4 swaps scripted informed bots for RL informed traders, who may learn to hide their flow, which changes how much edge exists at all. So the oracle is re-measured after each swap and the bar is re-set from the new figure.

## 5. Further concepts

Most of the concepts I'd add now are already built in gym-cda-rsi: continual backprop (cbp), market randomization through the Phase 2 regime generator, and the DiscoRL wiring. What is new is the exploiters and regime invariance as a selection rule. The priority column now says what exists and where each concept fits in the revised stages. Priority still weighs what each adds against PC cost and the pure-RL rule.

| Concept | What it adds | How it fits gym-CDA | Pure RL? | Priority |
| --- | --- | --- | --- | --- |
| Continual backprop | Keeps learning as opponents shift | Optimizer change in the policy and critic nets | Pure | **Built (cbp); counted arm at Stage 2** |
| Adversarial stress agents | Finds holes before the market does | The main and league exploiters in section 1 | Pure | **Now (Stage 3), new** |
| Domain randomization over market types | Robustness, a first step toward transfer | Sample pro-rata, exogenous and edge-dial markets per episode | Pure | **Built (Phase 2 regime generator); reuse from Stage 1** |
| Regime invariance as a selection rule | Rejects edges that only work in one market setting | Gate candidates on held-out market types and dial settings | Pure (selection, not training) | **Now (every gate)** |
| Open-ended market generation (POET-style) | A curriculum no one has to hand-design | Mutate dials and market types; keep the not-too-easy, not-too-hard ones | Pure | Later (Stage 3, on the regime generator) |
| Learnability curriculum (SFL, 2024) | Trains most where the agent wins sometimes but not always | Replaces random sampling in the regime generator | Pure | Stage 3 arm |
| Regularized self-play (Magnetic Mirror Descent, 2023) | Self-play that settles instead of cycling | A KL pull toward a reference policy in the PPO loss | Pure | Stage 3 arm |
| GPU simulation (JAX-LOB, PureJaxRL, 2023) | Far more samples per hour | Port gym-CDA and the PPO loop to JAX; under WSL2 on your PC | Pure (speed only) | Separate decision after Stage 1; a large port |
| Value learning as classification (HL-Gauss, symlog, 2024) | A critic that stays stable with rare huge rewards | Swap the critic's squared-error loss for a binned classification loss | Pure | First Stage 2 arm |
| Policy-space diversity PSRO (2023) | A pool of varied styles, not near-copies | A small diversity bonus for the league exploiter | Pure | Stage 3 arm |
| In-context RL with long memory (AMAGO, 2023 to 2024) | Adapts to the current regime while trading | A long-memory policy trained across randomized markets | Pure | Later: after Stage 3, once positions stay inside the cap; D8's memory run churned |
| Opponent shaping (Advantage Alignment, 2024) | Agents learn how their trades change what others do | An extra policy-gradient term built from other agents' advantage estimates during training | Pure RL, but trains with others' advantages | Park until after Stage 4: newer, less tested |
| Training-only central critic (MADDPG, MAPPO) | Less noisy credit for each trade | The critic sees all inventories and orders in training only | Pure | Stage 3 arm; plain MAPPO is the baseline |
| Forgetting guard (EWC, Synaptic Intelligence) | Keeps skill against old opponents | A penalty on moving weights that mattered against old snapshots | Pure | Stage 3 arm |
| Automatic domain randomization (2019) | Market ranges widen as agents cope | Regime generator ranges grow at their edges | Pure | Stage 3 arm |
| Classic microstructure agents and checks (Kyle, Almgren-Chriss, Glosten-Milgrom, zero-intelligence floor) | Realistic informed and execution flow, a sharper realism gate | Two agent types, five realism measures, a zero-intelligence baseline | Pure agents; the checks are measures | Stages 4 and 5; the floor from Stage 1 |
| Risk-sensitive objectives (CVaR, drawdown penalty) | Fewer blow-ups, closer to how real capital is judged | Replace mean return with a tail-risk objective in the critic or reward | Pure | Later, after an edge exists |
| Evolution strategies | An optimizer that ignores noisy gradients and parallelizes on CPU | Alternative to PPO for small policies on signature features | Pure | Later (Stage 2 arm) |
| DiscoRL update rule | A meta-learned update rule instead of PPO | Drop-in arm if the released code fits gym-CDA's spaces | Pure in my reading; your call | Wired (cda\_disco\_rl); Stage 2 arm |
| JEPA, SPR and other self-prediction | Faster feature learning | Auxiliary loss on the encoder | Grey; your call | cda\_jepa built; one counted Stage 2 arm after its review fixes |
| Intrinsic motivation or curiosity | Exploration when reward is sparse | Bonus for novel states (often via a prediction-error signal) | Grey when it uses prediction error | Park unless exploration stalls |
| Opponent modelling | Infers other agents' types and adapts | Implicitly via a recurrent policy (pure); explicitly via a type-prediction head (grey) | Implicit pure, explicit grey | Park; memory made the D8 policy churn |
| Meta-RL (fast adaptation to new regimes) | Adapts within an episode to a new market | Recurrent policy trained across randomized markets | Pure | Park until randomization works |
| Mean-field approximations | Scales to hundreds of agents | Treat other agents as an average flow | Pure | Park: a handful of seats needs no approximation |
| World models (DreamerV3) and MR.Q | Sample efficiency by planning in a learned model | Learn to predict the next book, train in imagination | Grey: DreamerV3 predicts the market and plans in it; MR.Q only shapes features | Park |
| Calibrated uncertainty for sizing | Smaller bets when unsure | Conformal sizing needs a predictor (crutch); critic-ensemble disagreement is grey | Mixed | Park; the position charge covers sizing for now |
| Offline RL or fine-tuning on recorded real books | The real bridge to live markets | Needs the crypto recorder | Pure RL on real data | Park: on hold with the recorder |

What the "Now" items share: none adds a predictor, each targets a failure already seen (forgetting, one-sided bets, edges that don't replicate), and each is cheap on one PC.

### Other AI fields that bear on the design

Eight more fields, added on Dec 15. Six go into the stages as checks or one arm, one is parked and one is excluded under your rule.

| Field | What it adds here | Where it fits | Pure RL? | PC hours |
| --- | --- | --- | --- | --- |
| Off-policy evaluation | Estimates a new policy's return from logs of old runs, so clear losers are dropped before they cost PC time | A screen before each Stage 2 counted arm, on saved rollouts | Pure (evaluation only) | About 2 to 4 to build; saves runs |
| Out-of-distribution and change detection | Notices when the market no longer looks like training, then cuts size or sits out; aimed at D10, which couldn't tell plain from edge markets | A score built on the market-type probe in Stage 0, used as a guard outside the policy | Pure while it stays outside the policy | About 2 to 3 |
| Causal inference | Tests whether an edge has the cause we think, for example by switching off one bot type or dial and checking that the edge goes too | Edge attribution before the sealed test, on common random numbers | Not training (a check) | About 2 to 4 |
| Mechanism design | Sets market rules (fees, tick size, matching) so the book behaves like a real one | A small rule sweep scored on realism in Stage 5, frozen before Stage 6 | Not training (market rules) | About 3 to 5 |
| Interpretability | Shows which inputs drive trades, which catches leaks like the size tell (PR 100) early | Input attribution on each stage's winner and before the sealed test | Not training (a check) | About 2 to 3 |
| Robust and adversarial RL | Trains against an adversary that pushes market parameters toward the worst case within bounds, a step beyond exploiters, which are traders | One short Stage 3 arm | Pure | About 3 to 5 |
| Graph neural networks | Models who trades with whom across many agent types | Only inside the training-only central critic, since traders don't see counterparties; after Stage 4 | Pure | Not counted |
| Time-series foundation models | Large pretrained models of price series | None: they predict prices | Crutch | Excluded |

Two cautions. Off-policy estimates are weak in a market, because a new policy's trades move the price and other agents react, so old logs cover it poorly; the screen only drops clear losers and never passes an arm. The out-of-distribution guard decides size outside the policy, so the RL agent itself is unchanged; feeding the score into the policy as an input would be a grey area under your rule.

### Concepts from the top-cited papers in these eight fields

Added on Dec 15 from the Top-cited papers doc (now section 9), which lists the ten most cited papers in each of these eight fields. That gives 29 concepts. Most are checks that cost little. Two are counted Stage 2 arms, one is an input for you to rule on, and the graph and foundation-model ones are parked. The ones marked optional came out of that doc as maybes and run only if a stage needs them.

| Field | Concept | Where it fits | Pure RL? | Status |
| --- | --- | --- | --- | --- |
| Off-policy evaluation | Doubly robust and per-decision importance sampling | The estimators behind the Stage 2 off-policy screen, run on logged episodes before an arm gets a run | Check | Stage 2 screen |
| Off-policy evaluation | High-confidence lower bound | Orders which screened arms get a counted run first; it never passes an arm | Check | Stage 2 screen |
| Off-policy evaluation | Log of random-action episodes | Short runs with random actions at known odds, which the estimates need | Check | Stage 0 |
| Out-of-distribution and change detection | CUSUM flag on order flow and spread | Flags drift from training; feeds the guard and a drift monitor | Check, outside the policy | Stage 0, then every run |
| Out-of-distribution and change detection | Bai-Perron break test on arm P&L | Finds where an arm's edge started or vanished during training | Check | Stage 2 to 6 reports |
| Out-of-distribution and change detection | Hamilton-filter regime probability as an input | A regime filter fitted once on the training panel, fed to the policy | Pure if fixed, grey if learned | Feeds the guard, not the policy |
| Out-of-distribution and change detection | Policy-confidence check on held-out markets | A drop in action confidence marks markets the policy doesn't understand | Check | Stage 0, part of the guard's score |
| Out-of-distribution and change detection | Isolation-forest anomaly score | A second anomaly score on order flow | Check | Optional |
| Causal inference | Intervention ablations | Switch off one bot type or dial at a time on common random numbers; the Stage 6 attribution, now also run on each stage winner | Check | Each stage winner and Stage 6 |
| Causal inference | Granger check on order flow | Which bot type's flow leads price, so the edge can be traced to the flow it reads | Check | Stages 5 and 6 |
| Causal inference | Validity checklist | A short list in each ledger entry of what else could explain the result | Check | Every counted arm |
| Mechanism design | Frequent batch auctions | One more market type, matching orders in short batches | Pure (a market setting) | Stage 0 probe, Stage 3 randomization |
| Mechanism design | Myerson-Satterthwaite check on the pass bar | With private information no rule captures every gain from trade, so the oracle's edge is a ceiling and the share asked of agents stays well below it | Check | Stage 0, before bars are written |
| Mechanism design | Linked private values | Need-driven agents' values correlate with each other and with true value, as in real markets | Pure | Stage 4 |
| Interpretability | SHAP and Integrated Gradients | The methods for the input-attribution leak check | Check | Each stage winner and Stage 6 |
| Interpretability | LIME for single odd trades | Explains one strange trade at a time | Check | Optional |
| Robust and adversarial RL | Constrained policy optimization (CPO) | Drawdown and inventory as hard constraints in the update, not reward terms | Pure | Stage 2 arm |
| Robust and adversarial RL | Reward-constrained PPO (RCPO) | A multiplier that learns how strong the per-step charge must be to keep inventory inside a set limit | Pure | Stage 2 arm, against the swept charge |
| Robust and adversarial RL | RARL adversary | The Stage 3 robust-RL arm: an RL agent sets market conditions within bounds to hurt the main agent | Pure | Stage 3 arm |
| Robust and adversarial RL | Adversarial observation test | Small bounded nudges to the inputs; a real edge should survive them | Check | Stage 3 winner and Stage 6 |
| Robust and adversarial RL | Worst-regime scoring | Each candidate's worst market type reported beside its average, and used by the regime check | Check | Every gate from Stage 3 |
| Robust and adversarial RL | Shield for hard limits | A filter outside the policy that blocks orders breaking limits such as order rate | Pure while outside the policy | Optional |
| Graph neural networks | Graph attention (GAT) | Attention over book levels in the encoder or over agents in the critic | Pure | Parked until after Stage 4 |
| Graph neural networks | GraphSAGE | Copes with a changing number of agents in the central critic | Pure | Parked until after Stage 4 |
| Graph neural networks | Message passing into the central critic | How graph features reach the training-only critic | Pure | Parked until after Stage 4 |
| Graph neural networks | Relational graph networks (R-GCN) | Typed edges, such as maker to taker | Pure | Optional, parked |
| Graph neural networks | Graph convolution over the agent population | A simpler graph critic | Pure | Optional, parked |
| Time-series foundation models | PatchTST-style patching | Cuts the window into short patches as the raw-stack encoder's input layout, trained by RL only | Pure | A variant of Stage 1 arm R, set in Stage 0 |
| Time-series foundation models | Frozen MOMENT encoder | A pretrained time-series encoder, frozen, as features against signatures | Grey: shaped by pretraining, not reward | Optional, only if you allow grey arms |

Three notes. RCPO and the Stage 0 charge sweep answer the same question, so the sweep sets the charge first and RCPO runs only as a Stage 2 arm against it, in the same ledger family. The high-confidence bound only decides the order in which arms run; passing still takes the usual bars. A Hamilton filter fitted on price data sits close to a predictor, so it stays outside the policy with the out-of-distribution guard as you chose (choice 13).

### Concepts from the past three years' top papers

Added on Dec 15 from the recent-papers part of the Top-cited papers doc (now section 9), which lists the ten most cited papers from the past three years in each of the 19 fields. That gives 84 concepts. 59 are new rows in section 8 and 25 fold into rows that were already there. None is a new counted arm: the new ones are checks, optional variants or parked, so the family bars stay where they were. All stay inside the pure-RL rule and your Dec 15 picks.

| Field | New in the design | Folded into what was there |
| --- | --- | --- |
| Multi-agent RL and game theory | Stopping rule for each self-play generation (Stage 3); separate advantage baseline per agent type, inside the central critic arm; fixed attacker and defender roles (optional) | Scenario proposer at learnable difficulty, into the RARL adversary; equilibrium mix, as a check on league sampling |
| Representation and self-supervised learning | None | LeJEPA regularizer, into the one JEPA arm; self-prediction as an auxiliary loss only, the rule already set |
| Statistics and experimental design | E-value tests with early stopping in the ledger (from Stage 2); conformal no-trade decision with per-market coverage (parked, outside the policy); nested hold-out for tuning (every stage) | Choosing which arms to trust under false discovery control, into the Benjamini-Yekutieli rule; per-market coverage, into the conformal row |
| AutoML and AI self-improvement | Darwin Gödel Machine archive for choosing parents (optional Stage 2 variant); meta-judge over the Red Queen judge (optional); second-pass revising policy (parked); written playbook and self-rewriting update rules (locked L3) | None |
| Continual learning and RL optimization | Adapter per regime and self-distillation from snapshots (parked); low-rank updates, old-regime replay, UPGD and Hare and Tortoise resets (optional) | None |
| Market microstructure and agent-based finance | AMM market type (optional Stage 3); LOB-Bench realism scores (Stage 5); loss-versus-rebalancing scoring, mixed CDA and AMM, auction-managed AMM (parked) | Dynamic fees, into the market rule sweep |
| Curriculum and open-ended learning | Reverse curriculum from mid-session starts; scenarios built from the agent's own losses (both optional Stage 3) | Bandit and UCB over market types and critic-estimated difficulty, into SFL; target success rate, into automatic domain randomization; fade-out, into the edge-dial curriculum; procedural markets, into market randomization |
| Meta-learning | Leave-one-market-type-out split (every gate from Stage 1); planner and executor trader (parked) | Sampled market rule sets, into market randomization |
| Risk management | Separate return and risk value heads (optional); extreme-value tail-risk line in the ledger (Stage 6) | Distributional critic, into risk-sensitive objectives; CVaR constraint, into CPO; generated stress paths, into the RARL adversary |
| Rough path theory | Jump-aware signatures (optional variant of arm S); signature-kernel realism test and path-dependent volatility check (Stage 5); signature-kernel causal tests (optional) | None |
| Simulation and compute | JaxMARL-HFT as the reference for the GPU port; MEAL benchmark (parked) | Training across generated markets for play against unseen bots, into market randomization and the held-out panel |
| Off-policy evaluation | None | Hard feasible region for inventory and losses, into the shield |
| Out-of-distribution and change detection | Prototype-distance regime scores (optional, in the guard); adapting ahead of scheduled changes (parked, grey) | Drift alarms on live features, into CUSUM; drift on policy embeddings, into the confidence check |
| Causal inference | Double machine learning for arm effects (optional); gym-CDA as a known-graph testbed (Stage 6); in-context causal estimates (parked) | Temporal causal discovery, into the Granger check |
| Mechanism design | Cross-checks against two double-auction MARL setups (Stage 5); bidder robustness and equilibrium-uniqueness checks and an exploiter aimed at no-regret bots (optional); learned manipulation-resistant rules and prediction-using rules (parked) | None |
| Interpretability | Sparse autoencoders, feature circuits, activation patching, transcoders (optional checks); readable KAN heads (parked) | None |
| Robust and adversarial RL | Worst-regime objective (optional Stage 3 arm); distributionally robust RL for sim-to-real (parked with the recorder); standard perturbation battery (Stage 6) | Robust Markov games, into the RARL adversary; changed dynamics, into the perturbation battery |
| Graph neural networks | Dynamic trader-interaction graph (parked); weight-space policy embeddings for diversity (optional) | Graph critic over agents, into message passing |
| Time-series foundation models | Multiscale encoder (optional variant of arm R); separate encoding of outside features (optional); ablation of each winner's largest component (from Stage 2); fixed benchmarking pipeline (every stage) | None |

Two notes. The conformal no-trade rule and adapting ahead of scheduled changes both lean on a forecast, so they stay parked and outside the policy. The many interpretability and causal items are cheap reads of frozen agents; they run on a stage winner only when its edge needs explaining.

## 6. Staged build plan

Seven stages (0 to 6) take the work from the reward fix to a sealed-test candidate in roughly 135 to 205 PC hours, because most parts are reused and the old standalone plasticity stage and the two league stages are folded in. The checks added on Dec 15 (a counted charge sweep, a market-type probe, a power check, a no-league control and long runs for realism) account for about 15 of those hours, and the evaluator refreshes and ranking checks for about 5 more. The 2023 to 2025 methods added later on Dec 15 (plasticity and network arms, a learnability curriculum and regularized self-play) add about 10 to 15 more, and the next five (an HL-Gauss critic arm and a league diversity arm) about 5 to 7 more. The six concepts from the top-cited papers (four league arms, Kyle-style and execution agents, and more realism checks) add about 12 to 20 more; the FDR rule costs none. The eight further AI fields in section 5 add about 14 to 24 more; graph networks and time-series foundation models are not counted. The 29 concepts from those fields' top-cited papers add about 10 to 16 more, mostly in Stages 0 and 2. Stage 1 runs three arms, as you chose on Dec 15, which saves about 10 hours. The 84 concepts from the past three years' top papers add about 7 to 12 more, all checks in Stages 1, 2, 3, 5 and 6; their optional and parked items are not counted. The GPU simulator, AMAGO, Advantage Alignment and the later Mamba and Neural CDE arms are not counted. Each stage has a pass bar written before it runs; a failed stage stops the plan and comes back to you. Stage numbers here are this plan's own; "the Dec 13 Stage 1 run" means gym-cda-rsi's run in PR 114.

Compute estimates assume one single-agent run takes about 50 minutes (from the Dec 13 Stage 1 run's 3 seeds in 2.5 hours) and that each S-series search took about 4 to 8 PC hours. League runs are assumed 3 to 6 times longer than a single-agent run. Treat the hours as rough until Stage 0 times a real run.

| Stage | Reuses (PR) | New build in gym-cda-rsi | Runs and PC time (estimate) | Pass bar |
| --- | --- | --- | --- | --- |
| 0. Fix the reward | Stage 1 run harness (PR 114), panel v6, sanity gate (PR 42), arms ledger (PR 71) | Per-step position charge and 200-lot cap; order-penalty ramp kept across restarts; log-signature transform of the snapshot stack; checks of the observation layout, pool sampling, per-episode bot share and episode length; a counted sweep of 3 to 4 charge strengths; the market-type probe; a check that zero-intelligence bots exist (added if not) and whether observations carry event times; an out-of-distribution score built on the market-type probe, with a CUSUM drift flag and a policy-confidence check; frequent batch auctions as one more market type; a short log of random-action episodes for the off-policy screen; a Myerson-Satterthwaite check before the bars are written | Smoke runs plus the charge sweep, about 9 to 14 hours | A flat agent scores about zero; same seed gives the same episode; no position exceeds 200 lots; signatures match a hand-checked example; a charge value chosen by the pre-set rule; probe and power check results written down before Stage 1 |
| 1. One agent learns, with the fix | The Stage 1 run and the Stage 1 test plan (signatures vs encoder) later in this section | Arms R (raw-stack encoder), S (signatures), and C (latest-snapshot control), the three arms you kept on Dec 15, all with the fix, fixed bots, no self-play; each also scored on a leave-one-market-type-out split | 15 runs, about 13 to 14 hours (more if the power check asks for more seeds) | Captures at least the set share of the oracle's edge in dial markets on at least 4 of 5 seeds (seed count set by the power check), with no harm in plain markets and positions inside 200 lots, and beats zero-intelligence bots in the same market; signatures learn faster on at least 4 of 5 seeds and beat the control. If every arm fails, the plan stops |
| 2. Search under the new reward | S-series PBT harness (PRs 86 to 91), Phase 3 method menu, cbp, cda\_disco\_rl, regime generator | Counted arms only: continual backprop on and off, DiscoRL's rule, an HL-Gauss critic, ReDo or scheduled resets, a SimBa-style network, one JEPA or MR.Q arm after cda\_jepa's review fixes (DreamerV3 left out); CPO and RCPO constraint arms; the Hamilton filter feeding the out-of-distribution guard, not the policy; an off-policy screen on saved runs (doubly robust estimates, with a high-confidence bound setting the run order) drops clear losers before any arm runs; break tests on each arm's P&L in the reports; ranking reported across seed counts and run lengths; e-value tests with early stopping in the ledger, a nested hold-out for tuning and an ablation of the winner's largest component | Capped, about 23 to 35 hours | A candidate clears the rising bar on panel v6 validation with no-harm passed, and replicates 5 of 5 on fresh seeds |
| 3. League | Phase 2 PSRO league and regime generator, Phase 3 mixed leagues | Snapshot pool sampled by win rate (if missing), main exploiter, league exploiter, a POET-style band on the regime generator; bots at 30 to 50% of flow; a no-league control that spends the same compute training one agent against fixed bots in the same randomized markets; SFL learnability sampling, automatic domain randomization, an MMD magnet term, a diversity bonus for the league exploiter, an EWC guard against old opponents, a training-only central critic (plain MAPPO as the baseline) and a RARL-style adversary that shifts market parameters, each as a short counted arm; worst-regime scoring at the gate and an adversarial observation test on the winner; a stopping rule for each self-play generation and a separate advantage baseline per agent type in the central critic; a Red Queen style evaluator: held-out panel and exploiters refreshed between phases, kept only if they rank better against the oracle edge | 5 seeds at about 3 to 5 hours plus the matched control and evaluator refreshes, about 45 to 73 hours with the seven short arms | Beats the held-out panel on at least 4 of 5 seeds at p below 0.01, and beats the no-league control; newer snapshots beat older; exploitability probe falls; off-diagonal gap stays small; stylized facts within loose bands |
| 4. Need-driven agents | The Stage 3 league | Liquidity traders, Kyle-style informed traders (size-blind), Almgren-Chriss execution agents, hedgers and makers as RL agents, swapped in step by step, at least a quarter of flow kept scripted; linked private values for the needy agents; the oracle re-measured after each swap | 3 to 4 swap steps, 3 seeds each, about 24 to 37 hours | Speculators keep the set share of the re-measured oracle edge on at least 4 of 5 seeds; liquidity traders hit at least 95% of targets by their deadlines; stylized facts as close as in Stage 3 or closer |
| 5. Realism check | Phase 1b calibration scorer (PR 17) | Scoring of simulated books against target stylized facts plus the Glosten-Milgrom spread response, Kyle's lambda, Amihud and Roll measures, the leverage effect and rough volatility; a small sweep of market rules (fees, tick size, matching) scored on realism and frozen before Stage 6; a Granger check on which bot flow leads price; LOB-Bench realism scores, a signature-kernel realism test, a path-dependent volatility check and cross-checks against two published double-auction MARL setups; dedicated long runs of frozen agents if episodes are too short; real-data scoring only once you turn the recorder on | About 11 to 16 hours on simulated books | Stylized facts inside set bands; the real-data part is reported, not gated, until recordings exist |
| 6. Sealed test | Ledger readiness check (PR 71) | A fresh sealed split, since earlier ones are spent; before it opens, edge attribution by switching off one bot type or dial at a time, and an input-attribution check (SHAP and Integrated Gradients) for leaks like the size tell, both also run on each stage's winner; the adversarial observation test; a validity checklist on each counted arm; a check that attribution recovers a known causal graph in gym-CDA, a standard perturbation battery and an extreme-value tail-risk line in the ledger | About 8 to 13 hours | Passes with the same bar used for G2 |

L3 (LLM-proposed code changes) is not a stage and stays locked (PR 65). It is an option after Stage 2 only if the searches stall, and only with your approval.

### A separate option: the simulator on the GPU

JAX-LOB (2023) runs a limit order book in JAX on the GPU, and PureJaxRL (2023) runs the whole PPO loop there too, with thousands of environments in parallel; both report large speedups over CPU simulators, and JaxMARL-HFT, a recent multi-agent build of the same idea, would be the reference for a port. With edges near +0.03% and a power check that may ask for more seeds, more samples per hour could help more than any method above. The cost is a port: gym-CDA's matching engine, bots and edge dials rewritten as pure JAX functions, then an equivalence test showing the port gives the same fills and P&L as the current simulator on the same seeds, before any result from it counts. As far as I know, JAX's GPU builds need Linux, so on your Windows PC it would run under WSL2. The port is mostly build time and isn't in the 135 to 205 hours. I suggest deciding after Stage 1, once a timed run shows whether sample count is the bottleneck.

### Checks in Stage 0 and before Stage 1

**Charge sweep (counted).** The plan rests on the per-step position charge, so its strength is a search, and the tries are counted. Run 3 to 4 strengths spread over about two orders of magnitude (a squared charge can be one extra value), 1 to 2 seeds each, short runs on the training panel only, every value logged as a variant in the arms ledger. The picking rule is set before the sweep: the lowest charge that keeps every position inside 200 lots and keeps trades per episode in dial markets above an idle floor fixed in advance. That rule guards against both failure modes at once: too high a charge and agents sit out, as S2's population did at about 1 trade per episode; too low and they make huge one-sided bets, as in the Dec 13 Stage 1 run and D10. If no value meets both, the sweep stops and comes back to you rather than widening.

**Market-type probe.** The project's notes blamed PPO as well as the reward, and D10's agent couldn't tell no-information markets from dial markets. A charge can't fix that. On saved checkpoints (D10, the Stage 1 run) and on the first new ones, train a small linear classifier on the policy's frozen hidden features to predict the market type and dial setting. It only reads features and changes no agent, so it is not a crutch, and it takes under an hour. If the features can't tell the markets apart, the problem is what the agent sees: inputs that reveal market activity (a longer signature window, or D7's market-activity input) come before more reward work. If they can, but the policy still acts the same in both, the problem is how the policy learns: the Stage 2 arms that replace PPO (DiscoRL, evolution strategies) move up.

**Power check.** Before Stage 1, check whether a true edge of about +0.03% to +0.1% could pass the rising bar plus 5-of-5 replication with the planned runs, using the Phase 0 noise floor and past seed spreads. A rough first look (inferred, assuming a one-sided t-test across seeds): the reported p-values put the seed-to-seed spread of trained agents' edge at roughly 0.06% for D9 and 0.3% for D10. With 5 seeds and a 0.06% spread, a true +0.03% edge gives a t of about 1.3, far short of a 0.005 bar, and +0.1% gives about 4.5, borderline. So the current setup probably cannot pass a small real edge. If the proper check agrees, the fix is chosen before Stage 1 and written down: more seeds (8 to 10), longer evaluation per seed, or one pre-registered primary test (one family, one market set, one metric) so the bar isn't divided as often. The bar is never loosened after results are in.

**Episode length.** Stage 0 confirms the episode length; the notes suggest 128 steps. Fat tails and volatility clustering need series of thousands of steps. If episodes are too short, stylized facts are measured on dedicated long runs of frozen agents (for example 20,000 steps or more), not on stitched episodes, because each reset breaks volatility clustering.

### Stage 1 test plan: signatures vs encoder

This subsection holds the full Signature vs encoder paired test plan (merged here on Dec 15). It is the Stage 1 representation test: Arms R, S and C in the stage table above. The separate plan doc still exists unchanged.

#### Question and design

The test asks one thing: does a fixed path-signature summary of the order book stack let a pure RL agent learn faster and replicate better than a learned encoder on the raw stack?

**Hypothesis.** Pure RL has only a noisy reward to teach the encoder what to keep. A signature hands the policy order information for free, so the reward has less to explain. If that is the bottleneck, the signature arm should reach its plateau sooner and replicate across more seeds.

**Design in one line.** Two arms that differ only in the observation front end, trained and judged on the same seeds and the same price paths, compared pair by pair, against a bar written down before the first run.

**What this test is not.** It does not try to beat G2, open the sealed test, or prove a tradeable edge. A win here means the signature front end goes into the next pure RL search; a loss means the encoder stays.

#### Assumptions to check in the code first

I wrote this from project notes and past chats, not from the cda\_rsi code. Each row is a guess to confirm or correct before anything is built.

| Assumption | Where it came from | Why it matters |
| --- | --- | --- |
| Observation is a stack of K book snapshots, each with L price levels of bid and ask price and size | Earlier chat in this channel | Sets the raw arm's input shape and the signature channels |
| Trades or signed volume per step are available to the agent | Assumed | Needed for the cumulative-flow channel; drop the channel if not |
| Training is PPO with an MLP policy and value head | Past review thread mentions PPO | Encoder arm design and parameter matching |
| Stage 1 setup: target-position action, mirrored buy/sell data, easy market at lag 16 with informed and noise bots | Stage 1 plan, Dec 13 | This test reuses Stage 1's market and action so only the observation changes |
| Reward pays per-step value at the hidden fundamental, with the order penalty ramped from about a quarter to full weight | Stage 1 plan and your stated rule | Reward must be identical in both arms |
| Seeds control both the bots' order flow and the fundamental path | Assumed | Needed for common random numbers (see Pairing and matching) |
| Evaluator and panel v6 can score any policy checkpoint unchanged | Assumed | Both arms judged by the same tool |

If the observation is already flattened features rather than raw levels, the raw arm uses what exists and the signature arm builds its channels from the same fields.

#### The arms

The two main arms differ only in what turns the snapshot stack into features for the policy. A cheap third arm checks whether history helps at all.

|  | Arm R: raw + encoder | Arm S: signature + small net | Arm C: latest only (control) |
| --- | --- | --- | --- |
| Book input | Full stack, K snapshots × L levels × (bid px, bid size, ask px, ask size), normalised | Log-signatures of 6 channels over two windows, plus the latest snapshot | Latest snapshot only |
| Front end | Learned: 2 temporal conv layers (32 filters, kernel 3) then flatten | Fixed calculation, no weights | None |
| Book features into the head | About 64 to 128 (encoder output) | 21 (level 2, last 10 steps) + 91 (level 3, last 50 steps) + latest snapshot | Latest snapshot |
| Own state (position, cash, time left) | Same | Same | Same |
| Policy and value heads | MLP, 2 × 64, shared trunk | Same | Same |
| Action, reward, PPO settings, step budget | Stage 1 setup | Same | Same |

**Why Arm C.** If neither R nor S beats C, the agent is not using history yet, and the R versus S comparison says nothing about signatures. C costs one extra run per seed, so I suggest keeping it.

**Held fixed across all arms:** market and bots, action space, reward and penalty ramp, PPO hyperparameters, learning rate schedule, entropy coefficient, total environment steps, evaluator.

#### Building the signature features

Each snapshot becomes one point on a 6-channel path; Arm S takes the log-signature of that path over two windows ending at the current step.

**Channels per snapshot**

1. **Time:** step index within the window, scaled to 0 to 1, so the signature sees pace as well as order.
2. **Mid change:** mid price minus the window's first mid, in ticks.
3. **Spread:** in ticks.
4. **Best-level imbalance:** (bid size − ask size) / (bid size + ask size) at the top level.
5. **Total-depth imbalance:** the same over all L levels, kept separate from channel 4 because you see them behave differently.
6. **Cumulative signed volume:** buy-initiated minus sell-initiated volume since the window start. If trades are not in the observation, use cumulative change in total depth instead and note it.

**Windows and levels**

| Window | Level | Features | Purpose |
| --- | --- | --- | --- |
| Last 10 snapshots | 2 (log-signature) | 21 | Short-term order of moves |
| Last 50 snapshots | 3 (log-signature) | 91 | Longer patterns, such as imbalance building before mid moves |

If K is under 50, the long window is the whole stack.

**Rules that keep it fixed and leak-free**

- **Scaling:** each channel divided by a fixed scale (median absolute value) measured once on training seeds only, then frozen. No running statistics, so the transform never changes during training.
- **No look-ahead:** windows end at the current snapshot. At episode start, pad by repeating the first snapshot.
- **Code check:** unit-test the signature against a known library (iisignature or esig) on random paths, and test that changing a future snapshot never changes today's features.
- **Cost:** a level 3 log-signature of a 50-point, 6-channel path is a few thousand multiplications per step, small next to the simulator.

#### Pairing and matching

Every comparison is arm against arm on the same seed and the same episodes, so market luck cancels and only the front end differs.

**Seeds.** 5 seeds, the same count as G2's replication. For each seed, Arms R, S and C use the same environment seed schedule, the same network init seed for the shared head, and the same PPO minibatch shuffling seed.

**Common random numbers.**

- **Training:** episode i of seed s draws the same fundamental path and bot order flow in every arm. Trajectories still drift apart once the agents act differently, but the outside randomness is shared.
- **Evaluation:** one fixed set of 200 eval episodes, seeds disjoint from training and from the sealed test. Every checkpoint of every arm plays the same 200 episodes, and results are compared per episode as R minus S.
- **Opponents:** fixed bots from the Stage 1 market, no self-play. Self-play would let each arm train against different opponents and break the pairing; it waits until one arm shows an edge.

**Parameters.** The policy and value heads are identical in all arms, so the main comparison isolates the front end. Arm R carries extra encoder weights, which is part of what is being tested. Report trainable parameter counts for each arm in the results.

**Compute.** Same number of environment steps per run. Wall-clock time is recorded but not matched, since the signature adds little and the encoder adds backprop cost.

#### What to measure

Two numbers decide the result, learning speed and replication; the rest explain it. All are scored on the fixed 200 eval episodes at 10 checkpoints, one every 10% of the step budget.

| Metric | How it is measured | Role |
| --- | --- | --- |
| Learning speed | Area under the eval-return curve across the 10 checkpoints, per seed | Decides |
| Replication | Seeds out of 5 whose final eval return, net of spread, is above zero at p < 0.01 (one-sided, per-episode bootstrap) | Decides |
| Eval return net of spread | Mean per episode, plus paired difference S minus R on the same episodes | Explains size of any gap |
| Position size | Mean and max absolute position, share of steps at the cap, signed mean over absolute mean (one-sidedness) | Guards against Stage 1's big one-sided bets |
| Trades per eval episode | Count, next to the passive control | Flags churn (Stage 1 had 350 to 417 against 21 to 46) |
| Lean-move | Correlation of position change with the next mid move | Shows whether the agent reads the book at all |
| Entropy per action head | Mean over training | Flags collapse or a policy that never commits |
| Train-eval gap | Train return minus eval return at the end | Flags luck from a few big episodes |
| Value explained variance | From PPO logs | Shows whether the critic can read the observation |

Log these from the first checkpoint and stop a run early only on the Stage 1 stop rules, applied the same way to every arm.

#### Success bar, fixed before the first run

The signature arm wins only if it clears all four lines below; the bar is committed to the repo, with its commit hash noted, before any run starts.

| Outcome | Rule |
| --- | --- |
| Signature wins | S beats R on learning speed on at least 4 of 5 seeds, with mean gain of 20% or more; S replicates on at least 3 of 5 seeds and on more seeds than R; S's mean absolute position is no more than 10% above R's; S beats C on learning speed on at least 4 of 5 seeds |
| Encoder wins | R beats S on learning speed on at least 4 of 5 seeds and replicates on at least as many seeds |
| No difference | Anything else. Read as: the observation is not the bottleneck, and the next step is on the reward side |
| History unused | Neither R nor S beats C on at least 4 of 5 seeds. The R versus S result is then set aside |

**Counting tries.** This test is one entry in the variant log, with three arms. If the windows, levels or channels are changed after seeing results, each change is a new logged try, and any follow-up confirmation must pass at p < 0.01 divided by the number of tries so far.

**Sealed test and panel v6.** Neither is used here. The sealed test stays unopened, and panel v6 is kept for a candidate that later clears the edge bar, not for a front-end comparison.

**Replication threshold note.** With 5 seeds, 4 of 5 is a strong majority but not proof on its own; that is why it is paired with the size-of-gain and replication lines rather than standing alone.

#### How it fits with the position fix

The position fix (a per-step position charge plus a 200-lot cap) is on in every arm, as you chose on Dec 15, because without it both arms would likely repeat Stage 1's huge one-sided bets and the comparison would drown in size-driven luck. It is a reward and action change, so it goes into all three arms identically and does not affect the pairing. The options were: 1, fix on in all arms, 15 runs (chosen: tests the front end in a setup that can actually learn); 2, fix off, 15 runs (starts at once, but a likely shared failure would read as no difference); 3, both, 30 runs (also measures the fix and any interaction, at double the PC time).

With option 1 the 200-lot cap also makes the position-size guard in the success bar easier to read, since neither arm can hide a lucky streak behind a 1,000-lot position.

#### Pure RL check

All three arms learn only from the RL reward; anything that adds a prediction target or pre-trained weights is left out of this test.

| Item | In the main arms? | Why |
| --- | --- | --- |
| Signature transform | Yes | A fixed calculation on the observation, like taking a difference. No weights, no target |
| Fixed channel scaling | Yes | Constants measured once, then frozen |
| Temporal conv encoder in Arm R | Yes | Trained end to end by the PPO loss only |
| Position charge and 200-lot cap | Yes (option 1 chosen) | Reward and action change, not a predictor |
| Auxiliary loss such as "predict the next snapshot" or "predict the mid move" | **No** | A supervised prediction target, which is a predictor by your standard |
| Encoder pre-trained on book data, or reconstruction loss (autoencoder) | **No** | A warm start |
| Learned channel mix before the signature | No, not in this test | Allowed under pure RL, but it adds a third variable; a later test if S wins |
| Signature into a small encoder (the middle ground) | No, not in this test | Same reason; a natural follow-up |

If you later want to try an auxiliary loss anyway, it should be its own logged try with its own arm, so it never mixes into this result.

#### Risks

The biggest risk is a shared failure: if neither arm learns, the test says little about signatures, which is why Arm C and the position fix are in the plan.

| Risk | Effect | How the plan handles it |
| --- | --- | --- |
| Both arms fail, as Stage 1 did | Result reads as no difference | Position fix on (option 1), Arm C to check history use, early stop rules |
| Encoder too small or too large | Unfair to Arm R | Use a standard 2-layer conv; report parameter counts; size changes after results count as new tries |
| Channels miss what matters, such as depth shape at one moment | Unfair to Arm S | Latest snapshot is fed beside the signature |
| Look-ahead in the feature code | False win for S | Future-change unit test (see Building the signature features) |
| Scaling fitted on eval or sealed data | Leak | Scales measured on training seeds only, then frozen |
| 5 seeds too few to tell a small gap | Inconclusive | Bar asks for a large gain (20%) plus replication; a small gap counts as no difference |
| Tuning windows after seeing results | Overfitting to this test | Every change is a logged try with a stricter bar |
| Assumptions above are wrong | Plan needs rework | Check the code before building |

#### Run order and decisions

Both choices are made (position fix option 1, fix on in all arms; keep three arms R, S and C with no Mamba arm, both chosen Dec 15), and the plan is ready to build. Mamba and Neural CDE arms are left for later, optional tests.

**Order of work**

1. Check the assumptions above against the cda\_rsi code, read only.
2. Build the signature module and its unit tests, plus the Arm R encoder.
3. Commit the success bar and note the commit hash.
4. Smoke test: one seed, 10% of the step budget, all three arms, to catch crashes and check logging.
5. Full runs, interleaved by seed (R, S, C for seed 1, then seed 2, and so on), so a stopped batch still leaves complete pairs.
6. Judge against the bar and record the result in the variant log.

**Time estimate.** Stage 1 ran 3 seeds in about 2.5 hours, so about 50 minutes per run. 15 runs is about 12.5 hours, a little more for Arm R's encoder; with the leave-one-market-type-out scoring added, the stage table above gives 13 to 14 hours. This is a rough guess from one past run, not a measurement.

### Decisions for you

**Decided on Dec 15.** You chose the position fix on in all arms, three Stage 1 arms, and my suggested pick for every other item below, so each now stands as written. The hand-off of Stage 0 to gym-cda-rsi, the last item, is separate and still waits for your yes.

1. Reopening the pure-RL line once. The S-series ended it under its stop rule; I suggest one counted try (Stage 1), because the per-step charge with a 200-lot cap is the one fix not yet tried, and the plan stops if it fails.
2. Position fix setup for Stage 1: decided on Dec 15. You chose the fix on in all arms, at the strength the Stage 0 sweep picks.
3. Where the pure-RL line sits for JEPA, MR.Q and other self-predictive losses, and for DreamerV3. I suggest at most one counted Stage 2 arm, after cda\_jepa's open review issues are fixed; MR.Q under the same ruling as JEPA, and DreamerV3 left out because it also plans inside a model of the market.
4. Whether DiscoRL's released rule counts as pure RL. I suggest yes, as one counted Stage 2 arm using the existing wiring.
5. Exogenous bot share. I suggest 30 to 50% of flow through Stage 3, then a step-by-step swap for need-driven RL agents in Stage 4, keeping at least a quarter scripted until Stage 4 passes.
6. Whether the realism gate can block a stage that passes on edge. I suggest yes from Stage 3 with loose bands; the real-data check waits until you turn the recorder on.
7. The share of the oracle's edge a pass must capture. I suggest at least a quarter in dial markets, plus no harm in plain markets.
8. What to change if the power check says a small edge can't pass. I suggest more seeds and longer evaluation, with one pre-registered primary test, decided before Stage 1.
9. Whether the Stage 3 judge may change between phases (Red Queen style). I suggest yes, refreshed only between phases and only when it ranks better against the oracle edge and the sealed test.
10. The 2023 to 2025 methods added on Dec 15. I suggest each as its own counted arm, none switched on by default: Mamba as a later optional arm after Stage 1, since you kept Stage 1 to three arms, ReDo or resets and a SimBa-style network in Stage 2, an HL-Gauss critic as the first Stage 2 arm, and the learnability curriculum, the MMD magnet term and the diversity bonus in Stage 3. AMAGO waits until after Stage 3 and Advantage Alignment until after Stage 4. The six from the top-cited papers join the same way: the Neural CDE as a later optional arm if Stage 0 finds event times, four short league arms in Stage 3, and the new agent types as one more Stage 4 swap step. Of the eight further fields, the robust-RL adversary is a Stage 3 arm and the rest are checks; graph networks wait until after Stage 4 and time-series foundation models stay out. Their top-cited papers add CPO and RCPO as Stage 2 arms and otherwise checks, with the graph and foundation-model ones parked or optional. Dropping some when you revise them later also eases the bar for the rest.
11. Whether to port the simulator to the GPU. I suggest deciding after Stage 1, once a timed run shows whether sample count is the bottleneck; it would run under WSL2 on your PC.
12. Whether the arms ledger screens arms with the Benjamini-Yekutieli rule and per-market ranking. I suggest yes within each stage, keeping the sealed test and 5-seed replication as the final proof.
13. Where the out-of-distribution guard sits. I suggest outside the policy, cutting size or sitting out when the market looks unlike training, so the policy itself stays pure RL. The same ruling covers a fixed Hamilton-filter regime probability: I suggest it feeds the guard, not the policy.
14. Separately: approving the hand-off of Stage 0 to gym-cda-rsi for building. Hyperagents and LLM-evolved RL algorithms stay locked with L3 either way. Nothing is built until you say so.

## 7. Risks and open questions

The biggest risk is that a self-play edge is an edge against gym-CDA's bots and against weaker copies, not against real markets. The design limits that risk with held-out opponents, randomized markets and regime checks, but cannot remove it without real data. A second risk is repeating what already failed: the RL-only search line ended under its stop rule (S2), so this plan reopens it once, behind the position fix, and stops again if Stage 1 fails.

- **Realism and edge pull apart.** A more realistic book usually means fewer easy edges, because informed flow is harder to read and makers price it in. If realism improves while edge shrinks, that may be the market working, not the agents failing. This is why the two are judged separately.
- **Zero-sum ceiling.** Among learning agents, gains are mostly transfers. Lasting edge needs the bots, or a real counterparty, to lose. If bot share falls too far, no agent can show a lasting edge. Need-driven agents (section 1) keep outside reasons to trade once the bots are reduced, but if they learn to hide their needs too well, edge can shrink toward zero. Their needs stay random and forced, and Stage 4 keeps a scripted anchor.
- **Tacit collusion.** Makers in a league can learn to keep spreads wide together. The bots' trading costs and spread distributions will show it.
- **Fat tails.** The closest published RL market reproduced stylized facts but with far thinner tails than real data, so the realism gate needs loose bands at first.
- **Compute.** League runs on one PC limit population size; PBT works best at 20 to 40 members, and this plan uses 4 to 8. Results may be noisier than the papers suggest.
- **Search overfitting.** Each RSI level adds tries. Without the ledger and rising bar, a lucky variant will pass, as nearly happened with U1 at p 0.013 against a 0.01 bar.
- **Plasticity vs stability.** Continual backprop resets units; too high a rate can erase a good policy. Its rate and maturity threshold need a small check in Stage 2.
- **Transfer gap to real markets.** Real books have far more participants, latency, queue priority, fees and news. A sim-trained policy would need recorded real data (on hold with the crypto recorder) and paper trading (on hold) before any live use.
- **Simulator quirks.** Fresh sealed splits guard against search luck, not against quirks of the simulator. Every split comes from the same gym-CDA, so an edge that exists only because of how the simulator builds informed flow would pass them all. The oracle-relative bar limits this, and only the real-data check, on hold with the recorder, tests it.
- **Stage 0 cost.** The plan comes from project notes, not code, so Stage 0 may cost more than estimated, for example if the Phase 2 league lacks win-rate sampling or the regime generator can't set bot share per episode.
- **A moving judge.** Refreshing the panel can let agents and judge drift together, so each new panel must rank better against fixed ground truth (oracle edge, sealed test) before it replaces the old one, and the sealed test itself never changes within a family.
- **Arm count: **the Dec 15 additions bring about twelve more counted arms across Stages 2 and 3. Each raises the bar for every other arm in its family, so a small true edge gets harder to confirm. Pruning them when you revise the list is the main fix. The Benjamini-Yekutieli rule eases this a little, but it limits the share of false wins rather than ruling them out, so the sealed test and replication stay the proof. The past three years' concepts add no counted arm, but 167 concepts is far more than one PC can build; the optional and parked items are the first to prune.
- **Opponent shaping: **an agent that learns how its trades move others could learn to bait the needy agents into bad trades, which looks like manipulation more than edge. If Advantage Alignment is ever tried, the collusion watch and the liquidity traders' costs are the checks.
- **Fixes that pull against each other: **EWC holds important weights in place while ReDo, resets and continual backprop free weights up. Stacked, they can cancel out, so each is judged alone first.
- **Market rules that flatter the agents: **a mechanism-design sweep could pick fees or tick sizes that make the agents look good. Rules are scored on realism only, taken from real exchange specs where possible, and frozen before the sealed test.

### Open questions

- What exactly is in gym-CDA's observation, and can bot share and edge dials be set per episode? Stage 0 answers this.
- Does the Phase 2 league already sample its snapshot pool by win rate, and can the regime generator set bot share per episode? Stage 0 checks both in the code.
- Can the PC hold 4 to 8 PBT members plus exploiters at once, or must they run in turns?
- This plan sits inside the Dec 13 design review's roadmap (Phases A to E). That review judges whether the objective is reachable at all; this doc lays out how to try within it.

## 8. All concepts by research field

Every concept in this design as of Dec 15, 167 in all (59 of them from the past three years' top papers, with 25 more of those folded into earlier rows), grouped into the 11 fields of the Top-cited papers doc (now section 9) and the eight further fields in section 5. The number after each field is its count. "Check" means a measure or test that trains nothing, so the pure-RL rule doesn't apply to it. A concept that spans two fields sits in the one it draws on most.

| Field | Concept | Stage or status | Pure RL? |
| --- | --- | --- | --- |
| Multi-agent RL and game theory (16) | League with snapshot pool sampled by win rate (prioritized fictitious self-play), with the sampling mix checked against the equilibrium mix | Stage 3 | Pure |
|  | Main exploiter and league exploiter | Stage 3 | Pure |
|  | Shared policy with agent types (Option E) | Core from Stage 3 | Pure |
|  | PSRO cross-play matrix and off-diagonal gap | Built (Phase 2); measure from Stage 3 | Check |
|  | Exploitability probe | Measure from Stage 3 | Check |
|  | Regularized self-play (Magnetic Mirror Descent) | Stage 3 arm | Pure |
|  | Policy-space diversity PSRO | Stage 3 arm | Pure |
|  | Training-only central critic (MADDPG, MAPPO) | Stage 3 arm; plain MAPPO is the baseline | Pure |
|  | Counterfactual baseline (COMA-style) | Optional | Pure |
|  | Opponent shaping (Advantage Alignment) | Parked until after Stage 4 | Pure, trains with others' advantages |
|  | Opponent modelling | Parked | Pure if implicit, grey if a prediction head |
|  | Mean-field approximation | Parked | Pure |
|  | Collusion watch | Monitor from Stage 3 | Check |
|  | Stopping rule for each self-play generation | Stage 3 | Check |
|  | Separate advantage baseline per agent type | Stage 3, inside the central critic arm | Pure |
|  | Fixed attacker and defender roles | Optional | Pure |
| Representation and self-supervised learning (10) | Small encoder over the raw snapshot stack (arm R) | Stage 1 arm | Pure |
|  | Mamba encoder over the same window (arm M) | Later optional arm, after Stage 1 | Pure |
|  | Signatures fed into a small encoder | After Stage 1, if both help | Pure |
|  | SimBa-style network (BRO's network part) | Stage 2 arm | Pure |
|  | Data augmentation or contrastive loss (CURL-style) | Optional arm | Grey, close to pure |
|  | JEPA (with the LeJEPA regularizer), SPR, BYOL-style self-prediction (cda\_jepa), as an auxiliary loss only, never for planning | One counted Stage 2 arm, after cda\_jepa's review fixes | Grey |
|  | MR.Q | Same ruling as JEPA | Grey |
|  | World model (DreamerV3) | Parked | Grey, close to a crutch |
|  | Intrinsic motivation or curiosity | Parked | Grey when it uses prediction error |
|  | Supervised price predictor, warm start from G2, behaviour cloning | Excluded | Crutch |
| Statistics and experimental design (12) | Arms ledger logging every variant | Built (PR 71); every stage | Check |
|  | Rising bar (Bonferroni-style) | Every family | Check |
|  | Benjamini-Yekutieli false discovery rule with per-market ranking (Demšar), also deciding which arms to trust | Every stage | Check |
|  | Three data splits and a fresh sealed test | Stage 6 | Check |
|  | 5-seed replication | Every candidate | Check |
|  | Power check | Stage 0 | Check |
|  | Common random numbers | Core | Check |
|  | Twin-environment baseline | Optional | Pure |
|  | Stable ranking across seed counts and run lengths (Evolution or Illusion) | Every counted search | Check |
|  | E-value tests with early stopping in the arms ledger | From Stage 2 | Check |
|  | Conformal no-trade decision, coverage checked per market type | Parked, outside the policy if ever used | Crutch inside the policy |
|  | Nested hold-out for tuning | Every stage | Check |
| AutoML and AI self-improvement (14) | Population-based training (S-series harness) | Stage 2 | Pure |
|  | Counted searches over the Phase 3 method menu | Stages 2 and 3 | Pure |
|  | DiscoRL update rule | Stage 2 arm | Pure, as you chose |
|  | Red Queen style judge | Stage 3 | Check |
|  | AlphaEvolve-style LLM code changes | Locked (L3) | Depends on the change |
|  | Hyperagents | Locked (L3) | Depends on the change |
|  | LLM-evolved RL algorithms | Locked (L3) | Depends on the change |
|  | Eureka (LLM-written rewards) | Locked (L3) | Depends on the change |
|  | FunSearch | Locked (L3) | Depends on the change |
|  | Darwin Gödel Machine archive for choosing parents | Optional variant of the Stage 2 search | Pure |
|  | Meta-judge over the Red Queen judge | Optional | Check |
|  | Second-pass policy that revises its own orders | Parked | Pure |
|  | Written strategy playbook | Locked (L3) | Depends on the change |
|  | Self-rewriting update rules | Locked (L3) | Depends on the change |
| Continual learning and RL optimization (12) | PPO | Built; the base learner | Pure |
|  | Continual backprop (cbp) | Stage 2 arm, then on in the league | Pure |
|  | ReDo, scheduled resets (BBF), shrink and perturb | Stage 2 arm | Pure |
|  | Forgetting guard (EWC, Synaptic Intelligence) | Stage 3 arm | Pure |
|  | Critic as classification (HL-Gauss, symlog) | First Stage 2 arm | Pure |
|  | Evolution strategies | Later Stage 2 arm | Pure |
|  | Adapter per market regime | Parked | Pure if switched by a fixed rule |
|  | Low-rank updates that avoid interference | Optional | Pure |
|  | Self-distillation from league snapshots | Parked | Grey, learns from old policies |
|  | Replay of generated old-regime episodes | Optional, beside EWC | Pure |
|  | Utility-based perturbed gradient descent (UPGD) | Optional, beside cbp | Pure |
|  | Hare and Tortoise resets | Optional | Pure |
| Market microstructure and agent-based finance (14) | Exogenous informed and noise bots at 30 to 50% of flow | Stages 1 to 3 | Scripted bots |
|  | Need-driven agents: liquidity traders, hedgers, informed traders, makers | Stage 4 | Pure |
|  | Kyle-style informed and Almgren-Chriss execution agents | Stage 4 | Pure |
|  | Stylized facts dashboard and gate | Gate from Stage 3; Stage 5 | Check |
|  | Glosten-Milgrom, Kyle lambda, Amihud, Roll, leverage effect, rough volatility | Stage 5 | Check |
|  | Zero-intelligence floor (Gode-Sunder) | Every gate from Stage 1 | Check |
|  | Pass bar set against the oracle's edge | Every gate | Check |
|  | Size-blind signed flow in the inputs | Core | Pure |
|  | Offline RL on recorded real books | Parked with the recorder | Pure RL on real data |
|  | Automated market maker (AMM) as a market type | Optional, Stage 3 randomization | Pure (a market setting) |
|  | Liquidity providers scored by loss-versus-rebalancing | Parked, with the AMM | Check |
|  | Mixed CDA and AMM market | Parked | Pure (a market setting) |
|  | LOB-Bench realism scores | Stage 5 | Check |
|  | Auction-managed AMM | Parked | Pure (a market setting) |
| Curriculum and open-ended learning (8) | Market randomization (Phase 2 regime generator), with procedurally generated markets and sampled market rule sets, for play against unseen bots | Built; reuse from Stage 1 | Pure |
|  | Edge-dial curriculum from easy to hard, with easy markets faded out | Stage 3 | Pure |
|  | POET-style band on the regime generator | Stage 3 | Pure |
|  | Learnability curriculum (SFL), with a bandit or UCB choosing market types and regime generators by learnability or critic-estimated difficulty | Stage 3 arm | Pure |
|  | Automatic domain randomization, widened to hold a target success rate | Stage 3 arm | Pure |
|  | Regime invariance as a selection rule | Every gate | Check |
|  | Reverse curriculum from mid-session starts | Optional, Stage 3 | Pure |
|  | Scenarios built from the agent's own losses | Optional, Stage 3 | Pure |
| Meta-learning (4) | In-context RL with long memory (AMAGO) | After Stage 3 | Pure |
|  | Meta-RL for fast adaptation | Parked | Pure |
|  | Leave-one-market-type-out split | Every gate from Stage 1 | Check |
|  | Two-level planner and executor trader | Parked | Pure |
| Risk management (10) | Per-step position charge | Stage 0 | Pure |
|  | 200-lot hard cap | Stage 0 | Pure |
|  | Counted charge sweep | Stage 0 | Check |
|  | Order penalty ramp kept across restarts | Your standing rule; Stage 0 | Pure |
|  | Volatility scaling of the reward | Core | Pure |
|  | Position check at every gate | Every gate | Check |
|  | Risk-sensitive objectives (CVaR, drawdown) through a distributional critic | Later, once an edge exists | Pure |
|  | Calibrated uncertainty for sizing | Parked | Conformal is a crutch, ensemble is grey |
|  | Separate return and risk value heads | Optional | Pure |
|  | Extreme-value tail-risk line in the ledger | Stage 6 | Check |
| Rough path theory (6) | Log-signature features (arm S) | Stage 1 arm, core | Pure |
|  | Neural CDE encoder (arm N) | Later optional arm, after Stage 1, if Stage 0 finds event times | Pure |
|  | Jump-aware signatures | Optional variant of arm S | Pure |
|  | Signature-kernel realism test | Stage 5; real data once the recorder is on | Check |
|  | Signature-kernel causal tests | Optional | Check |
|  | Path-dependent volatility check | Stage 5 | Check |
| High-performance computing for RL (3) | GPU simulator (JAX-LOB, PureJaxRL) | Separate decision after Stage 1 | Pure (speed only) |
|  | JaxMARL-HFT as the reference build | With the GPU decision | Pure (speed only) |
|  | MEAL continual multi-agent benchmark | Parked | Check |
| Off-policy evaluation (3) | Off-policy screen with doubly robust and per-decision importance sampling | Stage 2 screen | Check |
|  | High-confidence lower bound to order which arms run first | Stage 2 screen | Check |
|  | Log of random-action episodes | Stage 0 | Check |
| Out-of-distribution and change detection (9) | Out-of-distribution guard built on the market-type probe | Stage 0, outside the policy | Pure while outside the policy |
|  | Market-type probe on frozen features | Stage 0 | Check |
|  | CUSUM flag on order flow and spread, later on live features | Stage 0, then every run | Check |
|  | Bai-Perron break test on arm P&L | Stage 2 to 6 reports | Check |
|  | Policy-confidence check on held-out markets, with drift checks on policy embeddings | Stage 0, part of the guard's score | Check |
|  | Hamilton-filter regime probability as an input | Feeds the guard, not the policy | Pure if fixed, grey if learned |
|  | Isolation-forest anomaly score | Optional | Check |
|  | Prototype-distance regime scores | Optional, in the guard | Check |
|  | Adapting ahead of scheduled regime changes | Parked | Grey, needs a forecast |
| Causal inference (6) | Intervention ablations (edge attribution) | Each stage winner and Stage 6 | Check |
|  | Granger check and temporal causal discovery of which bot flow leads price | Stages 5 and 6 | Check |
|  | Validity checklist for each experiment | Every counted arm | Check |
|  | Double machine learning for arm effects | Optional | Check |
|  | gym-CDA as a causal testbed with a known graph | Stage 6 | Check |
|  | In-context causal effect estimates | Parked | Check |
| Mechanism design (10) | Market rule sweep scored on realism (fees, including dynamic fees, tick size, matching) | Stage 5, frozen before Stage 6 | Check (market rules) |
|  | Frequent batch auctions as a market type | Stage 0 probe, Stage 3 randomization | Pure (a market setting) |
|  | Myerson-Satterthwaite check on the pass bar | Stage 0 | Check |
|  | Linked private values for need-driven agents | Stage 4 | Pure |
|  | Two double-auction MARL setups as cross-checks | Stage 5 | Check |
|  | Learned rules that resist manipulation | Parked | Check (market rules) |
|  | Bidder robustness test | Optional | Check |
|  | Equilibrium-uniqueness check | Optional | Check |
|  | Exploiter aimed at no-regret bots | Optional, Stage 3 | Pure |
|  | Rules that use predictions but stay safe when they are wrong | Parked | Check (market rules) |
| Interpretability (7) | Input attribution with SHAP and Integrated Gradients | Each stage winner and Stage 6 | Check |
|  | LIME for single odd trades | Optional | Check |
|  | Sparse autoencoders on policy activations | Optional | Check |
|  | Feature circuits | Optional | Check |
|  | Activation patching | Optional | Check |
|  | Transcoders | Optional | Check |
|  | Readable KAN heads | Parked | Pure |
| Robust and adversarial RL (9) | Adversary that sets market conditions (RARL), also as a robust Markov game, a scenario proposer at learnable difficulty and a source of generated stress paths | Stage 3 arm | Pure |
|  | Constrained policy optimization on drawdown, inventory and a CVaR limit (CPO) | Stage 2 arm | Pure |
|  | Reward-constrained PPO setting the charge (RCPO) | Stage 2 arm | Pure |
|  | Adversarial observation test | Stage 3 winner and Stage 6 | Check |
|  | Worst-regime scoring | Every gate from Stage 3 | Check |
|  | Shield for hard limits such as order rate, inventory and losses (a hard feasible region) | Optional | Pure while outside the policy |
|  | Worst-regime objective across market types | Optional Stage 3 arm | Pure |
|  | Distributionally robust RL for sim-to-real | Parked with the recorder | Pure |
|  | Standard perturbation battery, including changed dynamics | Stage 6 | Check |
| Graph neural networks (7) | Graph attention over book levels and agents | Parked until after Stage 4 | Pure |
|  | GraphSAGE for a changing number of agents | Parked until after Stage 4 | Pure |
|  | Message passing into the central critic (a graph critic over agents) | Parked until after Stage 4 | Pure |
|  | Relational graph networks with typed edges (R-GCN) | Optional, parked | Pure |
|  | Graph convolution over the agent population | Optional, parked | Pure |
|  | Dynamic trader-interaction graph | Parked | Pure |
|  | Weight-space embeddings of league policies for diversity | Optional variant of the diversity arm | Pure |
| Time-series foundation models (7) | PatchTST-style patching as the raw encoder's input layout | Variant of Stage 1 arm R | Pure |
|  | Frozen MOMENT encoder against signatures | Parked; the one grey arm goes to JEPA or MR.Q | Grey |
|  | Pretrained price forecasting models | Excluded | Crutch |
|  | Multiscale observation encoder | Optional variant of arm R | Pure |
|  | Separate encoding of outside features | Optional | Pure |
|  | Ablation of each winner's largest component | Each stage winner from Stage 2 | Check |
|  | Fixed benchmarking pipeline | Every stage | Check |

## 9. Top-cited papers behind the concepts

This section holds the full research from the Top-cited papers by design domain doc, merged here on Dec 15; that doc still exists unchanged. Its 19 fields use the same names and order as [section 8](#8-all-concepts-by-research-field), so each paper's Key concept and In design? columns point to the concept rows for the same field there. The In design? column was checked against the design as it stood when each list was made; every concept you picked from these lists has since been added to section 8.

### Summary

The all-time most cited papers are mostly foundations the design already builds on, such as PPO, self-play leagues, curriculum, domain randomization, CVaR and signatures. A handful of concepts are missing from the design and fit the pure-RL rule. These are the strongest:

1. **Arms ledger under false discovery rate control:** use Benjamini and Yekutieli's form, which holds when arms share seeds and markets, and rank arms per market type as Demšar does. This is a cheaper and more principled version of the rising bar.
2. **Training-only central critic:** a value function that sees every trader's inventory and orders during training, while each policy acts on its own view. This comes from MADDPG and MAPPO. It is pure RL, and plain MAPPO is the baseline every other arm has to beat.
3. **Forgetting guard for the league:** an EWC or synaptic-intelligence penalty that keeps skill against old opponents as the league moves on.
4. **Microstructure agents and checks:** a Kyle-style informed trader and Almgren-Chriss execution agents as need-driven types. In the realism gate, add a Glosten-Milgrom spread test, Amihud and Roll measures, the leverage effect, rough volatility, and zero-intelligence bots as the floor learned agents must beat.
5. **Automatic domain randomization:** widen market-parameter ranges once agents cope with them, as OpenAI did for the Rubik's cube hand.
6. **Neural controlled differential equation encoder:** an RL-trained encoder for irregular event-time order flow, run beside the signature arm.

Smaller ideas: Optuna-style early pruning of weak trials to save PC hours; win-rate-weighted opponent sampling (PFSP) if the snapshot pool samples uniformly; a fixed evaluation protocol in the style of revisiting ALE.

The self-supervised papers (BERT, SimCLR, MoCo) are all grey self-prediction losses. The few-shot meta-learning papers would only help as regime classifiers, which is a crutch. You picked all six concepts above for the MARL design on 15 December 2026.

Fields 12 to 19 add these concepts that the design lacks and that fit the pure-RL rule. Items marked maybe are weaker fits.

- **Off-policy evaluation:** doubly robust and per-decision importance sampling to pre-screen arms on logged episodes; a high-confidence lower bound as the promotion rule; a replay log of random-action episodes to feed both.
- **Out-of-distribution and change detection:** a CUSUM flag on order flow and spread, as an observation and a drift monitor; a Bai-Perron break test on arm P\&L; a Hamilton-filter regime probability as an observation (pure if fixed, grey if learned); a policy-confidence check on held-out markets; an isolation-forest anomaly score as an observation (maybe).
- **Causal inference:** intervention ablations on the simulator; a Granger check on which bot type's flow leads price; a validity checklist for each experiment.
- **Mechanism design:** a frequent batch auction market type in the market-type probe; a Myerson-Satterthwaite check on the oracle pass bar; linked private values for need-driven agents.
- **Interpretability:** SHAP and Integrated Gradients as a leak check; LIME for single odd trades (maybe).
- **Robust and adversarial RL:** a CPO constraint on drawdown and inventory; an RCPO multiplier to set the per-step charge; a RARL adversary that sets market conditions; an adversarial observation test; worst-regime scoring; a shield for limits such as order rate (maybe).
- **Graph networks:** attention (GAT) over book levels and agents; GraphSAGE for a varying agent count; message passing that feeds the central critic; typed edges with R-GCN (maybe); a GCN over the agent population (maybe).
- **Time-series foundation models:** all are crutches except PatchTST-style patching as the policy encoder's input layout (pure); a frozen MOMENT encoder as a grey arm against signatures (maybe).

Concepts from the recent papers that the MARL design lacks (checked against the design's concept list as of the last round), by field:

- **1 Multi-agent:** a proposer agent that sets scenarios at learnable difficulty; a stopping rule per self-play generation; updating toward the equilibrium mix from head-to-head win rates; fixed attacker and defender roles; a separate advantage baseline per role.
- **2 Representation:** the LeJEPA regularizer for cda\_jepa; keeping self-prediction as an auxiliary loss only, never for planning.
- **3 Statistics:** anytime-valid e-value tests with early stopping in the arms ledger; a conformal no-trade decision; conformal coverage per market type; choosing which arms to trust with false-discovery-rate control; a nested hold-out for tuning.
- **4 Self-improvement:** archive-based parent selection (Darwin Gödel Machine); a meta-judge that grades the Stage 3 judge; a second-pass policy that revises the first; locked L3 only: a written playbook, self-rewriting update rules.
- **5 Continual:** one adapter per regime; interference-free low-rank updates; self-distillation from league snapshots; replay of generated old-regime episodes; UPGD; Hare and Tortoise resets.
- **6 Microstructure:** an AMM market type; liquidity-provider agents scored with loss-versus-rebalancing; fee rules including dynamic fees; a mixed CDA plus AMM market; LOB-Bench realism scores; an auction-managed AMM.
- **7 Curriculum:** a bandit over market types rewarded by absolute advantage; target-success difficulty; easy-to-hard with fade-out; reverse curriculum from mid-session starts; procedurally generated markets; critic-based difficulty estimates; UCB sampling over regime generators; new scenarios built from the agent's losses.
- **8 Meta-learning:** a leave-one-market-type-out split; sampled market rule sets; a two-level planner and executor trader.
- **9 Risk:** a distributional critic with a risk objective; a CVaR constraint; training on generated stress paths; separate reward heads for return and risk; an extreme-value tail-risk line in the ledger.
- **10 Rough paths:** jump-aware signatures; a signature-kernel realism test against real data; signature-kernel causal tests; a path-dependent volatility check.
- **11 Simulation:** training across generated market distributions for zero-shot play against unseen bots; JaxMARL-HFT as a reference GPU order-book MARL build; a continual multi-agent benchmark (MEAL).
- **12 Off-policy:** a hard feasible region for inventory and losses (FISOR).
- **13 Drift:** unsupervised drift alarms on live features; drift checks on the policy's embeddings; prototype-distance regime scores; adapting ahead of scheduled regime changes.
- **14 Causal:** double machine learning for arm effects; gym-CDA as a known-truth causal testbed; temporal causal discovery of which bot flows drive price; in-context causal effect estimates.
- **15 Mechanism design:** the two double-auction MARL papers as cross-checks; learned manipulation-resistant market rules; a strategic-robustness test for bidders; an equilibrium-uniqueness sanity check; an exploiter that targets no-regret bots; prediction-using but safe market rules.
- **16 Interpretability:** sparse autoencoders on policy activations; feature circuits; activation patching; transcoders; readable Kolmogorov-Arnold heads.
- **17 Robust RL:** a worst-regime objective across market types; distributionally robust RL for the sim-to-real gap; robust Markov games; off-dynamics robustness; a standard perturbation battery.
- **18 Graph networks:** a graph critic over agents; a dynamic trader-interaction graph; weight-space embeddings of league policies for diversity.
- **19 Time-series models:** a multiscale observation encoder; separate encoding of outside features; ablating the largest component of every arm; a fixed benchmarking pipeline.

### Method and caveats

- **Sources:** the first two domains use Google Scholar counts, read on 15 December 2026. The other seventeen use OpenAlex, read the same day. I switched because Scholar began blocking the browser with robot checks, and the Semantic Scholar API can't be reached from here. Scholar counts run higher than OpenAlex, often by a third or more, so compare ranks within a domain, not counts across domains.
- **How the lists were built:** I searched each domain's key title terms sorted by citations, then checked known classics by title. Where one paper had two records, the larger count is shown.
- **Age bias:** all-time counts favour older papers. Recent work the design relies on, such as PSRO, POET, PLR, Magnetic Mirror Descent, DreamerV3 and JAX-LOB, mostly falls outside the top ten.
- **Domain edges:** these were judgment calls, and each section notes what was left out (books, general optimizers, GANs and the Transformer, asset pricing). Rough paths is the one exception that keeps monographs, because they are that field's main references.
- **Column key:** "In design?" checks the concept against the 53 concepts in the current MARL design. "Pure-RL fit" marks pure, grey (self-prediction or similar), crutch (a predictor or warm start), or n/a for evaluation and tooling papers.
- **Code column:** links come from the Papers with Code catalog, read on 15 December 2026. Official means the catalog marks the repo as the authors' own; Other is the most-starred repo it lists. None listed means the paper is in the catalog with no repo. Not indexed means the catalog has no record of it. n/a marks papers I didn't look up, mostly economics, statistics and finance papers and books from before arXiv. Surveys show None (survey).

Recent papers (added 15 Dec 2026):

- Each field's Recent papers table lists the 10 most cited works published from 15 Dec 2023, by OpenAlex counts read on 15 Dec 2026. A paper whose arXiv preprint came out before 15 Dec 2023 was dropped even when its journal version is later (for example EarnHFT, JaxMARL, Jumanji).
- These papers are young, so a few dozen citations can swap ranks, and fast-moving LLM work crowds out RL work. Each table's "Next in line" note names close runners-up that matter for gym-CDA.
- The selection rule is the same as for the all-time tables: methods papers and general surveys kept, pure applications dropped (except the two double-auction energy-market papers in field 15), LLM papers kept and marked LLM or L3.
- Code: Papers with Code was checked for most method papers. "Not looked up" marks theory papers and others not checked to save time. In fields 3, 6, 8, 9 and 10 some titles are shortened and were not re-checked word for word.

### 1. Multi-agent RL and game theory

Counts from Google Scholar. Self-play game milestones are included; pure economics game theory and books are left out.

| # | Paper | Year | Cited by | Key concept | In design? | Pure-RL fit | Adds to gym-CDA | Code |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | AlphaGo (Silver et al.) | 2016 | 26,935 | Policy and value nets with tree search, then self-play | Self-play yes | Crutch (supervised start on human games) | No; search needs a model of the other traders | n/a |
| 2 | AlphaGo Zero | 2017 | 14,710 | Self-play from zero, no human data | Yes | Pure | Nothing new | n/a |
| 3 | MADDPG (Lowe et al.) | 2017 | 10,270 | Critic sees all agents during training; actors see only their own view | Partly (counterfactual baseline) | Pure | Yes: a critic that sees every trader's inventory in training only | [Official](https://github.com/openai/multiagent-particle-envs) (environments) |
| 4 | AlphaZero | 2018 | 7,129 | One self-play recipe across games | Yes | Pure | Nothing new | [Other](https://github.com/leela-zero/leela-zero) |
| 5 | AlphaStar (Vinyals et al.) | 2019 | 7,041 | League of main agents and exploiters; opponents sampled by win rate (PFSP) | Yes (league, exploiters) | Grey (human-replay start) | Maybe: PFSP weights, if the snapshot pool samples uniformly | n/a |
| 6 | QMIX | 2020 | 5,662 | Team value made from per-agent values | No | Pure | Low; gym-CDA traders don't share a reward | None listed |
| 7 | Littman, Markov games | 1994 | 5,177 | Minimax-Q; the Markov game framing | Framing only | Pure | No | n/a |
| 8 | MAPPO (Yu et al.) | 2022 | 4,883 | Plain PPO with a shared central value is a strong MARL baseline | Partly | Pure | Yes, as the baseline arm every fancy method must beat | None listed; paper links [on-policy](https://github.com/marlbenchmark/on-policy) |
| 9 | COMA (Foerster et al.) | 2018 | 4,191 | Counterfactual baseline per agent | Yes | Pure | Nothing new | Not indexed |
| 10 | Busoniu et al., MARL survey | 2008 | 3,820 | Survey | n/a | n/a | n/a | n/a |

Next in line: VDN 3,549; Tan 1993 3,476; Foerster communication 2016 3,159; Zhang, Yang and Başar overview 2021 3,125; Nash-Q 2003 1,992; Pluribus 2019 1,472; mean-field MARL 2018 1,280; PSRO 2017 1,218; LOLA 2017 911.

#### Recent papers (published since 15 Dec 2023)

OpenAlex counts read 15 Dec 2026. These papers are young, so a few citations can change the order. Most of this field's recent citations come from LLM self-play.

| # | Paper | Cited by | Key concept | Pure-RL fit | Adds to gym-CDA | Code |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | SPIN (self-play fine-tuning) | 799 | Train against your own frozen past version until the two can't be told apart | LLM | Idea: a stopping rule for each self-play generation | [Official](https://github.com/uclaml/SPIN) |
| 2 | Absolute Zero | 511 | One model proposes tasks and solves them; the proposer is paid for tasks of learnable difficulty | LLM | Yes: a proposer agent that sets market scenarios at learnable difficulty | [Official](https://github.com/leaplabthu/absolute-zero-reasoner) |
| 3 | Survey of multi-agent deep RL with communication | 436 | Learned messages between agents | Pure | Low: traders don't share messages | None (survey) |
| 4 | Survey of MARL and its applications | 374 | Overview | n/a | Nothing new | None (survey) |
| 5 | SPPO (self-play preference optimization) | 308 | Self-play that moves toward the Nash mix of a two-player constant-sum game | LLM | Yes: update toward the equilibrium mix from head-to-head win rates | [Official](https://github.com/uclaml/sppo) |
| 6 | Introduction to centralized training, decentralized execution (Amato) | 226 | When a central critic helps and when it hurts | Pure | Checks the central critic already added | Not indexed |
| 7 | LLM-based MARL: directions | 164 | LLM agents in teams | LLM | Locked L3 only | None (survey) |
| 8 | Comprehensive survey of MARL | 159 | Overview | n/a | Nothing new | None (survey) |
| 9 | AutoIF | 158 | Self-made tasks checked by self-written code | LLM | L3 only | [Official](https://github.com/QwenLM/AutoIF) |
| 10 | SPAG (self-play adversarial language game) | 152 | Two roles with opposite goals improve each other | LLM | Yes: fixed attacker and defender roles in self-play | [Official](https://github.com/linear95/spag) |

Next in line: SPIRAL (143), which keeps a separate advantage baseline for each role in multi-role self-play, and STP (141).

### 2. Representation and self-supervised learning

Counts from Google Scholar. Self-supervised NLP papers are included; GANs and the Transformer are left out as generative or architecture papers. Most concepts here are self-prediction losses, which sit in your grey area.

| # | Paper | Year | Cited by | Key concept | In design? | Pure-RL fit | Adds to gym-CDA | Code |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | BERT | 2019 | 191,063 | Predict masked tokens from context | Partly (JEPA family) | Grey | Maybe: mask book levels or events and predict them as an auxiliary loss | [Official](https://github.com/google-research/bert) |
| 2 | CLIP | 2021 | 82,852 | Contrastive match of two modalities | No | Grey | Low; gym-CDA has one modality | [Official](https://github.com/openai/CLIP) |
| 3 | VAE (Kingma & Welling) | 2013 | 62,664 | Probabilistic latent code learned by reconstruction | No | Grey | Low | [Other](https://github.com/AntixK/PyTorch-VAE) |
| 4 | word2vec, efficient estimation | 2013 | 57,403 | Embed discrete tokens by their context | No | Pure if trained by the RL loss | Yes: treat order events (side, type, level) as tokens with a learned embedding | [Official, per catalog](https://github.com/mindspore-courses/DeepNLP-models-MindSpore) (a course repo, not the authors') |
| 5 | GloVe | 2014 | 52,665 | Embeddings from co-occurrence counts | No | Grey | Low | n/a |
| 6 | word2vec, phrases | 2013 | 52,619 | Negative sampling | No | Grey | Covered by 4 | [Other](https://github.com/graykode/nlp-tutorial) |
| 7 | SimCLR | 2020 | 37,693 | Contrastive views of the same input | Yes (contrastive views) | Grey | Nothing new | [Official](https://github.com/google-research/simclr) |
| 8 | Hinton & Salakhutdinov | 2006 | 29,278 | Deep autoencoder compression | No | Grey | Low | n/a |
| 9 | MoCo | 2020 | 22,696 | Slow-moving target encoder and a queue of negatives | Partly (JEPA target encoder) | Grey | Nothing new | [Official](https://github.com/facebookresearch/moco) |
| 10 | Bengio, Courville & Vincent review | 2013 | 22,287 | What makes a representation good | n/a | n/a | n/a | None (review) |

Next in line: MAE 2022 19,116; data2vec 1,715.

#### Recent papers (published since 15 Dec 2023)

OpenAlex counts read 15 Dec 2026; young papers, so ranks are noisy. Most are predictive world models from robotics, which Huan's rule treats as grey or crutch.

| # | Paper | Cited by | Key concept | Pure-RL fit | Adds to gym-CDA | Code |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | Vision Mamba | 4,688 | Bidirectional state-space encoder | Pure | Already in design (Mamba arm) | [Official](https://github.com/hustvl/vim) |
| 2 | V-JEPA 2 | 1,675 | Predict hidden parts in latent space, then plan | Grey (self-prediction) | Already in design (cda\_jepa) | [Official](https://github.com/facebookresearch/vjepa2) |
| 3 | Cosmos world foundation model platform | 1,309 | Large pretrained world model | Crutch (predictive) | No | [Official](https://github.com/nvidia/cosmos-tokenizer) |
| 4 | World Action Models are Zero-shot Policies (DreamZero) | 1,059 | Policy and world model trained as one video model | Crutch | No | [Official](https://github.com/dreamzero0/dreamzero) |
| 5 | Fast-WAM | 780 | Prediction helps as a training signal, not as test-time imagination | Grey | Yes: keep self-prediction as an auxiliary loss only, never for planning | [Official](https://github.com/yuantianyuan01/fastwam) |
| 6 | DINO-WM | 761 | World model on frozen pretrained features | Crutch | No | [Official](https://github.com/gaoyuezhou/dino_wm) |
| 7 | Causal World Modeling for Robot Control (LingBot-VA) | 690 | Autoregressive video-action world model | Crutch | No | [Official](https://github.com/robbyant/lingbot-va) |
| 8 | LeJEPA | 531 | JEPA with one regularizer that keeps embeddings isotropic Gaussian, no stop-gradient tricks | Grey | Yes: a simpler, steadier loss for cda\_jepa | [Official](https://github.com/rbalestr-lab/lejepa) |
| 9 | Motus | 520 | Unified robot world model | Crutch | No | None listed |
| 10 | Navigation World Models | 517 | Plan by imagining futures | Crutch | No | [Official](https://github.com/facebookresearch/nwm) |

Next in line: a contrastive-learning survey (389), TimesURL (254, contrastive time-series representations) and TSLANet (155).

### 3. Statistics and experimental design

Counts from OpenAlex. Evaluation, multiple-testing and resampling papers are included; textbooks and phylogenetics uses of the bootstrap are left out. These are evaluation tools, so pure-RL fit doesn't apply.

| # | Paper | Year | Cited by | Key concept | In design? | Pure-RL fit | Adds to gym-CDA | Code |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | Benjamini & Hochberg, false discovery rate | 1995 | 125,336 | Control the share of false wins across many tests | Partly (counted searches, tightening bar) | n/a | Yes: run the arms ledger under an FDR rule rather than a hand-set bar | n/a |
| 2 | Holm, sequentially rejective test | 1979 | 34,099 | Step-down control of any false win | Partly | n/a | Stricter option to 1 | n/a |
| 3 | Duncan, multiple range tests | 1955 | 31,364 | Early multiple-comparison test | No | n/a | No; superseded | n/a |
| 4 | Efron, bootstrap | 1979 | 22,709 | Resample to get error bars | Partly (paired seeds) | n/a | Yes: block-bootstrap intervals on seed-paired PnL differences | n/a |
| 5 | Demšar, comparing classifiers over many datasets | 2006 | 17,959 | Rank methods per dataset, then Friedman and Nemenyi tests | Partly (ranking check) | n/a | Yes: rank arms per market type, not on pooled PnL | n/a |
| 6 | Kohavi, cross-validation and bootstrap | 1995 | 16,299 | How to estimate out-of-sample accuracy | Partly | n/a | Low; time series need blocked splits | n/a |
| 7 | Ioannidis, why most findings are false | 2005 | 12,759 | Many tests plus a low prior gives mostly false wins | In spirit | n/a | Framing for the rising bar | n/a |
| 8 | Benjamini & Yekutieli, FDR under dependency | 2001 | 11,941 | FDR that holds when tests are correlated | No | n/a | Yes: arms share seeds and markets, so this is the safe form of 1 | n/a |
| 9 | Storey & Tibshirani, q-values | 2003 | 10,342 | Estimate how many nulls are true | No | n/a | Maybe: estimate how many arms have any edge at all | n/a |
| 10 | Vehtari et al., LOO and WAIC | 2016 | 7,072 | Bayesian model comparison | No | n/a | Low | Not indexed |

Next in line: Dunnett 1955 6,682; Arlot and Celisse cross-validation survey 2010 5,517.

#### Recent papers (published since 15 Dec 2023)

OpenAlex counts read 15 Dec 2026; young papers, so ranks are noisy. Recent citations here are mostly conformal prediction for LLMs.

| # | Paper | Cited by | Key concept | Pure-RL fit | Adds to gym-CDA | Code |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | Overfitting pitfalls in ML research (title shortened) | 400 | Reused test sets and leakage inflate results | n/a | Supports the sealed test set already planned | Not looked up |
| 2 | Theoretical Foundations of Conformal Prediction | 293 | Coverage guarantees, including conditional coverage | n/a | Yes: coverage checked per market type for conformal sizing | Not indexed |
| 3 | Hypothesis Testing with E-values | 257 | Evidence that stays valid when you peek and stop early | n/a | Yes: anytime-valid tests and early stopping in the arms ledger | Not indexed |
| 4 | Language Models with Conformal Factuality Guarantees | 212 | Conformal filtering of claims | LLM | Idea only | Not indexed |
| 5 | LLM validity via enhanced conformal prediction | 160 | Conditional conformal guarantees | LLM | Idea only | None listed |
| 6 | Conformal Prediction: A Data Perspective | 150 | Survey | n/a | Nothing new | None (survey) |
| 7 | Conformal prediction for NLP: a survey | 139 | Survey | LLM | Nothing new | None (survey) |
| 8 | Mitigating LLM Hallucinations via Conformal Abstention | 137 | A calibrated decision not to answer | LLM | Yes: a calibrated no-trade decision | Not indexed |
| 9 | API Is Enough | 116 | Conformal sets for black-box model APIs | LLM | No | Not indexed |
| 10 | ConU | 113 | Conformal uncertainty for open-ended outputs | LLM | No | Not indexed |

Next in line: Conformal Alignment (107), which picks which outputs to trust with false-discovery-rate control (useful for picking which arms to trust); a study of inconsistent multiple-testing corrections (91); and HPO overfitting (81), which argues for a nested hold-out when tuning.

### 4. AutoML and AI self-improvement

Counts from OpenAlex. Where OpenAlex splits one paper into two records, the larger is shown. Hyperparameter and architecture search dominate the all-time list; LLM self-improvement papers are recent but already high.

| # | Paper | Year | Cited by | Key concept | In design? | Pure-RL fit | Adds to gym-CDA | Code |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | Optuna | 2019 | 14,587 | Define-by-run search with early pruning of bad trials | No | n/a (tooling) | Yes: prune weak PBT or arm trials early to save PC hours | Not indexed; paper links [pfnet/optuna](https://github.com/pfnet/optuna) |
| 2 | Bergstra & Bengio, random search | 2012 | 11,057 | Random beats grid when few knobs matter | Partly | n/a | Baseline every search arm must beat | n/a |
| 3 | Reflexion | 2023 | 10,802 | LLM agent writes lessons to memory after failures | No | LLM, locked L3 | Only as an L3 option | [Official](https://github.com/noahshinn024/reflexion) |
| 4 | Snoek et al., Bayesian optimization | 2012 | 9,355 | Gaussian-process search over hyperparameters | No | n/a | Overlaps 1 | Not indexed |
| 5 | NASNet, transferable architectures | 2018 | 8,007 | Search a small cell, then stack it | Yes (arch search) | n/a | Nothing new | [Other](https://github.com/tensorflow/models/tree/master/research/slim) |
| 6 | Bergstra et al., TPE | 2011 | 7,685 | Tree-structured density search | No | n/a | Used inside 1 | n/a |
| 7 | Self-Refine | 2023 | 7,548 | LLM critiques and rewrites its own output | No | LLM, locked L3 | Only as an L3 option | [Other](https://github.com/madaan/self-refine) |
| 8 | Zoph & Le, NAS with RL | 2016 | 6,578 | An RL controller proposes architectures | Yes (arch search) | n/a | Nothing new | [Official](https://github.com/tensorflow/models) |
| 9 | DARTS | 2018 | 5,446 | Make the architecture choice differentiable | No | n/a | Low; cheap encoder search if arch search stalls | [Official](https://github.com/quark0/darts) |
| 10 | MnasNet | 2019 | 4,365 | Search with a speed cost in the objective | No | n/a | Maybe: add a steps-per-second cost to arch search | [Official](https://github.com/tensorflow/tpu) |

Next in line: Self-Instruct 2023 4,351; Elsken NAS survey 2019 3,786; AmoebaNet 2019 3,334; Hyperband 2016 2,641.

#### Recent papers (published since 15 Dec 2023)

OpenAlex counts read 15 Dec 2026; young papers, so ranks are noisy. Nearly all recent self-improvement work uses LLMs, so most rows are locked L3.

| # | Paper | Cited by | Key concept | Pure-RL fit | Adds to gym-CDA | Code |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | The AI Scientist | 2,142 | LLM runs the whole research loop | L3 | Locked L3 | [Official](https://github.com/sakanaai/ai-scientist) |
| 2 | AlphaEvolve | 1,941 | LLM edits code, evaluators score it, evolution keeps the best | L3 | Already listed as locked L3 | None listed |
| 3 | The AI Scientist-v2 | 816 | Agentic tree search over experiments | L3 | Locked L3 | [Official](https://github.com/sakanaai/ai-scientist-v2) |
| 4 | Agentic Context Engineering (ACE) | 755 | An evolving written playbook of what worked, instead of weight updates | L3 | L3 idea: a playbook file the RSI loop keeps | [Official](https://github.com/ace-agent/ace) |
| 5 | Darwin Gödel Machine | 589 | Keep an archive of every variant and pick parents from the whole archive, not only the best | L3 (the archive part needs no LLM) | Yes: archive-based parent selection in the RSI loop | [Official](https://github.com/jennyzzt/dgm) |
| 6 | Review of hyperparameter optimization for CNNs | 463 | Overview of tuning methods | n/a | Nothing new | Not looked up |
| 7 | OS-Copilot (FRIDAY) | 314 | Agent that builds its own skill library | L3 | No | [Official](https://github.com/OS-Copilot/FRIDAY) |
| 8 | SkillWeaver | 291 | Self-built reusable skills | L3 | No | Not looked up |
| 9 | Recursive Introspection | 279 | Model learns to fix its own previous attempt | LLM | Idea: a second-pass policy that revises the first | Not looked up |
| 10 | Kosmos | 270 | Long-running AI scientist with a shared world model | L3 | Locked L3 | Not looked up |

Next in line: Meta-rewarding (267), where a meta-judge grades the judge (fits the co-evolving evaluator in Stage 3), and Gödel Agent (249), which rewrites its own update rule.

### 5. Continual learning and RL optimization

Counts from OpenAlex. The core deep-RL algorithm papers are included, since they are the optimizers the design runs; Sutton and Barto and Adam are left out as a book and a general optimizer.

| # | Paper | Year | Cited by | Key concept | In design? | Pure-RL fit | Adds to gym-CDA | Code |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | PPO | 2017 | 43,372 | Clipped policy updates | Yes (base learner) | Pure | Nothing new | [Other](https://github.com/DLR-RM/stable-baselines3) (no official) |
| 2 | DQN, human-level control | 2015 | 41,212 | Replay buffer and target network | No | Pure | Low; actions are mixed discrete and continuous | [Other](https://github.com/labmlai/annotated_deep_learning_paper_implementations) (for the 2013 arXiv version) |
| 3 | DDPG, continuous control | 2015 | 18,783 | Off-policy deterministic actor-critic | No | Pure | Low | [Other](https://github.com/DLR-RM/stable-baselines3) |
| 4 | Soft Actor-Critic | 2018 | 15,095 | Off-policy learning with an entropy bonus | No | Pure | Maybe: a sample-efficient off-policy arm if PPO's sample cost bites | [Official](https://github.com/haarnoja/sac) |
| 5 | EWC, overcoming catastrophic forgetting | 2017 | 13,605 | Penalize moving weights that mattered for old tasks | No | Pure (a regularizer) | Yes: keep skill against old league opponents as the league moves on | [Other](https://github.com/ContinualAI/avalanche) |
| 6 | A3C, asynchronous methods | 2016 | 11,632 | Many parallel actors, no replay | No | Pure | Tooling only | [Other](https://github.com/DLR-RM/stable-baselines3) |
| 7 | TRPO | 2015 | 8,608 | Trust-region policy step | Covered by PPO | Pure | Nothing new | [Other](https://github.com/DLR-RM/stable-baselines3) |
| 8 | CMA-ES, Hansen & Ostermeier | 2001 | 5,923 | Self-adapting evolution strategy | Yes (evolution strategies) | Pure | Use CMA-ES as the ES variant | n/a |
| 9 | Parisi et al., continual learning review | 2019 | 4,805 | Survey | n/a | n/a | n/a | None (review) |
| 10 | Synaptic Intelligence | 2017 | 4,091 | Online version of EWC's weight importance | No | Pure | Cheaper form of 5 | Not indexed |

Next in line: GEM 2017 3,968; French 1999 3,635; ICM curiosity 2017 3,179 (in design); Rainbow 2018 2,682.

#### Recent papers (published since 15 Dec 2023)

OpenAlex counts read 15 Dec 2026; young papers, so ranks are noisy. The top ten is dominated by LLM continual learning; the RL plasticity papers sit just below.

| # | Paper | Cited by | Key concept | Pure-RL fit | Adds to gym-CDA | Code |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | From RAG to Memory (HippoRAG 2) | 616 | Long-term memory through a retrieval graph | LLM | No | Not looked up |
| 2 | Continual Learning of Large Language Models: A Comprehensive Survey | 491 | Survey | LLM | Nothing new | None (survey) |
| 3 | Boosting Continual Learning of Vision-Language Models via Mixture-of-Experts Adapters | 441 | One small adapter per task, picked by a router | Pure (method) | Yes: one adapter per market regime | Not looked up |
| 4 | InfLoRA | 430 | Confine new updates to a subspace that leaves old tasks alone | Pure | Yes: interference-free updates when the league changes | None listed |
| 5 | Self-Distillation Enables Continual Learning | 394 | The model is its own on-policy teacher, so old skills stay | Pure in spirit | Yes: distil from frozen league snapshots | [Official](https://github.com/idanshen/Self-Distillation) |
| 6 | Continual Learning for Large Language Models: A Survey | 355 | Survey | LLM | Nothing new | None (survey) |
| 7 | Continual Learning with Pre-Trained Models: A Survey | 305 | Survey | n/a | Nothing new | None (survey) |
| 8 | Continual learning and catastrophic forgetting | 227 | Overview | n/a | Nothing new | None (survey) |
| 9 | SSR (self-synthesized rehearsal) | 226 | The model makes its own replay data | LLM | Idea: replay generated episodes from old regimes | Not looked up |
| 10 | Federated Continual Learning via Knowledge Fusion: A Survey | 208 | Survey | n/a | Nothing new | None (survey) |

Next in line, all RL plasticity: UPGD (77), which protects useful weights and refreshes useless ones; overestimation and plasticity in actor-critic (72); Hare and Tortoise networks (47), a fast network reset toward a slow one; loss of plasticity in on-policy RL (43); and a plasticity survey (36).

### 6. Market microstructure and agent-based finance

Counts from OpenAlex, which undercounts finance because many citations go to working-paper versions. The order is still a fair guide. Most of these give checks or agent types, not learning methods.

| # | Paper | Year | Cited by | Key concept | In design? | Pure-RL fit | Adds to gym-CDA | Code |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | Amihud, illiquidity and stock returns | 2002 | 11,217 | Price move per unit of volume | No | n/a (a check) | Yes: an Amihud-style impact number in the realism gate | n/a |
| 2 | Kyle, continuous auctions and insider trading | 1985 | 10,931 | Informed trader hides in noise; dealer sets impact lambda | Partly (need-driven agents) | n/a | Yes: an informed-trader agent type, and measure lambda in the sim | n/a |
| 3 | Glosten & Milgrom | 1985 | 7,002 | Spreads exist to cover losses to informed traders | No | n/a | Yes: check that learned market makers widen spreads as informed share rises | n/a |
| 4 | Amihud & Mendelson, bid-ask spread | 1986 | 5,878 | Investors demand return for wider spreads | No | n/a | No | n/a |
| 5 | Cont, stylized facts | 2001 | 4,763 | Fat tails, volatility clustering, no return autocorrelation | Yes (realism gate) | n/a | Nothing new | n/a |
| 6 | Roll, implicit spread | 1984 | 3,299 | Spread from negative return autocovariance | No | n/a | Cheap extra realism statistic | n/a |
| 7 | Hasbrouck, information content of trades | 1991 | 2,031 | How much trades move the price for good | No | n/a | Diagnostic: is learned flow informative or noise | n/a |
| 8 | Almgren & Chriss, optimal execution | 2001 | 1,916 | Trade off impact cost against price risk | Partly (need-driven agents) | n/a | Yes: execution agents that must work a parent order | n/a |
| 9 | Gode & Sunder, zero-intelligence traders | 1993 | 1,857 | Random budget-limited traders already reach efficient prices | Check (gym-CDA likely has ZI bots) | n/a | Baseline: learned agents must beat ZI on the same market | n/a |
| 10 | Easley et al., PIN | 1996 | 1,694 | Probability that a trade is informed | No | n/a | Diagnostic for learned flow | n/a |

Next in line: Avellaneda & Stoikov 2008 678; Farmer, Patelli & Zovko 2005 558.

#### Recent papers (published since 15 Dec 2023)

OpenAlex counts read 15 Dec 2026; young papers, so ranks are noisy. Titles here are shortened. Automated market makers (AMMs) dominate recent citations. EarnHFT was dropped because its preprint is from September 2023.

| # | Paper | Cited by | Key concept | Pure-RL fit | Adds to gym-CDA | Code |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | Uniswap and automated market maker economics | 182 | Constant-function market makers as a venue | n/a | Yes: an AMM market type beside the CDA | Not looked up |
| 2 | Predictable losses of AMM liquidity providers | 117 | Loss-versus-rebalancing (LVR) measures what liquidity providers lose to informed traders | n/a | Yes: liquidity-provider agents scored with LVR | Not looked up |
| 3 | AMM arbitrage with fees | 110 | Fees and block timing set arbitrage profit | n/a | Yes: fee rules as a market parameter, including dynamic fees | Not looked up |
| 4 | Optimal execution on DeFi AMMs | 56 | How to split trades on an AMM | n/a | Idea only | Not looked up |
| 5 | Deep RL with order-book imbalance for high-frequency trading | 49 | RL with imbalance features | Pure | Checks the imbalance tests already planned | Not looked up |
| 6 | Coexisting limit order book and AMM | 46 | Liquidity split between two venue types | n/a | Yes: a mixed CDA plus AMM market | Not looked up |
| 7 | Deep learning for limit order book forecasting: a guide | 40 | Mid-price forecasting | Crutch | No | Not looked up |
| 8 | Review of limit order book simulations | 39 | Survey of simulators and their realism | n/a | Yes: a realism checklist | None (survey) |
| 9 | Short-term predictability with deep learning | 36 | Forecasting | Crutch | No | Not looked up |
| 10 | LOB-Bench | 34 | Scores for how realistic a simulated order book is | n/a | Yes: realism scores for gym-CDA against real data | Not looked up |

Next in line: am-AMM (31), an AMM whose fee-setting rights are auctioned.

### 7. Curriculum and open-ended learning

Counts from OpenAlex. The newer open-ended RL papers (POET, PAIRED, PLR, ACCEL) fall below this list on all-time counts.

| # | Paper | Year | Cited by | Key concept | In design? | Pure-RL fit | Adds to gym-CDA | Code |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | Bengio et al., curriculum learning | 2009 | 8,856 | Easy examples first, then harder | Yes (edge-dial curriculum) | Pure | Nothing new | n/a |
| 2 | Tobin et al., domain randomization | 2017 | 5,659 | Randomize the simulator so the policy works on reality | Yes (market-type randomization) | Pure | Nothing new | None listed |
| 3 | Hindsight Experience Replay | 2017 | 2,916 | Relabel failed episodes with goals they did reach | No | Pure | Low; agents aren't goal-conditioned | [Other](https://github.com/DLR-RM/stable-baselines3) |
| 4 | MentorNet | 2018 | 2,035 | A learned curriculum over noisy data | No | n/a | No | Not indexed; paper links [google/mentornet](https://github.com/google/mentornet) |
| 5 | OpenAI, Rubik's cube with a robot hand | 2019 | 1,893 | Automatic domain randomization: widen ranges once the agent copes | Partly (learnability curriculum) | Pure | Yes: widen market-parameter ranges automatically as agents master them | [Other](https://github.com/bay3s/auto-dr) |
| 6 | Kumar et al., self-paced learning | 2010 | 1,833 | Learner picks samples it can handle | No | Pure | Low | n/a |
| 7 | Lehman & Stanley, novelty search | 2011 | 1,385 | Reward new behavior, not the objective | Partly (league diversity) | Pure (intrinsic reward) | Maybe: keep an archive of distinct trading styles | n/a |
| 8 | Tremblay et al., domain randomization with synthetic data | 2018 | 1,377 | Same as 2 for vision | Covered by 2 | Pure | Nothing new | Not indexed |
| 9 | Wang et al., curriculum learning survey | 2021 | 1,325 | Survey | n/a | n/a | n/a | Not indexed |
| 10 | Jiang et al., self-paced curriculum | 2015 | 626 | Mix a fixed curriculum with self-pacing | No | Pure | Low | n/a |

Left out as off-topic: FlexMatch 2021 1,372 (semi-supervised labels).

#### Recent papers (published since 15 Dec 2023)

OpenAlex counts read 15 Dec 2026; young papers, so ranks are noisy. Most are curricula for LLM RL, but the curriculum rules carry over to pure RL because they only decide which tasks to train on.

| # | Paper | Cited by | Key concept | Pure-RL fit | Adds to gym-CDA | Code |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | WebRL | 408 | Make new tasks from failed attempts | LLM | Idea: build the next scenarios from the agent's losses | [Official](https://github.com/thudm/webrl) |
| 2 | Self-Evolving Curriculum (SEC) | 157 | A bandit picks the task type; its reward is the absolute advantage, a proxy for learning gain | Pure (curriculum part) | Yes: bandit over market types by learning gain | [Official](https://github.com/servicenow/sec) |
| 3 | AdaRFT | 133 | Keep task difficulty near a target success rate | Pure (curriculum part) | Yes: target-success difficulty for market generators | [Official](https://github.com/uscnlp-lime/verl) |
| 4 | OMNI-EPIC | 130 | A foundation model writes new environments in code | L3 | Locked L3 | [Official](https://github.com/maxencefaldor/omni-epic) |
| 5 | E2H Reasoner | 126 | Easy to hard, then fade the easy tasks out | Pure (schedule) | Yes: fade easy markets out | [Official](https://github.com/divelab/e2h-reasoning) |
| 6 | R3 (reverse curriculum RL) | 117 | Start from late states and slide the start earlier | Pure (schedule) | Yes: start episodes mid-session, move the start back | [Official](https://github.com/woooodyy/llm-reverse-curriculum-rl) |
| 7 | CORAL | 99 | Curriculum method (not read in detail) | Not checked | Not checked | Not looked up |
| 8 | Kinetix | 74 | A huge procedurally generated task space trained in JAX | Pure | Yes: procedurally generated markets | None listed |
| 9 | Prompt Curriculum Learning | 66 | The critic picks tasks of middle difficulty with no extra rollouts | Pure (curriculum part) | Yes: cheap difficulty estimates from the critic | None listed |
| 10 | DUMP | 60 | Upper-confidence-bound sampling over task distributions by mean absolute advantage | Pure (curriculum part) | Yes: UCB sampling over regime generators | [Official](https://github.com/zhentingwang/dump) |

Next in line: SFL (58), already in the design.

### 8. Meta-learning

Counts from OpenAlex. The all-time list is mostly few-shot image classification, which has little to give gym-CDA. Two classics did not match in OpenAlex (Andrychowicz et al., learning to learn by gradient descent by gradient descent; Ravi and Larochelle), so the list has nine papers.

| # | Paper | Year | Cited by | Key concept | In design? | Pure-RL fit | Adds to gym-CDA | Code |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | MAML | 2017 | 16,225 | Learn weights that adapt in a few gradient steps | No | Pure | Low; in-context adaptation (9) fits trading better | [Official](https://github.com/cbfinn/maml); RL: [maml\_rl](https://github.com/cbfinn/maml_rl) |
| 2 | Matching networks | 2016 | 9,786 | Few-shot classification by attention over examples | No | Crutch if used as a regime classifier | No | [Other](https://github.com/oscarknagg/few-shot) |
| 3 | Prototypical networks | 2017 | 9,210 | Classify by distance to class means | No | Crutch if used as a regime classifier | No | [Official](https://github.com/jakesnell/prototypical-networks) |
| 4 | Relation network | 2018 | 6,022 | Learned similarity for few-shot | No | Crutch if used as a regime classifier | No | Not indexed |
| 5 | Siamese networks (Koch et al.) | 2015 | 4,999 | Twin nets for one-shot matching | No | Crutch if used as a regime classifier | No | n/a |
| 6 | Reptile, first-order meta-learning | 2018 | 3,927 | Cheap MAML | No | Pure | Low | None listed |
| 7 | Hospedales et al., meta-learning survey | 2021 | 3,594 | Survey | n/a | n/a | n/a | Not indexed |
| 8 | Memory-augmented networks (Santoro et al.) | 2016 | 2,624 | External memory for fast binding | Partly (AMAGO) | Pure | Nothing new | Not indexed |
| 9 | Wang et al., learning to reinforcement learn | 2016 | 1,207 | A recurrent policy learns to adapt within an episode | Yes (AMAGO, meta-RL) | Pure | Nothing new; it is the root of the AMAGO idea | Not indexed |

#### Recent papers (published since 15 Dec 2023)

OpenAlex counts read 15 Dec 2026; young papers, so ranks are noisy. Titles of the surveys are shortened.

| # | Paper | Cited by | Key concept | Pure-RL fit | Adds to gym-CDA | Code |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | Meta-learning review | 498 | Overview | n/a | Nothing new | None (survey) |
| 2 | Few-shot meta-learning survey | 314 | Overview | n/a | Nothing new | None (survey) |
| 3 | Domain generalization via meta-learning survey | 176 | Train so the model works on domains it never saw | n/a | Yes: a leave-one-market-type-out test split | None (survey) |
| 4 | MALMEN | 164 | Meta-learned editing of model weights | LLM | No | Not looked up |
| 5 | SKILL0 | 140 | LLM agent skill learning | LLM | No | Not looked up |
| 6 | ReMA | 127 | A high-level planner agent and a low-level executor trained together with MARL | LLM | Idea: a two-level trader (planner and executor) | [Official](https://github.com/ziyuwan/rema-public) |
| 7 | XLand-MiniGrid | 81 | Procedurally sampled rule sets for meta-RL, in JAX | Pure | Yes: sample market rule sets, not only parameters | [Official](https://github.com/corl-team/xland-minigrid) |
| 8 | Meta-World+ | 69 | A cleaned-up meta-RL benchmark | Pure | Idea only | Not looked up |
| 9 | LLMs as in-context bandit learners | 67 | In-context RL by LLMs | LLM | No | Not looked up |
| 10 | In-context RL survey | 66 | Overview | Pure | Checks AMAGO, already in the design | None (survey) |

### 9. Risk management

Counts from OpenAlex. Volatility models and risk measures are included; asset pricing (CAPM) and option pricing are left out.

| # | Paper | Year | Cited by | Key concept | In design? | Pure-RL fit | Adds to gym-CDA | Code |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | Markowitz, portfolio selection | 1952 | 37,361 | Trade mean return against variance | Partly (tail-risk objectives) | Pure (a reward term) | Maybe: a mean-variance reward arm as the simple baseline for CVaR | n/a |
| 2 | Bollerslev, GARCH | 1986 | 29,397 | Volatility clusters and persists | Partly (realism gate) | Grey if fed in as a feature | Yes: fit GARCH to sim returns as a realism check | n/a |
| 3 | Engle, ARCH | 1982 | 28,076 | Variance depends on recent shocks | Partly | Grey as a feature | Same as 2 | n/a |
| 4 | Nelson, EGARCH | 1991 | 12,992 | Falls raise volatility more than rises | No | n/a | Yes: check the sim shows this leverage effect | n/a |
| 5 | Artzner et al., coherent risk measures | 1999 | 11,002 | Rules a sound risk measure must follow | Partly | n/a | Framing: why CVaR and not VaR | n/a |
| 6 | Engle, DCC | 2002 | 9,207 | Time-varying correlation across assets | No | n/a | No; one asset | n/a |
| 7 | Rockafellar & Uryasev, CVaR | 2000 | 9,056 | Optimize expected loss in the worst tail | Yes (tail-risk objectives) | Pure | Nothing new | n/a |
| 8 | Merton, lifetime portfolio selection | 1969 | 5,887 | Dynamic portfolio choice under uncertainty | No | n/a | No | n/a |
| 9 | Rockafellar & Uryasev, CVaR for general losses | 2002 | 4,831 | CVaR for discrete loss distributions | Yes | Pure | Nothing new | n/a |
| 10 | Baillie et al., FIGARCH | 1996 | 2,704 | Long memory in volatility | No | n/a | Realism check on slow volatility decay | n/a |

Next in line: Moreira & Muir, volatility-managed portfolios 2017 737 (in design as volatility scaling).

#### Recent papers (published since 15 Dec 2023)

OpenAlex counts read 15 Dec 2026; young papers, so ranks are noisy. Some titles are shortened.

| # | Paper | Cited by | Key concept | Pure-RL fit | Adds to gym-CDA | Code |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | DSAC (distributional soft actor-critic) | 166 | Learn the whole return distribution and correct overestimation | Pure | Yes: a distributional critic with a risk objective | Not looked up |
| 2 | CVaR-constrained policy optimization | 105 | Limit tail loss as a hard constraint | Pure | Yes: a CVaR constraint on drawdown | Not looked up |
| 3 | Physics-informed RL deep hedging with systemic risk | 76 | Hedging with a systemic-risk term | Pure | Low | Not looked up |
| 4 | Risk-sensitive MDPs: an overview | 69 | Overview | n/a | Nothing new | None (survey) |
| 5 | Deep hedging with generative market models | 64 | Train hedgers on generated price paths | Pure (the generator is the environment) | Yes: train against generated stress paths | Not looked up |
| 6 | Risk-adjusted deep RL portfolio with multiple rewards | 63 | Separate reward heads for return and risk | Pure | Yes: multi-reward value heads | Not looked up |
| 7 | VaR and CVaR stress testing | 49 | Stress scenarios for tail risk | n/a | Idea only | Not looked up |
| 8 | Risk-sensitive deep RL portfolio | 40 | Risk-sensitive objective | Pure | Low | Not looked up |
| 9 | FinRL-DeepSeek | 40 | LLM signals inside RL trading | Crutch | No | Not looked up |
| 10 | Extreme value theory for VaR and expected shortfall: a review | 38 | Tail estimates from extreme value theory | n/a | Yes: a tail-risk line in the arms ledger | None (survey) |

### 10. Rough path theory

Counts from OpenAlex. This is a small mathematical field whose main references are monographs, so books are included here and marked.

| # | Paper | Year | Cited by | Key concept | In design? | Pure-RL fit | Adds to gym-CDA | Code |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | Lyons, differential equations driven by rough signals | 1998 | 1,423 | The signature summarizes a path's effect on any system it drives | Yes (signatures) | Pure (fixed transform) | Nothing new | n/a |
| 2 | Hairer, regularity structures | 2014 | 1,258 | Rough paths extended to stochastic PDEs | No | n/a | No | Not indexed |
| 3 | Friz & Victoir (book) | 2010 | 1,238 | Reference text | n/a | n/a | n/a | n/a |
| 4 | Kidger et al., neural controlled differential equations | 2020 | 1,158 | A network that evolves continuously, driven by the input path | No | Pure (trained by the RL loss) | Yes: an encoder for irregular event-time order flow, next to the signature arm | Not indexed |
| 5 | Gatheral, Jaisson & Rosenbaum, volatility is rough | 2018 | 842 | Log-volatility is very rough (Hurst near 0.1) | No | n/a | Yes: a realism check on the sim's volatility roughness | Not indexed |
| 6 | Gubinelli, controlling rough paths | 2004 | 711 | Simpler rough integration | n/a | n/a | n/a | n/a |
| 7 | Lyons, Caruana & Lévy (lecture notes) | 2007 | 704 | Reference text | n/a | n/a | n/a | n/a |
| 8 | Lyons & Qian (book) | 2002 | 627 | Reference text | n/a | n/a | n/a | n/a |
| 9 | Friz & Hairer (book) | 2014 | 550 | Reference text | n/a | n/a | n/a | n/a |
| 10 | Hambly & Lyons, uniqueness of the signature | 2010 | 417 | The signature fixes a path up to tree-like detours | Supports the signature arm | n/a | Justifies signatures as lossless features | n/a |

Next in line: Coutin & Qian 2002 391; Chevyrev & Kormilitzin, signature primer 386.

#### Recent papers (published since 15 Dec 2023)

OpenAlex counts read 15 Dec 2026; young papers, so ranks are noisy. Mostly theory, so code was not looked up. Some titles are shortened.

| # | Paper | Cited by | Key concept | Pure-RL fit | Adds to gym-CDA | Code |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | Universal approximation for càdlàg paths and Lévy signature models | 68 | Signatures for paths with jumps | Pure | Yes: jump-aware signatures for order flow | Not looked up (theory) |
| 2 | Rough and path-dependent volatility | 43 | Volatility depends on the past path | n/a | Yes: check simulated volatility for path dependence | Not looked up (theory) |
| 3 | Signature-kernel conditional independence tests | 42 | Test causal links between whole paths | n/a | Yes: causal tests between bot flows and price | Not looked up (theory) |
| 4 | Cass and Salvi lecture notes on rough paths | 42 | Teaching notes | n/a | Nothing new | None (notes) |
| 5 | Weighted signature kernels | 32 | Weight the terms of the kernel | n/a | Low | Not looked up (theory) |
| 6 | The Signature Kernel | 30 | A kernel between whole paths | n/a | Yes: a two-sample (MMD) realism test of gym-CDA paths against real data | Not looked up (theory) |
| 7 | Path-by-path regularisation | 28 | Theory | n/a | No | Not looked up (theory) |
| 8 | Path-dependent PDE solver via signature kernels | 27 | Theory | n/a | No | Not looked up (theory) |
| 9 | Deep signature algorithm for path-dependent options | 27 | Signatures for pricing | n/a | Low | Not looked up (theory) |
| 10 | Insertion pre-Lie products | 23 | Algebra | n/a | No | Not looked up (theory) |

### 11. High-performance computing for RL

Counts from OpenAlex. Simulators, benchmarks and distributed training systems are included.

| # | Paper | Year | Cited by | Key concept | In design? | Pure-RL fit | Adds to gym-CDA | Code |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | OpenAI Gym | 2016 | 10,810 | Standard environment interface | Yes (gym-CDA uses it) | n/a | Nothing new | None listed |
| 2 | MuJoCo | 2012 | 9,535 | Fast physics simulator | No | n/a | No | n/a |
| 3 | Arcade Learning Environment | 2013 | 3,752 | Shared benchmark suite | No | n/a | Idea only: a fixed benchmark set of markets | [Other](https://github.com/mgbellemare/Arcade-Learning-Environment) |
| 4 | Isaac Gym | 2021 | 2,582 | Whole simulation and learning on the GPU | Yes (GPU simulator) | n/a | Nothing new | None listed |
| 5 | IMPALA | 2018 | 2,042 | Many actors, one learner, V-trace correction for stale data | No | Pure | Maybe: if actors and learner split across machines | [Official](https://github.com/deepmind/scalable_agent) |
| 6 | Ray | 2017 | 2,038 | Distributed task framework | No | n/a | Tooling | [Official](https://github.com/ray-project/ray) |
| 7 | RLlib | 2018 | 1,504 | Multi-agent RL library on Ray | No | n/a | Tooling | Not indexed |
| 8 | Ape-X | 2018 | 1,025 | Distributed prioritized replay | No | Pure | Low | Not indexed |
| 9 | Brax | 2021 | 775 | JAX physics on accelerators | Partly (GPU simulator) | n/a | Nothing new | Not indexed |
| 10 | Machado et al., revisiting ALE | 2018 | 705 | Sticky actions and fair evaluation rules | No | n/a | Yes: fixed evaluation protocol (random delays, fixed seeds) for arm comparisons | Not indexed |

#### Recent papers (published since 15 Dec 2023)

OpenAlex counts read 15 Dec 2026; young papers, so ranks are noisy. JaxMARL and Jumanji were dropped because their preprints are from 2023.

| # | Paper | Cited by | Key concept | Pure-RL fit | Adds to gym-CDA | Code |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | Isaac Lab | 578 | GPU robot learning framework | n/a | Nothing new | None listed |
| 2 | Gymnasium | 236 | The maintained Gym interface | n/a | Nothing new | None listed |
| 3 | MuJoCo Playground | 184 | GPU physics with sim-to-real | n/a | No | None listed |
| 4 | Craftax | 137 | A whole open-ended game written in JAX, run on the GPU | Pure | Idea: the whole market simulator in JAX | [Official](https://github.com/michaeltmatthews/craftax) |
| 5 | mjlab | 136 | GPU robot learning | n/a | No | Not looked up |
| 6 | XLand-MiniGrid | 81 | Procedural rule sets in JAX (also in field 8) | Pure | Yes (see field 8) | [Official](https://github.com/corl-team/xland-minigrid) |
| 7 | Kinetix | 74 | Procedurally generated tasks in JAX (also in field 7) | Pure | Yes (see field 7) | None listed |
| 8 | Cross-environment Cooperation | 30 | Train on a wide generated set of environments so the agent plays well with new partners zero-shot | Pure | Yes: generated market distributions for zero-shot play against unseen bots | [Official](https://github.com/kjha02/crossenvcooperation) |
| 9 | Robust Gymnasium | 28 | A battery of perturbations (also in field 17) | Pure | Yes (see field 17) | Not looked up |
| 10 | NAVIX | 23 | MiniGrid rewritten in JAX | n/a | No | Not looked up |

Next in line: SocialJax (20); MEAL (19), a continual multi-agent RL benchmark; and JaxMARL-HFT (9), GPU multi-agent RL for high-frequency trading on a limit order book, the closest match to gym-CDA found anywhere in this search.

### 12. Off-policy evaluation

Off-policy evaluation estimates how well a policy would do using episodes that a different policy played. Counts are from OpenAlex, read 15 December 2026. For gym-CDA it is an evaluation tool, not a training method: it can screen a new arm on logged episodes before it gets PC hours.

| # | Paper | Year | Cited by | Key concept | In design? | Pure-RL fit | Adds to gym-CDA | Code |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | Precup, Sutton and Singh, eligibility traces for off-policy evaluation | 2000 | 985 | Per-decision importance sampling | No | Pure (evaluation) | Yes: cheap pre-screen of an arm from logged episodes | Not indexed |
| 2 | Dudík, Langford and Li, doubly robust policy evaluation | 2011 | 714 | Doubly robust estimate: value model plus importance weights | No | Pure (evaluation) | Yes: lower-variance pre-screen | None listed |
| 3 | Li et al., unbiased offline evaluation of bandits | 2011 | 683 | Replay evaluation on logged random actions | No | Pure (evaluation) | Idea: keep a log of random-action episodes for replay checks | Not indexed |
| 4 | Jiang and Li, doubly robust off-policy evaluation for RL | 2016 | 679 | Doubly robust estimate for multi-step episodes | No | Pure (evaluation) | Yes: the form to use for full episodes | Not indexed |
| 5 | Thomas and Brunskill, data-efficient off-policy evaluation | 2016 | 668 | Blend model-based and importance estimates | No | Grey (needs a market model) | Low | Not indexed |
| 6 | Dudík et al., doubly robust evaluation and optimization | 2014 | 399 | Journal version of row 2 | No | Pure (evaluation) | Same as row 2 | Not indexed |
| 7 | Swaminathan and Joachims, counterfactual risk minimization | 2015 | 363 | Variance-penalised learning from logs | No | Grey (learns from logs, not by playing) | Low | Not indexed |
| 8 | Thomas et al., high-confidence off-policy evaluation | 2015 | 354 | Lower confidence bound on a new policy's value | No | Pure (evaluation) | Yes: promote an arm only if its lower bound beats the incumbent | Not indexed |
| 9 | Farajtabar et al., more robust doubly robust | 2018 | 299 | Fit the value model to cut estimate variance | No | Pure (evaluation) | Low | Not indexed |
| 10 | Kallus and Uehara, double reinforcement learning | 2020 | 250 | Efficient estimate with cross-fitting | No | Pure (evaluation) | Low | Not indexed |

Next in line are offline RL papers that learn from logs: Levine et al.'s survey (3,697), CQL (3,521), IQL (2,037) and TD3+BC (1,532). Learning from logs breaks your pure-RL rule, so they are context only.

#### Recent papers (published since 15 Dec 2023)

OpenAlex counts read 15 Dec 2026; young papers, so ranks are noisy. No off-policy evaluation paper from this period reached the top ten; offline RL with diffusion models dominates.

| # | Paper | Cited by | Key concept | Pure-RL fit | Adds to gym-CDA | Code |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | FISOR | 124 | Learn a hard feasible region first, then optimize inside it | Pure | Idea: a hard safe region for inventory and losses | [Official](https://github.com/zhengyinan-air/fisor) |
| 2 | Diffusion World Model | 91 | Diffusion model predicts long futures | Crutch | No | None listed |
| 3 | WSRL | 88 | Warm start from offline data, then online RL without keeping that data | Crutch (warm start) | No, by Huan's rule | [Official](https://github.com/zhouzypaul/wsrl) |
| 4 | OREO | 85 | Offline RL for LLM reasoning | LLM | No | Not looked up |
| 5 | QT (Q-value regularized transformer) | 74 | Sequence policy kept honest by a Q-function | Pure (offline) | Low | Not indexed |
| 6 | CGDT (critic-guided decision transformer) | 74 | Sequence policy guided by a critic | Pure (offline) | Low | Not indexed |
| 7 | DTQL (diffusion trusted Q-learning) | 70 | One-step policy kept near a diffusion model of the data | Pure (offline) | Low | [Other](https://github.com/TianyuCodings/Diffusion_Trusted_Q_Learning) |
| 8 | DRO (LLM) | 65 | Offline preference learning for LLMs | LLM | No | Not looked up |
| 9 | Diffusion-DICE | 65 | Distribution-correction weights with diffusion | Pure (offline) | Low | Not indexed |
| 10 | DiffStitch | 63 | Make new training paths by stitching old ones | Pure (offline) | Low | Not indexed |

### 13. Out-of-distribution and change detection

These methods notice when data stops looking like what a model was trained on, or when a series changes regime. Counts are from OpenAlex. In gym-CDA a fixed detector can feed a flag into the observation; the agent still learns only by RL, so this stays pure.

| # | Paper | Year | Cited by | Key concept | In design? | Pure-RL fit | Adds to gym-CDA | Code |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | Chandola, Banerjee and Kumar, anomaly detection survey | 2009 | 16,426 | Map of anomaly detectors | No | n/a | Reference only | Not indexed |
| 2 | Hamilton, regime switching | 1989 | 11,752 | Hidden regimes that switch by a Markov chain | Partly (regime generator) | Pure as a fixed filter; grey if learned in the agent | Maybe: regime probability from a fixed filter as an observation | n/a |
| 3 | Liu, Ting and Zhou, isolation forest | 2008 | 10,981 | Outliers separate in few random splits | No | Pure as a fixed transform | Maybe: anomaly score of the book state as an observation | Not indexed |
| 4 | Breunig et al., local outlier factor | 2000 | 8,464 | Outlier score from local density | No | Pure as a fixed transform | Low | Not indexed |
| 5 | Schölkopf et al., one-class SVM | 2001 | 7,595 | Boundary around normal data | No | Pure as a fixed transform | Low | Not indexed |
| 6 | Page, CUSUM | 1954 | 7,448 | Running sum that alarms on a mean shift | No | Pure | Yes: CUSUM flag on order flow or spread as an observation, and a drift monitor | n/a |
| 7 | Bai and Perron, multiple structural breaks | 1998 | 7,358 | Find and date several breaks | No | Pure (offline check) | Yes: test an arm's P&L series for breaks before trusting its average | n/a |
| 8 | Pettitt, non-parametric change point | 1979 | 5,544 | Rank test for one change point | No | Pure (offline check) | Low | n/a |
| 9 | Hendrycks and Gimpel, out-of-distribution baseline | 2016 | 5,456 | Low top probability flags unfamiliar inputs | No | Pure (uses the policy's own output) | Yes: low policy confidence as an OOD check on held-out markets | [Official](https://github.com/hendrycks/error-detection) |
| 10 | Andrews, tests for parameter instability | 1993 | 5,001 | Break test with unknown date | No | Pure (offline check) | Low (row 7 covers it) | n/a |

Next in line: Pang et al.'s deep anomaly detection review (4,249).

#### Recent papers (published since 15 Dec 2023)

OpenAlex counts read 15 Dec 2026; young papers, so ranks are noisy. Some titles are shortened.

| # | Paper | Cited by | Key concept | Pure-RL fit | Adds to gym-CDA | Code |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | NegPrompt | 124 | Learn negative prompts for out-of-distribution detection | Vision-language | No | [Official](https://github.com/mala-lab/negprompt) |
| 2 | Unsupervised concept-drift detectors: benchmark and survey | 117 | Which drift detectors work without labels | n/a | Yes: drift alarms on live market features | Not looked up |
| 3 | DriftLens | 100 | Real-time drift detection on a model's own embeddings | n/a | Yes: drift checks on the policy's embeddings | Not indexed |
| 4 | Out-of-distribution detection: a task-oriented survey | 99 | Overview | n/a | Nothing new | None (survey) |
| 5 | Concept drift in data streams: a systematic review | 94 | Overview | n/a | Nothing new | None (survey) |
| 6 | Cross-domain OOD detection with class imbalance | 91 | OOD under skewed classes | n/a | Low | Not looked up |
| 7 | Explainability in concept drift: a systematic review | 90 | Explaining why drift was flagged | n/a | Idea only | None (survey) |
| 8 | PALM | 89 | Several prototypes per class; OOD score is distance to the nearest | n/a | Yes: prototype distance as a regime OOD score | [Official](https://github.com/jeff024/palm) |
| 9 | Proceed | 88 | Adapt the model before a predicted drift arrives | Crutch as a forecaster; the idea is pure | Idea: adapt ahead of scheduled regime changes | [Official](https://github.com/sjtu-dmtai/onlinetsf) |
| 10 | Graph OOD generalization via causal intervention | 87 | OOD on graphs | n/a | Low | Not looked up |

Next in line: a survey of LLMs for anomaly and OOD detection (78).

### 14. Causal inference

These are tools for telling cause from correlation. Most are statistics and economics papers, and none trains an agent. Counts are from OpenAlex, and two are books (marked). For gym-CDA they sharpen how arms and market effects are tested.

| # | Paper | Year | Cited by | Key concept | In design? | Pure-RL fit | Adds to gym-CDA | Code |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | Rosenbaum and Rubin, propensity score | 1983 | 38,258 | Compare like with like through treatment probability | No | n/a (analysis) | Low | n/a |
| 2 | Granger, causality tests | 1969 | 30,542 | Does the past of X help forecast Y | No | n/a (analysis) | Maybe: check which bot type's order flow leads price in the simulator | n/a |
| 3 | Shadish, Cook and Campbell (book) | 2002 | 16,897 | Threats to the validity of an experiment | Partly (sealed test, replication) | n/a | A checklist for the pass bar | n/a |
| 4 | Pearl, Causality (book) | 2009 | 14,419 | Causal graphs and interventions | No | n/a | Yes: intervention ablations (switch off one bot type or one input) instead of reading correlations | n/a |
| 5 | Rubin, potential outcomes | 1974 | 12,428 | An effect is the gap between two worlds | Partly (paired seeds) | n/a | Nothing new | n/a |
| 6 | Holland, statistics and causal inference | 1986 | 7,413 | No causation without manipulation | Partly | n/a | Nothing new | n/a |
| 7 | Angrist, Imbens and Rubin, instrumental variables | 1996 | 7,172 | An outside nudge isolates an effect | No | n/a | Low | n/a |
| 8 | Hainmueller, entropy balancing | 2012 | 6,944 | Reweight controls to match | No | n/a | Low | n/a |
| 9 | Stuart, matching methods review | 2010 | 6,840 | Overview of matching | No | n/a | Low | n/a |
| 10 | Robins, Hernán and Brumback, marginal structural models | 2000 | 6,578 | Weights for treatments that change over time | No | n/a | Low | n/a |

Next in line: Chernozhukov et al.'s double machine learning (5,869) and Wager and Athey's causal forests (4,474). I left out applied panel-data econometrics (Sun and Abraham, Dumitrescu and Hurlin, de Chaisemartin), which rank higher but are about policy studies, not causal methods for agents.

#### Recent papers (published since 15 Dec 2023)

OpenAlex counts read 15 Dec 2026; young papers, so ranks are noisy. Some titles are shortened.

| # | Paper | Cited by | Key concept | Pure-RL fit | Adds to gym-CDA | Code |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | Applied Causal Inference Powered by ML and AI (book) | 200 | Double machine learning (DML) and related tools | n/a | Yes: DML estimates of each arm's effect | None (book) |
| 2 | Efficient causal graph discovery using LLMs | 137 | LLM proposes causal links | LLM | No | Not looked up |
| 3 | The value added of ML to causal inference | 116 | Where ML helps causal estimates | n/a | Low | Not looked up |
| 4 | Causal chambers | 111 | Physical testbeds where the true causal graph is known | n/a | Yes: use gym-CDA as a known-truth causal testbed | Not looked up |
| 5 | Causal emergence survey | 102 | Overview | n/a | Nothing new | None (survey) |
| 6 | Do-PFN | 95 | A pretrained network estimates causal effects in context | n/a | Idea only | Not looked up |
| 7 | LLMs for causal discovery: a survey | 87 | Overview | LLM | Nothing new | None (survey) |
| 8 | CausalFormer | 72 | Temporal causal discovery with a transformer | n/a | Yes: find which bot flows drive price | Not looked up |
| 9 | LLM-driven causal discovery via harmonized prior | 68 | LLM priors for causal discovery | LLM | No | Not looked up |
| 10 | Causal discovery with functional causal models: a survey | 67 | Overview | n/a | Nothing new | None (survey) |

Next in line: ALCM (63), DML tuning (62) and CausalStock (48).

### 15. Mechanism design for markets

Mechanism design studies how a market's rules shape what traders do. Counts are from OpenAlex. In gym-CDA these are ideas for market types and fee rules that agents train against, not agent methods, so they keep the agents pure RL.

| # | Paper | Year | Cited by | Key concept | In design? | Pure-RL fit | Adds to gym-CDA | Code |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | Vickrey, counterspeculation and auctions | 1961 | 9,170 | Second-price auction makes truthful bids best | No | Pure (market rule) | Low: a continuous double auction is not sealed-bid | n/a |
| 2 | Gale and Shapley, stable matching | 1962 | 7,940 | Deferred acceptance | No | n/a | No | n/a |
| 3 | Myerson, optimal auction design | 1981 | 7,100 | Revenue-maximising auction | No | n/a | Low | n/a |
| 4 | Milgrom and Weber, theory of auctions | 1982 | 4,314 | Linked values and the winner's curse | No | Pure (environment) | Idea: linked private values for need-driven agents | n/a |
| 5 | Groves, incentives in teams | 1973 | 4,040 | VCG payments | No | Pure (market rule) | Low | n/a |
| 6 | Clarke, multipart pricing | 1971 | 3,837 | Pivot rule in VCG | No | Pure (market rule) | Low | n/a |
| 7 | Myerson and Satterthwaite, efficient bilateral trading | 1983 | 2,937 | Fully efficient trade is impossible with private values | No | n/a | Yes as a check: the oracle-relative pass bar should not expect full efficiency | n/a |
| 8 | McSherry and Talwar, design via differential privacy | 2007 | 2,711 | Exponential mechanism | No | n/a | No | n/a |
| 9 | Abdulkadiroğlu and Sönmez, school choice | 2003 | 1,987 | Matching for school places | No | n/a | No | n/a |
| 10 | Budish, Cramton and Shim, frequent batch auctions | 2015 | 1,043 | Clearing in short batches removes the speed race | No | Pure (environment) | Yes: a batch-auction market type in the market-type probe | n/a |

Next in line: Gode and Sunder's zero-intelligence traders already sit in field 6 of this section.

#### Recent papers (published since 15 Dec 2023)

OpenAlex counts read 15 Dec 2026; young papers, so ranks are noisy. Two energy-market papers are applications, kept because they train MARL traders in a double auction. Some titles are shortened.

| # | Paper | Cited by | Key concept | Pure-RL fit | Adds to gym-CDA | Code |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | MARL with privacy for a continuous double auction peer-to-peer energy market | 115 | MARL traders in a CDA | Pure | Yes: the closest applied match to gym-CDA; a cross-check | Not looked up |
| 2 | GemNet | 52 | A network that learns strategy-proof mechanisms | n/a | Idea: learn market rules that resist manipulation | Not indexed |
| 3 | LLM Economist | 41 | LLM agents in a simulated economy | LLM | Locked L3 | Not looked up |
| 4 | Multi-agent deep RL for a centralized double-sided auction electricity market | 36 | MARL in a double-sided auction | Pure | Yes: a second CDA cross-check | Not looked up |
| 5 | Mechanism design with output advice | 28 | Mechanisms that use predictions but stay safe if the predictions are wrong | n/a | Idea only | Not looked up (theory) |
| 6 | Strategically-robust bidding in first-price auctions | 27 | Bidding that others can't exploit | Pure | Yes: a robustness test for bidding agents | Not indexed |
| 7 | LLM-Auction | 25 | LLM bidders | LLM | No | Not looked up |
| 8 | Uniqueness of Bayesian coarse correlated equilibria in first-price and all-pay auctions | 22 | When learning dynamics have only one outcome | n/a | Yes: a sanity check on league results | Not looked up (theory) |
| 9 | Clock auctions with unreliable advice | 21 | Robust auctions with predictions | n/a | Low | Not looked up (theory) |
| 10 | Strategizing against no-regret learners in first-price auctions | 20 | How a strategic agent exploits learning bidders | Pure | Yes: an exploiter that targets no-regret bots | Not looked up (theory) |

Next in line: online combinatorial allocations (20).

### 16. Interpretability

These methods explain which inputs drove a model's output. Counts are from OpenAlex. Run after training, they change nothing in how agents learn, so they stay pure. Their main use in gym-CDA is catching leaks, like the size tell found earlier.

| # | Paper | Year | Cited by | Key concept | In design? | Pure-RL fit | Adds to gym-CDA | Code |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | Lundberg and Lee, SHAP | 2017 | 60,524 | Shapley-value credit for each input | No | Pure (analysis) | Yes: attribute actions to observation inputs to catch leaks | [Other](https://github.com/slundberg/shap) |
| 2 | Selvaraju et al., Grad-CAM | 2017 | 34,400 | Gradient-weighted activation maps | No | Pure (analysis) | Low: built for image networks | [Official](https://github.com/ramprs/grad-cam) |
| 3 | Ribeiro, Singh and Guestrin, LIME | 2016 | 29,959 | Simple local model explains one output | No | Pure (analysis) | Maybe: quick check of a single odd trade | [Official](https://github.com/marcotcr/lime-experiments) |
| 4 | Zeiler and Fergus, visualizing convolutional networks | 2014 | 19,476 | Show what each layer responds to | No | n/a | Low | [Other](https://github.com/pytorch/captum) |
| 5 | Rudin, stop explaining black boxes | 2019 | 17,374 | Prefer models that are readable by design | No | n/a | Low | Not indexed |
| 6 | Barredo Arrieta et al., explainable AI survey | 2019 | 16,298 | Map of explainability methods | No | n/a | Reference only | Not indexed |
| 7 | Zhou et al., class activation maps | 2016 | 14,000 | Activation maps from global pooling | No | n/a | Low | Not indexed |
| 8 | Sundararajan, Taly and Yan, Integrated Gradients | 2017 | 11,070 | Gradients summed along a path from a baseline | No | Pure (analysis) | Yes: cheaper than SHAP for the policy network, per input group (book level, signature term) | [Official](https://github.com/ankurtaly/Attributions) |
| 9 | Simonyan, Vedaldi and Zisserman, saliency maps | 2013 | 9,855 | Input gradient as importance | No | Pure (analysis) | Low (row 8 does it better) | [Other](https://github.com/pytorch/captum) |
| 10 | Adadi and Berrada, explainable AI survey | 2018 | 9,286 | Survey | No | n/a | Reference only | n/a |

Next in line: Grad-CAM++ (5,250).

#### Recent papers (published since 15 Dec 2023)

OpenAlex counts read 15 Dec 2026; young papers, so ranks are noisy. Mechanistic interpretability of LLMs dominates; the methods work on any network, a policy net included.

| # | Paper | Cited by | Key concept | Pure-RL fit | Adds to gym-CDA | Code |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | Mechanistic interpretability for AI safety: a review | 762 | Overview | n/a | Nothing new | None (survey) |
| 2 | Scaling Monosemanticity | 638 | Sparse autoencoders (SAEs) at scale find readable features | n/a | Yes: SAEs on the policy's activations to see what it reacts to | Not looked up |
| 3 | Sparse Feature Circuits | 554 | Causal graphs of SAE features that explain a behavior | n/a | Yes: trace which features drive a trade | [Official](https://github.com/saprmarks/feature-circuits) |
| 4 | Unlocking the black box: a review | 482 | Overview | n/a | Nothing new | None (survey) |
| 5 | Open problems in mechanistic interpretability | 457 | Overview | n/a | Nothing new | None (survey) |
| 6 | Rethinking interpretability in the era of LLMs | 362 | Overview | LLM | Nothing new | None (survey) |
| 7 | How to use and interpret activation patching | 331 | Swap activations between two runs to find what causes a difference | n/a | Yes: find what makes the agent trade in one market and not another | Not looked up |
| 8 | Transcoders Find Interpretable LLM Feature Circuits | 328 | A sparse stand-in for each MLP layer makes circuits readable | n/a | Yes: readable circuits through the policy's MLP layers | [Official](https://github.com/jacobdunefsky/transcoder_circuits) |
| 9 | A practical review of mechanistic interpretability | 308 | Overview | n/a | Nothing new | None (survey) |
| 10 | Kolmogorov-Arnold networks for time series | 255 | Layers made of learned one-dimensional functions you can plot | Pure | Idea: small readable policy heads | Not looked up |

Next in line: automatically interpreting millions of features (254).

### 17. Robust, adversarial and safe RL

This field trains policies that hold up when the world shifts, an opponent pushes, or limits must not be broken. Counts are from OpenAlex. Nearly all of it is pure RL.

| # | Paper | Year | Cited by | Key concept | In design? | Pure-RL fit | Adds to gym-CDA | Code |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | García and Fernández, safe RL survey | 2015 | 2,982 | Constrained goals versus safe exploration | No | Pure | Reference only | n/a |
| 2 | Achiam et al., constrained policy optimization | 2017 | 2,228 | Policy updates that keep a cost under a limit | Partly (hard position cap) | Pure | Yes: treat drawdown or inventory as a constraint, not a penalty to tune | Not indexed |
| 3 | Brunke et al., safe learning in robotics | 2022 | 1,510 | Review of safe control and safe RL | No | n/a | Reference only | Not indexed |
| 4 | Alshiekh et al., shielding | 2018 | 1,255 | A shield blocks unsafe actions | Partly (position cap acts as one) | Pure | Maybe: shield for other limits, like order rate | Not indexed |
| 5 | Pinto et al., robust adversarial RL | 2017 | 1,223 | An adversary agent perturbs the world, zero-sum | Partly (exploiters, league) | Pure | Yes: an adversary that sets market conditions (latency, fees, liquidity) against the trader | None listed |
| 6 | Nilim and El Ghaoui, robust MDPs | 2005 | 1,219 | Plan for the worst case of uncertain dynamics | No | Pure | Idea: score arms on their worst regime, not their average | n/a |
| 7 | Berkenkamp et al., safe model-based RL | 2017 | 1,199 | Stability guarantees from a learned model | No | Grey (needs a dynamics model) | No | Not indexed |
| 8 | Huang et al., adversarial attacks on policies | 2017 | 1,152 | Small input changes break policies | No | Pure (test) | Yes: perturb observations at test time to measure brittleness | Not indexed |
| 9 | Iyengar, robust dynamic programming | 2005 | 1,099 | Same idea as row 6 | No | Pure | Same as row 6 | n/a |
| 10 | Tessler, Mankowitz and Mannor, reward constrained policy optimization | 2018 | 878 | A learned multiplier sets the penalty weight | No | Pure | Yes: let a multiplier set the per-step charge instead of a hand sweep | Not indexed |

Next in line: Wiesemann et al. on robust MDPs (671) and Zhang et al.'s state-adversarial MDPs (506), which train against observation noise. I left out SeqGAN and AIRL, which are adversarial imitation and text generation, not robust RL.

#### Recent papers (published since 15 Dec 2023)

OpenAlex counts read 15 Dec 2026; young papers, so ranks are noisy. Some titles are shortened.

| # | Paper | Cited by | Key concept | Pure-RL fit | Adds to gym-CDA | Code |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | Group Robust Preference Optimization | 152 | Maximize the worst group's result by re-weighting groups that do badly | LLM (the method is general) | Yes: a worst-regime objective across market types | [Official](https://github.com/rsshyam/Group-robust-preference-optimization) |
| 2 | Robust preference optimization via reward model distillation | 81 | Distil several reward models | LLM | No | Not looked up |
| 3 | RIME | 64 | Preference-based RL that survives noisy labels | Pure | Low | Not indexed |
| 4 | Robust MDPs: AI and formal methods (survey) | 59 | Overview | n/a | Nothing new | None (survey) |
| 5 | Reward-robust RLHF | 52 | Robust to reward model errors | LLM | Low | Not looked up |
| 6 | Multi-view message certification in MARL | 52 | Certified robustness of messages between agents | Pure | Low | Not looked up |
| 7 | Distributionally robust RL with interactive data collection | 46 | Learn online a policy that holds up when the dynamics shift | Pure | Yes: robustness to the gap between gym-CDA and real markets | Not looked up |
| 8 | Sample-efficient robust MARL | 39 | Robust Markov games | Pure | Yes: robustness to errors in the opponent mix | Not looked up |
| 9 | Distributionally robust off-dynamics RL | 37 | Train in one dynamics, stay robust in the target dynamics | Pure | Yes: train in sim, robust to real-data dynamics | Not looked up |
| 10 | Robust Gymnasium | 28 | A standard battery of perturbations (observations, actions, dynamics) | Pure | Yes: a perturbation battery for every arm | Not looked up |

### 18. Graph neural networks

Graph networks pass messages between connected items, so they suit a changing set of agents or a book with levels. Counts are from OpenAlex. Trained end to end by the RL loss, they are a pure architecture choice.

| # | Paper | Year | Cited by | Key concept | In design? | Pure-RL fit | Adds to gym-CDA | Code |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | Kipf and Welling, graph convolutional networks | 2016 | 46,884 | Convolution over graph neighbours | No | Pure (architecture) | Maybe: encode the agent population as a graph | None listed |
| 2 | Veličković et al., graph attention networks | 2017 | 25,249 | Attention over neighbours | No | Pure (architecture) | Yes: attention over book levels or other agents, any count | [Official](https://github.com/PetarV-/GAT) |
| 3 | Hamilton, Ying and Leskovec, GraphSAGE | 2017 | 25,190 | Sample and aggregate neighbours; works on unseen nodes | No | Pure (architecture) | Yes: handles a varying number of agents per market | [Official](https://github.com/williamleif/GraphSAGE) |
| 4 | Wu et al., graph network survey | 2020 | 16,370 | Map of graph networks | No | n/a | Reference only | None (survey) |
| 5 | Grover and Leskovec, node2vec | 2016 | 14,753 | Node embeddings from random walks | No | Grey (separate pretraining) | Low | [Official](https://github.com/aditya-grover/node2vec) |
| 6 | Scarselli et al., the graph neural network model | 2008 | 13,122 | First graph neural network | No | n/a | Reference only | n/a |
| 7 | Gilmer et al., message passing networks | 2017 | 12,002 | General message passing form | No | Pure (architecture) | Yes: messages between agents feeding the central critic | [Official](https://github.com/brain-research/mpnn) |
| 8 | Perozzi, Al-Rfou and Skiena, DeepWalk | 2014 | 11,767 | Random walks treated as sentences | No | Grey (separate pretraining) | Low | [Other](https://github.com/shenweichen/GraphEmbedding) |
| 9 | Zhou et al., graph network review | 2020 | 9,538 | Review | No | n/a | Reference only | None listed |
| 10 | Schlichtkrull et al., relational graph convolution | 2018 | 8,285 | Different edge types | No | Pure (architecture) | Maybe: typed edges (same side, opposite side, own order) in a book graph | [Official](https://github.com/tkipf/relational-gcn) |

Next in line: spatio-temporal graph convolution (7,811) and LightGCN (7,164).

#### Recent papers (published since 15 Dec 2023)

OpenAlex counts read 15 Dec 2026; young papers, so ranks are noisy. Mostly surveys. Some titles are shortened.

| # | Paper | Cited by | Key concept | Pure-RL fit | Adds to gym-CDA | Code |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | A review of graph neural networks | 922 | Overview | n/a | Nothing new | None (survey) |
| 2 | Graph neural networks (Nature Reviews Methods Primers) | 721 | Overview | n/a | Nothing new | None (survey) |
| 3 | G-Designer | 291 | A GNN designs how LLM agents talk to each other | LLM | No | Not looked up |
| 4 | Dynamic GNNs: a survey | 269 | Graphs that change over time | n/a | Idea: a trader-interaction graph that changes each step | None (survey) |
| 5 | GNNs in the real world: a survey | 204 | Overview | n/a | Nothing new | None (survey) |
| 6 | Reconstructed GNN with knowledge distillation for anomaly detection | 185 | Graph anomaly detection | n/a | Low | Not looked up |
| 7 | A comprehensive survey of dynamic GNNs | 150 | Overview | n/a | Nothing new | None (survey) |
| 8 | Geometric GNNs: a survey | 146 | Overview | n/a | Nothing new | None (survey) |
| 9 | GNNs meet MARL: a survey | 118 | A graph over agents for the critic and for communication | Pure | Yes: a graph critic over agents | None (survey) |
| 10 | GNNs for equivariant representations of neural networks | 107 | Treat a network's weights as a graph and embed it | Pure | Yes: embed league policies by their weights to measure diversity | Not looked up |

### 19. Time-series foundation models

These are large forecasters pretrained on many series and used zero-shot. Counts are from OpenAlex; the field is only about three years old, so counts are low. Every one is a predictor, which makes it a crutch under your pure-RL rule. At most, a frozen encoder used as an observation transform is grey.

| # | Paper | Year | Cited by | Key concept | In design? | Pure-RL fit | Adds to gym-CDA | Code |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | Ansari et al., Chronos | 2024 | 2,199 | Turn values into tokens and train a language model | No | Crutch (predictor) | No | [Official](https://github.com/amazon-science/chronos-forecasting) |
| 2 | Zhou et al., One Fits All | 2023 | 1,583 | Fine-tune a frozen language model on series | No | Crutch (predictor) | No | Not indexed; [paper's link](https://github.com/DAMO-DI-ML/One_Fits_All) |
| 3 | Gruver et al., language models as zero-shot forecasters | 2023 | 1,391 | Forecast digit strings with a language model | No | Crutch (predictor) | No | [Official](https://github.com/ngruver/llmtime) |
| 4 | Das et al., TimesFM | 2024 | 1,350 | Patched decoder-only forecaster | No | Crutch (predictor) | No | [Official](https://github.com/google-research/timesfm) |
| 5 | Woo et al., Moirai | 2024 | 1,204 | Masked encoder for any number of variables | No | Crutch (predictor) | No | [Official](https://github.com/salesforceairesearch/uni2ts) |
| 6 | Goswami et al., MOMENT | 2024 | 1,037 | Open masked-encoder models for many tasks | No | Grey as a frozen encoder | Maybe: one arm with frozen embeddings, tested against signatures | [Other](https://github.com/moment-timeseries-foundation-model/moment) |
| 7 | Rasul et al., Lag-Llama | 2023 | 788 | Decoder that uses lags as inputs | No | Crutch (predictor) | No | [Official](https://github.com/time-series-foundation-models/lag-llama) |
| 8 | Jin et al., Time-LLM | 2024 | 703 | Reprogram a frozen language model | No | Crutch (predictor) | No | [Other](https://github.com/kimmeen/time-llm) |
| 9 | Garza, Challu and Mergenthaler-Canseco, TimeGPT-1 | 2023 | 636 | Hosted pretrained forecaster | No | Crutch (predictor) | No | [Official](https://github.com/Nixtla/nixtla) |
| 10 | Liu et al., Timer | 2024 | 509 | GPT-style pretraining on a billion points | No | Crutch (predictor) | No | [Official](https://github.com/thuml/Large-Time-Series-Model) |

The per-dataset forecasting networks these build on have more citations: Informer (13,144), Autoformer (7,363), PatchTST (7,241), Zeng et al. (6,540), Temporal Fusion Transformers (5,552), TimesNet (4,494), DeepAR (4,215), iTransformer (4,204) and FEDformer (4,081). I kept them out of the table because they are not foundation models. One idea from them is pure: PatchTST's patching as the input layout for the policy encoder, trained by the RL loss alone.

#### Recent papers (published since 15 Dec 2023)

OpenAlex counts read 15 Dec 2026; young papers, so ranks are noisy. All are forecasters, so as models they are crutches under Huan's rule; a few encoder and benchmarking ideas carry over.

| # | Paper | Cited by | Key concept | Pure-RL fit | Adds to gym-CDA | Code |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | TimeMixer | 1,936 | Mix fine and coarse time scales | Crutch as a forecaster; the encoder idea is pure | Idea: a multiscale observation encoder | [Official](https://github.com/kwuking/TimeMixer) |
| 2 | Moirai | 1,204 | A universal pretrained forecaster | Crutch | No | [Official](https://github.com/salesforceairesearch/uni2ts) |
| 3 | TimeXer | 1,042 | Embed outside variables apart from the main series | Crutch as a forecaster; the encoder idea is pure | Idea: encode own-book and outside features separately | [Official](https://github.com/thuml/timexer) |
| 4 | MOMENT | 1,037 | Open pretrained time-series models | Crutch | No | None listed |
| 5 | Foundation models for time series: tutorial and survey | 703 | Overview | n/a | Nothing new | None (survey) |
| 6 | S-Mamba (Is Mamba Effective for Time Series Forecasting?) | 598 | Mamba across variables | Crutch as a forecaster | Checks the Mamba arm | [Official](https://github.com/wzhwzhwzh0921/s-d-mamba) |
| 7 | Deep learning for time series: a survey | 564 | Overview | n/a | Nothing new | None (survey) |
| 8 | Pathformer | 554 | Multi-scale patches with adaptive routing | Crutch as a forecaster | Idea only | [Official](https://github.com/decisionintelligence/pathformer) |
| 9 | Are Language Models Actually Useful for Time Series Forecasting? | 551 | Removing the big LLM part doesn't hurt | n/a | Yes: ablate the largest component of every arm | None listed |
| 10 | TFB | 540 | A fair, fixed benchmarking pipeline | n/a | Yes: benchmark hygiene for arm comparisons | [Official](https://github.com/decisionintelligence/TFB) |

Next in line: Time-MoE (491).

## Sources

Pages read for this doc:

- [AlphaStar: Grandmaster level in StarCraft II using multi-agent reinforcement learning](https://deepmind.google/blog/alphastar-grandmaster-level-in-starcraft-ii-using-multi-agent-reinforcement-learning/) (DeepMind blog)
- [A Unified Game-Theoretic Approach to Multiagent Reinforcement Learning (PSRO)](https://ar5iv.labs.arxiv.org/html/1711.00832) (Lanctot et al.)
- [Population Based Training of Neural Networks](https://ar5iv.labs.arxiv.org/html/1711.09846) (Jaderberg et al.)
- [Towards Multi-Agent Reinforcement Learning driven Over-The-Counter Market Simulations](https://arxiv.org/pdf/2210.07184) (Vadori et al.)
- [Reinforcement Learning in Agent-Based Market Simulation: Unveiling Realistic Stylized Facts and Behavior](https://ar5iv.labs.arxiv.org/html/2403.19781)
- [Loss of plasticity in deep continual learning](https://pmc.ncbi.nlm.nih.gov/articles/PMC11338828/) (Dohare et al., Nature 2024)
- [JEPA for RL: Investigating Joint-Embedding Predictive Architectures for Reinforcement Learning](https://ar5iv.labs.arxiv.org/html/2504.16591) (Kenneweg et al.)
- [DiscoRL: Discovering state-of-the-art reinforcement learning algorithms](https://google-deepmind.github.io/disco_rl) (DeepMind, Nature 2025)
- [POET: Paired Open-Ended Trailblazer](https://www.uber.com/us/en/blog/poet-open-ended-deep-learning/) (Uber AI Labs blog)
- [AlphaEvolve: a Gemini-powered coding agent for designing advanced algorithms](https://deepmind.google/blog/alphaevolve-a-gemini-powered-coding-agent-for-designing-advanced-algorithms/) (DeepMind blog)
- [Red Queen Gödel Machine (University of Cambridge news, July 2026)](https://www.cl.cam.ac.uk/misc/news/2026/07-21-red-queen/)
- [Evolution or Illusion? (2026)](https://arxiv.org/pdf/2609.19799)
- [Hyperagents (Meta AI, March 2026)](https://ai.meta.com/research/publications/hyperagents)
- [LLM-evolved RL algorithms (March 2026)](https://arxiv.org/abs/2603.28416)

CURL, SPR, BYOL-style losses, COMA, CVaR objectives, Dreamer, mean-field RL, curiosity, meta-RL, SFL, Magnetic Mirror Descent, ReDo, BBF, SimBa, BRO, JAX-LOB, PureJaxRL, Mamba, DreamerV3, MR.Q, Eureka, HL-Gauss, policy-space diversity PSRO, AMAGO, Advantage Alignment and FunSearch are described from general knowledge, not from pages read here.

The six concepts added from the [top-cited papers doc](https://claude.ai/artifact/CuKVYSFC3oJvyA1ULAufxz) (Benjamini-Yekutieli and Demšar, MADDPG and MAPPO, EWC and Synaptic Intelligence, Kyle, Almgren-Chriss, Glosten-Milgrom, Amihud, Roll and Gode-Sunder, automatic domain randomization, Neural CDEs) rest on that doc's summaries and general knowledge, not on the papers read in full. The eight further AI fields in section 5 are described from general knowledge, and their 29 top-cited concepts from that doc's summaries and general knowledge. The 84 concepts from the past three years' top papers rest on that doc's recent-papers summaries and general knowledge, not on the papers read in full. That doc is now section 9 of this one; its citation counts come from OpenAlex, read on Dec 15, 2026, and each table row carries its own code link.

The four 2026 sources above (Red Queen, Evolution or Illusion, Hyperagents, LLM-evolved RL algorithms) were read only at summary level, so how they are used here rests on their summaries, not on their full methods.

Project context comes from gym-cda-rsi's project notes, its Dec 13 design review and earlier chats, not from the gym-CDA or cda\_rsi code.
