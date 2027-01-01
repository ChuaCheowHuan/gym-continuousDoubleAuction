# 8. The self-play league

Agents get better by playing against others. The league decides who plays, which networks are worth keeping as opponents, and how to tell whether the whole group improves. The code is [`league.py`](../gym_continuousDoubleAuction_jax/train/callbk/league.py) and [`league_eval.py`](../gym_continuousDoubleAuction_jax/train/callbk/league_eval.py), called from [`train.py`](../gym_continuousDoubleAuction_jax/train/train.py).

## 1. Who sits where

A market has `num_agents` seats (8).

| Seats | Who plays |
| --- | --- |
| The first `num_trained_agents` (2) | the networks in training, `policy_0` and `policy_1`, always in the same seat |
| The others | opponents, drawn again for every episode and every market |

Opponents are of two kinds. A **random baseline** picks any possible action with equal chance. A **champion** is a frozen copy of a network that was in training.

Champions live in a fixed number of slots: `max_champions` (8) and one spare. Adding or removing one changes numbers in an array and compiles nothing. In a full league the new champion goes into the spare slot and the oldest is then removed. A removed champion is no longer drawn, and its weights stay in its slot until the next promotion uses it, so games already under way against it finish against it, provided promotions are at least one episode length apart ([29](29_fixed_issues.md), #616).

## 2. When a network becomes a champion

```mermaid
flowchart TD
    A["An iteration ends:<br/>returns and trades of every module"] --> C{"Best trained network above<br/>the threshold?"}
    C -->|no| Z["No promotion"]
    C -->|yes| D{"Does it still trade?"}
    D -->|no| RP["Refused: passive"]
    D -->|yes| E{"Enough iterations since<br/>the last champion?"}
    E -->|no| Z
    E -->|yes| G{"Does it beat the champions<br/>in extra episodes?"}
    G -->|no| RH["Refused: head to head"]
    G -->|yes| P["Frozen as a new champion;<br/>the oldest leaves if there are too many"]
```

This runs once per iteration. A module that finished no episode is left out.

### 2.1 The threshold

```text
threshold = mean return + std_dev_multiplier x standard deviation
```

`std_dev_multiplier` is 1.5. `promotion_reference` says whose returns count: `pooled` (default) is every module that played, and `excluding_baselines` leaves the random ones out.

With `n` modules nobody can be more than `sqrt(n - 1)` standard deviations above the mean, so a multiplier at or above that can never be passed. The league warns about it, and falls back to `pooled` while the smaller group makes promotion impossible.

### 2.2 The guards

- **It must trade.** Doing nothing earns exactly 0, which beats a group that is losing money. A network with fewer than `min_champion_trades` (1) trades per episode is refused.
- **Not too often.** At least `min_iterations_between_champions` (2) apart.
- **It must win a direct match.** One iteration's returns can be luck. The network plays `gate_episodes` (4) episodes against the current champions, and its mean NAV change must be higher by more than `gate_margin` (0). With no champions yet it passes. An open position counts at what the episode's last step pays for it (`terminal_valuation`, [07](07_reward_function.md)), not at the market price, which the players' own orders move.

### 2.3 Names

Champions are `champion_1`, `champion_2` and so on. A number is never used again.

## 3. Drawing opponents

Each time a market starts an episode, every opponent seat draws one player:

| Player | Weight |
| --- | --- |
| each random baseline | `original_opponent_weight`, 1 |
| each champion | `champion_weight`, 3 |

If all weights are 0 the draw is even, with a warning. The draw runs inside the compiled rollout.

## 4. Is the league improving?

Returns cannot show it, because the opponents change too. So every `payoff_every` (4) iterations the champions play each other, `payoff_episodes` (2) episodes per pair:

- **The payoff matrix** holds the mean NAV change of each pairing, counted as in the direct match.
- **Elo ratings** are worked out from it (`elo_k` 32, starting from 1,500).

If newer champions beat older ones and rate higher, the league is improving. If A beats B, B beats C and C beats A, it is going in circles.

These settings are in `jax_league` of `tunable_constants.json`.

## 5. What a checkpoint keeps

| File | Content |
| --- | --- |
| `state.npz`, `state.json` | networks, optimiser state, champions, the running markets and the random key |
| `league_state.json` | history, champion numbers and slots, and the layout stamp ([05](05_observation_space.md) §10) |

A checkpoint is written to a temporary folder and then renamed, so a stopped run never leaves half of one. The newest `chkpt_keep` (3) are kept.

## 6. What to watch

In `progress.jsonl`:

| Field | Good | Worrying |
| --- | --- | --- |
| `league.promoted` | now and then | never, or as often as the spacing allows |
| `league.refused_passive` | 0 | repeated: the best network wins by not trading |
| `league.refused_head_to_head` | sometimes | always: the threshold is passed by luck |
| `league_elo` | newest champions highest | flat, or in circles |
| NAV violations | 0 | any: the run stops |

## 7. Troubleshooting

| Symptom | Likely cause | What to do |
| --- | --- | --- |
| No champion, ever | the multiplier is too high for this many modules, or the direct match always fails | lower `std_dev_multiplier`, or read the gate's result in the log |
| Champions never appear as opponents | `champion_weight` is 0 | raise it |
| Several iterations without any judgement | no market finished an episode | keep `jax_train.stagger_start` on, or collect more steps |
| A restore is refused because of the layout | the checkpoint has another observation or action layout | use the config it was trained with |
