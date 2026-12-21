# Phase 4: the environment wrapper (2026-12-21)

Phase 4 of [parity_plan.md](../../packages/cda_selfplay/docs/parity_plan.md) is the environment around the exchange of Phase 3: gym-CDA's `envs/continuousDoubleAuction_env.py`, `envs/layout_version.py` and `CDA_rand.py`. `settings.py` has no counterpart of its own: the settings are `exchg_helper.from_config`, which reads the same `config/` files through the same loader and validates them.

## What is here

- `envs/continuousDoubleAuction_env.py`, class `continuousDoubleAuctionEnv(config)`, a configured exchange whose methods are pure functions over an `EnvState`:
  - `reset(key)`: an episode from a key (opening price, and the horizon in `random` mode), with `info` holding `episode_horizon` and the `fundamental`.
  - `step(state, action, key)`: one step (`exchg_helper.step`), no auto-reset.
  - `step_auto(state, action, key)`: when the step ends the episode (every agent out, or the horizon) the returned state is a fresh episode's, the returned `obs` its first observation, and the step's own last observation stays in `terminal_obs`. `done` is `all_terminated | all_truncated`.
  - `sample_action(key)`: one uniform draw per head of gym-CDA's action space (`category`, `size`, `price`, `price_offset`, `order_slot`); `noop_action()`.
  - `reset_batch(keys)`, `step_batch(states, actions, keys)`: the `vmap`ped forms. `rollout(state, key, n_steps)`: random play as one `lax.scan`.
- `envs/layout_version.py`: `layout_stamp(book_mode, trade_history)`, the same JSON-able stamp as gym-CDA's (the two layout versions, the private field names, the action keys and head sizes). Checking a checkpoint against it comes with the checkpoints, in Phase 5.
- `CDA_rand.py`: the smoke run. `python gym_continuousDoubleAuction_jax/CDA_rand.py` takes its defaults from `config/cli_defaults.json` -> `cda_env_rand` as gym-CDA's does; `--envs N` runs N environments side by side.

RLlib's agent-ID dictionaries are arrays over agents: row `i` is `agent_i`, and `reported` says the agent is still in the episode (gym-CDA stops emitting a terminated agent). Differences are entry 46 of the [register](parity_divergences.md).

## How it is checked

`test/test_env.py`:
- the layout stamp equals gym-CDA's, with and without `trade_history`; the observation width, the action head sizes and the agent IDs equal a real gym-CDA env's; samples stay inside the space and reach every code of every head;
- `reset` is deterministic in its key, opens at the configured cash and a price in the configured range, and its horizon equals gym-CDA's (fixed) or lies in the configured range (random);
- an episode ends at the step gym-CDA's ends at, `step_auto` then returns a fresh episode (step 0, opening cash, an empty book, nobody out) whose observation equals a reset from the key it used, while an unfinished step equals the plain `step`;
- a batch of six environments equals the same six run one by one, past the horizon so auto-reset is in the comparison;
- a scanned rollout is deterministic and conserves money (`sum(NAV) + fees` is the starting cash);
- with background traders, reset and step work through the wrapper;
- `CDA_rand` runs from Python and from the command line, and is deterministic in its seed.

Planted bugs, one at a time (measured): 10 of 12 failed the tests; a thirteenth could not be applied after reformatting. The two survivors: the size head's lower bound (the same while `size_low` is 0, which it is) and the rollout's step key being its action key (rollouts stay deterministic either way).

## Not done

`train/`, the league and checkpoints (Phase 5), `visualize` and the probes (Phase 6), the research layer (Phase 7); the `levels` book mode (3b-iii) and `market_variety` (entry 43).

## Speed (measured 2026-12-21, an RTX 4060 with 8 GB, WSL2, JAX 0.12.1)

`bench/env.py` times `rollout` (random play under `step_auto`, one `lax.scan`, 4 agents, 64-step episodes) over a batch of environments, best of several runs; `--gym` times gym-CDA's env one call at a time. Environment steps per second:

