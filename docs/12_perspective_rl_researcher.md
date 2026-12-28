# 12. A reinforcement learning researcher's view

Is this a sound learning problem, and what would limit a result obtained on it?

**In short.** The training code is correct: its loss, gradients and optimiser steps equal those of RLlib's learner ([10](10_testing.md)). What is missing is evidence. No run at scale has yet shown a policy that learns to trade well.

```mermaid
flowchart LR
    O["Observation<br/>market + own state"] --> P["Policy and value<br/>networks"]
    P --> A["Action<br/>five parts"]
    A --> M["Market with<br/>other agents"]
    M --> R["Reward<br/>NAV change"]
    R --> G["Advantages, PPO"]
    G --> P
    P -.->|"frozen copies"| L["League of<br/>opponents"]
    L -.-> M
```

## 1. The algorithm

Each of the two trained networks learns with its own PPO, against random baselines and frozen champions.

- **PPO fits.** Opponents change all the time, and PPO's limit on the size of each update copes with that.
- **A league fits.** Training only against the latest self tends to go in circles.
- **Two separate networks** give the league two lines of descent, at the cost of half the data for each.
- **The value network sees only its own agent.** One that saw every account would predict better, and could be used in training only. It does not exist here.
- **The random baseline is truly random** among possible actions. An untrained network would not be: it has fixed habits.

## 2. The observation

The reward depends on the agent's position, cash, NAV and peak NAV, and all of them are in its private block ([05](05_observation_space.md)). Two agents with the same market and opposite positions therefore see different inputs.

Not shown:

- **Agent identity.** This matters only if one network plays several roles.
- **The change of the book** between frames, and **the last trade price**.

These are open decisions ([15](15_findings_and_recommendations.md)).

## 3. The reward

### 3.1 It adds up to zero

NAV only moves between agents, so the main term sums to exactly 0 over all of them. The small adjustments make the total slightly negative: -0.0104 for 4 random agents over 300 steps ([07](07_reward_function.md) §4).

### 3.2 Returns are not fully comparable

An agent that trades less pays less in adjustments. It can pass the league's threshold that way and not by being better. Two guards help: a candidate must still trade, and it must beat the champions directly ([08](08_self_play_league.md) §2.2). `promotion_reference: "excluding_baselines"` is a further option.

### 3.3 Doing nothing scores zero

It always will, in a closed market. What matters is that trading is taxed so lightly that an agent with an edge still gains.

### 3.4 Every weight is in the config

Reward shaping is the main thing to experiment with, so all six weights can be changed without touching code.

## 4. The value network

Rewards are fractions of starting cash, so returns are near 1 and the clip on the value loss (`vf_clip_param`, 10) never binds. Watch `vf_explained_var` in `progress.jsonl`, not the total loss.

`grad_clip` is 0.5: a larger gradient is scaled down to that norm, so one bad batch cannot throw the network far. Adam rescales what it is given, so the effect on an ordinary update is small. Five seeds of 10 million steps with and without it showed no clear difference ([report](../experiments/20261228-grad-clip-order-limit/report.md)).

## 5. The action space

- **The size is part of the policy**, so PPO scores exactly what was sent ([06](06_action_space.md) §3).
- **Observation and action share one grid.** Price code `j` is always `j` ticks from the market.
- **All agents act at once** and a random order breaks ties.
- **One key determines everything.** The same key repeats an episode, and one seed repeats a run on the same device.

### 5.6 Actions that do nothing

Impossible modifies and cancels are masked. Orders that are refused for lack of cash are not: they come from the size. Both are counted, and the agent sees a miss in its next observation. Neither is punished, because any penalty makes the game's total negative. Whether to shape them is an open decision.

## 6. Exploration

| Source | Setting |
| --- | --- |
| Entropy bonus | 0.01, falling to 0.001 over 16 iterations |
| Opponents | a new draw for every seat and episode; new champions over time |
| Episodes | random opening price and arrival order |

The league is the strongest of these. It only stays varied if champions keep appearing.

## 7. How much data

| Quantity | Default |
| --- | --- |
| Steps per iteration | 4,096 x 4 = 16,384 |
| Epochs, minibatch | 4, and 128 |
| Updates per iteration | about 512 per network |
| Learning rate | 0.00005 |
| Discount `gamma`, and `lambda_` | 0.999 (a horizon of about 1,000 steps), 0.95 |
| Default run | 16 iterations, about 262,000 steps |

- **The default run is a smoke test.** A competitive game with 8 agents probably needs 10 to 100 million steps. On a GPU the environment gives over 100,000 per second ([34](34_port_build_record.md#speed)).
- **Few episodes per iteration.** Four episodes means four opening prices and few opponent draws. More markets at once (`--num-envs`) and more episodes per iteration both help.
- **Markets start staggered**, so that some episode ends in every iteration.

## 8. Stability

Working in its favor: separate policy and value networks, advantages standardised per network, a KL penalty, spacing between champions, and bankrupt agents that leave at once.

Worth watching:

1. **The network does not normalise its input.** It relies on the observation being scaled at the source.
2. **The tick is relative.** With opening prices from 10 to 100, one tick is 10% of the price in one episode and 1% in another. `log_mid` tells the agent which. `--market-preset realistic` opens at 1,000 to 2,000, where it varies only twofold.

## 9. What to do next

First, a long run that shows learning against fixed opponents and rising Elo ratings. That run also shows whether what the observation leaves out matters ([15](15_findings_and_recommendations.md#decided-not-planned)).
