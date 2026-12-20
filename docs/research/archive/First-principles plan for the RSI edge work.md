# First-principles plan for the RSI edge work

Dec 16, 2026 · @Chua Cheow Huan

I would stop adding concepts and run five gated steps that test the three things that have actually limited every arm: how much edge the agent's inputs contain, an action design that lets position drift, and noise that makes a +0.03% edge unprovable with 5 seeds. The plan proves pure-RL learning first where the edge is large, walks it down to panel v6, then adds self-play as a robustness test and need-driven agents as a realism step. It takes about 60 to 85 PC hours instead of 135 to 205, keeps about 12 of the 167 concepts plus four new changes, and each step has a kill rule.

Marks used below: (read) = from gym-cda-rsi's notes or the MARL design doc; (inferred) = my reasoning or arithmetic, to be checked in Step 0.

## 1. The objective, written so it can be tested

Edge here means return above passive, after fees, on unseen seeds and market types, with positions inside a cap. In gym-CDA that edge exists only where the informed bots leak information through the order flow, and only noise and forced traders pay for it. Learning agents trading among themselves are close to zero-sum, so they move edge around rather than create it.

That gives three claims this simulator can actually prove:

1. Pure RL can extract the information the market's observable flow contains, about as well as a supervised reference like G2.
2. That extraction survives opponents who adapt, including one built to exploit it.
3. The market stays realistic while it happens.

Whether any of it is edge in a real market needs real data, which is on hold with the recorder. I treat that as a later, separate objective (decision 1).

## 2. What has limited every arm so far

| Limit | Evidence | What it implies |
| --- | --- | --- |
| Information in the inputs | A seat that sees the hidden value earned +0.53% an episode in the Dec 13 reward check (read). On panel v6, with the size tell removed, the best supervised predictor reaches about +0.03% (read). The hand gate's v5 edge leaned on order size (PR 100, read) | Observable edge on v6 is about 6% of the oracle's (inferred). No learner, RL or not, beats the information in its inputs |
| Action design | Stage 1 (PR 114) leaned the right way (0.22 to 0.27) yet its position did not follow the mispricing and drifted to about 1,000 lots. D10 reached about 2,000 lots. A 20-lot cap cut edge (read) | When actions are orders, position is the running sum of past actions, so credit for holding a position is hard to learn (inferred). Charges and caps treat the symptom |
| Reward noise and credit | The untrained predictor clone scored +0.081%, above every RL fine-tuned checkpoint (D3 to D5, read). S2's population collapsed to about 1 trade per episode (read) | RL gradient noise swamps a small signal. RL fine-tuning destroyed edge that supervised learning had found |
| Market recognition | D10 could not tell no-information markets from dial markets. 96 to 110% of D9's no-harm loss was inventory liquidated at episode end (PR 82, read) | The agent needs to see time to the end and to hold nothing when it has no signal |
| Statistical power | U1 missed at p 0.013 against 0.01. S4c reached +0.0292% against a +0.03% bar (read). Seed-to-seed spread is roughly 0.06% (inferred from reported p-values) | With a 0.06% spread, confirming a true +0.03% edge at p 0.005 needs about 47 seeds (inferred: one-sided test, 80% power). 5 seeds cannot do it |
| Multiple testing | Dozens of arms are logged in the ledger (read) | Every new arm raises the bar for the rest, so a long arm list makes a small edge harder, not easier, to confirm |

What has not been the limit: the network (no architecture beat the MLP, PR 19), memory (D8 churned), and self-play (PR 40 ran when no agent beat passive, so it was never a real test). All read.

## 3. What this means for MARL, representation and RSI

Self-play is the right tool for robustness and realism, and the wrong place to look for the edge itself. Real counterparties adapt, so a policy trained only against fixed bots will be fragile, and that is why the league matters for any eventual live use. But adding learning rivals shrinks the edge in the simulator; it does not grow it. So self-play comes after a single agent can capture edge, as the test of whether that edge survives an adaptive rival and an exploiter.

