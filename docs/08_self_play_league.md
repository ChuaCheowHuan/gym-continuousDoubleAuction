# 8. Self-Play League

League play: who sits in which seat, how a trainable module becomes a champion, how opponents are
drawn, the head-to-head gate and the Elo ratings, what a checkpoint keeps, and how to read a run.

Related: [02_architecture.md](02_architecture.md) §2.7 (the training iteration),
[11_logging_and_observability.md](11_logging_and_observability.md) (what the league records),
[18_configuration.md](18_configuration.md) (the keys). The code is
[`train/callbk/league.py`](../gym_continuousDoubleAuction_jax/train/callbk/league.py) (the
champions, the pool, the draw), [`league_eval.py`](../gym_continuousDoubleAuction_jax/train/callbk/league_eval.py)
(the gate, the payoff matrix, Elo), [`league_stats.py`](../gym_continuousDoubleAuction_jax/train/callbk/league_stats.py)
and [`train/train.py`](../gym_continuousDoubleAuction_jax/train/train.py) (the run driver that
calls them).

The rules are the RLlib implementation's: the same threshold, guard, spacing, pool and weights, and
`test_league.py` checks the JAX league against the RLlib one decision by decision. What the RLlib
version needed to make them work (module specs, a dynamic mapping function, weights force-pushed to
remote env runners, a pickled callback) is in
[deprecated/docs/08_self_play_league.md](../deprecated/docs/08_self_play_league.md). The JAX league
has none of that machinery, because the league is host-side Python that changes arrays (register
entry 51). The gate and the Elo ratings are new in the JAX league.

---

## 1. Seats and modules

```text
seat 0 … k-1        policy_0 … policy_{k-1}     trainable (k = num_trained_agents)
seat k … n-1        an opponent, drawn per episode from the pool:
                      policy_k … policy_{n-1}   the uniform random baselines
                      champion_1, champion_2 …  frozen snapshots of trainable modules
```

Every agent seat of every market is played by a module. The trainable modules sit in fixed seats.
The other seats are filled when an episode starts, by a draw from the pool, independently in each
market of the batch. The random baseline draws each action uniformly among the possible ones (the
masked categories excluded), so it is a true baseline and not an untrained network.

The rollout plays a **stack** of parameter sets: the trainable modules, then a fixed number of
champion slots (`max_champions`). `Seating.module[env, seat]` names a row of the stack, or the
random baseline. A free champion slot holds zeros and has probability 0 in the draw. The stack's
shape never changes, so a promotion or an eviction recompiles nothing.

## 2. One iteration of the league

```mermaid
flowchart TD
    A["iteration ends: per-module episode returns,<br/>trades per episode"] --> B["threshold = mean + std_dev_multiplier x std<br/>over the reference set (pooled, or excluding baselines)"]
    B --> C{"best trainable module<br/>above the threshold?"}
    C -->|"no"| Z["no promotion"]
    C -->|"yes"| D{"trades per episode<br/>>= min_champion_trades?"}
    D -->|"no"| RP["refused: it has stopped trading"]
    D -->|"yes"| E{"min_iterations_between_champions<br/>since the last champion?"}
    E -->|"no"| Z
    E -->|"yes"| G["head-to-head gate:<br/>gate_episodes against the champions"]
    G -->|"fails"| RH["refused head to head"]
    G -->|"passes"| P["snapshot its parameters into a free slot<br/>as champion_N; evict the oldest over max_champions"]
    P --> W["new pool weights (arrays)"]
    Z --> W
    RP --> W
    RH --> W
    W --> N["next iteration's episodes draw from them"]
```

