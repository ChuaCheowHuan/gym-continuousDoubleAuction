# Signature vs encoder paired test plan

Dec 15, 2026 @Chua Cheow Huan

## Question and design

The test asks one thing: does a fixed path-signature summary of the order book stack let a pure RL agent learn faster and replicate better than a learned encoder on the raw stack?

**Hypothesis.** Pure RL has only a noisy reward to teach the encoder what to keep. A signature hands the policy order information for free, so the reward has less to explain. If that is the bottleneck, the signature arm should reach its plateau sooner and replicate across more seeds.

**Design in one line.** Two arms that differ only in the observation front end, trained and judged on the same seeds and the same price paths, compared pair by pair, against a bar written down before the first run.

**What this test is not.** It does not try to beat G2, open the sealed test, or prove a tradeable edge. A win here means the signature front end goes into the next pure RL search; a loss means the encoder stays.

## Assumptions to check in the code first

I wrote this from project notes and past chats, not from the cda\_rsi code. Each row is a guess to confirm or correct before anything is built.

| Assumption | Where it came from | Why it matters |
| --- | --- | --- |
| Observation is a stack of K book snapshots, each with L price levels of bid and ask price and size | Earlier chat in this channel | Sets the raw arm's input shape and the signature channels |
| Trades or signed volume per step are available to the agent | Assumed | Needed for the cumulative-flow channel; drop the channel if not |
| Training is PPO with an MLP policy and value head | Past review thread mentions PPO | Encoder arm design and parameter matching |
| Stage 1 setup: target-position action, mirrored buy/sell data, easy market at lag 16 with informed and noise bots | Stage 1 plan, Dec 13 | This test reuses Stage 1's market and action so only the observation changes |
| Reward pays per-step value at the hidden fundamental, with the order penalty ramped from about a quarter to full weight | Stage 1 plan and your stated rule | Reward must be identical in both arms |
| Seeds control both the bots' order flow and the fundamental path | Assumed | Needed for common random numbers (section 5) |
| Evaluator and panel v6 can score any policy checkpoint unchanged | Assumed | Both arms judged by the same tool |

If the observation is already flattened features rather than raw levels, the raw arm uses what exists and the signature arm builds its channels from the same fields.

## The arms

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

## Building the signature features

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

## Pairing and matching

Every comparison is arm against arm on the same seed and the same episodes, so market luck cancels and only the front end differs.

**Seeds.** 5 seeds, the same count as G2's replication. For each seed, Arms R, S and C use the same environment seed schedule, the same network init seed for the shared head, and the same PPO minibatch shuffling seed.

**Common random numbers.**

- **Training:** episode i of seed s draws the same fundamental path and bot order flow in every arm. Trajectories still drift apart once the agents act differently, but the outside randomness is shared.
- **Evaluation:** one fixed set of 200 eval episodes, seeds disjoint from training and from the sealed test. Every checkpoint of every arm plays the same 200 episodes, and results are compared per episode as R minus S.
- **Opponents:** fixed bots from the Stage 1 market, no self-play. Self-play would let each arm train against different opponents and break the pairing; it waits until one arm shows an edge.

**Parameters.** The policy and value heads are identical in all arms, so the main comparison isolates the front end. Arm R carries extra encoder weights, which is part of what is being tested. Report trainable parameter counts for each arm in the results.

**Compute.** Same number of environment steps per run. Wall-clock time is recorded but not matched, since the signature adds little and the encoder adds backprop cost.

## What to measure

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

## Success bar, fixed before the first run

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

## How it fits with the position fix

The position fix is on in every arm, as you chose on Dec 15, because without it both arms would likely repeat Stage 1's huge one-sided bets and the comparison would drown in size-driven luck.

The pending fix is a per-step position charge plus a 200-lot cap. It is a reward and action change, so it goes into all three arms identically and does not affect the pairing.