| Backend | Environments | Steps/s | Per env-step |
| --- | --- | --- | --- |
| gym-CDA, Python, one core | 1 | 1,815 | 551 us |
| JAX on the CPU (12 threads) | 1 / 16 / 256 | 1,748 / 1,801 / 2,351 | 572 / 555 / 425 us |
| JAX on the GPU | 1 | 13 | 72 ms |
| JAX on the GPU | 16 / 256 / 1,024 | 77 / 1,166 / 4,458 | 13 ms / 858 us / 224 us |
| JAX on the GPU | 4,096 | 16,809 | 59 us |
| JAX on the GPU | 16,384 | 20,480 | 49 us |

Compile time is 20 to 50 s (6 to 17 s on the CPU). Reading it:
- **The GPU wins only at scale**: one step of the batch takes about 0.2 s at any size up to a few hundred environments (the step is a long chain of small kernels, so it is latency bound), and throughput rises with the batch until it saturates near 20,000 steps/s at 16,384 environments, about 11 times gym-CDA on one core and 8 times the CPU run. Memory is not the limit: 134 MB at 1,024 environments, 1.7 GB at 16,384.
- **The JAX CPU run is no faster than gym-CDA**: the port's step is built for batches, and it computes every branch of every `cond` (what `vmap` does to it) where Python takes one.
- **Where the time goes** (4,096 environments): the liquidation engine is 60% of a step (`liquidation: "off"` runs at 41,771 steps/s, 2.5 times faster: its `2 x traders` rounds each build a full close-out that a batch computes whether or not anyone is due). The cost per environment step grows with the agents, 8 agents running at 7,450 steps/s (2.3 times slower than 4).
- **Batch clearing does not fit at that scale**: `step_clearing: "batch"` needs 14 GB at 4,096 environments and runs out of memory; at 256 environments it uses 927 MB (about 3.6 MB each, so about 2,000 on this card) at 1,034 steps/s.

None of this is a defect against the plan, whose bar is the same behavior; it says where a speed pass would go before Phase 5 trains on it: the liquidation rounds (skip the close-out when no one is due, rather than compute it), the per-agent output loop (it builds every agent's info for every agent), and the book capacity (256 slots a side; the resting orders under random play are far fewer).

### After the speed pass (measured 2026-12-21, the same card)

Three changes, each kept equal to gym-CDA by the differential tests:
1. **The liquidation loops run only while someone is due** (`while_loop` instead of `2 x traders` fixed rounds of a full close-out, and the pull of bankrupt traders' orders visits only the bankrupt). Under `vmap` a `cond` computes both branches, so the fixed rounds built a close-out every round for nobody; the liquidation pass fell from 154 ms to 1.4 ms of a 4,096-environment step.
2. **A fresh episode is built only on a step at which some environment ended** (`step_batch`, `rollout_batch`; a `vmap` of `step_auto` built them every step to throw them away). The result for each environment is unchanged.
3. **The book holds 64 orders a side, from `tunable_constants.json` -> `jax_exchange.book_capacity`, not 256** (a literal that had no place in Python, AGENTS.md rule 1). A step's cost grows with the capacity: 157 ms at 256, 49 ms at 64, 32 ms at 32 at 4,096 environments. Under random play over 1,024 environments and 256 steps the most orders resting on one side were 13 (4 agents), 19 (8) and 27 (16), and none was ever dropped at 64; the exchange refuses a capacity below 4 per agent plus the background traders' quotes (entry 47).

| Backend | Environments | Steps/s before | Steps/s after |
| --- | --- | --- | --- |
| gym-CDA, Python, one core | 1 | 1,815 | 1,815 |
| JAX on the CPU (12 threads) | 1 / 16 / 256 | 1,748 / 1,801 / 2,351 | 4,339 / 10,726 / 11,569 |
| JAX on the GPU | 1 | 13 | 152 |
| JAX on the GPU | 256 | 1,166 | 12,740 |
| JAX on the GPU | 4,096 | 16,809 | 134,808 |
| JAX on the GPU | 16,384 | 20,480 | 154,643 |

At 4,096 environments that is 74 times gym-CDA on one core, and the JAX step on the CPU is now 2.4 times it. Other settings at 4,096 environments on the GPU: 8 agents 65,315 steps/s; `step_clearing: "batch"` 66,494 steps/s and 1.1 GB (it ran out of memory at 14 GB before); `gradual_adl` 133,631. What is left of a step (48 ms at 4,096): the arrival-order loop (`place_order`, every order type computed for every order) about 22 ms and the private observation (the action mask judges eight categories) about 16 ms; `bench/profile.py` reproduces the split.