`League.assess` runs it once per iteration, after the update, on the iteration's per-module episode
returns. A module that played no episode this iteration is left out of the statistics. Iterations
whose markets finish no episode have no returns to assess; staggering the markets' clocks at the
start of a run (#503) keeps episodes ending every iteration.

### 2.1 The threshold

`threshold = mean + std_dev_multiplier × std` (`std_dev_multiplier` 1.5 by default), over the
returns of:

- `pooled` (default): every module that played, the random baselines included;
- `excluding_baselines`: the trainable modules and the champions only. With `n` modules nobody can
  be more than `sqrt(n − 1)` standard deviations above the mean, so while that set is too small to
  be cleared the threshold falls back to the pooled one, with a warning.

The same bound means a multiplier at or above `sqrt(n − 1)` for the whole league can never be
cleared; the league warns at construction.

### 2.2 The guards

- **It must trade.** A policy that has stopped trading earns exactly 0, and 0 beats a league of
  modules that are losing money. A candidate trading fewer than `min_champion_trades` times per
  episode (1.0) is refused and counted in `refused_passive`. If the trade count is missing, the
  guard reports it and promotes on return alone, so missing data cannot stop the league growing.
- **Spacing.** No promotion within `min_iterations_between_champions` (2) of the last one.
- **The head-to-head gate** (JAX only, #509). Clearing the threshold on one iteration's returns can
  be luck. Before a promotion, `gate` plays `gate_episodes` (4) episodes with the candidate in seat 0
  and the current champions in the other seats, cycled, and passes when the candidate's mean NAV
  change beats the champions' by more than `gate_margin` (0.0). With no champions yet it passes.
  A refusal is counted in `refused_head_to_head`.

### 2.3 Snapshots and eviction

A promotion copies the candidate's parameters into a free slot of the `ChampionStore` under the
next id (`champion_1`, `champion_2`, …; the counter never reuses an id). Over `max_champions` (8),
the oldest champion is evicted and its slot freed. A failed promotion changes nothing.

## 3. Matchmaking

When an episode ends in a market, the next one's opponents are drawn for that market's
non-trainable seats from the pool: the random baselines weighted `original_opponent_weight` (1.0)
and the champions `champion_weight` (3.0), normalised (`League.pool_weights`). If every weight is
0, the draw is uniform, with a warning. The draw is a JAX function of a key
(`make_reseat`), so it runs inside the rollout, per market, with no host round trip.

## 4. Progress measures (JAX only)

Every `payoff_every` iterations (4), `payoff` plays each pair of champions against each other for
`payoff_episodes` episodes (2), alternating seats, and builds the payoff matrix of mean NAV changes.
`elo` rates the champions from it (`elo_k` 32, starting at `elo_start` 1,500). A league that is
improving shows newer champions beating older ones and climbing in Elo; a league going round in
circles shows a cyclic payoff matrix. Both are in `progress.jsonl`
([11](11_logging_and_observability.md)). The settings are in `tunable_constants.json` →
`jax_league`.

## 5. Checkpoints

A checkpoint (`checkpoint.py`) holds the training state as arrays (`state.npz`, with `state.json`
naming each leaf): each trainable module's parameters and optimiser state, the frozen champion
slots, the batch of market states and the key. Beside it is a sidecar, `league_state.json`: the history, the id counter, which champion sits in which
slot, and the layout stamp. It is plain JSON, readable without importing anything. On restore the
sidecar is reconciled with the slots present, and a restore into a different observation or action
layout fails by name. Saves go into `iter_<n>/`, staged in `<dir>.tmp` and renamed, and the newest
`chkpt_keep` are kept.

## 6. Monitoring

What to watch in `progress.jsonl`, iteration by iteration:

| Field | Healthy | Worry |
|---|---|---|
| `league.threshold`, `league.mean_return` | the threshold moves with the league | a threshold nobody approaches for many iterations: the multiplier may be too high for the league's size |
| `league.promoted`, `league.champions` | an occasional promotion, spaced out | none ever (check `refused_passive`, `refused_head_to_head`), or one every allowed iteration (the gate may be too lenient) |
| `league.refused_passive` | 0 | repeated: the best module is winning by not trading |
| `league.refused_head_to_head` | occasional | every time: the threshold is being cleared by luck |
| Elo of the newest champions | above the older ones | flat, or cycling |
| the NAV audit | 0 violations | any: the run stops ([04](04_accounting.md) §1) |

## 7. Troubleshooting

| Symptom | Likely cause | What to do |
|---|---|---|
| No champion ever promoted | `std_dev_multiplier` at or above `sqrt(n − 1)` (the league warns), or the gate refuses every time | Lower the multiplier, add modules, or read `league.gate` |
| Champions promoted but never met | `champion_weight` 0 | Raise it |
| The league assesses nothing for several iterations | no market finished an episode in those iterations | Keep `jax_train.stagger_start` on, or collect more steps per iteration |
| A restore fails on the layout | the checkpoint was saved with another observation or action layout | Restore into the config it was trained with |
