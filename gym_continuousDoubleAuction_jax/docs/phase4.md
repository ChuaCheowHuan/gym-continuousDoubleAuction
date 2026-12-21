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