Representation cannot create information the inputs lack. Before spending RL hours on encoders, I would rank representations with a supervised ruler: a small probe that measures how much each one (latest snapshot, raw stack, signatures) predicts the next move and the market type. It runs in minutes, is never part of the agent, and tells us which representation is worth an RL run. Signatures are cheap and fixed, so they stay.

An RSI loop is only as good as its judge. With today's noise, outer loops mostly fit luck, which is what S1 to S4c and the U1 near miss look like. The one loop that pays now is an automatic curriculum on the edge dials: start where the edge is large, tighten as the agent passes. PBT, the co-evolving judge and L3 wait until the evaluation has power.

## 4. Four changes I would make first

1. Target-position actions. The policy outputs a desired position, for example one of seven levels from -200 to +200 lots, and the environment trades toward it, paying spread and fees. Position then depends on the current input, drift is impossible by construction, and sitting out is just choosing 0. It is an action-space change, so it is pure RL. The 200-lot cap stays; a position charge is added only if Step 1 shows it is needed. Step 0 checks whether the Dec 6 "bounded maker action" idea was ever built.
2. A discount matched to the signal. Informed lag is 4 to 16 steps, so a discount of about 0.9 to 0.95 (a horizon of 10 to 20 steps) fits it and cuts return variance (inferred). Step 0 reads the current setting.
3. Time to episode end in the input, with positions flattened by the end, so end-of-episode liquidation stops being a surprise.
4. Paired evaluation and a ceiling-relative score. Every policy is scored on the same seeds as a control (common random numbers), with more evaluation episodes per seed, and reported as a share of the ruler's ceiling in that market. The oracle share is still reported, but it is not the bar.

Two rules go with these. Each gate has one pre-registered primary test; anything else is labelled exploratory and cannot count as a pass. And the rulers are measurements only: never an input, a warm start or a reward (decision 2).

## 5. The plan: five gates

| Step | What runs | PC hours (estimate) | Pass | If it fails |
| --- | --- | --- | --- | --- |
| 0. Build and measure | Target-position wrapper, discount, time to end, paired evaluator; ruler probes on three representations in every market type; one timed run. No RL training | 3 to 5, plus build time | A ceiling table per market. At least one market has an observable edge of about +0.10% or more, enough to measure with 6 to 8 seeds | No market qualifies: the simulator's observable edge is too small to prove learning. Bring options: a deliberate learnability market (longer lag, more informed flow) or the recorder |
| 1. Learn where the edge is large | One agent, fixed bots, best representation from the rulers against a latest-snapshot control, 2 arms x 6 seeds, short runs | 10 to 14 | Captures at least half the ruler's ceiling on 5 of 6 seeds, paired, positions inside the cap, no harm in no-information markets | Below a quarter of the ceiling: up to three counted tries in order (discount, more samples per update, evolution strategies), about 10 hours. Still failing: pure RL cannot learn this signal on this budget; stop the line and bring options |
| 2. Climb to panel v6 | The edge-dial curriculum tightens lag and signal quality and mixes market types until it reaches v6 | 12 to 18 | On v6 validation, captures at least half the v6 ceiling and is within noise of G2; 5 of 5 fresh seeds replicate | Capture falls to zero partway: report the dial setting where it breaks; that is the honest limit of the method |
| 3. Adaptive rivals | Two learner seats on one shared policy, a snapshot pool, one main exploiter, a training-only central critic, bots at 30 to 50% of flow; a no-league control with matched compute | 18 to 25 | Keeps at least 70% of its Step 2 edge against held-out snapshots and the exploiter, and beats the no-league control on held-out opponents | Edge is competed away: report it as the finding, then go to need-driven flow and real data rather than more league features |
| 4. Forced flow | Liquidity traders with hard deadlines replace the noise bots (first swap only); ceiling re-measured; stylized-facts dashboard | 12 to 16 | Edge holds against the re-measured ceiling; liquidity traders hit at least 95% of targets; stylized facts reported | Edge vanishes once noise is replaced: the simulator's edge was a bot artifact; report it |
| 5. Fresh sealed test | One pre-registered primary test on a new sealed split | 4 to 6 | Same bar as G2 | Stop and report |