| Option | What it means | Runs | Trade-off |
| --- | --- | --- | --- |
| 1. Fix on in all arms (chosen) | Pick the fix, then run R, S, C with it | 15 | Tests the front end in a setup that can actually learn; needs your fix choice first |
| 2. Fix off | Run as Stage 1 is today | 15 | Starts now, but a likely shared failure would read as no difference |
| 3. Both | Fix on and off × three arms | 30 | Also measures the fix and any interaction, at double the PC time |

Under option 1 the 200-lot cap also makes the position-size guard in section 7 easier to read, since neither arm can hide a lucky streak behind a 1,000-lot position.

## Pure RL check

All three arms learn only from the RL reward; anything that adds a prediction target or pre-trained weights is left out of this test.

| Item | In the main arms? | Why |
| --- | --- | --- |
| Signature transform | Yes | A fixed calculation on the observation, like taking a difference. No weights, no target |
| Fixed channel scaling | Yes | Constants measured once, then frozen |
| Temporal conv encoder in Arm R | Yes | Trained end to end by the PPO loss only |
| Position charge and 200-lot cap | Yes, if you pick option 1 | Reward and action change, not a predictor |
| Auxiliary loss such as "predict the next snapshot" or "predict the mid move" | **No** | A supervised prediction target, which is a predictor by your standard |
| Encoder pre-trained on book data, or reconstruction loss (autoencoder) | **No** | A warm start |
| Learned channel mix before the signature | No, not in this test | Allowed under pure RL, but it adds a third variable; a later test if S wins |
| Signature into a small encoder (the middle ground) | No, not in this test | Same reason; a natural follow-up |

If you later want to try an auxiliary loss anyway, it should be its own logged try with its own arm, so it never mixes into this result.

## Risks

The biggest risk is a shared failure: if neither arm learns, the test says little about signatures, which is why Arm C and the position fix are in the plan.

| Risk | Effect | How the plan handles it |
| --- | --- | --- |
| Both arms fail, as Stage 1 did | Result reads as no difference | Position fix on (option 1), Arm C to check history use, early stop rules |
| Encoder too small or too large | Unfair to Arm R | Use a standard 2-layer conv; report parameter counts; size changes after results count as new tries |
| Channels miss what matters, such as depth shape at one moment | Unfair to Arm S | Latest snapshot is fed beside the signature |
| Look-ahead in the feature code | False win for S | Future-change unit test in section 4 |
| Scaling fitted on eval or sealed data | Leak | Scales measured on training seeds only, then frozen |
| 5 seeds too few to tell a small gap | Inconclusive | Bar asks for a large gain (20%) plus replication; a small gap counts as no difference |
| Tuning windows after seeing results | Overfitting to this test | Every change is a logged try with a stricter bar |
| Assumptions in section 2 are wrong | Plan needs rework | Check the code before building |

## Run order and decisions

At Stage 1's pace the full test is roughly 12 to 13 hours of PC time; both choices are made, and the plan is ready to build. Mamba and Neural CDE arms are left for later, optional tests.

**Order of work**

1. Check the section 2 assumptions against the cda\_rsi code, read only.
2. Build the signature module and its unit tests, plus the Arm R encoder.
3. Commit the success bar from section 7 and note the commit hash.
4. Smoke test: one seed, 10% of the step budget, all three arms, to catch crashes and check logging.
5. Full runs, interleaved by seed (R, S, C for seed 1, then seed 2, and so on), so a stopped batch still leaves complete pairs.
6. Judge against the bar and record the result in the variant log.

**Time estimate.** Stage 1 ran 3 seeds in about 2.5 hours, so about 50 minutes per run. 15 runs is about 12.5 hours, a little more for Arm R's encoder. This is a rough guess from one past run, not a measurement.

**Decisions for you**

- [x] Position fix: option 1, fix on in all arms (chosen Dec 15)
- [x] Keep three arms: R, S and the latest-snapshot control C, with no Mamba arm (chosen Dec 15)