The total is about 60 to 85 PC hours (inferred: about 50 minutes per full run from the Dec 13 Stage 1 run, shorter runs in Step 1). Every run keeps your standing rule to auto-resume after any interruption. Step 0's timed run replaces these estimates, and it also settles whether a GPU simulator port is worth doing.

## 6. Which concepts to keep, park and cut

| Group | Concepts | Why |
| --- | --- | --- |
| New | Target-position actions, matched discount, time to end, paired evaluation with ceiling rulers | Each aims at a measured limit in section 2 |
| Keep (about 12) | 200-lot cap; signatures; RL-trained encoder only if the rulers show it adds information; edge-dial curriculum; snapshot pool; main exploiter; training-only central critic; no-league control; liquidity-trader agents; arms ledger with one primary test; fresh sealed split; stylized-facts dashboard | Needed by a gate, cheap, or both |
| Park until Gate 3 passes | League exploiter, PSRO cross-play, Kyle and Almgren-Chriss agents, hedgers and makers, continual backprop, ReDo and resets, EWC, magnet term, diversity bonus, SFL, ADR, POET band, Red Queen judge, DiscoRL, HL-Gauss critic, GPU simulator (decide after Step 0's timing), real-data realism | Useful once there is a learner and a league worth improving; each counted arm before then raises the bar |
| Cut | JEPA, MR.Q, DreamerV3, Mamba, Neural CDE, SimBa, CPO and RCPO, the out-of-distribution guard with the Hamilton filter and CUSUM, SHAP and Integrated Gradients, BY-FDR with Friedman tests and e-values, LOB-Bench, the signature-kernel test, the market-rule sweep, Granger and rough-volatility checks, AMAGO, Advantage Alignment, graph networks, time-series foundation models | Grey under your pure-RL rule, aimed at live trading, or a check that a single pre-registered test replaces. L3 items stay locked as before |

## 7. Where I disagree with the current design

- The pass bar of a quarter of the oracle's edge. The oracle sees the hidden value; on v6 even the supervised predictor gets about 6% of it (inferred). I would gate on the observable ceiling and report the oracle share.
- The position charge sweep as the core fix. It treats drift; target-position actions remove it.
- The three-arm RL representation test, 13 to 14 hours. The rulers rank representations in minutes; RL then tests only the best one against a control.
- About ten counted Stage 2 arms before any league. None targets a measured limit, and each raises the bar.
- Learning on v6 from the start. Start where the edge is big enough to see, then climb.

Where I agree: fix positions before anything else, run the league only after one agent works, keep the bots as the edge source, judge realism as a gate rather than a reward, and keep the ledger and a fresh sealed split.

## 8. Decisions, settled on Dec 16

1. Objective for the next stretch of work. My pick: the simulator objective in section 1 (pure RL extracts the available information and keeps it against adaptive rivals). The other option is to make real-market edge the objective, which means turning on the recorder first.
2. Supervised rulers as measurement only, never in the agent. My pick: yes. Without them there is no way to tell a weak learner from an empty market.
3. Target-position actions as the core fix, with the 200-lot cap and a charge only if needed. My pick: yes.
4. Start in a high-edge market and climb to v6 by curriculum. My pick: yes.
5. Prune to the keep list above, which brings the plan from 135 to 205 hours to about 60 to 85. My pick: yes; parked items come back only after Gate 3.
6. One pre-registered primary test per gate, with other arms marked exploratory. My pick: yes.
7. Whether evolution strategies count as pure RL for Step 1's last try. My pick: yes, since it learns only from reward.

You chose my pick for all seven on Dec 16, so each stands as written. Handing Step 0 to gym-cda-rsi for building is still a separate yes.

## Sources

- gym-cda-rsi project notes and timeline, through the Dec 13 Stage 1 result (PRs 19, 40, 55 to 56, 64 to 114).
- [MARL self-play design and build plan](https://claude.ai/artifact/AF2oo2UKTVrEmfAfF4195b), revision 216, sections 0 to 7.
- This channel's notes on G2, U1, S1 to S4c and the size-tell finding.
