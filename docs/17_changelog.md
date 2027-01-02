# 17. Changelog

Modernizations made to `gym-continuousDoubleAuction` since the `original_v1` branch (released
2020), in rough chronological order.

Each entry links to the document that describes the *current* state of that area; this file
records what changed and why, not how things work today.

---

## Version 2

### 1. Dependency modernization

- **Gymnasium migration** — switched from the legacy `gym` package to `gymnasium`.
- **Ray RLlib update** — compatibility with Ray 2.4+, notably the transition from `dones` to
  `terminated` and `truncated`.

### 2. Environment API (Ray 2.4+)

`step` and `reset` now follow the current multi-agent environment standard:

- `reset()` returns `(observations, infos)` instead of just `observations`.
- `step()` returns the 5-tuple `(obs, rewards, terminateds, truncateds, infos)` instead of the
  old 4-tuple.

See [02_architecture.md](02_architecture.md) §2.5.

### 3. Self-play: league-based replaces naive

| | Approach |
|---|---|
| `original_v1` | **Naive self-play** with competitive weight copying — two policies competed and the winner's weights were periodically copied onto the loser |
| Current | **League-based self-play** with champion snapshotting |

Multiple learning policies now evolve independently with no weight copying; exceptional
performances are frozen as "champions" and added to a rotating opponent pool, with a rolling
window maintaining diversity. This prevents catastrophic forgetting and stops agents
over-optimizing against a single opponent.

See [08_self_play_league.md](08_self_play_league.md).

### 4. Redesigned action space

| | Structure |
|---|---|
| Original | Nested `Tuple` — `(side, type, size_mean, size_sigma, price_code)` with a 12-value price code |
| Current | Flat `Dict` per agent |

- **Category mapping** — separate `side` and `type` collapsed into one `category` (0–8) covering
  none plus buy/sell × market/limit/modify/cancel.
- **Price offsets** — a new `price_offset` dimension (passive / join / aggressive) makes it
  possible to *join* a price level, which the old forced ±1-tick mapping prevented.
- **Deterministic anchoring** — "ghost levels" replaced the old random-price fallback for empty
  book levels, eliminating the non-stationarity that made price codes behave like a lottery in
  thin books.

See [06_action_space.md](06_action_space.md), which retains the legacy design and the full
rationale.

### 5. Robust testing

- **Granular unit testing** — moved from manual scripts to a formal `unittest` suite covering
  every component (`Order`, `OrderList`, `OrderTree`) and process (NAV calculation, position
  tracking).
- **Precision accounting** — replaced floats with `Decimal` throughout the accounting layer,
  eliminating rounding error in financial simulation.
- **Complex scenario coverage** — dedicated tests for position flips (atomic long-to-short
  transitions), crossed books, and volume synchronization.

See [10_testing.md](10_testing.md).

### 6. Order modification fix

`OrderBook.modify_order` previously updated price and quantity in place without re-running the
matching engine, so a modification could leave the book crossed. Modifications that can trigger a
trade are now removed and re-processed through `process_limit_order`; only a quantity *decrease*
at the *same* price is updated in place and keeps queue priority. The trader's accounting gained
an "undo-then-process" flow so balances stay exact when a modification fills.

See [03_matching_engine.md](03_matching_engine.md) §3.

### 7. Reward function refinement

Replaced raw NAV change with a multi-factor formula: asymmetric loss aversion, an
order-placement penalty for selectivity, a per-trade execution penalty, a drawdown penalty, and a
passive-fill bonus for liquidity provision. The account gained `max_nav` and three per-step
counters to support it.

See [07_reward_function.md](07_reward_function.md). Two structural defects in this formula are
recorded as S1-3 and S2-1 in
[15_findings_and_recommendations.md](15_findings_and_recommendations.md).

### 8. Observation pipeline — three successive changes

The observation has changed shape twice and gained two transforms. All are described in
[05_observation_space.md](05_observation_space.md).

**8a. Midpoint normalization and action unnormalization** — price depth scaled relative to the
Level-1 midpoint `M`: bids `(M − P)/M ≥ 0`, asks `−((|P| − M)/M) ≤ 0`, preserving the sign
convention. Volumes scaled `±√V` to stabilize variance. Because agents now perceive normalized
values but must submit real prices, the unnormalized book is kept in parallel as `agg_LOB_raw`
and used for action price resolution.

**8b. Temporal history stacking** — the environment now returns the last *N* sequential snapshots
as one flat vector instead of a single frame. Default `n_hist = 4`. This change also exposed and
fixed cooperative-multiple-inheritance bugs across `State_Helper`, `Action_Helper` and
`Exchg_Helper` (kwargs reaching `object.__init__`), and required a `print_table` fix for the new
flat array format.

Observation shape: `(40,)` → `(160,)`.

**8c. Market-level scalars** — `log_mid` and `log1p_spread_ticks` appended to every frame, always
on with no config flag. These restore the price anchor that midpoint normalization discards, so
agents can perceive what an absolute tick is worth.

Observation shape: `(160,)` → `(168,)`; snapshot 40 → 42. Widths are now derived from
`SNAPSHOT_DIM` constants rather than hardcoded, because the previous `[-40:]` slicing failed
*silently* rather than loudly when the width changed.

> **Checkpoint compatibility:** any policy checkpoint or `episode_data` pickle built against an
> older observation width will not load against the current one.

---

## Ray 2.56.1 upgrade + new API stack migration

Dependency upgrade from ray 2.48.0 / gymnasium 1.0.0 / torch 2.7.1 to ray 2.56.1 /
gymnasium 1.2.2 / torch 2.13 / pandas 3.0 / numpy 2.5, plus the RLlib new-API-stack migration
that the upgrade required.

### Self-play correctness fixes

Three defects meant no self-play was actually taking place. All are now covered by
`test/integration/test_league_wiring.py`.

* **Baseline opponents were not random.** They were declared as
  `PolicySpec(RandomPolicy, ...)`, but the new API stack reads only the *keys* of
  `multi_agent(policies=...)` and fills `module_class` from the algorithm default, so every
  opponent was built as `DefaultPPOTorchRLModule` and frozen at its random initialisation. Module
  classes are now declared through `MultiRLModuleSpec`, and the baselines use a real
  `RandomRLModule`.
* **Champion snapshots never reached the EnvRunners.** `add_module` syncs weights before the
  snapshot's weights are copied in, and PPO's per-iteration sync only covers modules that
  produced losses — never a frozen champion. The champion *playing in the environment* therefore
  stayed randomly initialised while the trained copy sat unused in the LearnerGroup. The callback
  now force-pushes the champion state to the EnvRunners. Note this cannot go through
  `sync_weights()`, which carries a `WEIGHTS_SEQ_NO` the runner already has and is dropped
  silently.
* **Champion trigger read dead metric keys.** `policy_reward_mean` and `custom_metrics` are
  old-API-stack only. The fallback remapped `agent_X -> policy_X`, which is wrong for opponent
  slots since those play whichever module the pool assigned. Now reads
  `module_episode_returns_mean`, already keyed by real ModuleID.

### Other callback fixes

* Evicted champions are now dropped via `Algorithm.remove_module` instead of being left in memory
  for the run's lifetime.
* `add_module` / `remove_module` now pass `new_agent_to_module_mapping_fn`, so champions are
  selectable when `num_env_runners > 0` (remote workers hold a pickled copy of the callback
  frozen at construction).
* Per-episode step data is keyed by episode ID; previously one shared list was corrupted, and
  crashed with `None.append`, under `num_envs_per_env_runner > 1`.
* The episode-start "Policy Map" log now calls the real mapping function instead of a divergent
  reimplementation, so it reports the actual opponents.
* Opponent selection seeds from `zlib.crc32` rather than the builtin `hash()`, which is salted
  per process and made the documented determinism hold only within a single interpreter.
* Per-episode step pickles became optional via `episode_data_dir=None` / `--no-episode-data`.

### Removed

* `train/weight/` (`cp_weight` et al) — superseded by the league callback, which already ranks
  learners; the two schemes are redundant. Was dead code reading `result["hist_stats"]`, which no
  longer exists.
* `train/policy/policy_handler_0.py` — imported `ray.rllib.agents.ppo`, deleted in Ray 2.0.
* `train/callbk/callbk_handler.py`, `train/policy/league_policies.py`,
  `train/callbk/example_league_based_training.py` — dead old-stack code.
* `CustomRLModule` — never instantiated (`ModelCatalog` is not read on the new stack) and would
  have crashed on this env's `Dict` action space.
* `docker/ml/dockerfile` (duplicate), `dockerfile_ray_tf` + `test_rrlib_tf.ipynb` (TF cannot run
  the new API stack), `.travis.yml` (replaced by GitHub Actions).

### Other

* Env exposes `observation_spaces` / `action_spaces` (new stack) instead of the `@OldAPIStack`
  singular attributes; agent ordering is now stable across processes (built from a sorted list
  rather than iterating a set of salted-hash strings).
* Training extracted from `CDA_NSP.ipynb` into `train/train.py` with a `TrainConfig` dataclass
  and CLI; the notebook is now a thin driver.
* GPU count falls back to CPU when `torch.cuda.is_available()` is False (was hardcoded `0.75`,
  which hard-failed on CPU machines).
* `setup.py` uses `find_packages()` with real `install_requires` and extras; missing `__init__.py`
  files added, so tests no longer need `PYTHONPATH`.
* `CDA_env_rand.py` fixed — it had been broken independently of this upgrade (positional
  constructor args, iterating agent IDs as `Trader` objects).
* **CI added** — `.github/workflows/tests.yml`, Python 3.11/3.12 matrix, three staged jobs.
* `episode_data` added to `.gitignore` (both the repo-root and package-relative paths).

### Distributed-training fixes (post-migration commits)

Four narrow commits on `update_lib`, each with a regression test:

| Commit | Fix |
|---|---|
| `9c1c6da` | Champion propagation to remote EnvRunners (`num_env_runners > 0`) — the `available_modules`-before-`add_module` ordering |
| `d53c9fd` | `TestLeagueWiringRemoteEnvRunners` added, with its premise guard |
| `a446281` | Champion snapshotting with a remote LearnerGroup (`num_learners > 0`) — read state through `learner_group.get_state` rather than the private `_learner` |
| `3dcfc53` | Documented `num_env_runners` / `num_learners`; fixed a section-numbering collision |

See [09_distributed_training.md](09_distributed_training.md) §4 for the full analysis of why
these bugs were invisible at the default `0/0` configuration.

---

## 9. Documentation

The `/doc` folder was expanded with deep dives on the action space, accounting, temporal stacking
and observation normalization, then **restructured** into a set of topic-based documents indexed
by `doc/README_v2.md`, replacing an earlier mix of per-test walkthroughs, dated analysis
snapshots, plans and implementation reports. Four one-line redirect shims (`change.md`,
`CHANGES_obs_normalization.md`, `CHANGES_temporal_obs_history.md`,
`CHANGES_obs_market_features.md`) were kept solely because the top-level `README.md` links to
them.

A second, independent analysis was then produced in `doc_new/` — eight documents derived
exclusively from source code, with executed verification.

**This folder merges both sets**, resolving fifteen points of disagreement against the source
tree and re-running every behavioural probe. It was originally created as `doc_new_2/` alongside
the two source folders; once complete, both `gym_continuousDoubleAuction/doc/` and `doc_new/`
were deleted and `doc_new_2/` was renamed to `doc/`, taking their place at the repository root.
The reconciliation table produced during that merge was not carried into the current
[README.md](../README.md), which indexes the merged set instead.

**Follow-up since done.** The top-level `README.md` was not part of that restructuring: it still
pointed at `gym_continuousDoubleAuction/doc/change.md` and three `CHANGES_*.md` redirect shims in
a folder that no longer existed, and every entry in its own document table omitted the `doc/`
prefix, so all 39 of those links resolved against the repository root and were broken. Both are
fixed; the table now lists every document, including [18](18_configuration.md), [19](19_docker.md), [20](20_colab.md) and [21](11_logging_and_observability.md#5-distributed-runs-multiple-env-runners-multiple-learners-and-rays-built-ins).

**Later follow-up.** The index has since moved out of the top-level README into
[doc/README.md](map.md), which GitHub shows when someone browses the folder; see §58.

## 10. Test suite: unittest → pytest

The entire test suite (90 unit tests across 13 files, plus the 13-test RLlib integration file)
was converted from `unittest.TestCase` to plain pytest-native classes: `self.assertX(...)` calls
became `assert` statements, `setUp` / `tearDown` / `setUpClass` / `tearDownClass` became pytest's
built-in xunit-style `setup_method` / `teardown_method` / `setup_class` / `teardown_class` hooks
(no decorator needed — pytest recognises these names on any class), and `self.assertAlmostEqual`
became `pytest.approx`. `test_probabilistic_mapping.py` needed no changes — it was already a
bare pytest-style function.

One behavioural consequence: every file previously ended with
`if __name__ == "__main__": unittest.main()`, which let a test file be run directly
(`python test_foo.py`) or via a notebook's `%run`. That block is gone, since pytest doesn't need
it and it would have called `unittest.main()` against classes that no longer inherit
`TestCase`. Running a file directly, or `python -m unittest discover`, now does nothing — `pytest`
is required. See [10_testing.md](10_testing.md) §0.

## 11. Configuration surface: `config/`, and knobs that were literals

Previously the project's parameters lived in three places with no map between them: the
`env_config` dict, the `TrainConfig` dataclass, and a scattering of hardcoded literals. Some of
the literals mattered a great deal — the five reward coefficients among them.

**`config/`** was added at the repository root, initially as four JSON files inventorying the
configuration surfaces. `env_config.json` has since been **merged into `train_config.json`**, whose
`environment` group is what `TrainConfig.env_config` forwards to the env, leaving three files.
Each carries `_source` keys naming the module its values come from, since JSON has no comments.

`train_config.json` is now a **real input**, loaded by `TrainConfig.from_json(path)` or
`--config`. Precedence is dataclass defaults → file → explicit flags, which required every flag to
declare `argparse.SUPPRESS` as its default so an unset flag cannot overwrite a value from the
file. Unknown keys raise; while the files were purely descriptive a misspelled key had no symptom.
`--config` is also the only way to reach fields with no flag, `num_learners` among them.
`cli_defaults.json` and `tunable_constants.json` remain descriptive.

The merge added `TrainConfig` fields for `initial_price_min` / `initial_price_max`, which `reset()`
read but no training run could set. One key changes name across the env boundary — the field is
`num_agents`, the env receives `num_of_agents` — and is covered by a test.
See [18_configuration.md](18_configuration.md).

**Promoted to config**, each with the wiring that makes the key real:

- The five reward coefficients (`order_penalty`, `trade_penalty`, `drawdown_penalty`,
  `passive_bonus`, `loss_multiplier`), from literals inside `Reward_Helper.set_reward` to
  `env_config` keys. See [07_reward_function.md](07_reward_function.md) §2.
- Order sizing (`min_size`, `mkt_max_size`, `limit_size_multiple` — the last previously the
  single-letter `Action_Helper.N`), likewise to `env_config` keys.
- `fcnet_activation` and `vf_share_layers`, from literals in `model_handler` to `TrainConfig`
  fields, next to the `fcnet_hiddens` field that was already there.

These reach their consumers through the mixin `__init__` chain. `State_Helper.__init__` called
`super().__init__()` with no arguments, which would have silently swallowed every new key; it now
forwards `**kwargs`.

**`tick_size` half-consolidated.** It was two independent values: a hardcoded
`Action_Helper.min_tick` that drove prices, and an `OrderBook` argument that was stored, never
read, and discarded anyway when `reset()` rebuilt the book as `OrderBook(1, ...)`. `tick_size` now
sets `min_tick`, so the key governs the price grid agents quote on. Both defaults were 1, so
behaviour at default config is unchanged.

The other half — deleting `OrderBook`'s inert copy so the action layer is the single definition —
was implemented and then **deliberately reverted**, because the `envs/orderbook/` package is
off-limits to changes. `OrderBook` still accepts and stores a `tick_size` it never reads, and
`reset()` still hardcodes `OrderBook(1, ...)`. `_set_price` performs no quantization. S3-4 in
[15_findings_and_recommendations.md](15_findings_and_recommendations.md) is therefore **partly
fixed**, not resolved, and carries the reasoning for the deferred half.

**Book depth de-duplicated.** `K_ROWS`, the action space's `price: Discrete(10)`, and two literal
`.reshape(4, 10)` calls in `action_helper` were four copies of one number. All now derive from
`K_ROWS`. Depth is still not an `env_config` key — that needs `SNAPSHOT_DIM` to become
per-instance — but changing it is now a one-line edit rather than a four-site one.

**`max_price` deleted.** It was stored on `Action_Helper`, passed into `_set_price`, and read by
nothing; `_higher` / `_lower` carried it as an unused parameter and have no callers at all. No
behaviour change. Closes half of S4-3.

`TestTickGrid` in `test_new_action_space.py` covers the tick reaching the action layer and the
depth/action-space agreement. Its assertion that `OrderBook` carries no tick was removed with the
revert described above.

## 12. `config/` became the only place values live

Section 11 left the project with one real input file and two descriptive inventories, and with
values still written twice — once in JSON, once as a Python default. That duplication had already
produced a live discrepancy: the `TrainConfig` dataclass said `num_cpus_per_env_runner = 1.0` and
`num_gpus_per_learner = 0.75`, while `train_config.json` said `0.25` and `0.25`. A run without
`--config` used the dataclass pair, so editing the file did nothing unless you also remembered the
flag.

The rule is now that **no module holds a literal copy of a configured value**. Python declares the
schema; `config/` holds every value.

**[`config_loader.py`](../gym_continuousDoubleAuction/config_loader.py)** was added as the single
entry point. A missing key raises — naming the file, the group and the keys that do exist — rather
than resolving to a default written in Python. `$CDA_CONFIG_DIR` repoints it at another config
tree, which is what makes the no-literals claim testable.

**All four files became inputs** (a fifth, `runtime_profiles.json`, arrived later — see §13).
`env_defaults.json` was added to hold the env's standalone
fallbacks, which deliberately differ from the training values and had been literals in
`continuousDoubleAuctionEnv.__init__`. `tunable_constants.json` and `cli_defaults.json` stopped
being inventories and became live. `train_config.json` is no longer opt-in: `TrainConfig()` reads
it, so `--config` now means "run against a *different* file" rather than "actually use the config".

**Structural constants became real.** `k_rows`, `book_rows` and `extra_dim` moved to config and
onto the env instance, so the observation space is built from `self.snapshot_dim` and book depth is
genuinely changeable — the refactor §11 deferred. `category_n` and `price_offset_n` moved too, and
are now **validated against the code that decodes them**: `category_n` against the `_CATEGORY_MAP`
table that replaced the hardwired `if`/`elif` chain, `price_offset_n` against the requirement that
it be odd. The offset is computed as `price_offset - price_offset_n // 2` instead of a literal
`- 1`, so widening it to 5 codes extends the range to ±2 ticks and works. A structural value the
code cannot honour now raises at env construction instead of being silently ignored.

**The two `100.0` price-anchor fallbacks are one value.** So are the plot figure sizes, the
visualizer paths, the `policy_` / `champion_` prefixes, and the `RAY_DEBUG_DISABLE_MEMORY_MONITOR`
setting. `reset()` builds the book with the configured `tick_size` rather than a literal `1`.

**Still hardcoded, deliberately:** `OrderBook`'s inert `tick_size` default of `0.0001`, because
`envs/orderbook/` remains off-limits. It is the one exception, recorded as such in
`tunable_constants.json`.

[`test_config_sources.py`](../gym_continuousDoubleAuction/test/test_config_sources.py) proves the
property rather than asserting current values: it copies `config/`, edits a value, points
`$CDA_CONFIG_DIR` at the copy, and checks the change reaches the observation space, the action
space, the env fallbacks and `TrainConfig`. A literal left behind would keep the old value and fail.
See [18_configuration.md](18_configuration.md).

---

## 13. The notebook runs on two machines, from config

`CDA_NSP.ipynb` was a Colab notebook that happened to also work elsewhere: a hand-flipped
`IS_COLAB = False`, a hardcoded pip list, a hardcoded Drive path, and a `TrainConfig(...)` call
passing eleven keyword arguments. It now runs unchanged on a Colab VM and inside the
[docker/ml image](19_docker.md).

**The config cell stopped holding values.** Ten of its eleven arguments restated
`train_config.json` exactly; the eleventh (`num_gpus_per_learner=0.75` against the file's `0.25`)
was a no-op, since with `num_learners=0` the fraction only selects a device and never becomes a
Ray resource request. The consequence was worse than the redundancy: editing `train_config.json`
changed nothing for those ten keys, and a config tree swapped in via `$CDA_CONFIG_DIR` applied to
every field *except* them. The cell is now `TrainConfig()` and reports what it read.

**`config/runtime_profiles.json` (new, the fifth file).** Two hardware parameter sets — `gpu`
(2 CPUs + 1 GPU) and `cpu` (1 CPU, none) — plus per-platform paths, resolved by the new
[`train/runtime.py`](../gym_continuousDoubleAuction/train/runtime.py). The split it introduces is
the point: `train_config.json` is *what the run does* and is identical everywhere;
`runtime_profiles.json` is *what the machine is*. A test asserts a profile moves no field that
changes the learning problem, so a Colab run and a docker run stay comparable.

**Two knobs left in the notebook**, `PLATFORM` and `USE_GPU`, both defaulting to `auto`. Detection
covers Colab (`COLAB_RELEASE_TAG`) and the docker image (`/.dockerenv` **and** the recorded
`repo_path` existing — `/.dockerenv` alone is true in any container, including a dev container that
is not this image). `$CDA_PLATFORM` / `$CDA_USE_GPU` pin either one for headless runs.

**Colab specifics that were previously left to the reader.** The bootstrap installs only what is
missing, at the pinned versions, then stops with a restart banner — the install moves packages
Colab has already imported, and continuing in the same session is the classic silent failure. It
is a no-op on the second run. Checkpoints go to the Drive-backed repo so `is_restore` survives a
disconnect, while the per-episode pickles (~10MB per 4096-step episode, measured) go to the VM's
local disk instead of crossing the Drive FUSE layer. `torch`, `numpy` and `pandas` are absent from
the install list on purpose: this repo's pins would replace Colab's preinstalled CUDA torch with a
CPU wheel.

**Under Jupyter the kernel's working directory is the notebook's own directory**, one level below
the repo root that `python -m ...train` runs from — so notebook and CLI runs had been writing to
two different `results/` trees. `runtime.chdir_to_repo()` resolves it, best-effort: a container
with the working tree bind-mounted somewhere other than `/workspace/code` degrades to the `local`
platform, which relocates nothing.

`train.main()` also lost its private copy of the `runtime_env_vars` export loop; both it and the
notebook now call `runtime.apply_env_vars()`.

See [18_configuration.md](18_configuration.md) §8 and
[10_testing.md](10_testing.md) §6.3 (23 tests).

---

## 14. Checkpointing became recoverable

A run's checkpoint used to be a single directory. `algo.save(checkpoint_dir)` wrote every save to
`results/chkpt`, so the run had exactly one recoverable state — no way back from a league that
collapsed at iteration 12, and a save interrupted partway through destroyed the only copy. That is
the event checkpointing exists to survive, and on Colab (§13) it is the expected way for a session
to end.

**Each save is now its own directory**, `results/chkpt/iter_00008`, staged as `iter_00008.tmp` and
renamed into place; the newest `chkpt_keep` (default 3) are retained and the rest pruned. An
interrupted save leaves a `.tmp` directory the scanner skips rather than a half-written one that
looks complete, and a restore that cannot read the newest checkpoint falls back to the one before
it — verified against a real truncated checkpoint
([16 §16.8.1](16_verification_log.md), probe 8). Rolling back is now just deleting the newest
directory. A checkpoint in the old layout is still found and restored from, and is never pruned.

**A restore no longer silently discards config edits.** `Algorithm.from_checkpoint` rebuilds
everything from the config stored *in the checkpoint* and drops the `PPOConfig` just built from
`train_config.json`. Since resuming is documented as "edit `train_config.json`, set `is_restore`",
that is the same file holding `lr`, the reward coefficients and `num_agents` — an edit made in the
same pass had no effect and said nothing. A structural change (`num_agents`, `n_hist`, the policy
set) now raises, because the restored weights do not fit the requested problem; everything else
prints as ignored, with both values.

**`num_iters` became a target rather than an amount.** The driver loop counted from zero, so 16
configured iterations after a restore meant 16 *more*, and the length of a run depended on how many
times it was interrupted. It now reads `algo.iteration` — RLlib restores `training_iteration` with
the weights — and trains through `num_iters`, printing true iteration numbers. `num_iters_is_delta`
opts back into the old reading for extending a finished run.

**Champion metadata got a readable copy.** `champion_history`, `champion_id_counter` and
`available_modules` reached the next run only via cloudpickle of `SelfPlayCallback`; a rename, an
`__init__` change or a Ray upgrade would bring the champion modules back without the league that
indexes them, restarting the counter and re-minting `champion_1` over a champion still in play.
`league_state.json` is now written beside every checkpoint and reconciled on restore against the
modules that actually came back. See [08 §8.1](08_self_play_league.md).

**`build_algo` returns the algorithm's own callback on the restore path** (S3-8), not the fresh,
empty one from `build_config`. Training never used the returned object, which is why the bug
survived — the damage was to anything that inspected the league.

**Which checkpoint to resume from became selectable.** `restore_path` (`--from-checkpoint`) pins
one save; `null`, the default, takes the newest, which is what a disconnect wants. It requires
`is_restore` — set without it the run would silently start from scratch, so it raises — and a
pinned checkpoint never falls back to its neighbour, since training from a checkpoint other than
the named one is exactly what pinning exists to prevent. Rolling a run back past a collapsed
league no longer means deleting directories.

40 tests in `test_checkpointing.py` ([10 §6.1.1](10_testing.md)), plus eleven probes against real
checkpoints in [16 §16.8.1](16_verification_log.md).

See [18_configuration.md](18_configuration.md) §5.1–5.2 and [20_colab.md](20_colab.md) §20.5.

---

### Logging and the conservation invariant

**`logging` replaces `print`** (S2-8). There was no logging framework at all: ~86 `print()` calls
across `envs/` and `train/`, 42 in the self-play callback alone, and with `num_env_runners > 0`
every remote worker wrote all of them into one stream with no level filter, no attribution and no
way to turn them off short of editing the source.

Everything now reports through
[`logging_setup.get_logger`](../gym_continuousDoubleAuction/logging_setup.py), at levels: `DEBUG`
for per-step detail (the env render, account and LOB tables), `INFO` for per-episode and
per-iteration events, `WARNING` and `ERROR` for the rest. The format carries the pid, so
interleaved worker output is separable. `cda_log_level` in `train_config.json` sets the level and
is exported as `$CDA_LOG_LEVEL`, which is how it reaches Ray's worker processes — they are
separate interpreters that never run `main()`. It is kept distinct from Ray's own `log_level`.

Two consequences worth knowing: the env's per-step render is now gated on DEBUG as well as
`is_render`, so a bare env no longer dumps the whole book on every step at the default level (the
random runner's `--render` raises the level itself); and entry points name their loggers
explicitly, because `python -m` sets `__name__` to `"__main__"`, which is not under the package
logger and would have dropped every INFO line.

**A NAV conservation violation raises.** The check compares the sum of every agent's NAV against
the cash the system started with — a hard ledger invariant — and reported a break by printing
`FAILED` into a stream nobody read. It now emits `nav_conservation_error` through
`metrics_logger` whether or not the invariant held, logs at ERROR when it did not, and raises
unless `strict_nav_check` is off. The tolerance is configurable (`nav_tolerance`) for a future
change that legitimately removes cash from the system, such as fees.

**The `g_store` trio was deleted** (S4-1): `train/storage/store_handler.py`,
`train/logger/log_handler.py` and `train/plotter/plot_handler.py`, ~270 LOC depending on a
detached Ray actor that was never created anywhere, so every entry point into them would have
raised at call time. The orphaned `plot_defaults` config group went with them.

`test_logging_setup.py` (10 tests) covers level resolution and export, handler setup, and fails
the build if a `print` reappears in `envs/` or `train/`; `test_nav_callback.py` grew from 2 tests
that asserted nothing to 6 that assert the behaviour above. See
[11_logging_and_observability.md](11_logging_and_observability.md).

---

## 16. The iteration that trained on nothing

A GPU Colab run of 16 iterations finished in 19 minutes having done **zero gradient steps**, and
said so only in a warning that reads like a performance hint:

```
WARNING rollout_ops.py:122 -- No samples returned from remote workers...
```

`sample_timeout_s` was left at RLlib's default of 60s. The batch is
`max_step × num_episodes_per_iter` = 16,384 env steps, and the Python order book delivers roughly
60 env-steps/sec per runner with 8 agents, so two runners need about two minutes. Every iteration
timed out, and a timed-out iteration does not return a short batch — it **discards** the partial
rollouts. The learner got nothing, while the loop counted the iteration, logged it, and wrote
checkpoints of the initial random weights. The only visible symptom downstream was a `KeyError:
'env_runners'` in the notebook cell that reads the league table, since a result with no samples has
no `env_runners` block at all.

- **`sample_timeout_s` is now a `TrainConfig` field** (`rollouts` group, `--sample-timeout`),
  defaulting to 600s rather than inheriting RLlib's 60.
- **`_log_iteration` names the failure**: an iteration whose result has no `env_runners` block logs
  a WARNING quoting the batch size, the timeout it missed, and the two knobs that fix it.
- **`train()` returns `(algo, last_result)`.** It returned only the Algorithm, so inspecting the
  league meant calling `algo.train()` again — a second full iteration of sampling and learning, run
  for its return value, outside this function's checkpointing. `CDA_NSP.ipynb` now reads the result
  it was handed.

See [18 §5.1](18_configuration.md#51-sample_timeout_s-and-the-run-that-trains-on-nothing) and
[09 §5.1](09_distributed_training.md).

---

## 17. What the first two GPU runs that trained showed

With `sample_timeout_s` fixed (§16), two full 16-iteration runs completed on 2026-08-15 doing real
gradient steps: one on a Colab T4 at 186s/iter, one in an RTX 4060 docker container at 58s/iter.
The docker run is recorded in `CDA_NSP.ipynb`; the Colab notebook was not committed, so the figures
below come from that run's own output rather than from a file in this repository. Both reached
262,144 lifetime env steps, kept NAV conserved in every episode check, and finished with 2 healthy
workers and 0 restarts.

Both also hit the same two silent failures, on different machines with different seeds.

### 17.1 Each fresh checkpoint was deleted the moment it was written

The log says it plainly, once you look for it:

```
pruned old checkpoint: .../results/chkpt/iter_00002
checkpoint at iter 2:  .../results/chkpt/iter_00002
```

Same path, prune first. Repeated at iterations 4, 6, 8 and 10, then stopping — which is the tell:
`chkpt_keep` is 3, and the directory already held `iter_00012/14/16` from an earlier run.
`_prune_checkpoints` ranked by iteration number, so the save just written was the "oldest" of four.

Retention now ranks by **mtime**, with the iteration number as tiebreaker. mtime says what the
iteration number cannot: which of these did *this* run write. A run starting from scratch in a
directory holding checkpoints it did not write also warns and names them, newest first —
`warn_about_foreign_checkpoints`. Nothing is deleted; the directory belongs to the operator.

The reason this matters beyond disk hygiene is restore selection, which still ranks by iteration
number (correctly — a resumed run's saves genuinely are the higher-numbered ones). For the first
eleven iterations of both runs, `--restore` would have loaded the *previous* run: in this case the
one from §16 that trained on nothing. See [15 S3-17](15_findings_and_recommendations.md).

### 17.2 Champion promotion died two-thirds of the way through

`iteration N league stats: mean=nan std=nan threshold=nan` — from iteration 12 of 16 on Colab,
iteration 10 in docker, and every iteration after.

`on_train_result` filtered `None` out of `module_episode_returns_mean` but not `NaN`, which is what
RLlib reports for a module the mapping fn did not draw that iteration. One NaN makes the mean, the
std and the threshold NaN, and every `best_return > threshold` False. Both runs froze at 4
champions. It is self-reinforcing: each champion in the pool makes an undrawn baseline likelier,
so the failure becomes more certain the longer the run goes.

NaN is now filtered alongside `None`, and the modules that played no episodes are named at INFO
rather than silently distorting the league. See [15 S3-16](15_findings_and_recommendations.md).

### 17.3 What both runs did not do is learn

Unchanged and already documented as S1-1: `vf_loss` pinned at the `vf_clip_param` bound of 10.0,
`vf_loss_unclipped` between 1.4e11 and 6.6e11, `vf_explained_var` at 0.0 to 1.8e-07. The critic
receives no gradient, PPO degenerates to REINFORCE, and `best_trainable` across the 16 iterations
of either run is noise with no trend. The infrastructure now works end to end; the learning
problem is untouched.

---

## 18. A run leaves a record behind

The two GPU runs in §17 could only be diagnosed after the fact, from scrollback, because
`algo.train()` returns a full metrics dict every iteration and the driver loop read two keys out
of it — `num_env_steps_sampled` and `module_episode_returns_mean` — for a log line and dropped the
rest. The loop calls `algo.train()` directly rather than through `tune.Tuner`, so nothing wrote
`progress.csv` or TensorBoard events either. A finished run left checkpoints and no history.

**Every iteration now appends its whole result dict to `<log_base_dir>/progress.jsonl`.** Not a
chosen subset: the loss terms, KL, entropy, timers and learner stats are all in there, because
deciding in advance which of them a future question needs is what produced this gap. A
`_json_safe` pass runs first, since RLlib results carry numpy scalars and arrays, the occasional
object with no JSON form, and NaNs — numbers stay numbers rather than being stringified by a bare
`default=str`, non-finite floats become `null` because `NaN` is not valid JSON, and anything left
over is stringified. The file is opened and closed per iteration so a killed run keeps the
iterations it finished, and every failure inside the writer is swallowed with a warning:
instrumentation must not be what takes down a run that is otherwise training fine.

**`vf_explained_var` is now in the per-iteration log line**, per trainable module, beside the
returns. This is the metric §17.3 identifies as the one that exposes S1-1, and nothing surfaced
it — which is why a critic pinned at 0.0 survived two full runs. It is read from
`result["learners"][<module_id>]`, keyed on `trainable_policy_ids`: only the modules in
`policies_to_train` appear there, so the frozen champions and the random baselines are absent by
construction. A module missing from the result is omitted rather than reported as 0.0, since
"absent" and "the critic explains nothing" are different states and telling them apart is the
whole point.

**CI asserts on it.** `test/integration/test_progress_and_vf.py` trains a real PPO for three
iterations at the existing tiny test size and checks that the file has one line per iteration,
that a real result survives the JSON round trip, and that every trainable module reports a finite
`vf_explained_var`.

The obvious next assertion — `!= 0.0`, the value a critic that never received a gradient reports —
was written, run, and thrown away, because it **passes on this repository today**. A run of the
suite reports values around 1e-5, matching the "0.0 to 1.8e-07" that §17.3 records from the two
GPU runs, and all of it is nonzero: floating-point noise is not evidence of learning, so the
assertion would have guarded nothing while looking like it guarded the defect. What is there
instead is `test_the_critic_actually_explains_something`, asserting `|vf_explained_var| >= 1e-3`
under a **strict xfail**. It fails today because S1-1 is open. When S1-1 is fixed it XPASSes and
fails the build, at which point the marker comes off and it becomes the live regression guard it
cannot be while the defect is still there.

`test_progress_log.py` (19 tests) covers the writer itself against hand-built results — the
append-across-a-restart case, numpy and NaN handling, and a write failure that must not stop the
loop.

See [11_logging_and_observability.md](11_logging_and_observability.md) §1.6.

---

## 19. A step leaves a record behind

§18 gave the *run* a history. The *step* still had almost none: `Info_Helper.set_info` reported
`reward`, `NAV` and `num_trades`, and everything else a step knew about itself was computed,
consumed and dropped inside the same function call. The position was in the account, the drawdown
was calculated in `set_reward` and thrown away the moment the penalty was charged, the spread was
derived in `state_helper` as `log1p(spread_ticks)` for the observation and the raw number
discarded, and the five reward components existed only as terms in one expression. Every question
in [11](11_logging_and_observability.md) §2.2–2.4 was unanswerable not because the data was hard
to get, but because nothing kept it.

**The per-step `info` dict now carries account state, market state, the reward decomposition and
the submitted action** — see [11 §1.7](11_logging_and_observability.md) for the field list. The
original three fields are untouched in name, type and order, and `NAV` remains the exact `str()`
of a `Decimal` so the conservation check (§1.5) and `visualize_nav.py` both keep working.

Four decisions in that change were not obvious, and one of them was a trap.

**The reward terms sum to the reward, and the sum is the reward.** `set_reward` builds a dict of
signed contributions and accumulates it, rather than keeping the old expression and computing a
parallel breakdown beside it. A decomposition that can drift from the number the agent was trained
on is worse than no decomposition, because it looks authoritative.

**The trap: `sum()` would have changed the reward.** The obvious way to write that accumulation is
`sum(terms.values())`. On Python 3.12+ the builtin applies Neumaier compensated summation to
floats — it is *more* accurate than the original left-to-right expression, and it disagrees with
it on ~44% of random inputs, by ~1e-13 relative. `math.fsum` likewise. Adding instrumentation must
not perturb what is being instrumented, so the reward is accumulated with an explicit loop, which
reproduces the previous arithmetic bit for bit — verified over 200,000 random inputs. Iterating
the dict rather than naming the five keys also means a sixth term added later cannot be logged but
left out of the reward.

**`net_position` is reported as a float.** `account.py` initialises it to `int` 0 and then
rebuilds it as a `Decimal` on the first fill, so its type changes partway through every episode.
That is a latent inconsistency in the account, not something this change fixes; reporting one type
throughout at least keeps it from reaching consumers.

**`spread` is `None`, not `0.0`, when the book is one-sided.** The observation needs a finite
sentinel and uses `0.0`. A log does not, and `0.0` there could not be told apart from a book whose
touch is one tick wide — the collision [15](15_findings_and_recommendations.md) S3-14 describes.

`test_info_dict.py` (18 tests) covers the back-compat of the original three fields, the terms
summing exactly, penalties equalling coefficient × counter, `spread` on a one-sided book, and the
whole dict surviving `json.dumps` — a numpy `int64` in `info` would break the progress log, and
unlike `np.float64` it does not subclass its Python counterpart. One of those tests was checked by
mutation: moving the per-step counter reset to before `set_info` makes it fail, which is the point
— the counters would otherwise log a valid, healthy-looking, permanent 0.

See [11 §1.7](11_logging_and_observability.md) and [07 §6.4](07_reward_function.md).

---

## 20. Money in Decimal, sizes in int

The account was `Decimal` where it mattered, but four of its fields did not hold one type for a
whole episode. Measured over a real run: `net_position` was `int` until the first fill and
`Decimal` after; `VWAP` was `Decimal` until a position went flat and `int` after, from a bare `0`
at `account.py:136`; `reward` was `int` until the first `set_reward`; `drawdown` was `Decimal`
until the first step, introduced by §19, the change that documented the pattern.

The policy is now explicit — money and prices `Decimal`, sizes `int`, `reward` and `drawdown`
`float` — and enforced by `test_type_policy.py` (15 tests) rather than left to convention. See
[11 §1.8](11_logging_and_observability.md).

**This is not tidiness.** `Decimal * float` raises `TypeError`; `Decimal * int` does not. The
orderbook already carries two workarounds for that exact error, each commented with the traceback
it came from, and `cash_processor.py:78` computes `Decimal(str(price)) * qoute['quantity']`, which
would raise on the modify path with a float size. Making sizes `int` removes the failure mode
instead of adding a third workaround.

**The orderbook is untouched**, per `ec1f5ea`. It stores sizes as `Decimal` — `order.py:12`
coerces on the way in — so a fill reports whichever type its branch held: `quantity_to_trade`
(int) on a partial or exact fill, `head_order.quantity` (Decimal) when the incoming order is the
larger one, 84 against 10 on one tape. Rather than change the book, the mixing is absorbed at the
one point every trade passes through on its way into env code, `trader._normalise_trade_sizes`.
That coercion is lossless by construction and not by luck: ints go in, the book only subtracts
whole sizes from whole sizes, and a fractional size raises rather than truncating silently.

Sizes are also `int` at ingress. The old `act["size"] = (size + self.min_size) * 1.0`, commented
*"\*1 for float"*, was the single character that made every downstream size a float.

**A mutation test earned its keep here.** Restoring that `* 1.0` left all thirteen type tests
green, because the egress normalisation absorbs float sizes so completely that the account never
sees the difference. The tests could not distinguish a working ingress from a broken one. Two
ingress tests were added for that reason, and the same mutation now fails both — which matters
because `cash_processor`'s modify path is reached by orders, not by the trades the egress tests
inspect.

Two deliberate exceptions. `reward` and `drawdown` stay `float`: RLlib requires float rewards and
the drawdown feeds the reward, so they are learning signals rather than money. `last_price` stays
`float` because it never reaches the ledger — `mark_to_mkt` hands the account the tape's `Decimal`,
while `last_price` is a separate anchor consumed only by `_set_price`'s NumPy arithmetic and by
`state_helper`, which already wraps it in `float()`.

`info` is unaffected as a format, being a serialisation boundary where JSON has no `Decimal` —
except that `net_position` is now a plain `int` rather than a `float()` cast that existed only to
hide the account changing type underneath it.

---

## 21. The log outlives the terminal

§18 gave the run a machine-readable history and §19 gave the step one. The log itself was still
written only to stdout, so a finished run left its numbers on disk and its narrative in scrollback:
the per-episode NAV tables, the league statistics, and the ERROR that immediately precedes a
`strict_nav_check` raise. §17 records two GPU runs diagnosed exactly that way — after the fact,
from a terminal buffer. There was one `addHandler` call in the package and it attached a
`StreamHandler`.

**Every process now writes a rotating log file under `log_base_dir`, beside `progress.jsonl`** —
`run.log` from the driver, `run.<pid>.log` from each env runner. Bounded by `file_max_bytes` and
`file_backup_count`, so it does not re-create the unbounded-growth problem [11 §3] lists for the
episode pickles. A failure to open it warns rather than raising: instrumentation must not take
down a run that is otherwise training, the same rule `_append_progress` follows.

**One file per process is not a detail, and measuring it changed the design.** The first version
wrote from the driver only, on the reasoning that `RotatingFileHandler` is unsafe across processes
— two of them crossing the size threshold together rename and truncate the same file — and that
Ray captures worker stdout anyway. A real two-runner run showed what that costs: the driver file
held 7 lines and **not one NAV table**. The episode callbacks run on the env runners, so with
`num_env_runners > 0` the NAV tables and the conservation ERROR are emitted in a worker and reach
no file at all. Since the shipped runtime profiles use `num_env_runners=2`, driver-only logging
would have missed precisely the lines that motivated the change. Per-process files keep them and
sidestep the rotation race, since no two processes share an inode. `log_base_dir` reaches the
workers through `$CDA_LOG_DIR`, the same channel the level already takes.

**Timestamps carry the date.** `datefmt` was `"%H:%M:%S"`. A training run outlasts a day, so a
time-only stamp cannot be ordered across midnight or joined to anything dated.

**Log lines carry the training iteration.** `progress.jsonl` is keyed by iteration and the log was
keyed by nothing, so relating the two meant matching on wall-clock order. Lines are now stamped
`iter=<n>`, tracked in a `ContextVar` — per-thread, not a module global, since the driver loop may
not be the only thread — and injected by a filter on the *handlers* rather than the logger, because
a filter on the package logger never sees records propagating up from a child module. It reads `-`
where the iteration is unknown, which is deliberate: `0` is a real iteration number.

Being honest about the limit: with remote runners a worker's NAV table is dated, attributed and
durable but reads `iter=-`. The worker does not know which iteration its episode belongs to.
Recovering that means passing the iteration to the runners, which is a change to what RLlib hands
the callbacks rather than a logging change.

`test_logging_setup.py` grows from 10 tests to 29. Two isolation hazards the new ones introduced
are handled in the fixture rather than left to luck: file handles are closed before pytest removes
the `tmp_path` they point into, and `$CDA_LOG_DIR` is restored, since `configure` now exports it
and a leaked value would make the next test write into a directory that no longer exists.

See [11 §1.9](11_logging_and_observability.md).

---

## 22. Two behaviours a return series cannot tell apart

An agent that stops trading looks the same in its returns whether it *chose* to pass or whether
every order it sent was refused for want of cash. Both produce a flat, unremarkable line, and
nothing recorded could separate them.

The first case is **S1-1's companion, S1-3**. `entropy_coeff` is 0.0, so policies can collapse to
always-pass, and a do-nothing policy still clears the champion promotion threshold because 0 beats
a negative league mean. The pool then fills with snapshots of the do-nothing policy while the
returns series looks ordinary. [11 §2.2](11_logging_and_observability.md) has listed the
`category=0` count as "**directly detects** the passivity collapse predicted by S1-3" since the
audit; it was still not counted.

The second is a policy quoting past its cash. `order_step_placed` cannot express it: that flag is
`0` both for an agent that never tried and for one whose order was refused, which are opposite
behaviours.

**Both are now metrics** — `pass_action_fraction` and `order_rejection_fraction`, per episode,
`window=10` (§1.2). The custom-metric count goes from four to six.

Two details worth recording.

**The pass flag is set where the encoding lives.** `is_pass_action` is written in `set_actions`,
beside `_CATEGORY_MAP`, rather than derived by a consumer from `category == 0` — a reader of `info`
should not have to know the action encoding to ask whether an agent passed. `test_info_dict.py`
cross-checks that the flag and the encoding agree, over every agent-step of a real episode; they
did, 200 of 200.

**A counter that never fires is indistinguishable from a broken one.** The first run of the
rejection counter reported 0 across 200 agent-steps, which proves nothing — at `init_cash=1e6`
every order is affordable. Re-run at `init_cash=500` it reported 151 of 200, and that case is now
a test, so the counter is known to be able to fire rather than assumed to be.

The tally is a plain dict keyed by episode ID, not a `defaultdict` with a lambda factory: this
callback is cloudpickled into every checkpoint, and a lambda default_factory is exactly the kind of
thing that passes every local test and fails on a restore path nobody exercised. There is a test
that pickles the callback mid-episode. It is also counted independently of the per-episode pickle
store, since `episode_data_dir=None` is a supported configuration and these metrics must not
depend on that dump being switched on.

**[verified]** on a real 2-iteration run: `pass_action_fraction` reported `0.122` and `0.130`,
consistent with 1 of 9 action categories being the pass code for near-uniform untrained policies.

This also makes [11 §4](11_logging_and_observability.md)'s recommendation list accurate again.
Item 3 is done; items 1, 2 and 4 turn out to be half done in the same way — the reward
sub-components, the per-agent account state and the market price and spread are all captured in
`info` but none is reduced into a metric. That is the shape of what remains: capture is good,
aggregation is six metrics.

---

## 23. Logging: concurrency, run isolation, and the traceback that was never logged

A review of the logging *functionality* rather than its coverage — what happens when more than one
thread or process writes at once, and what a run leaves behind when it dies. Six changes, in
descending order of how much they can cost.

See [11_logging_and_observability.md](11_logging_and_observability.md) §1.10–§1.14.

### 23.1 Two runs shared one `run.log` and one `progress.jsonl`

The per-worker file names (§1.9) kept the processes of *one* run apart, and the reasoning was
explicit: `RotatingFileHandler` is not safe across processes, so two of them crossing the size
threshold together rename and truncate the same file. But the driver's own file carries no pid, and
`log_base_dir` defaulted to a fixed `results`. So two concurrent runs — or a notebook session
alongside a CLI run — hit exactly the race the worker naming exists to avoid, on the driver's file.

`progress.jsonl` was the worse of the two, because the failure is not rotation but line integrity.
`json.dump` writes incrementally: 61 `write()` calls for a trivial dict. `TextIOWrapper` coalesces
them into ~8 KiB chunks, so a small record is one atomic `O_APPEND` write — but a real RLlib result
dict is bigger than the buffer and splits (measured: 31 KB → 4 syscalls, 314 KB → 39). Two drivers
appending interleave *inside* a JSON line, and the record is then unparseable.

Each run now gets `<log_base_dir>/<run_id>/`, `run_id` generated from the date, time and four random
hex digits. The random suffix is not decoration: two runs launched by one script in the same second
would collide on a timestamp alone.

**The checkpoint tree deliberately stays outside it.** Restoring from a disconnect means finding the
newest `iter_*` an *earlier* run wrote; a per-run checkpoint tree would hide it and every resumed
run would silently start from nothing. So what must be shared is, and what cannot tolerate sharing
is not. `--run-id` re-enters an existing directory, which is how a restored run extends its own
`progress.jsonl`.

### 23.2 A run that died did not say why in its log

`main()` was `try: train(cfg) / finally: ray.shutdown()`, with no `except`. Python's default hook
writes the traceback to `sys.stderr`, outside logging — so `run.log` ended mid-sentence and the
reason lived in scrollback. That is precisely the failure §1.9 was written to fix, still present
for the single most valuable line in a failed run, and it applied to the `strict_nav_check`
`AssertionError` whose whole purpose is to stop a run loudly enough to be diagnosed later.

Now: `main()` logs it where it happens, so it carries the `iter=` that failed; `sys.excepthook`
catches whatever gets past that, including in *worker* processes that no driver-side try/except
could reach; and `threading.excepthook` catches a thread dying, which Python handles separately
again. Previous hooks are chained, so stderr still gets what it always did. `KeyboardInterrupt` is
one INFO line with no stack — these runs normally end by being killed.

### 23.3 The log level and directory did not reach a pre-existing cluster

`configure()` exports `$CDA_LOG_LEVEL` and `$CDA_LOG_DIR`, which workers inherit because the raylet
inherits the driver's environment. That holds only when this process *starts* the cluster. Against
`ray.init(address=...)` the raylet was started long before, so neither variable arrives: workers
come up at the config default and write no run log — and since the episode callbacks run on the
runners, the NAV tables and the conservation ERROR would reach no file anywhere. They are now also
passed as a `runtime_env`, which Ray applies to the workers it starts for the job regardless of who
started the cluster.

### 23.4 A pid is not a unique file name

`run.<pid>.log` is unique per *node*. On a multi-node run with `log_base_dir` on a shared mount —
NFS, or the Drive mount Colab uses — two workers on different nodes can hold the same pid and open
the same file, reintroducing the rotation race through the naming meant to prevent it. The name now
carries Ray's cluster-unique worker id behind the pid, which is kept because it is what the `pid=`
field of every line matches. Ray is read from `sys.modules` rather than imported: `apply_env_vars()`
must run before ray is first imported, and `configure()` runs before that.

### 23.5 Configuration was racy; nothing tested concurrency at all

The write path was always safe — `Handler.handle` takes the handler's lock around `emit`. The setup
path was not: `get_logger` checks `_configured` then acts on it, and `configure` closes and removes
handlers before adding replacements, so two threads inside that sequence produce duplicate handlers
or a handler closed mid-emit. It is now under one lock.

The reason this survived is that `test_logging_setup.py` had no thread or process test in it at all;
every safety property was asserted in prose. It now has both, including real subprocesses, which is
the one thing threads cannot stand in for.

The `iter=` tag also stopped being a `ContextVar`. It was chosen to be per-thread, but a new thread
starts from an empty context, so the driver's own lines read `iter=-` whenever they came from
anywhere but the loop thread — and a value set inside a Ray actor task is not guaranteed to survive
into the next task, which is what §23.6 depends on. One training loop per process makes the
iteration a property of the process, so it is a module global.

### 23.6 `iter=` now reaches the env runners

§1.9 recorded the worker's `iter=-` as needing "a change to what RLlib hands the callbacks". It did
not: the driver knows the number and `foreach_env_runner` already reaches every runner, so it only
had to be sent, once per iteration, before sampling starts. Best-effort — a restarting runner costs
`iter=-` on its lines, never the run. This is what makes a worker's NAV table joinable to its
`progress.jsonl` row under `num_env_runners > 0`, which is the configuration where those lines are
emitted nowhere else.

### 23.7 Two smaller corrections

**Output went to stderr, not stdout.** `logging.StreamHandler()` defaults to stderr, while §1.3,
§1.9 and `tunable_constants.json` all described stdout — so `train ... > run.txt` captured nothing.
Now explicitly `sys.stdout`.

**`warnings.warn` went nowhere.** A `DeprecationWarning` from Ray or gymnasium is the earliest
signal that an upgrade is about to break this repository, and it was going to stderr unrecorded and
unrotated. `logging.captureWarnings(True)` alone would not have been enough — it logs to
`py.warnings`, outside this package's namespace, which inherits none of its handlers and falls
through to stderr anyway; the handlers are mirrored onto it.

---

## 24. Logging under multiple env runners

§23 made the logging correct within a process and between two runs. It did not ask what happens
once sampling moves off the driver — which is what `runtime_profiles.json`'s GPU profile does at
`num_env_runners=2`, and what CI, at `num_env_runners=0`, never exercises.
[21_logging_review.md](11_logging_and_observability.md#5-distributed-runs-multiple-env-runners-multiple-learners-and-rays-built-ins) is that audit. Three of its findings were defects
rather than gaps, and all eight of its recommendations are implemented.

### 24.1 The stop signal stopped nothing

`strict_nav_check` exists to end a run whose ledger is corrupt. It did that by raising inside
`on_episode_end` — a hook that runs **on the env runner**. So the raise arrived as a `RayTaskError`
from `sample()`, and `restart_failed_env_runners` (True by default) made `EnvRunnerGroup` log it
through Ray's own logger and restart the actor. `algo.train()` returned normally, and the run kept
training on the ledger the check had just condemned. It stopped the run only at
`num_env_runners=0`, which is the default and what CI runs, which is why nobody had seen it.

The raise also destroyed the evidence: `synchronous_parallel_sample` asks each runner for
`(sample(), get_metrics())` in one call, so a throwing `sample()` means that runner's metrics —
including any record of the violation — are discarded with the error.

The hook now reports and returns: the ERROR, `nav_conservation_error`, and a
`nav_conservation_violations` count emitted on conserved episodes too, so the key always exists.
`train._check_nav_conservation` reads it after `algo.train()` and raises `NavConservationError` on
the driver, after the progress row is written and before the checkpoint. At `num_env_runners=0` the
stop is one iteration later than it used to be; that is the price of one code path that behaves the
same at every runner count.

### 24.2 The off switch turned off the write, not the work

`--no-episode-data` disabled the `pickle.dump` and left `on_episode_step` appending every step to an
in-memory store regardless. At 8,314 pickled bytes per step and `max_step=4096` that is ~34 MB per
episode of memory bought for nothing — `runtime_profiles.json` had estimated ~10 MB for the files,
which was wrong by 3.4× as well.

### 24.3 The episode record was the one path with no protection

The run log had been made absolute and run-scoped in §23; `episode_data_dir` had not. It was a bare
relative string, pickled into every env runner and resolved there against whatever working
directory that worker inherited — today usually the driver's, by accident rather than by guarantee
— and shared by every concurrent run.

### 24.4 What replaced the pickles

A Parquet record: one row per (episode, step, agent), a declared schema, and `run_id`, `iteration`,
`wall_time` and `module_id` columns. That closes three separate entries from
[11 §3](11_logging_and_observability.md) at once — arbitrary code execution on load, no timestamp or
iteration metadata, and no bound on growth — and makes champion matchups a group-by rather than
missing instrumentation. Writing happens on a background thread per process, every failure in it is
a warning, and `episode_sample_every` (default 10) plus `episode_max_bytes` (default 2 GiB per
writer) bound it.

It is written with `pyarrow.parquet`, not `ray.data`, deliberately. Starting a Ray Data execution
inside an env runner is the same objection [21 §5](11_logging_and_observability.md#5-distributed-runs-multiple-env-runners-multiple-learners-and-rays-built-ins) raises against RLlib's own
offline recording: it clamps to `num_cpus_per_env_runner` and competes with sampling on a two-core
profile. `ray.data.read_parquet` reads the output natively, so nothing downstream is lost.

**RLlib's Offline Dataset Logging cannot be used at all**, which is what prompted the review.
Setting `output` selects a recording env runner whose class selection opens with
`raise ValueError("Multi-agent recording is not supported, yet.")`, and this environment is
multi-agent by construction. Past that, the columnar format writes no `info` — which is most of what
this repository's per-step record exists to keep.

### 24.5 Six metrics became 27

The gap across [11 §2](11_logging_and_observability.md) was never capture; it was aggregation. The
per-step `info` already held the reward decomposition and the account state, and the callback
already computed the league's timing and pool. None of it was reduced into anything a run could
watch. Now: `reward_term_mean_*` and `reward_term_var_share_*` for all five contributions,
`episode_nav_mean`/`_min`/`_max`, `mean_agent_drawdown`, `mean_abs_net_position`, `mean_num_trades`,
`maker_fill_ratio`, `champions_promoted`, `iterations_since_champion`, `available_modules` and
`idle_modules`.

On a real 2-iteration run the variance split reads `nav_term` 0.95, `drawdown_penalty` 0.05, the
other three below 1e-8 — the [07 §6.4](07_reward_function.md) split, live, from a run rather than
from a post mortem.

### 24.6 Ray's own logging, and three things found while building this

`ray.init(logging_config=ray.LoggingConfig(...))` is the only lever that reaches a worker's Ray-side
output — the restart notices and the traceback §24.1 describes being swallowed. `ray_log_encoding`
selects it, feature-detected so an older Ray degrades to its own formatting, and setting it turns
propagation off on this package's logger since `LoggingConfig` configures root.

Three things the review had not predicted:

* **A 30-second hang at process exit.** The recorder's first design stopped its writer thread with a
  sentinel on the queue — and the one moment `close()` runs under load is the one moment the queue
  is full, so the put failed, the thread never stopped, and the join sat out its whole timeout. Two
  tests taking exactly 30.00s is what made it visible. It is a `threading.Event` now.
* **`on_train_result` metrics are one iteration late.** The hook is handed an already-compiled
  `result`, so `champions_promoted` reads 1.0 in the row *after* the promotion. Always true of
  `league_size` and the return statistics; the new champion metrics simply made it visible against a
  known event. Documented, not corrected — the lag is uniform.
* **Live state should never have been pickled.** The callback ships to every env runner and every
  checkpoint, carrying its in-flight episode tallies along. The unpickling side is a different
  process; a tally for an episode it never ran is not bookkeeping it should continue.

---

## 25. Three defects at the edges of a working simulator

A code review of the tree at `7e6e8fb` (see [15](15_findings_and_recommendations.md) S1-4, S3-6,
S3-18, S3-19). The finding worth recording is not any one of these individually but what they had
in common: the parts of this codebase that are *hard* to get right — Decimal accounting, price/time
priority, position flips, league checkpointing — were correct and defended by tests, while three of
the parts that are *easy* to get right were broken in ways that made both documented entry points
fail immediately. A 487-test suite exercised the env's parts thoroughly and never the shape of one
whole default episode.

### 25.1 The default env could not trade

`env_defaults.json` shipped `init_cash: 0`, and `_order_approved` gates on `nav <= 0`. A bare
`continuousDoubleAuctionEnv({})` placed no order ever and terminated after one step. Its
`max_step: 64` had never been reachable.

The reason this survived is worth more than the fix: CI's only bare-env job is the `CDA_rand.py`
smoke run, which supplies its own `init_cash` from `cli_defaults.json` — so the one job covering
the default env overrode the value that broke it. The new tests read the checked-in file on
purpose, because a fixture with its own cash would rebuild the same blind spot.

### 25.2 An episode ran `max_step + 1` steps

`set_all_done` tested `t_step > max_step - 1` while `step()` increments `t_step` afterwards.
`train_batch_size` is `max_step * num_episodes_per_iter`, so the env had been quietly delivering
four more steps per iteration than the batch it was sized for. Now written as
`t_step + 1 >= max_step` — in terms of steps taken, which is the quantity the caller counts.

### 25.3 An installed package had no config and could not import

Two independent defects behind one symptom, and the "Resolved since" table in
[15](15_findings_and_recommendations.md) had already claimed `setup.py` fixed for non-editable
installs on the strength of an earlier pass that addressed neither.

`install_requires` did not name `ray[rllib]` (the env subclasses `MultiAgentEnv`), `scikit-learn`
(`action_helper` imports `shuffle` at module scope) or `six` (`envs/orderbook/`, which is
off-limits, and which had been resolving by accident as a transitive dependency of pandas).
Separately, `config/` sits at the repo root outside the package with no `package_data`, so a wheel
carried zero JSON files — and because the config reads are default arguments evaluated at
class-definition time, that failed at *import*, not at first use.

A `build_py` subclass now stages `config/*.json` into the package at build time, which is exactly
the second location `config_dir()` already searched and never found. Nothing moved and no
documented path changed. Verified the way it should have been all along: build a wheel, install it
into a clean environment, construct an env.

The prior entry's remediation note was also wrong in a way that would have preserved the bug —
it said `import ray` in the env was "entirely unused". There were two ray imports, and the one
that mattered was the base class.

---

## 26. Reproducible episodes, and one deletion

Two follow-ups to §25, from the same review (see [15](15_findings_and_recommendations.md) S3-5,
S3-6, S3-20).

### 26.1 `reset(seed=...)` now seeds the episode

The env had three sources of randomness — the price anchor in `reset`, order sizes in
`_set_size`, and the queueing order in `rand_exec_seq` — and all three drew from the *global*
`np.random`. The `seed` argument reached `gymnasium.Env`, which set `self._np_random`, which
nothing read. All three now use `self.np_random`.

Worth recording because it changes how the old behaviour should be understood: **training runs
were already reproducible**, by accident. RLlib seeds global `random` and `np.random` per
EnvRunner from `config.seed + worker_index`, which happened to cover all three sources. What was
broken was reproducibility for anything that is *not* RLlib — the probes in
[16](16_verification_log.md), the generated-LOB figures, and any test that wants to pin what a
specific episode does rather than an invariant that holds for every episode. That last absence
is visible in the shape of the suite: it tests conservation and structure, and had nothing
pinning a trajectory.

Three things also made the accidental version unreliable: `run.seed` is `null` by default, the
seeding happens once per worker rather than per episode, and a runner restarted by
`restart_failed_env_runners` re-seeds from the same value and rewinds its stream mid-run.

`rand_exec_seq` had accepted a `seed` parameter since it was written that nothing ever passed.
It is honoured now, and the shuffle is `Generator.permutation` rather than
`sklearn.utils.shuffle` — so `scikit-learn`, a ~30 MB dependency in every EnvRunner used to
reorder at most `num_agents` dicts, is out of the requirements entirely. Fixing the seeding and
removing the dependency turned out to be the same edit.

### 26.2 `modify_cash_transfer` deleted

The one function in the accounting layer that computed the escrow delta of a size change
directly, with no call sites. It is gone rather than wired up because it is only correct where
the live cancel-and-reprocess path already is: when a modify does not match, the two are
algebraically the same expression, which is why NAV conservation never distinguished them. When
a modify *does* match — which `modify_order` fully supports, since it re-runs the quote through
`process_limit_order` — the escrow-delta form has no term for the fill and holds cash against
quantity that is no longer resting. Measured divergence and the full table are in
[15](15_findings_and_recommendations.md) S3-20.

The lesson is the one §25 opened with. This is the third piece of code found in this review that
was plausible, documented, and unreachable; a reader extending modify handling would reasonably
have changed it and seen no effect.

---

## 27. The documentation caught up with the code, and learned to draw

A review pass over every markdown file in `doc/` (`README_v1.md` deliberately untouched, as the
preserved 2020 README) against the source tree.

### 27.1 Line-anchored links had all rotted

Sixty-three code references carried a line range in both the link text and the anchor, in the
form `` `file.py:154-186` `` linking to `...#L154-L186`. Almost none
of them still pointed at the thing they named — `process_limit_order` had moved from 154 to 162,
`process_market_order` from 136 to 144, `on_train_result` from 265 to 757 — and several landed
inside an unrelated function or in a block comment. A line number is a reference that rots on the
next edit and rots *silently*, since nothing checks it.

All of them now point at the file, with the function or class named in the prose beside the link.
That is one indirection worse to follow and does not go stale. Ray-internal citations in
[21](11_logging_and_observability.md#5-distributed-runs-multiple-env-runners-multiple-learners-and-rays-built-ins) keep their line numbers: they cite a pinned version of somebody else's
source, which is exactly the case where a line number is the right reference.

### 27.2 What the docs said that the code no longer did

The specific corrections, each verified against the tree:

| Doc | Said | Actually |
|---|---|---|
| 02 §2.3 | `train/logger/`, `plotter/`, `storage/` exist as dead code; `test/` has 90 tests | Those three packages are deleted. 474 unit + 36 integration. `config/`, `config_loader.py`, `logging_setup.py`, `episode_record.py` and the eight `visualize/` scripts were missing from the map entirely |
| 02 §2.7, 05 §3.2, 15 S3-4 | `reset()` hardcodes `OrderBook(1, ...)`; the env never stores `self.tick_size`; `min_tick` is a second independent hardcoded tick | `min_tick` *is* the `tick_size` config key and `reset()` uses `self.tick_size`. Only the book's own copy is still inert |
| 02 §2.6 | `initial_price_min` / `initial_price_max` are unreachable from training | Both are `TrainConfig` fields, forwarded by `env_config` |
| 06 §6, 12 §5.5, 10 §8 | No episode is reproducible even with a seed set | S3-5 is fixed; `test_seeding.py` pins it eleven ways |
| 07 §2, 12 §3.6 | The five reward coefficients are function-local literals | They are `env_config` keys — the same document already said so two paragraphs earlier |
| 08 §7 | "Six metrics is the entirety of what reaches RLlib's structured logger" | 27. [21 §8](11_logging_and_observability.md#5-distributed-runs-multiple-env-runners-multiple-learners-and-rays-built-ins) had already corrected the same sentence in doc 11 and missed the copy here |
| 08 §9 | The NAV check raises `AssertionError` from the episode hook | The hook counts; the driver raises. That split is the whole point of [21 §2.1](11_logging_and_observability.md#5-distributed-runs-multiple-env-runners-multiple-learners-and-rays-built-ins) |
| 08, 04 §1, 07 §3 | Three per-step counters | Four, plus `reward_terms` and `drawdown` |
| 04 §3, 12 §5.6, 15 S4-14 | Rejections are silent and the dead-action fraction is unmeasurable | `num_rejected_step` and `is_pass_action` reach `info` and become metrics. The `modify` / `cancel`-with-no-target case is still uncounted |
| 05 §10, 11 §1.1, 14, 15 S4-9 | Episode data is `pickle`; two `.pkl` fixtures are committed | Parquet, and the files are gone from the repository |
| 02 §2.1, 10 §7 | CI is a 3.11 / 3.12 matrix of three jobs | Python 3.12 only, plus a second `packaging` job that installs the built wheel into a clean venv outside the checkout |
| 10 §0, §4.2, 01 §1.6 | 349 / 458 / 176 tests, depending on which line you read | 510: `509 passed, 1 xfailed`. `test_env_lifecycle.py` and `test_seeding.py` were missing from the inventory, and two tests listed under `test_observation_history.py` had moved |
| 08 §1 | The callback is 633 LOC | ~1,340 |

[16](16_verification_log.md) is a log rather than a status page, so its entries are kept as
recorded, with dated re-measurements added beside the two that read differently today.

### 27.3 Diagrams

Twenty-three Mermaid diagrams, because several things in this system are graphs that were being
described in prose or in ASCII art that had drifted from the code. Flow diagrams for the step
lifecycle, order routing, modify handling, action decoding, observation construction, reward
accumulation, champion promotion, config precedence, the logging channels, and the Docker and
Colab paths; a class diagram for the mixin chain; a state diagram for the position machine; a
sequence diagram for one `env.step`; and mind maps for the documentation set, the observation
defects, the findings register, the config tree and test coverage.

Two of them replaced ASCII art that had gone stale — [02](02_architecture.md) §2.9's data-flow
picture predated the Parquet record and the metrics path, and [09](09_distributed_training.md)
§2.2's topology box predated the per-runner `EpisodeRecorder`.

Every diagram is parsed by Mermaid 11 in CI-less form during authoring: the four that failed —
`Box(-inf, inf)` and `(1 xfail = S1-1)` inside mind-map nodes, where a parenthesis is shape
syntax, and a `-v "$PWD"` shell quote inside an edge label — were caught that way rather than by
rendering wrong on GitHub.

---

## 28. The observation encoder became selectable

The trainable modules' network was RLlib's stock MLP, and the only way to change it was to edit
`model_handler`. The `encoder` group in [`train_config.json`](../config/train_config.json) now
selects it, so an LSTM or a transformer becomes a config change and a new file rather than a
rewrite of the module wiring. See [18](18_configuration.md) §5.4.

### 28.1 The catalog was already the seam

`DefaultPPOTorchRLModule.setup` builds three things from its catalog — the actor/critic encoder,
the pi head, the vf head — and `Catalog._determine_components_hook` reads `latent_dims` off
whatever `_get_encoder_config` returns. Overriding that one classmethod therefore replaces the
network without touching PPO, the heads, or the league.

Two consequences that kept this small. `PPOCatalog.__init__` wraps the result in an
`ActorCriticEncoderConfig`, which is what supplies the `ENCODER_OUT/{ACTOR, CRITIC}` contract, the
`.critic_encoder` attribute `compute_values` reaches for, `inference_only` handling, and the
stateful wrapper a recurrent config gets — none of which has to be written per encoder. And
`Catalog.__init__` converts a dataclass `model_config` with `dataclasses.asdict`, so a
`DefaultModelConfig` subclass carrying two extra fields survives into `_model_config_dict` where
the catalog can dispatch on it. An encoder is consequently just a `ModelConfig` and an `Encoder`;
`DefaultPPOTorchRLModule` needs no subclass.

`RLModuleSpec.from_module` already clones the module class, catalog and model config, so champion
snapshots inherit the encoder with no change to `SelfPlayCallback`.

### 28.2 `mlp` is a pass-through, and is tested as one

The default resolves to the same stock `DefaultModelConfig` spec as before, with no
`catalog_class`, so a default run and every checkpoint written by one are unaffected. That is
pinned by a test comparing the spec against `default_model_config()`.

The cost of that guarantee is that `mlp` exercises none of the new code — it can pass while the
whole custom path is broken. `_passthrough`, a registered test fixture too simple to be the cause
of a failure, is what travels the full route instead. It is buildable but refused from a config
file, which is the distinction between `known_encoder_type` and `validate_encoder_type`:
config is validated once at the `TrainConfig` boundary, and everything downstream takes the
encoder as a parameter.

### 28.3 The restore guard had to learn a second shape

`encoder_type` and `encoder_spec` joined `STRUCTURAL_CONFIG_KEYS`, for the reason `n_hist` is
there: `Algorithm.from_checkpoint` discards the freshly built config, so changing the architecture
in the same pass as `is_restore` would otherwise be a silent no-op.

Writing that check surfaced a live bug in it. The encoder is not an `AlgorithmConfig` attribute —
it sits on each trainable module spec's `model_config` — and reading it with `getattr` worked only
until the first champion, because `add_module` normalises every spec's `model_config` to a plain
dict. From that point the fingerprint reported the `mlp` default whatever was actually running,
which disabled the structural check for the rest of the run. Every real run creates champions, so
this was the normal path, not an edge case. `_model_config_get` reads both shapes;
`test_the_fingerprint_survives_a_champion_snapshot` pins it.

### 28.4 `transformer`

Self-attention over the order-book grid, and the first encoder to use the seam.

The flat observation is a `(time, level, field)` grid that the MLP was
discarding. `ObsLayout` recovers it and `tokenize` slices it three ways — `time`
(one token per snapshot), `level` (one per book level), `both` (one per cell,
the default). Under `level` and `both` a token is one level's four fields, and
the two market-level scalars, which are per-snapshot rather than per-level, ride
on an extra global token per snapshot — so `both` is `n_hist * (k_rows + 1)`
tokens, 44 at the shipped settings.

Positions are two learned embeddings, time and level, summed. A single flat
embedding over 44 indices would have to learn the factorisation from scratch
before it could tell "level 3 at t=0" from "level 0 at t=3". Learned rather than
sinusoidal on both axes: the level axis is 11 long and ordered by book depth,
where the touch is qualitatively unlike level 9 rather than merely earlier, so
translation-invariance buys nothing.

Blocks are hand-written rather than `nn.TransformerEncoderLayer`, because the
MoE encoder is this stack with each block's feed-forward replaced and a factory
parameter makes that substitution one line. Pre-norm, since nothing in this
project's PPO config does learning-rate warmup and a post-norm stack without one
fails in a way that reads as "the architecture doesn't work".

**The input LayerNorm is not a knob.** Measured over 40 real steps, the four
channels of a token have standard deviations `[1.27, 8.17, 0.046, 9.52]` —
`sqrt(volume)` runs some 200× the ask-price channel, and all four sit inside the
same 4-wide token. Through an untrained projection that puts a mean 47% of the
attention mass on one token (entropy 1.62 of a possible 3.78); with the norm,
9.5% and 2.76. Removing it does not degrade the transformer, it stops it
attending.

`dropout` ships at 0 and should stay there. PPO's ratio compares a log-prob
recorded during rollout against one recomputed on the learner; dropout is live
for the second and not the first, so a non-zero value feeds mask noise straight
into the policy gradient. `test_eval_forward_is_deterministic` pins the
consequence for every encoder.

### 28.5 A parametrised architecture suite

`test_encoder_architectures.py` runs the shared contract over every registered
encoder automatically — usable pi/vf outputs, a state dict that round trips,
`vf_share_layers` honoured both ways, the `get_non_inference_attributes`
naming contract, a deterministic eval forward, and gradients actually reaching
the encoder. A new encoder is covered when it is registered, not when someone
remembers to write its tests. Two further checks close the loop between code and
config: every selectable encoder must have an `encoder_specs` block, and that
block's keys must be exactly what its builder accepts.

### 28.6 `lstm`, and the bug it found in the info dict

The structured recurrent encoder: a `TokenEmbedConfig` tokenizer embeds one
observation's book grid per step, and an LSTM recurs over the *rollout* axis on
top of that. The alternative — RLlib's `use_lstm=True` — feeds the raw 168-float
observation to a stock MLP tokenizer and discards the structure exactly as `mlp`
does, which would have made the recurrent run an ablation of the MLP rather than
of the transformer.

It needs no custom `Encoder` class. `RecurrentEncoderConfig` already takes a
`tokenizer_config`, and `TorchLSTMEncoder` already does the fold / tokenize /
unfold / recur sequence, `get_initial_state`, and the batch-first to
layers-first state transposition. So the encoder is a stock
`RecurrentEncoderConfig` holding our tokenizer — the same shape RLlib's own
`use_lstm` path builds. Being an instance of `RecurrentEncoderConfig` is also
load-bearing twice over, both by `isinstance`: `DefaultPPORLModule.setup` forces
`inference_only=False` so the critic's states are collected, and
`ActorCriticEncoderConfig.build` returns the stateful wrapper.

`max_seq_len` is the one knob that could not live on the encoder config, because
RLlib's connectors read it to cut batches into sequences before any encoder
exists. It is declared in the `lstm` spec block and lifted onto the top-level
model config, which is what `model_config_overrides` is for.

**The env broke before the model did.** Selecting `lstm` made every env step
fail with `'int' object is not iterable`, from `info_helper._plain` — which
assumed a numpy array is at least 1-D, when `tolist()` on a 0-d array returns a
bare scalar. No stateless module had ever produced a 0-d array; the
time-dimension connectors hand back the Discrete action components that way. The
bug was pre-existing and latent, reachable only by making a module stateful.

Registering an encoder now also declares its full spec schema, so
`encoder_settings` does the merge and the unknown-key check once instead of each
builder repeating it, and `model_config_overrides` sees a default the config
file omitted rather than silently inheriting an unrelated one from
`DefaultModelConfig`.

The parametrised suite learned about statefulness at the same time: it builds
`(B, T, obs)` batches with a `STATE_IN` tree for a recurrent module, and expects
one value per timestep rather than per row. Without that it could not have
covered a recurrent encoder at all — it would just have failed on shape.

### 28.7 `moe_transformer`

The transformer with each block's feed-forward replaced by a top-k gated
mixture of experts. Everything else — tokenisation, positional encoding,
pooling, the mandatory input LayerNorm — is inherited, which is what
`TransformerBlock`'s feed-forward factory was for.

The interesting part is not the mixture, it is getting its auxiliary loss to the
optimiser. `ActorCriticEncoder._forward` returns only `ENCODER_OUT` and discards
every other key its inner encoders produced, so an encoder cannot simply return
a second term. The chain is: `MoEFeedForward` returns `(output, stats)`, the
block passes the tuple through, the encoder stages it, `CDAPPOTorchRLModule`
moves it into `fwd_out` — the one channel from a forward pass to the loss — and
`CDAPPOTorchLearner` adds `aux_loss_coeff * aux` to PPO's total.

The staging is taken, not read: `take_moe_stats` clears as it returns. A stale
auxiliary loss silently added to a later batch's gradient would be invisible;
getting `None` because a link broke is not.

Both the module and the learner are wired unconditionally rather than only for
this encoder. They are exactly their base classes when no stats exist, which is
every other encoder, so this is one code path instead of a branch.

Per-expert routing fractions are logged as `moe_max_expert_share` and
`moe_min_expert_share`. This is not decoration: a collapsed mixture and a
healthy one produce identical losses and identical throughput, and differ only
in those numbers. Given a 168-float observation and a small league, the honest
prior is that the experts specialise weakly — the metric is what makes that
finding falsifiable rather than assumed either way.

One test-harness bug surfaced here and is worth recording, because it was the
kind that makes a test pass while testing nothing: both suites' `build_module`
helpers overwrote `module_class` with the stock `DefaultPPOTorchRLModule`, which
had been correct when every spec left it `None`. Once custom encoders set their
own it silently swapped `CDAPPOTorchRLModule` back out, taking the auxiliary
loss with it. They now only fill it in when the spec left it unset.

### 28.8 Making the comparison mean something

Three additions aimed at the failure where a run compares architectures and
actually measures something else.

**Per-encoder `lr` and `vf_share_layers`.** Both `ppo` defaults were chosen for
the MLP. `lr = 5e-05` was tuned for a 2x256 tanh net, and holding an attention
stack to it measures the learning rate; `vf_share_layers: false` costs an MLP
little and doubles a transformer. Either may now be set in any encoder's spec
block, overriding the group for that encoder only. They are accepted everywhere
and consumed centrally, so no encoder has to know about them, and absent means
inherit — a null would be indistinguishable from a value nobody chose.

**Parameter counts at startup.** Each trainable module logs its own. At the
shipped settings the alternatives run 3-6.5x the MLP (225k, 672k, 799k, 1.46M),
which is the difference between "this architecture is better" and "this
architecture had six times the parameters". RLlib already reports sampling
throughput per iteration, which is the other half.

**A comparison protocol**, written down in [18](18_configuration.md) §5.5: fix
the seed and use several, one run per architecture rather than a resume, re-tune
the learning rate or say you didn't, and read the parameter counts.

### 28.9 Checkpoint round-trip for a custom encoder

`Algorithm.from_checkpoint` rebuilds from the config stored in the checkpoint,
so a custom encoder's module class, catalog class and spec all have to survive
serialisation and re-import. The unit suite's `get_state` / `set_state` cannot
show that — it never leaves the process and both ends were built by the same
code path — so there is now an integration test that saves and restores for
real.

Writing it surfaced a wrong assumption worth recording. The first version
compared every parameter on the EnvRunner and failed on
`encoder.critic_encoder`. That is correct behaviour, not a bug:
`get_non_inference_attributes` marks `vf` and `encoder.critic_encoder` as
training-only, so they are never synced out and each runner's copy keeps its own
random initialisation. The authoritative weights are the Learner's, which is
what the checkpoint persists and what the test now compares; the EnvRunner is
checked for the actor-side tensors only, which is what actually acts in the
environment.

### 28.10 Review pass

Three findings from a review of the five commits above, all of the same shape:
something silently doing the wrong thing where this codebase's rule is that a
bad configuration raises.

**A token is now `max(book_rows, extra_dim)` channels wide**, not `book_rows`.
The global token carrying the market-level scalars was right-padded to
`book_rows` and truncated to fit, so a scalar past the fourth was dropped with
no error. Unreachable at the shipped layout — 4 book fields against 2 scalars —
but `extra_dim` is a `tunable_constants.json` knob whose own note anticipates
more market features being added. The failure it would have produced is the
nastiest kind for this particular change: the dropped feature would still reach
`mlp`, which does not tokenise, so the architectures would have been compared on
different observations with nothing anywhere to say so.

**An `mlp` block in `encoder_specs` is validated rather than ignored.** `mlp`
returned from `build_trainable_module_spec` before any spec validation, so a
block written for it was accepted and had no effect. Validation now happens
before the branch, which also means `mlp` honours the two common keys (`lr`,
`vf_share_layers`) like every other encoder instead of dropping them.

**`model_config_get` has one definition.** Reading a spec's `model_config` with
`getattr` is wrong once `add_module` has normalised it to a dict — that was the
bug in 28.3 — and `policy_handler`'s log line still had the same pattern. It was
not reachable there (the spec is a dataclass at that point, and it is only a log
line), but the helper now lives in the encoders package with both callers
sharing it, so the pattern cannot be reintroduced by copying a call site.

Also worth recording, since 28.2 claimed more than it should have: the `mlp`
*module* is byte-for-byte what it was, but 28.7 set `learner_class` for every
run, `mlp` included. `CDAPPOTorchLearner` is exactly `PPOTorchLearner` when no
auxiliary loss exists, so the loss is unchanged — but "bit-identical" was true
of the module spec, not of every field of the algorithm config.

### 28.11 The MoE auxiliary loss is averaged, not summed

`aux_loss_coeff` did not mean a fixed thing. The load-balancing term was summed
over every MoE block, and both the actor's and the critic's blocks route
independently, so at `num_layers: 2` with the shipped `vf_share_layers: false`
four feed-forwards contributed: the aux loss read ~8.6 where a single block's
floor is `top_k` = 2. Flipping `vf_share_layers` halved it to ~4.2; doubling
`num_layers` would have doubled it again.

Nothing about that is incorrect - summing per layer is what Switch Transformer
does - but it makes the coefficient depth-dependent. Two consequences, both
silent: a coefficient tuned at one depth applies different balancing pressure at
another, and comparing two MoE configs of different depths confounds depth with
how hard the gate is being pushed. That second one is the same confound the
per-encoder `lr` override was added to remove in 28.8, so it had no business
surviving in the encoder that override was written alongside.

`_collect` now averages. The floor is `top_k` in every configuration, and the
measured value sits at ~2.1 across `num_layers` 1, 2 and 4 with
`vf_share_layers` either way - pinned by
`test_aux_loss_does_not_scale_with_the_stack`, which is parametrised over all
six combinations.

This changes what a given `aux_loss_coeff` does. Nothing has been trained with
the old behaviour, so there is nothing to migrate; if there had been, the
equivalent old coefficient is this one divided by the block count.

### 28.12 The existing docs caught up

28.1-28.11 documented the *new* subsystem thoroughly and left the docs describing
the old world untouched. An audit found four places still describing a
single-architecture codebase.

**[10](10_testing.md) was wrong by 172 tests and three files.** It claimed "510
tests: 474 unit + 36 integration" in both the run command and its mind map, when
the suite is 682 (623 + 59). Worse, its stated purpose is "every test file, what
each case pins down", and the three encoder suites were absent entirely. They now
have a §6.4 in the same per-file, per-class style, and every count in the file
inventory was re-verified against `--collect-only` rather than trusted.

Two of those tests were worth describing rather than just counting, because they
exist for bugs a unit test could not have reached:
`test_the_fingerprint_survives_a_champion_snapshot` (the `add_module`
dict-normalisation that silently disabled the restore check from the first
champion onward) and the recurrent class (selecting `lstm` broke the *info dict*,
not the model).

**[02](02_architecture.md) still said the trainable modules use the default PPO
module "with `fcnet_hiddens=[256,256]`, `tanh`".** True only for `mlp` now. The
package tree had been updated in 28.1 and this sentence four hundred lines away
had not - the usual way a doc goes stale.

**[12](12_perspective_rl_researcher.md)'s "unnormalised observations into a `tanh`
MLP" finding is now partially mitigated**, and says so. It stands unchanged for
`mlp`, which is still the default and still has nothing in front of it; every
other encoder LayerNorms after its input projection. The finding's own table
(sqrt size to 47.01 against normalised price 0.40) and the measurement taken while
building the transformer (channel stds `[1.27, 8.17, 0.046, 9.52]`; 47% of
attention mass on one token) are two independent measurements of one problem, and
the note says the source fix that finding asks for would still be better than
every encoder compensating for it.

A new gap is recorded in [10](10_testing.md) §8: the suite proves every encoder
builds, trains for an iteration and checkpoints - mechanics, not merit. Nothing
runs long enough to say whether any of them beats the MLP, which is the question
the whole group exists to answer.

---

## 29. The reward stops fighting the learner

Three of the four blocking findings were one arithmetic problem wearing three hats: the reward was
denominated in dollars of NAV. See [07 §2.1 and §4](07_reward_function.md).

### 29.1 Rewards are a fraction of starting capital (S1-1)

`set_reward` divides every NAV-derived quantity by `trader.acc.init_nav`. Value targets are now
O(1), so PPO's `vf_clip_param` — RLlib's default 10.0, set nowhere in this repo — stops binding.
It had been clamping a value loss of ~1.3e7 to a flat constant, which has zero derivative: the
critic received **no gradient at all** and `vf_explained_var` sat at ~9e-05 while `total_loss`
looked small and stable because 10.0 of it never moved.

`acc.init_nav` rather than the configured `init_cash`: the account already records what the trader
actually started with, so the scale cannot drift from the ledger it normalises. A second copy of
that number is how S1-4 happened.

`integration/test_progress_and_vf.py` had pinned this as a **strict xfail**, with a note saying
that fixing S1-1 would make it XPASS and that the marker should then be deleted. That is exactly
what happened, on the first real run after the change. It is now a live regression guard.

### 29.2 Drawdown is charged on the signed change, not the level (S2-1)

`max_nav` never decreases within an episode, so charging the level billed one early loss on every
one of the remaining ~4,000 steps — even to an agent that never traded again — and the total scaled
with episode length, making `max_step` a hidden risk-aversion knob.

The fix is the *signed* change, and the sign is the interesting part. Charging only newly opened
drawdown — `max(0, Δ)`, which is what doc/15 and doc/12 had both recommended — bills `nav_term` a
second time on every losing step below the peak and refunds nothing on recovery, so a round trip
costs `drawdown_penalty × X`. That is an asymmetric loss multiplier by another name, and it would
have left S1-3 half-open while looking like a fix for S2-1. Signed, the charges telescope to
`-drawdown_penalty × final_drawdown` over an episode regardless of path.

`trader.acc.drawdown` is now load-bearing twice — the recorded diagnostic *and* the next step's
`previous_drawdown` — and carries a comment saying so, because dropping it would silently restore
the level penalty.

### 29.3 The market is zero-sum again (S1-3)

`loss_multiplier` 1.5 → **1.0**. Total NAV is conserved exactly, so any multiplier above 1 makes
the summed reward negative even though the summed NAV change is zero — which made passing dominant
for every agent and predicted empty-market collapse.

| 4 agents × 300 steps | before | after |
|---|---|---|
| all agents pass | `0.0` | `0.0` |
| random trading | **−591,027** | **−0.0104** |

Measured over 1,000 steps, `nav_term` now sums to **exactly 0.000000** across agents: the zero-sum
property is visible in the reward, not only in the ledger.

### 29.4 The micro-penalties mean something again (S2-3)

They were 0.1 and 0.05 against per-step NAV moves of ±10⁴ — five orders of magnitude too small to
express any of the three economic objectives they encoded. Now in the same units as everything
else, and calibrated against measurement rather than chosen: over 8,000 random-agent steps, 37% of
steps move NAV at all and one that does moves it by a median 1.9e-03 of starting capital, so the
penalties sit at 0.5–1% of that. `passive_bonus` equals `trade_penalty`, making a passive fill
net-free while an aggressive one costs 0.2 bps — "capture spread" expressed as a price.

Charging real maker/taker fees through NAV rather than through the reward remains open.

### 29.5 What this does not fix

Passing still scores exactly zero, and that is correct: in a zero-sum market no reward can make
trading positive-sum on average. What changed is that the residual friction is ~0.5% of a typical
NAV move rather than dominating it, so trading is no longer dominated for an agent with an edge.
S1-2 — no private state in the observation — is untouched and is the next blocker.

---

## 30. The observation stops hiding the agent from itself

S1-2: every agent received the byte-identical public book vector, while the reward is
`f(nav, prev_nav, max_nav, ...)`. An agent long 100 lots and one short 100 lots saw the same input
and needed opposite actions — which a policy, being a function of its observation, cannot do. See
[05 §1.0](05_observation_space.md).

### 30.1 A per-agent private block

The observation is now `[ n_hist x snapshot | private ]`, 4x42 + 9 = **177 floats**. The book
prefix is still shared and computed once per step; only the tail differs.
`State_Helper.PRIVATE_FIELDS` names its nine entries in order and is the single definition of the
layout — `__init__` checks its length against `private_dim` from `tunable_constants.json`, on the
same rule `book_rows` already followed.

Every field is normalised by the trader's own `init_nav` or is already a ratio. That is not
cosmetic: the block shares a vector, and a `tanh` MLP, with the normalised book, so an unbounded
private field would saturate it exactly as the raw sizes do (S2-2).

`drawdown` is the entry that could not have been supplied any other way. The reward's drawdown
term depends on `max_nav`, a path functional over the whole episode, so no amount of recurrence
could have recovered it from a stream that never showed it.

### 30.2 The private block is not tokenised with the book

`tokenize` builds tokens `max(book_rows, extra_dim)` channels wide. Folding `private_dim` into that
width would take every book token from 4 channels to 9 and right-pad each with five zeros —
attention over padding on every level of every snapshot, to carry nine numbers belonging to none of
them.

So `split_private` splits before tokenisation, `tokenize` never sees the tail, and
`blocks.PrivateToken` projects it into a single extra token. Every tokenising encoder uses that one
class rather than its own copy: two architectures reading private state through differently-shaped
heads would differ by the head as much as by the architecture. The token deliberately receives no
positional embedding — the two axes are time and book level, and the agent's own state belongs to
neither.

`mlp` needed no change at all; it sees a wider flat vector.

### 30.3 `obs[-SNAPSHOT_DIM:]` is now wrong everywhere

The newest book frame no longer ends where the vector does. Slicing off the end returns the private
block plus a truncated snapshot — an array of exactly the right *shape* with every field
misaligned, which is the same failure `[-40:]` produced before `EXTRA_DIM` existed.

`ObsLayout.book_flat_dim` and `split_private` exist so the correct slice has a name. Four test
files and the probe harness held the old assumption; `from_obs_space` refusing a width that is not
`private_dim` plus a whole number of snapshots is what surfaced all of them at once, rather than
letting them reshape into garbage.

### 30.4 What is still missing

Own resting orders and agent identity are not in the block. Resting orders are the larger gap:
`modify` and `cancel` remain partly blind, because an agent can see its escrowed cash but not which
orders that cash is committed to.

---

## 31. A JEPA encoder, added without touching any of the others

`encoder_type: "jepa"` is a transformer that also trains a self-supervised objective: mask part of
the book, predict the masked part's *representation* from the rest, and score that against a
slowly-updated copy of the encoder itself. Nothing reconstructs the input. See
[22 4.2](22_jepa_integration.md) and [18 5.4](18_configuration.md).

### 31.1 Why latent prediction rather than reconstruction

The measured per-channel standard deviations of a `both` token
`[bid_price, bid_size, ask_price, ask_size]` are `[1.27, 8.17, 0.046, 9.52]`. The size channels are
`sqrt(volume)` and run some 200x the ask-price channel, so a squared-error loss in *input* space is
dominated by queue-size jitter - the least predictable and least economically meaningful quantity
in the observation. Predicting in representation space removes that structurally: the target comes
from an encoder that is itself being trained, so anything genuinely unpredictable is free to drop
out of the representation and the loss stops paying attention to it.

### 31.2 Added without editing a single existing encoder

The requirement was that `mlp`, `transformer`, `lstm` and `moe_transformer` keep behaving exactly
as they did. Two design choices follow from it, and both differ from what doc/22 4.2 originally
proposed:

- **The aux-loss seam was not generalised.** Renaming `moe_learner` into a shared seam is the
  better design in the abstract - two consumers is usually when that pays - but it edits code on
  every custom encoder's path. `JEPARLModule` and `CDAJEPALearner` *subclass* the MoE ones instead,
  so `CDAJEPALearner` still adds the MoE term and a league mixing the two works.
- **The encoder composes rather than subclasses.** Subclassing `TorchTransformerEncoder` would have
  needed an `_encode_tokens()` hook extracted from the class `moe_transformer` inherits. Instead
  `jepa.py` imports `tokenize`, `positional_index`, `TransformerBlock`, `AttentionPool` and
  `PrivateToken` as they stand and duplicates ~15 lines of the forward sequence. That duplication
  is the price of the isolation, paid deliberately.

`@register` gained optional `module_class_path` and `learner_class_path`, resolved lazily because
those classes live in `train/model/`, which imports the encoder package. Nothing else declares
either, so every previously registered encoder resolves to exactly the classes it did before.

Eight files were required to stay untouched and did:
`transformer.py`, `moe_transformer.py`, `lstm.py`, `token_embed.py`, `moe.py`, `blocks.py`,
`tokenize.py`, `moe_learner.py`. `TestOtherEncodersAreUnaffectedByJEPA` asserts the same claim from
the registry side.

Exactly one existing test changed. `test_non_inference_attributes_contract` asserted the literal
list `["vf", "encoder.critic_encoder"]` for every encoder; it now asserts that list as a *prefix*
and requires every encoder except `jepa` to add nothing to it. A fixed list would make adding any
encoder with training-only submodules look like a regression in all the others.

### 31.3 The policy never sees a mask

The policy latent is computed from the **unmasked** observation - the agent acts on everything it
was given - and the objective runs in train mode only. Inference therefore costs one trunk pass,
the same as `transformer`; a training step costs two plus the target's. That matters beyond
throughput: mask sampling is stochastic, and PPO's ratio compares a log-prob recorded during
rollout against one recomputed on the learner, so anything stochastic on the inference path becomes
noise in the ratio rather than an error.

### 31.4 Watch `jepa_latent_std`

This is the `moe_max_expert_share` trap, and worse. A collapsed JEPA maps every observation to the
same latent, which makes the prediction *perfect*: its loss goes to **zero**, which reads as
success, and throughput is unchanged. `jepa_latent_std` goes to zero at the same moment and is the
only thing separating the two; it should sit near 1.0, the scale LayerNormed targets already have.
`jepa_offdiag_cov` catches the slower variant where variance holds up but the dimensions become
redundant, and `variance_coeff` weights a VICReg-style hinge that pushes back once either starts.

Anti-collapse rests on the asymmetry: the target trunk moves only by EMA, never by gradient, so the
predictor is chasing a target that keeps moving - which a constant encoder cannot satisfy.

### 31.5 What the probe says, and what it does not

Scored against `mlp` and `transformer` on the reward-free targets, `jepa` is competitive and wins
nothing decisively. That is the expected reading rather than a disappointment: the probe scores
encoders **untrained**, so it measures JEPA's *architecture* - essentially the transformer's - and
not its *objective*, which has had no chance to train. Scoring the objective needs `--checkpoint`
after a real run, or the offline pretraining of doc/22 4.4.

---

## 32. An encoder can be taught before a policy exists

`train/pretrain/` trains a JEPA encoder's self-supervised objective on observations alone - no
reward, no policy, no opponents - and writes weights a training run starts from. See
[24_pretraining.md](23_probe_harness.md#part-2-offline-jepa-pretraining).

### 32.1 Almost entirely reuse

Nothing in it reads a Parquet file or steps an env. `train/probe/corpus.py` already reads both
sources, deduplicates the per-agent copies, marks episode boundaries and validates widths;
`probe.probe.split_masks` already splits by episode; `probe.features.build_module` already builds
the module *training* would build. What was added is the optimiser, the checkpoint format and the
guard on it.

Building the whole `RLModuleSpec` and training the encoder inside it - rather than instantiating a
`TorchJEPAEncoder` directly - is what makes the pretrained architecture provably the one training
will use. The pi and vf heads are built and never touched.

### 32.2 The fingerprint, and one definition of it

A checkpoint holds `encoder.pt`, `encoder_fingerprint.json` and `rl_module/`. The fingerprint is
the point of the format: `train.py` already refuses a restore whose `encoder_type` or
`encoder_spec` differs from the checkpoint's, because the weights are that architecture's weights,
and pretrained weights need the same guard.

`encoders.encoder_fingerprint` is now the single definition, called by both
`train._encoder_fingerprint` and the pretrainer, so the two cannot drift. That function exists at
all because a `getattr`-only read once reported the `mlp` default from the first champion onward,
silently disabling the structural check for a whole run.

The check runs at *spec-build* time, before the path reaches any encoder, so a mismatch names the
architectures rather than surfacing as a shape error on some env runner.

### 32.3 Not `RLModuleSpec.load_state_path`

There is a field that looks made for carrying a pretrained path. In RLlib 2.56 it is stored, merged
and copied, and never read back - setting it would have silently done nothing, which is the same
dead-config-key shape as `OrderBook`'s `tick_size`.

The path rides on the model config instead, and `TorchJEPAEncoder.__init__` loads its own weights,
so every process that builds an encoder loads them itself with no state to synchronise. The load is
last in `__init__`, so anything explicit afterwards wins - which is what makes it safe on the two
paths that would otherwise surprise: a champion snapshot constructs the encoder and then
`set_state`s trained weights over it, and a restored run does the same with its checkpoint.

`mlp` refuses a pretrained encoder outright, having no objective that could have produced one.

### 32.4 Watch latent_std, not the loss

The report carries the training loss, a validation loss split by episode, and `latent_std`. Only the
last is load-bearing: a collapsed JEPA maps every observation to one vector, which makes its
prediction *perfect* - the loss goes to zero and reads as success. `PretrainReport.collapsed`
detects it and the CLI exits non-zero rather than leaving a flattering number beside unusable
weights.

### 32.5 The first measurement

`--pretrained` was added to the probe so the same architecture appears twice in one report, on
identical rows with an identical split. On a 150-step run over 4 random-agent episodes the result is
directional rather than uniform:

| target | untrained | pretrained |
|---|---|---|
| `spread_change` h=1 | -0.0094 | **+0.0165** |
| `imbalance_change` h=20 | -0.3529 | **+0.1090** |
| `realized_vol` h=5 | +0.1292 | **-0.4961** |

It won on the structural targets and lost on the temporal one, which is what `mask_axis: level`
should do - level masking only ever asks what depth is consistent with the rest of the book, so
nothing in the objective preserves temporal structure in the latent. The obvious next experiment is
`mask_axis: time`. This is a smoke-sized budget and establishes that the mechanism works and its
effect is legible, not that pretraining pays at scale.

---

## 33. An action-conditioned world model

`world_model: true` in the `jepa` spec block adds a second self-supervised term:
`z_hat_t+1 = P(z_t, a_t)`, the next observation's latent predicted from this one's plus the action
taken, scored against the EMA target encoder's view of `o_t+1`. See
[22 4.3](22_jepa_integration.md) and [18 5.4](18_configuration.md).

What it learns is the **latent market impact of an order** - how the book responds to a market
order versus a passive quote versus a cancel. That is a first-class microstructure quantity, and
this environment generates it endogenously, which is exactly the setting [01](01_overview.md) 1.3
describes.

### 33.1 The connector is attached only for it

PPO's train batch carries no `Columns.NEXT_OBS`. RLlib ships
`AddNextObservationsFromEpisodesToTrainBatch`, and `train.py` attaches it through
`encoders.needs_next_obs` - true only for a `jepa` encoder with `world_model` on. Attaching it
unconditionally would put an observation-sized tensor per row into every other architecture's train
batch, for a column none of them reads.

The connector fills each episode's next observations from that episode, so the boundary needs no
masking: the last step of an episode takes that episode's final observation, never the next
episode's reset.

### 33.2 Absent is not an error

The encoder reads `NEXT_OBS` and `ACTIONS` off the batch it is already handed, and returns no
world-model term when either is missing. That is every path except the connector-fed training one -
`compute_values`, a manual forward, a test that built a batch by hand - and raising on a key PPO
never promised would have broken all of them.

### 33.3 Two economies in the implementation

The prediction reuses the trunk output already computed for the policy latent, so the term costs
one extra *target* pass rather than two more.

Its target is mean-pooled rather than run through `self.pool`. The pool is trained by the policy
gradient, so putting it inside the target path would make the world model's target move for reasons
that have nothing to do with the market.

### 33.4 The floor is not underfitting

`z_t+1` depends on every agent's action and the predictor conditions on one of them, so it is
fitting a conditional expectation over the opponents. Its loss has a non-zero floor. That is
interesting rather than wrong - it is an opponent model - and tuning the floor away would mean
overfitting to noise. Both the config note and the code say so, because a loss that will not reach
zero invites exactly that.

### 33.5 Still not included: the intrinsic reward

The predictor's error would make a curiosity signal, and RLlib ships the connector pattern for it.
It stays out, for the reasons doc/22 4.3 records - chiefly that it would destroy Phase 1's control
(you could no longer tell whether the reward fix worked or curiosity was papering over it) and that
it would invert champion selection, since an agent with a *better* world model earns *less*
intrinsic reward.

---

## 34. Review of sections 29-33, and what it found

Seven defects, all of which built, trained and reported plausible numbers.

### 34.1 An inference-only `jepa` module could not be built

Champions are inference-only copies, so a `jepa` league failed at its first
snapshot. Two causes stacked:

`JEPARLModule.get_non_inference_attributes` read `self.encoder` unguarded, and
RLlib calls that method from `TorchRLModule.__init__` - *before* `setup()` has
created the encoder. `RLModuleSpec.build` catches `AttributeError` in order to
fall back to a deprecated constructor, so the real error was swallowed and
resurfaced as a confusing complaint about `RLModuleConfig`.

Underneath it, RLlib's own stripping loop mishandles a dotted path whose target
actually exists: it traverses to the leaf and then calls `delattr` on the
**module** rather than on the leaf's parent. PPO's own `encoder.critic_encoder`
escapes only because inference-only setup never creates it, so the loop's
"absent, skip" branch runs first. `JEPARLModule.setup` now deletes the
training-only submodules itself, which makes them absent by that same route; the
dotted paths stay in `get_non_inference_attributes`, where `get_state` still
needs them to filter the state dict and handles dots correctly.

An inference-only `jepa` module is now 339K parameters against 1.42M.

### 34.2 A `time` mask could hide the whole sequence

The clamp was against `n_hist - 1`, which bounds *snapshots* rather than tokens.
At `n_hist: 1` - a value the `lstm` block explicitly recommends - it masked
every token, leaving the context encoder no input while the objective went on
reporting a loss. Both structural branches now check the token count, and a
tokenisation that yields a single token is refused at construction, since one
token cannot be both hidden and visible.

### 34.3 `time_left` was off by one step

`step()` increments `t_step` *after* `set_step_outputs` builds the observations,
so reading it raw made the reset observation and the one after the first step
both report 1.0, and the terminal observation report `1/max_step` remaining
rather than 0. `set_private_state` now takes the completed-step count, and
`reset` passes 0.

### 34.4 The critic ran the objective and it was thrown away

`vf_share_layers` is false by default, so the critic gets its own encoder - and
`_jepa_sub_encoder` only ever collects the actor's stats, to avoid
double-counting the term. The critic's copy therefore ran a mask pass, a target
pass, the predictor and the world model on every training forward, had all of it
discarded, and retained the autograd graph in `_jepa_stats` until the next
forward overwrote it. `JEPARLModule.setup` now switches `objective_enabled` off
on the branch whose stats are not collected.

### 34.5 The Parquet reader's premise had been invalidated by section 30

`from_parquet` deduplicated on `(episode_id, step)` because every agent received
the byte-identical observation - which is precisely what the private block
removed. The deduplication kept working and silently discarded N-1 agents'
private state.

One row per step is still the right default, for a reason that outlived the
original: every target is a public book quantity, so N agents at one step carry
N identical targets over a shared book prefix, and keeping them all would put
near-identical rows across the held-out split. But that is now a *choice* rather
than a lossless collapse, the docstring says so, and `per_agent=True` keeps
every row for pretraining, where the private block is part of what the objective
encodes.

### 34.6 Validation EMA-stepped the target encoder

The objective only exists in train mode, so the pretrainer evaluates it in train
mode under `no_grad`. The EMA update fired there too, moving the target with no
corresponding update to the online trunk - making the saved weights a function
of `log_every` and the validation split size. The update is now gated on
`torch.is_grad_enabled()`.

### 34.7 `world_model` was not declared training-only

It computes an auxiliary loss and is never read on the inference path, so an
inference-only copy carried it. Added to `_TRAINING_ONLY` - and declared only
when it exists, since it is an attribute set to None when off and `hasattr`
alone would have declared a submodule that `setup` would then try to delete.

### 34.8 One thing the review got wrong

It attributed 34.1 solely to the nested-`delattr` mechanism. That is real and is
the *second* failure, but the first is the unguarded `self.encoder` read, and
fixing only the mechanism the review named would have left the module still
unbuildable. Worth recording because the finding was correct while its stated
cause was not - the reproduction is what separated them.


---

## 35. An audit of the plan's own checklist

The review in §34 read the code. This one read the *plan* against the repository
and asked which of its stated gates were actually discharged. Every finding is a
documentation defect rather than a code defect, which is exactly the category a
code review does not catch.

### 35.1 Four test counts in `10` were wrong

`test_encoder_registry.py` (38, now 45), `test_probe.py` (43, actually 45),
`integration/test_probe_harness.py` (25, actually 28), and the JEPA section (30,
actually 42 across three classes). The per-file table's rows summed to 751 and
109 against stated totals of 752 and 112, which is what made them findable: the
totals had been updated and the rows they are a sum of had not.

`TestJEPAReviewRegressions` - the 18 tests §34 added - was not documented at all.
It is now `10` §6.4.4.

### 35.2 `10` still described the critic guard as an xfail

Three places: the §6.2.2 heading, its table row, and the §8 gaps table. §29.1
records that the marker was deleted when S1-1 was fixed and the assertion went
live; the testing document was never brought along, so it described a suite that
records a frozen critic rather than one that catches it.

The §8 row on encoder learning was stale in a subtler way. It said the strong
question "still needs S1-1 and S1-3 fixed". Both are fixed. What actually
remains is that **no multi-seed training comparison has been run** - the protocol
in `18` §5.5 is unexecuted for every architecture, `jepa` included. The gap did
not close; its reason changed, and the row now says which.

### 35.3 `23` still called the deduplication load-bearing

The same defect §34.5 found in the code, left behind in the document. Its section
argued from "every agent receives the byte-identical public book vector", which
§30 made false. Rewritten to say what the row selection now does, why the default
is still right for public-book targets, and what `per_agent=True` buys and does
not buy.

### 35.4 The `private_dim` guard was relied on and never confirmed

The plan flagged it as a risk: `n_hist` is in `STRUCTURAL_CONFIG_KEYS` and
`private_dim` is not, so the only thing between a changed value and a silently
misread checkpoint is `ObsLayout.from_obs_space` failing to divide. Confirmed by
measurement, and now pinned by `TestPrivateDimIsGuardedByArithmeticAlone`:

| `private_dim` against a saved 177-float space | Result |
|---|---|
| 9 (unchanged) | builds, `n_hist=4` |
| 6, 8, 10, 12 | **raises** - remainder against a 42-float snapshot |
| 51 | **builds silently as `n_hist=3`** |

The guard holds for every change anyone would make by hand. Its blind spot is a
change of exactly `snapshot_dim`, which leaves no remainder and is read as one
fewer snapshot plus a larger tail. Pinned as a known property rather than fixed:
closing it means adding `private_dim` to `STRUCTURAL_CONFIG_KEYS`, and the case
is off by 42.

### 35.5 What is genuinely still open

Not defects - work the plan scoped and this branch did not do:

| Item | State |
|---|---|
| Multi-seed encoder comparison (`18` §5.5) | **Unexecuted.** The largest gap. No claim that any encoder trades better than another is supported by anything here |
| World-model loss curve | Mechanics are tested; §33.4 argues the floor from first principles. No measured curve is recorded |
| JEPA pretraining at scale | §32.5 is a 150-step smoke measurement, explicitly not evidence that pretraining pays |
| Own resting orders in the private block | §30.4. The larger half of what S1-2 left |
| Maker/taker fees through NAV | §29.4 |
| `12` §9 items 5-10, 12-14 | Untouched by this branch |

---

## 36. Documents that had started arguing with themselves

§35 audited the plan against the repository. This pass audited the *documents*
against the code, and found one real bug and a set of claims that had gone
false when the code beneath them changed. The pattern worth naming: none of
these were in the sections describing the new work, which were written last and
are correct. They were in the older sections that the new work invalidated
without touching.

### 36.1 `visualize_orderbook` plotted private state as ask sizes

The one code defect. It read the newest book snapshot as
`np.asarray(obs)[-SNAPSHOT_DIM:]`, which was right until §30 appended a 9-float
private block and moved the end of the vector:

```
obs width: 177   SNAPSHOT_DIM: 42   n_hist: 4
correct newest snapshot at [126:168]
buggy slice at            [135:177]        offset: 9 floats

plotted as "ask sizes":
   correct : [-0. -0. -0. -0. -0. -0. -0. -0. -0. -0.]
   buggy   : [-0. -4.554 -0. -0. -0. -1. -0. -1. -0. -0.]
```

That `-4.554` is a private float - a position or a cash balance - charted as
depth. Nothing raises: every index resolves, every sum is a float, the plot
renders. `05` §1 warns about this exact slice in prose and §9 even lists this
file as a consumer that reads from the end; the env, the tests and the probe
were all updated for the new layout and this file was missed.

It survived because **nothing in `visualize/` had a single test**. The fix is a
`_newest_snapshot` helper that slices against `n_hist * SNAPSHOT_DIM`, derives
`n_hist` from the vector rather than assuming it, and raises on a width it
cannot decompose - the same contract `ObsLayout.from_obs_space` holds on the
model side. `test_visualize_orderbook.py` (12 tests) pins it, including a
sentinel test that fails if the old slice is restored.

### 36.2 `--per-agent` was documented and unreachable

§34.5 added `per_agent` to `from_parquet` and both `10` and `23` presented it as
the remedy for the dropped private state. It was on no command line, so the
remedy could not be taken. Now a probe flag.

### 36.3 Two documents contradicted themselves

`07` §2.1 said "**The reward is zero-sum when NAV is**". Twenty lines later a
blockquote said "**The reward is not zero-sum.**" Both were written honestly -
the second predates §29 - and together they say nothing. Rewritten to the
distinction that actually holds: `nav_term` sums to exactly zero, the four
shaping terms do not, and the comparability caveat survives at ~0.5-1% of a NAV
move rather than 2.4x it. The flowchart below it was pre-§29 in three separate
ways: `x loss_multiplier (1.5)`, a drawdown term fed the *level*, and no
`init_nav` division anywhere - which is to say it drew the formula §29 replaced.

`05` §1 documented the private block as shipped while §7's mindmap and §7.7
still called "no private state" the single biggest flaw, and §8 said time
remaining "is missing and cheap... the agent cannot currently condition on it" -
`time_left` is `PRIVATE_FIELDS[8]`.

### 36.4 `12` was six sections of present-tense description of fixed defects

§2, §3.1, §3.3, §3.4, §3.5 and §4 all described live blockers, while §9's agenda
table in the same document marked those same items **done**. The analysis is
kept - it is the record of *why* each mattered, and it is correct as history -
under a status banner in the convention §3.6 and §5.6 already used.

§3.4 needed more than a banner. Its recommended patch is
`max(0.0, new_dd - prev_dd)`, the clipped form §29.2 rejected on the evidence
that it is an asymmetric loss multiplier in disguise. A reader following that
advice would reintroduce the bias §3.1 is about, so the correction sits with the
code block rather than only in the banner.

### 36.5 The rest

`02` §2.6 listed the reward coefficients as `0.1 / 0.05 / 0.2 / 0.1 / 1.5` -
the pre-§29 values, including the `1.5` that made passivity dominant, in the
table a reader tunes from. `15`'s mindmap and sequencing list still showed
S1-1/S1-2/S1-3/S2-1/S2-3 and items 1/3/5 as open though its own body marked each
fixed; item 2 was split, because the `vf_explained_var` half is done and
`grad_clip` is genuinely still unset. S4-16 described a test that no longer
exists. `01` cited `02` §6 where every other reference uses §2.x. Four documents
still gave the observation as 168 floats.

`22` §3 - the "read this before §4" gate - still named S1-1, S1-2 and S1-3 as
prerequisites for the JEPA proposals, all three of which are fixed. Its two
blocking caveats now carry status banners: §3.1's gate is open and unwalked (the
multi-seed comparison is what would walk it), and §3.2 is collected except for
resting orders. `15`'s S1-1/S1-2/S1-3/S2-1/S2-3 headings said `[verified]` while
their bodies said Fixed; they now say `[verified, fixed]` in the convention S1-4
already used.

`16` was deliberately left alone. It carries a banner saying it is a log and not
a status page, and its `(168,)` readings are correct as dated measurements. The
one transcript in `05` §6 is labelled rather than rewritten, for the same
reason.

---

## 37. The 2026-08-30 review pass

A review that re-audited every open item in [15](15_findings_and_recommendations.md) against the
code as it stood, and searched the two areas the register did not cover: the risk layer of the
accounting, and everything added since it was written. It found one blocking defect and four major
ones the register did not contain, each confirmed by running the code. Every S2 in the register is
now closed.

### 37.1 An agent's position was not bounded by its capital (S1-5)

`Trader._order_approved` waived the cash check for the portion of an order reducing the *current*
net position, and nothing netted an order against the trader's **other resting orders** — so N
individually-"closing" orders were each approved against the same lots. Executed: a trader long 10
with `cash = 0` rested ten 10-lot asks across ten price levels, every one approved, and filled into
a **90-lot short with no refusal**. The approval is what bounds risk, so this was the absence of a
position limit rather than a rounding error.

It now nets against the position not already claimed by this trader's own resting orders, excluding
the order an upsert or a modify is about to replace. Nine of the ten are refused and the position
goes flat.

This contradicted the register's own summary, which called the buying-power logic "subtle and
right". That line is amended rather than deleted: the design is sound and the defect was one missing
term in it.

### 37.2 Bankrupt agents kept trading (S2-4)

`set_done` recorded bankruptcy and `set_all_done` then rebuilt the dictionary as all-`False`, so
`terminateds[agent]` was `False` for every agent on every step: the agent kept emitting transitions,
kept accruing reward, and kept resting executable orders in a book it had no capital behind. Its
module return — what champion promotion reads — was then dominated by a constant unrelated to its
policy.

Termination is decided and applied in the same call, which also settles the monotone-`done_set`
worry: an agent goes at the moment its NAV is non-positive, so no later step can terminate a
recovered one.

**The consequence worth recording**, because it was one edit away from being a silent regression:
the NAV conservation check read only the *final* step's `info`, so a terminated agent's NAV vanished
from the total and any episode containing a bankruptcy would have read as a violation — halting a
strict run over an intact ledger. `on_episode_step` carries each agent's last reported NAV forward,
and a test pins that a genuine breach is still caught when an agent terminated.

### 37.3 One participant could set the price everyone was marked at (S2-5)

Self-matching printed to the tape and `mark_to_mkt` marked every account off the last print, so one
self-traded contract re-priced the whole market: a 1-lot self-print moved **1,000 NAV**. It was also
free — `_process_trades` sends a self-trade down a branch that never calls `process_acc`, so neither
trade counter incremented and `trade_penalty` never charged for it.

Both halves were needed. `Trader._prevent_self_match` withdraws the trader's own crossing orders
before they reach the matcher (in `Trader`, not `process_order_list`, because `envs/orderbook/` is
off-limits). But the *resting leg* of a prevented self-cross survives, and with the mark falling
back to a one-sided quote that lone order simply became the mark — the same 1,000 NAV, with no trade
at all. So `mark_price` uses the midpoint only when the book is genuinely two-sided and falls back
to the last trade otherwise. Moving the mark now means posting a better quote somebody else can
lift.

### 37.4 The observation (S2-2, S2-6, S2-7, S2-11)

Four changes, and the vector grows from 177 floats to **193**, so no earlier checkpoint loads.

- **Scales.** Level volumes are `sqrt(V / limit_max_size)`; `log_mid` is centred on the log of the
  geometric mean of the anchor range; `position` divides by a new `position_scale` key rather than
  by `limit_max_size`, which is not a maximum of anything. The size/price standard-deviation ratio
  falls from **220× to 3.7×** and inventory saturates its scale on **0.0%** of agent-steps
  against 13.2%.
- **One normaliser per stack.** The deque holds raw frames and the whole stack is normalised once,
  at emission, by `M_t`. A bid resting at 90 while the midpoint moved 100 → 96 read 0.100 then
  0.063; it now reads 0.0625 in both, with `mid_return` recording the move as −0.04.
- **Trade flow.** The tape loop that iterated, counted and discarded is now `_trade_flow`, and
  `signed_volume` / `log1p_trade_count` / `trade_direction` join the snapshot. `extra_dim` is
  checked against a new `EXTRA_FIELDS` tuple; it was documentation before, so setting it was a
  silent no-op.
- **A cost basis that is still a price.** `_size_decrease` rolls realised P&L into the remaining
  lot's basis — load-bearing on the short side, so it stays — which let `VWAP` go negative and made
  `vwap_vs_mid` report `0.0`, the encoding for *flat*, on **5.0%** of open-position steps.
  `entry_vwap` is the price actually paid; the rolled basis stays as `carrying_vwap`.

### 37.5 The learning stack (S2-9, S2-10, S3-22)

- **The JEPA anti-collapse hinge carried no gradient.** It was computed from `target`, built under
  `torch.no_grad()` by a trunk with `requires_grad_(False)`, so `loss + coeff * penalty` was the
  prediction loss plus a *constant*. Nothing raised, because adding a constant to a tensor that does
  carry a `grad_fn` is legal. The encoder had collapse detection and no collapse prevention, and
  `variance_coeff` was a dead knob that still invalidated checkpoints. The statistics now come from
  the online side.
- **The `lstm` encoder ignored the grid.** Its tokenizer was `tokenize → Linear → LayerNorm → mean`,
  a linear function of the token sum: permuting book levels moved the latent by 1.8e-07. Positional
  embeddings alone do not fix that — under a linear projection and a mean they are an
  input-independent constant, verified at 0.000000 — so a token-wise nonlinearity goes with them.
  The guard is in the every-encoder contract.
- **The encoder fingerprint did not identify the encoder.** It hashed the raw spec, giving both
  false mismatches (a stated default vs an omitted one) and false matches (an omitted key surviving
  an edit to `*_DEFAULTS`). It hashes the merged settings now, and `pretrain`, `save` and
  `verify_fingerprint` share one definition of what `encoder_spec=None` means.

### 37.6 Two documented entry points that did not work (S2-12, S3-21)

`gymnasium.make("continuousDoubleAuction-v0")` — documented in `setup.py`'s own docstring — raised
`TypeError` because only the plural spaces were set. `visualize/` had no `__init__.py`, so no wheel
carried it, while [01](01_overview.md) documents it as an entry point. Both were invisible to every
CI job, because each job constructs what it needs directly.

Both are covered by `test/test_entry_points.py`, and both were additionally verified against a real
wheel installed into a clean venv outside the checkout. **The matching change to the CI packaging
job is not in this branch**: the credential this work was pushed with has no `workflow` scope, so
GitHub refused the update to `.github/workflows/tests.yml`. The job should build the wheel, call
`gymnasium.make`, import `gym_continuousDoubleAuction.visualize`, and fail if
`visualize/run_all.py` is absent from the archive — importing the *package* rather than `run_all`,
which needs matplotlib and, through `visualize_modules → policy_handler`, torch. Until that lands,
these two entry points are guarded by the unit test and by nothing in CI, which is the same blind
spot that let them break.

### 37.7 Documents that had gone stale again

Test counts (`681 passed, 1 xfailed`, `36`, `59`) against the real 863 + 112; the S1-1 xfail still
described as live in two documents, contradicting a third that correctly records its deletion;
[14](14_perspective_ai_engineer.md) §5.1 and §5.3 measuring a tree a quarter the current size, now
carrying the same "original audit" banner §5.4 already had; `168 floats` in five places; "episode
pickles ~10 MB" for what is 34 MB of Parquet; and a `1/num_experts` target for a metric that sums
to `top_k`, stated identically in two notes that would have read a healthy mixture as collapsed.

Dependencies: `pyarrow` is imported directly and was declared nowhere — the exact reasoning that
produced S3-6 — while `scipy` and `tensorboardX` were declared as direct dependencies and are
imported nowhere. `six` was in `install_requires` but missing from `requirements.txt`. The lock file
still carried the removed scikit-learn stack and lacked `GPUtil`; the Docker image still installed
scikit-learn and pinned a numpy floor `requirements.txt` does not use. `setup.py` said `0.1.0` while
`CITATION.cff` and the README said `2.0.0`. The duplicate `CODEOWNER` file, which GitHub never read,
is deleted.

### 37.8 What this pass did not close

`S1-5`'s escrow half: a resting order is escrowed at full notional whether it opens or closes, so a
cash-poor trader closing a position drives `cash` negative while `cash_on_hold` rises by the same
amount. NAV is untouched — it is a reclassification, not a loss — and it is asserted rather than
fixed, because changing it means tracking escrow per order and every partial-fill path in
`Cash_Processor` assumes escrow equals full notional.

Everything in S3 and S4 that was open remains open, including `sys.exit()` in the matching engine
(S3-7), the two degenerate size dimensions (S3-1, S3-2), the level index as a non-stationary
coordinate (S3-15), the league ranking a signal not comparable across roles (S3-12), and the absence
of `entropy_coeff`, `grad_clip`, `gamma` and `lambda_` from the PPO configuration (S3-11, S3-13).
`envs/orderbook/` remains off-limits, which is why S2-5's fix lives in `Trader`.

---

## 38. A pre-existing flake that the merge surfaced

CI on `master` failed immediately after §37 landed:

```
TestMoETransformer::test_aux_loss_does_not_scale_with_the_stack[False-1]
assert 2.5662789344787598 == 2.0 ± 0.5
```

### 38.1 It was not a regression

The obvious reading — the observation layout grew from 177 floats to 193, token
width from 4 to 6, so the input distribution to an untrained MoE gate changed — is
wrong, and it is worth recording *why*, because the measurement points the other
way.

The MoE auxiliary term is a load-balancing loss whose floor is `top_k` at perfectly
uniform routing. Its value on an untrained gate depends on the gate's **random
initialisation**, which nothing in the test seeds. Sampled 1,500 times with the RNG
walking forward exactly as it does inside a pytest process:

| | `1a6996a` (PR #81's base, 177 floats) | after §37 (193 floats) |
|---|---|---|
| pooled mean | 2.149 | 2.142 |
| max observed | **2.694** | 2.541 |
| draws past the 2.5 bound | 4 of 600 | 1 of 1,500 |

So the flake existed at the base, with a maximum *higher* than the value CI actually
failed on. §37 did not introduce it and did not measurably worsen it; CI happened to
draw a tail on the first run after the merge. The rate is worst at `num_layers=1`,
where there are fewest blocks to average over.

### 38.2 The band was the wrong instrument

The test asserted `approx(2.0, abs=0.5)` independently in each of six
(depth, sharing) parametrisations. But its own docstring states the claim as
*invariance*: the term is averaged over MoE blocks rather than summed, so
`aux_loss_coeff` means the same thing at every depth. An absolute band around the
floor is a proxy for that, and a leaky one — under a summed implementation the
`(1, True)` configuration comes out at 2.26, comfortably **inside** the band it was
supposed to police.

It now builds all six configurations from one seed and compares them with each
other: the floor (`>= top_k`), proximity to it (`< 1.5 x top_k`), and the ratio
across the stack (`< 1.25`, against a measured spread of 1.03–1.06). Summing gives a
ratio near 8 and a deepest-configuration value of 17.6, so the replacement is a much
sharper test than the band — and being seeded, it is deterministic. Verified by
swapping `torch.stack(aux_terms).mean()` for `.sum()` in `moe_learner.py`: it fails
and names every configuration's value.

The seeding is done under `torch.random.fork_rng`, so the suite's global stream is
left where it was found — other tests rely on it varying, and silently pinning it
would mask their own nondeterminism rather than fix it.

### 38.3 Scope

Only this one test had the defect. The two neighbouring assertions on the same
quantity are deterministic by construction: one sums the routing fractions, which
equal `top_k` whatever the routing does, and the other zeroes the gate's weights to
force exactly uniform load. No suite-wide seeding fixture was added for that reason.

The unit count moves from 863 to 858: six parametrisations became one test.

---

## 39. A research note on Continual Backprop

[25_continual_backprop.md](25_continual_backprop.md), in the same genre as
[22](22_jepa_integration.md): a design exploration, not a change. No code was added, no
configuration key was introduced, and no run behaves differently.

It asks whether Continual Backprop — backprop plus the continual, utility-ranked reinitialisation
of low-utility hidden units — has anything to offer a league-based self-play trainer, and reaches a
qualified yes with the qualification in a different place than JEPA's. JEPA suited *this
observation* and not *this reward*. Continual Backprop suits *this training regime* — the champion
pool turning over under `max_champions: 8` and `min_iterations_between_champions: 2` makes the
learning problem non-stationary by construction, which is the regime loss of plasticity is a
phenomenon of — and is aimed at a failure **nobody has yet confirmed this system has**. Before the
note, grepping `doc/` for *plasticity*, *dormant* or *dead unit* returned nothing at all.

### 39.1 The structural finding

Every previous extension to the learning stack went through the encoder registry. Continual
Backprop must not, for three reasons the note develops in §2.5:

- `encoder_type: "mlp"` is a deliberate pass-through that never reaches `CDACatalog`, so a
  registry-based mechanism would be unavailable for the shipped default — which is a 2×256 **tanh**
  MLP, the configuration most susceptible to the saturation CBP targets.
- `learner_class_for` fills RLlib's single algorithm-wide Learner slot from the *configured
  encoder*, so a CBP learner registered against an `encoder_type` would be mutually exclusive with
  `jepa` rather than composable with it.
- Resetting Adam's moment estimates for replaced units is part of the algorithm, and only the
  Learner can see the optimiser.

The shape the note proposes instead is a `CBPLearnerMixin` composed over whatever
`learner_class_for` returned, with its per-unit state held on the Learner rather than on the module
— which also keeps it out of champion snapshots by construction, rather than by remembering to
declare it the way `jepa` must via `get_non_inference_attributes`.

### 39.2 What was measured

Two feasibility probes, logged in [16](16_verification_log.md) §16.13. The mixin composes over both
`CDAPPOTorchLearner` and `CDAJEPALearner` with every existing loss term intact, and
`Learner.update` calls `after_gradient_based_update` exactly once per update — which is what lets a
replacement event avoid invalidating PPO's `exp(logp_new - logp_old)` ratio mid-update.

The second probe corrected the note's own first draft. It had repeated the usual claim that zeroing
a replaced unit's outgoing weights makes the replacement *function-preserving*. Measured on
`blocks.feedforward`, only half of that is true: the fresh random incoming weights reach the output
**not at all** (exactly `0.0`), but dropping the old unit's contribution moves the layer by `0.098`
even for the lowest-utility units. Nothing makes that half zero; it is bounded only by selecting
the minimum-utility unit, and on a freshly initialised network that bound is weak because the
utility spread is barely 2×.

### 39.3 What it recommends

Not the algorithm. §4.1 first — plasticity *instrumentation* only: dormant and saturated unit
fractions, effective rank, weight norm, and the CBP utility statistic computed and logged but
**not acted on**. It cannot change a run's trajectory, it is most of the implementation of the real
thing, and it answers the question everything else is blocked on, which is whether this system
loses plasticity at all.

The note is also explicit that CBP must be scored on the [23](23_probe_harness.md) probe rather
than on episode return until S1-3 is fixed: under a reward where passivity is the joint optimum,
preserved plasticity preserves the capacity to learn nothing, and a returns-based comparison would
measure which variant reaches passivity faster.

---

## 40. Continual Backprop, implemented

[25_continual_backprop.md](25_continual_backprop.md) §39 proposed this and recommended measuring
before building. Both halves are now built, off by default; the measurement is still outstanding
and is now the blocking step rather than the code.

Two modules, splitting algorithm from wiring the way `encoders/` splits architecture from
`moe_learner.py`:

- `train/model/cbp.py` — layer discovery, the three utility measures, the replacement rule, the
  plasticity metrics. Imports no RLlib, so the formulas are testable against hand-computed values
  without building an `Algorithm`.
- `train/model/cbp_learner.py` — forward hooks, the generate-and-test step, metrics, checkpoint
  state, and the composition helpers.

Plus two config groups, `optimizer` and `continual_backprop`, and 67 tests.

### 40.1 Reading the papers changed three things

The §39 note was written from general knowledge of the method. Against the sources it was wrong in
two places and understated in a third.

**It is the same network, not a similar one.** §39 said the shipped default is "very close to" the
configuration loss of plasticity was demonstrated on. arXiv Appendix D specifies "Policy Network:
(256, tanh, 256, tanh, Linear)", "Value Network (256, tanh, 256, tanh, linear)" and "separate
networks for policy and value function". That is `fcnet_hiddens: [256, 256]`, `fcnet_activation:
"tanh"`, `vf_share_layers: false` — exactly, trunks included. The mechanism can be validated
against a known-good reference instead of invented.

That turned up the structural trap: the **second hidden layer's outgoing weights are in the `pi`/`vf`
head, not the encoder**, so a layer walker that stops at the encoder boundary finds one replaceable
layer per network where there are two and silently leaves half the units alone. Discovery joins
across the boundary and a test names `pi.net.mlp.0` to keep it joined.

**Replacement fires per minibatch, not per iteration.** §39 reasoned that it must run once per
iteration to protect PPO's `exp(logp_new - logp_old)` ratio. arXiv Algorithm 3 runs generate-and-test
after *every* Adam step, inside the minibatch loop, and that is the configuration that produced the
paper's 100M-step RL results. Three things bound the disturbance: outgoing weights are zeroed so the
function is unchanged at the instant of replacement, Nature Algorithm 1 caps it at one unit per
layer per step (`If c > 1`, not `while` — the first implementation here used `while` and was
corrected), and at the shipped rate it happens about once per 39 steps. `cbp_fire_on: "iteration"`
keeps the conservative placement available.

**The recipe includes the optimiser.** Neither paper runs CBP alone in RL: it is CBP with L2 at
weight decay `1e-4` and "tuned Adam" at `β₁ = β₂ = 0.99`, the last because the usual `(0.9, 0.999)`
mismatch is itself identified as a cause of plasticity loss. This repo runs stock Adam with no
weight decay. Both are now configurable — in a **separate** group, so that enabling CBP and
retuning Adam cannot be done accidentally in one step and measured as one effect.

### 40.2 The finding that decides how to read any result

CBP's replacement rate and maturity threshold are counted in **optimiser steps**, and this project
takes far fewer of them than the papers do: 4 per iteration at the defaults against Continual PPO's
320. Transplanting the Nature paper's PPO values makes the maturity threshold 2,500 iterations
against a default run of 16 — **continual backprop would never fire once**.

A mechanism that never fires logs exactly what a working one logs. So `cbp_replacements` and
`cbp_mature_unit_frac` are required metrics, the maturity default is the arXiv value of 100 rather
than the Nature PPO value of 1e4, and both the config note and [18 §5.6.4](18_configuration.md) say
to read those two counters before believing anything else.

### 40.3 Isolation

Continual backprop is an update rule, not an architecture, so it is composed *over* whatever
`learner_class_for` returned rather than registered as another candidate to come back from it — the
argument in [25](25_continual_backprop.md) §2.5. Registering it in the encoder registry would have
made it mutually exclusive with `jepa` and unavailable for `mlp`, which never reaches the catalog.

With both switches off, `_learner_class` returns the base class object itself, and
`test_off_resolves_to_exactly_the_base_learner` asserts identity rather than behaviour. Nothing
that existed before regressed: the suite moves from 970 to **1,042 tests**, all passing, the 72 new
ones being 42 in `test_cbp.py` and 30 in `integration/test_cbp_wiring.py`.

### 40.4 Three bugs the tests found

None was hypothetical, and the third was found only by a real save and restore.

`find_replaceable_layers` originally returned the `jepa` encoder's EMA `target_trunk`, which is
structurally identical to the trunk it mirrors. Replacing a unit there would break the EMA
relationship the objective rests on, and nothing would undo it, because nothing updates that trunk
by gradient descent. Layers whose weights do not require gradients are now skipped.

`CBPLayerState.get_state` used `.detach().cpu()`, which returns *the same object* for a tensor
already on the CPU. The returned state therefore aliased the live tensors: a checkpoint would have
serialised whatever the values had drifted to rather than what they were when taken. Found by a
round-trip test that zeroed the live state and watched its own saved copy go to zero with it.

Third, and the one that mattered most: **continual backprop attached itself to league champions.**
A champion is a snapshot of a past policy, kept fixed so the opponent it represents does not drift,
and it shares the `MultiRLModule` with the trainable policies. Replacing a unit in one would have
silently mutated an opponent that is supposed to be constant, with no gradient to undo it. It did
not show up on a fresh run, where the league is empty when the learner is built; it showed up on a
restore, where the champions come back with the checkpoint and are present from `build()`. The fix
is `should_module_be_updated` - the same rule, one level up, that keeps replacement off the `jepa`
encoder's EMA target trunk: continual backprop replaces units gradient descent maintains, and
nothing else.

---

## 41. Four bugs a code review found in section 40

All four were at boundaries the test suite does not cross. None was in the algorithm: the utility
formulas, the accumulator, the one-replacement-per-step cap and the optimiser resets were correct
against the papers and covered. The suite runs **CPU-only, at `num_learners: 0`, and only ever
restores an unchanged config** - which is exactly the envelope the bugs lived outside of.

### 41.1 Two that would have crashed every GPU run

`CBPLayerState.zeros(layer.num_units)` omitted the device. `TorchLearner.build` sets `self._device`
and moves the module to CUDA *before* the mixin's setup runs, so the state sat on the CPU while the
activations arrived on the GPU, and `activation_stats`'s `h - f_hat` raised on the first forward
pass. The shipped `gpu` runtime profile is a supported configuration, so this was not an exotic
path. The state is now allocated from `layer.incoming.weight.device`.

`torch.Generator()` is a CPU generator, and `_reinitialise` hands it to `uniform_` on a tensor that
lives wherever the parameter does. Worse than the first because it is *delayed*: it does not raise
at build time but the first time the accumulator crosses 1.0, some tens of optimiser steps in. Now
built on the learner's device.

### 41.2 One that silently halved the mechanism

`_trunk_head_layers` reads `encoder`, `pi` and `vf` by attribute. At `num_learners > 1` RLlib wraps
each module in a `TorchDDPRLModule`, which subclasses `DistributedDataParallel`, keeps the real
module as a submodule named `module`, and defines no attribute forwarding - so all three lookups
returned None, the trunk-to-head join found nothing, and the default network came back with 2
replaceable layers instead of 4. No error, and metrics that look perfectly healthy. Precisely the
layers [25 §2.2](25_continual_backprop.md) identifies as easy to miss.

Unwrapping fixes a second thing that had not been noticed: `named_modules()` on the wrapper prefixes
every name with `module.`, and those names are the checkpoint keys, so a checkpoint could not have
moved between a distributed run and a single-learner one.

### 41.3 One that made a documented operation a no-op

`Algorithm.from_checkpoint` rebuilds from the config stored in the checkpoint, so the
`learner_class` and `learner_config_dict` assembled for the new run were used only for comparison
and never took effect. And `_config_fingerprint` carried neither group, so the existing "these
values will NOT take effect" warning could not fire either. Turning continual backprop on alongside
a resume therefore did nothing at all and looked identical to a run honouring it.

The note in `train_config.json` said the opposite - that a restore "may legitimately turn continual
backprop on, off, or up" - which made this the worst of the four: a documented operation that
silently did nothing.

Changing one of these keys alongside `is_restore` is now a hard error. They are
`UNRESTORABLE_CONFIG_KEYS`, a third category beside the structural ones and the merely ignorable,
with their own message: the weights fit perfectly, only the settings cannot apply, and a reader who
took "cannot restore" to mean the checkpoint was dead would throw away a good one.

Two softenings keep it from being noise. A tuning knob edited while continual backprop is off on
both sides is allowed, since it describes something that was not going to happen either way. And a
checkpoint predating the groups is compared against what such a run actually did - CBP off, torch's
own Adam - rather than skipped, which matters because every checkpoint in existence predates the
feature; comparing only the intersection of the two fingerprints would have made the fix hollow on
exactly the checkpoints most likely to be resumed.

### 41.4 What the tests can and cannot now pin

The suite goes from 1,042 to **1,058**. The device and DDP tests assert the *property* - state
allocated from the weight's device, the RNG from the learner's, a wrapper unwrapped before
discovery - rather than executing it, because a CPU-only box cannot do the latter: a `meta`-device
tensor stands in for CUDA and a stub with DDP's two relevant behaviours stands in for the wrapper.
That is weaker than running on the real hardware and is stated as such in
[10 §6.5](10_testing.md) and [25 §3.7](25_continual_backprop.md).

One test was also found to be flaky rather than wrong: `TestCBPSurvivesARealSaveAndRestore` asserted
that the restored league carries a champion, which depends on league statistics that are not
reproducible across test orderings. It now creates one explicitly, the same manoeuvre
`test_checkpoint_roundtrip.py` uses, so the class cannot pass vacuously on an empty league.

---

## 42. The plasticity measurement, and the metric that got it wrong

[25](25_continual_backprop.md) §7 made one thing the blocking step after §40 and §41: actually
run `cbp_metrics_only` and find out whether this system loses plasticity. It has now been run.
**The answer at this scale is no — and the instrument §39 proposed said yes.**

### 42.1 The result

Numbers in [16](16_verification_log.md) §16.16. The network is the shipped default untouched;
the environment is scaled down and the update schedule up to buy optimiser steps, those being the
clock plasticity runs on.

| | optimiser steps | effective rank |
|---|---|---|
| On the training minibatch | 17,875 | 97.1 → 73.2, **−24.6%**, both policies |
| On a fixed corpus, 8 layers | 19,500 | **+2.5% to −1.9%** |

Two further readings agree with the second. The training-batch rank is **not monotone** — it fell
to 68.2 by iteration 178 and recovered to 73.2 by 275 as the league turned over, ρ weakening from
−0.90 to −0.71 — and capacity loss does not come back. And dead and saturated units sat at
**exactly zero** on every layer, where arXiv Appendix G reports ~90% of features saturated under
plain backprop.

### 42.2 Why the two disagree, and what it says about the metric

The rank of an activation matrix has two parents: the network and the inputs. Both papers measure
it in supervised settings where the inputs are a fixed dataset, so only the network can move it.
In reinforcement learning the policy chooses its own inputs, and under S1-3 — where passivity is
the joint optimum — a converging agent visits an ever narrower set of book states. The rank of
what it sees falls with the network unchanged.

So `cbp_effective_rank` as shipped in §40 was confounded, and on this system it produced a 24.6%
false positive. A reader following [18](18_configuration.md) §5.6.4, reading the correlates, and
seeing that number would reasonably have switched continual backprop on to treat a patient who
was not ill.

§40 argued instrumentation is safe because it cannot change a run's trajectory. That is true of
the run and false of the conclusion: a metric that cannot break training can still be believed.

### 42.3 The fix

`train/probe/rank.py`. The probe harness already exists to answer questions about an encoder
without going through the reward, and it already holds a corpus fixed while the encoder varies —
which is exactly the property the metric was missing. It reports each feature set's effective
rank beside its width, flags any set whose rank is bounded by the corpus rather than the encoder,
and prints as its own table under the score matrix rather than as a column on it, since rank is a
property of a feature set while every row of that matrix is a (feature set, target) pair.

The Learner-side version is **kept and renamed** `cbp_batch_effective_rank`. "What the network is
doing on the data it is actually training on" is a real thing to want; what was wrong was a name
that did not say what it was measured on.

There are now two implementations of effective rank — torch in `cbp.py`, which must not import
RLlib or the probe package, and numpy in `probe/rank.py`, which is what the harness works in.
`test_it_agrees_with_the_torch_definition` is the only thing keeping them the same measurement.

Two notes on the other correlates, both of which read zero throughout and neither of which is
confounded this way (weights do not depend on the batch, and a unit dead on one input
distribution is generally dead on others):

- `cbp_dead_unit_frac` is ReLU-shaped — a tanh unit does not die toward zero, so it cannot fire
  on the shipped network whatever happens to it.
- `cbp_saturated_unit_frac` uses the per-unit batch mean |h| > 0.9, i.e. "saturated on
  essentially every input", which is stricter than the papers' per-output definition.

### 42.4 What is still open

A null at 2×10⁴ optimiser steps on a scaled-down environment at one seed does not rule out loss
of plasticity at the 10⁶–10⁸ the project needs. [25](25_continual_backprop.md) §7 step 5 is the
re-run at scale, on real hardware, multi-seed, reading the fixed-corpus rank rather than the batch
one. Step 7 — continual backprop in the offline pretrainer — is worth promoting if that stays
null, since the pretrainer has no policy and so cannot have this confound at all.

Also fixed here: §40 appended its testing section as `## 6.5 Continual Backprop` *after* section 7
of [10](10_testing.md), where `### 6.5 The probe harness` already existed. Renumbered to 6.6 and
moved into section 6 where it belongs.

---

## 43. A code review, and the documents §37 left behind

A review pass over the working tree. The code findings are small; the documentation ones are not,
and they are all the same finding.

### 43.1 The observation reference was a version behind the observation

§37.4 widened the observation from **177 floats to 193** — `extra_dim` 2 → 6, snapshot 42 → 46,
book block 168 → 184 — and rescaled two of the existing features. It updated
[15](15_findings_and_recommendations.md), [16](16_verification_log.md) and this changelog. It did
not update [05](05_observation_space.md), which is the *reference* for the thing it changed, and
the stale numbers had spread from there into eight more documents.

What [05](05_observation_space.md) still said, and now does not:

- the snapshot is 42 floats and the observation 177;
- `extra_dim` is 2, and there are two market scalars;
- volumes are `sqrt(V)` and `log_mid` is `ln(M)`;
- the deque holds already-normalised frames, so §7.1 — frames cannot be compared — is a live
  defect;
- §7.3 — the tape loop is dead code, there is no trade-flow information at all — is a live defect;
- §7.5 — the size block is 80–250× the price block — is a live defect;
- every agent receives the same array, `distinct obs vectors across agents: 1`.

The last one had been fixed two passes earlier, in §30. Three of the six are §37.4's own subject.
§7.1, §7.3 and §7.5 are marked fixed rather than deleted, because the fix only reads as a fix
against what it replaced, and §6 now carries the before-and-after measurements side by side.

Sections 3.3–3.5 are new: `mid_return` and the three trade-flow scalars had no reference entry
anywhere, only a line in this changelog.

The same numbers were corrected in [README](../README.md), [01](01_overview.md),
[02](02_architecture.md) §2.5 and §2.9, [09](09_distributed_training.md),
[12](12_perspective_rl_researcher.md), [18](18_configuration.md), [21](11_logging_and_observability.md#5-distributed-runs-multiple-env-runners-multiple-learners-and-rays-built-ins),
[22](22_jepa_integration.md), [23](23_probe_harness.md) and [25](25_continual_backprop.md). Two of
those were not just a width:

- [18](18_configuration.md) §5.4 said a token is 4 channels wide because `max(book_rows,
  extra_dim)` is `max(4, 2)`. It is `max(4, 6)` now, so tokens are **6** wide and it is the
  per-level tokens that are zero-padded, not the global one. That paragraph had predicted exactly
  this ("the `max` matters if you add market features") and then went stale on its own prediction.
- The [README](../README.md) summary named the per-frame normalizer and the missing trade-flow
  features as what remained wrong with the observation pipeline. Both are §37.4.

### 43.2 A verification-log entry recorded numbers from a tree it did not run on

[16](16_verification_log.md) §16.14 enumerated the default network as `Linear 177->256` and
checked the initialisation bound against `1/sqrt(177) = 0.075165`. The tree those probes ran on
already emitted 193; re-measured, it is `Linear 193->256` and `1/sqrt(193) = 0.071982`, with a
measured max |w| of 0.07198. Corrected in place with a note, since a verification log that quietly
changes its numbers is worse than one that says it got them wrong. Nothing the entry exists to
support depends on the input width, so the conclusion stands.

### 43.3 §2.5 of the Continual Backprop note argued for a hook the code does not use

[25](25_continual_backprop.md) §2.5 was written before §3.1 was, and still said
`after_gradient_based_update` "is the correct hook", pointing at §3.1 for the argument — where
§3.1 in fact reverses it and the shipped default is `apply_gradients`. Its two code sketches had
drifted too: a mixin method that no longer exists and a `cfg.cbp["enabled"]` config shape that
never did. Rewritten to make the ordering explicit — §3.1 settles the hook, §2.5 only claims it is
*on the Learner* — and the sketches now match `cbp_learner.py`.

Also in that note: §5's instrument table named `dormant_unit_frac` and `effective_rank`, neither
of which is emitted, and asked for the rank metric §3.8 had just established is confounded. §6
still said the disease was "unmeasured" after §3.3 measured it.

### 43.4 Four smaller ones

- `CBPLearnerMixin._cbp_log`'s docstring described reductions the method does not perform — it
  says the correlates are averaged and two utility statistics take extremes, where in fact
  `dead_unit_frac` and `saturated_unit_frac` take the max, `utility_min` the min, and
  `utility_median` the mean. [11](11_logging_and_observability.md) had the table right, so the
  code comment was the one arguing with the reader.
- `train_config.json`'s `_note_metrics_only` still said whether this system loses plasticity "is
  currently unknown" after §42 answered it, and `_note_restore` said every key in the group is a
  hard error alongside `is_restore` when nine of the eleven are only checked while the mechanism
  is running.
- `cbp.effective_rank` and `probe.rank.effective_rank` disagree on a matrix with fewer than two
  rows — NaN and 0 respectively — while three docstrings and a test claimed one definition. The
  divergence is right (a metric series wants NaN where a report column wants 0) and is now stated
  in both docstrings and pinned by a test of its own.
- The rank table's `used` column was formatted one character narrower than its header.

### 43.5 What the review did not find

No correctness defect in the Continual Backprop implementation, the probe harness or the
observation pipeline. 914 unit tests and 153 integration tests pass. The utility formulas, the
accumulator, the one-per-step cap, the optimiser resets, the device and DDP handling and the
checkpoint round trip were all checked against the papers and against §41's four boundary bugs,
and nothing further turned up.

Two tests are new — the deliberate torch/numpy divergence in `effective_rank`, and the
fingerprint-collision guard — and one latent hazard was closed rather than merely noted:
`_config_fingerprint` flattens `learner_config_dict`'s groups into the same namespace as the
AlgorithmConfig attributes, so a future group with a bare `num_epochs` would have shadowed the
real one and made a genuine divergence invisible to the restore check. It raises now.

### 43.6 The test inventory, re-counted

[10](10_testing.md) §"File inventory" was itself a version behind: it reported `858 passed` and a
unit total of 770 against a real 914, was missing nine files outright — including both continual
backprop suites, and `test_self_match`, `test_resting_exposure`, `test_entry_vwap`,
`test_obs_pipeline` and `test_obs_feature_scales`, which are §37's own tests — and thirty-eight of
its per-file counts were wrong. Re-measured with `--collect-only`: **914 unit, 153 integration,
1,067 total**. The coverage mindmap's per-area counts were regenerated from the same numbers, and
the four other documents quoting a total — [01](01_overview.md), [02](02_architecture.md),
[14](14_perspective_ai_engineer.md) and [15](15_findings_and_recommendations.md) — were brought to
it. [16](16_verification_log.md) §16.2 keeps its `90 passed`: it is a dated record of the original
audit's run, not a claim about now.

This is the third pass to re-count these (§36, §37.7, here), which suggests the counts want a
generator rather than a reviewer.


## 44. The 2026-09-18 review pass: a cancel that could not cancel, and a grid that was not one

A code review of the merged tree, in the same shape as §37 and §43: read everything, run
everything, probe what the tests do not reach. The suite was green before (914 + 153) and is green
after (935 + 153). Two defects in the simulator's action path were found by asking what happens at
the edges the tests do not visit — a trader with nothing left to spend, and a tick that is not 1 —
and both turned out to be the rule at those edges rather than the exception.

### 44.1 A cancel was cash-checked, so an over-committed trader could not cancel (S2-13)

`Trader._order_approved` applied the same predicate to every order type. For a `cancel` that meant
"is `size × price` affordable from `cash`", where `size` and `price` are the cancel's own,
irrelevant, decoded values. A trader with all its cash escrowed in resting orders — the one state
in which cancelling is the thing to do — was therefore refused the cancel, silently, with
`num_rejected_step` incremented as if it had quoted past its means. A `modify` that shrank an
order, or re-priced it at the same notional, was refused the same way, because the check compared
against `cash` before `cancel_cash_transfer` had returned the old order's escrow.

A cancel is now approved unconditionally once the `nav > 0` gate passes. A `modify` or a
`limit` upsert may spend the escrow the order it replaces gives back, so only a real increase in
notional beyond `cash + released` is refused. `_replaced_order` returns the order alongside its id
so the exclusion S1-5 introduced and the release this needs come from one lookup. Seven tests in
`test_cash_check.py`. [15](15_findings_and_recommendations.md) S2-13, [16](16_verification_log.md)
§16.17.

### 44.2 The action layer put off-grid prices in the book on any non-integer tick (S3-4)

[15](15_findings_and_recommendations.md) S3-4 said `_set_price` emits on-grid prices "by
construction" and measured the drift as one combination in sixty. That measured the anchor path.
The level path — taken whenever the targeted book level is occupied — read the resting price out
of `agg_LOB_raw`, a **float32** array, so 100.1 came back as `100.0999984741211`, and the offset
was then added in float. The book keys its price map on `Decimal(str(price))` and rounds nothing,
so every re-quote at an occupied level opened a new level one ulp away, and `_get_order_ID`,
comparing the book's `Decimal` with the action's `float`, never found the trader's own order:
cancels were no-ops and a same-price limit rested a second order instead of upserting. At default
`tick_size` 1 none of this fires, which is why nothing noticed.

Three changes: `agg_LOB_raw` is float64 (the observation is still float32 at emission),
`_set_price` snaps its result to the tick grid in `Decimal`, and `_get_order_ID` compares as
`Decimal(str(price))` — the book's own conversion. `test_tick_grid.py` (14 tests) covers seven
ticks including 0.3 and 0.0001, the upsert, the cancel and NAV conservation under random play at
0.1. The dead `OrderBook.tick_size` parameter is the only part of S3-4 left, and it stays for the
reason it always did: `envs/orderbook/` is off-limits.

### 44.3 Smaller

- Two unused locals (`counter_party` in `_process_trades`, `best_bid` / `best_ask` in
  `_set_price`) and one placeholder-less f-string in `test_logging_setup.py`, all flagged by
  pyflakes, which otherwise reports only unused imports across the package.
- `tunable_constants.json`'s `observation_layout` note still listed two market scalars; there
  have been six since §37.4.
- [10](10_testing.md) §8 still carried `test_insufficient_funds` as an empty `pass`; it has
  asserted the behaviour since §37, and S4-5 in [15](15_findings_and_recommendations.md) now
  says so.

### 44.4 A runbook

[26](26_runbook.md) is new: the install, the checks, the train / restore / inspect loop, the
reward-free tools, what to watch while a run is going, and a troubleshooting table — each command
verified against `--help` and, for the training loop, against a two-iteration run whose output
tree is reproduced there. The information existed across [18](18_configuration.md),
[19](19_docker.md), [20](20_colab.md), [11](11_logging_and_observability.md) and the module
docstrings; there was no single page an operator could follow top to bottom.

### 44.5 Recommendations carried forward

Recorded in [15](15_findings_and_recommendations.md) and the closing message of the review rather
than acted on here, because each is a scope decision: the dead `OrderBook.tick_size` parameter and
`from decimal import *` in `order.py` (both blocked on the `envs/orderbook/` policy); a counter for
a `modify` / `cancel` that finds nothing to target (S4-14, the remaining half); the escrow that
still charges closing orders (S1-5's open tail); a lint step in CI, which this pass could not add
because the push credential has no workflow scope (§37 hit the same wall); and the multi-seed
encoder comparison [10](10_testing.md) §8 has called the largest gap for three passes running.


## 45. The recommendations of §44, carried out

§44.5 listed six things a review pass should not decide on its own. Asked to proceed, this pass
did all six. The suite grows from 935 to 979 unit tests; the first run of the new property suite
found two defects of its own, which is the best argument for it.

### 45.1 The `envs/orderbook/` freeze is lifted (S3-4, S3-7, S4-3, S4-4)

The package had been off-limits since the first review, on the grounds that nothing tested its
invariants well enough to change it safely. §45.4 changed that, and with the invariant suite in
place the deferred items went through: `OrderBook` takes no `tick_size` (it stored one and never
read it - `OrderBook(0.0001, 10)` is now a `TypeError`, and the `inert_tick_size_copy`
documentation block is gone); all six `sys.exit` calls raise `ValueError` naming the method and the
refused value; `from decimal import *` is `from decimal import Decimal`; `six.moves.cStringIO` is
`io.StringIO`, so `six` leaves `install_requires` and `requirements.txt`; and ~150 lines of
commented-out and superseded code (`__str__0` twice, `to_str`, the old `modify_order`, the shadowed
`Order.next_order`/`prev_order` methods) are deleted. `test_config_sources` no longer asserts the
book carries the tick, because nothing does but the action layer.

### 45.2 The third silent no-op is counted (S4-14)

`num_unmatched_step` on the account, incremented when a `modify` or `cancel` names no resting
order, reset per step with the other counters, reported in `info`, given a column in the episode
record, and aggregated into `unmatched_action_fraction` beside the pass and rejection fractions.
Ten tests in `test_unmatched_actions.py` and three in `test_activity_metrics.py`.

### 45.3 Lint is enforced without a workflow change (S4-6)

The push credential cannot edit `.github/workflows/` (§37.6), so `test_lint.py` runs pyflakes over
the package and fails on any message, and CI enforces it through the test step it already runs.
Getting there meant removing 69 unused imports and declaring `__all__` in the five `__init__`
files that re-export (`envs`, `orderbook`, `probe`, `pretrain`, and the encoder registry, whose
side-effect imports are now named as `REGISTERED_ENCODER_MODULES`). `pyflakes` and `hypothesis`
join the `dev` extra.

### 45.4 Property-based tests, and what they found (S4-13, S3-23)

`test_orderbook_properties.py` drives Hypothesis-generated order sequences through `Trader` and
`OrderBook`, and Hypothesis-chosen seeds through the whole env at three ticks, asserting the
invariants [10](10_testing.md) §8 had listed for three passes: tree caches against a walk, time
priority within a level, no locked or crossed book, escrow equal to own resting notional,
positions netting to zero, NAV conservation, `cash + cash_on_hold >= 0`, prices on the grid.

Its first run failed twice. A size-reducing `modify` kept an order's queue position but stamped it
with the modify time, so `_get_order_ID`'s "oldest order" rule could pick the wrong one next time;
`Order.update_quantity` now moves the timestamp only when it moves the order. And NAV conservation
is exact only to about `1e-22`: the VWAP quotient rounds at the Decimal context and
`mark_to_mkt` multiplies it back in two independently rounded products. That is not a regression -
17.6% of steps carried the residual on the tree before this pass - but [16](16_verification_log.md)
§16.10 had recorded conservation as exact, and the `nav_tolerance` note says the expected error
is zero. Both are corrected; the finding is S3-23, with the cost-basis-as-sum fix that would make
it exact.

### 45.5 The encoder comparison protocol, as a command (doc/18 §5.5)

`python -m gym_continuousDoubleAuction.train.compare` runs every (encoder, seed) as a separate
training run with the seed pinned and its own checkpoint tree, scores each final checkpoint on
the probe harness against one shared corpus, and writes per-run JSON plus a Markdown table of
means and standard deviations across seeds. It reports two encoders as *separated* on a metric
only when the gap exceeds both standard deviations and each side has at least three seeds; below
that the footer calls the table a smoke test. Run once at smoke scale ([16](16_verification_log.md)
§16.18) to prove the path; the run at scale remains the open item in [10](10_testing.md) §8.
Twelve tests cover the aggregation; the `cda_compare` group in `cli_defaults.json` holds its
defaults.

### 45.6 The S1-5 tail, measured and closed

Escrow against a resting order that would only close the position was treated as spent by the
cash check. Measured first: at `init_cash` 100,000 under random play, 84% of refusals happened
while such escrow existed and 67% would have passed had it counted. Then fixed in the approval
predicate alone - `Trader._closing_escrow`, capped at the quantity that actually closes, oldest
order first - leaving the ledger and every partial-fill path untouched. `cash` may now sit below
zero by at most that amount while both orders rest; the property suite asserts `cash +
cash_on_hold >= 0` and NAV is unaffected. Refusals at 100,000 fell from 607 to 340.

### 45.7 Still open after this pass

The run of §45.5 at scale; the cost-basis fix of S3-23; a formatter, coverage and type hints in
`envs/` (the rest of S4-6); the remaining dead code in `continuousDoubleAuction_env.py` and
`action_helper.py` (S4-3, S4-4); and whether a dead action should cost the agent anything, which
is a reward question rather than an accounting one.


## 46. Conservation exact, and a plan for aimable order management

### 46.1 S3-23 closed the day it was opened

§45.4 found that NAV conservation held only to about `1e-22`, because the ledger stored the
position's basis as a VWAP quotient and rebuilt it by multiplication. The basis is now stored as
what it always was in substance: `Account.cost_basis`, the exact `Decimal` sum of the trade values
that built the position, which every path reads and writes directly. `VWAP` is a derived property
over it, kept for display and for the tests that construct positions by hand. `mark_to_mkt` forms
`position_val` from the basis with one product, so for a long it is `|pos| × mark` exactly and for
a short `2 × cost_basis − |pos| × mark`. Re-measured over the same 12,000 steps: zero residual, at
`tick_size` 1 and 0.1. The property suite asserts `==` again; the `nav_tolerance` note is true
again and now says why. [15](15_findings_and_recommendations.md) S3-23,
[16](16_verification_log.md) §16.19, [04](04_accounting.md) §1 and §5.

### 46.2 A plan for making `modify` and `cancel` usable (S3-24)

Measured first: under random play a `cancel` hits one of the agent's own orders **7%** of the time
it is issued and a `modify` 48%, with agents holding 1.6 orders on average. The three causes -
the agent cannot see its own orders, a cancel is aimed by exact price out of thirty codes, a modify
is aimed by FIFO - and the four-phase plan that follows (own-book observation block; aim by
`order_slot`; make a miss visible in the next observation; prove it learned with `train.compare`)
are written up as [15](15_findings_and_recommendations.md) S3-24, with effort and the structural
consequence: both layout changes should land as one checkpoint generation, and that is the moment
to record a layout version (S4-19).


## 47. Order management made aimable (S3-24, phases 1–4; S1-2 and S4-19 closed)

The plan of §46.2, carried out as one checkpoint generation. The observation is 216 floats (from
193), the action Dict has six heads (from five), and every checkpoint now says which layout it was
trained against.

### 47.1 Phase 1 — the own-book block

The private block is `[9 base | own bid sizes (k_rows) | own ask sizes (k_rows) | own counts (2) |
unmatched_last_step]`, built by `State_Helper.private_fields(k_rows)` so a config tree with a
different depth gets the block for its depth. Own size at level k is this agent's resting quantity
at the price of public level k, read from the live book after the step's orders and put on the
public book's scale and sign. `tokenize` writes the two own sizes into channels 4 and 5 of the
newest snapshot's level tokens — the channels the six market scalars had left as zero padding on
level tokens — so every tokenising encoder sees them per level at no extra width, and `ObsLayout`
learns where the block sits from the env's own definition rather than a second constant.

### 47.2 Phase 2 — `order_slot`

A sixth action head, `Discrete(max_own_orders + 1)` with `max_own_orders` 4, the measured p90 of
resting orders. Slot k names the agent's k-th own order from the touch (best price first, oldest
first within a level, the order the own-book block lists them in); 0 is "all on this side" for a
cancel and the oldest order for a modify, which is the pre-slot FIFO rule so a policy that ignores
the head loses nothing. A cancel no longer reads `price`.

**One departure from the plan, forced by measurement.** The plan had a slot past the agent's count
miss. Under random play that made modify worse than FIFO — 48% → 23% of issued modifies landed —
while cancel rose only from 7% to 19%, because a uniform policy spends a fifth of its order
management on each slot and the upper ones name orders it does not have. A learned policy gains
nothing from dead slots: it can read its own-order counts and aim exactly. So a slot past the count
now clamps to the deepest own order, the only miss left is a side with nothing resting on it, and
under random play 35–36% of issued cancels and modifies land, 58–62% of those with anything
resting. [16](16_verification_log.md) §16.20 has the four-row table.

### 47.3 Phase 3 — feedback

`unmatched_last_step` in the private block, 1.0 on the observation after a dead modify or cancel.
And a sixth reward term, `dead_action_penalty`, shipped at 0.0 with the S1-3 warning on the knob:
`x + (-0.0) == x`, so the reward is bit for bit what it was, and the term is in
`info["reward_terms"]`, the record and the variance-share metrics like the other five.

### 47.4 Phase 4 — proving it, as far as this session can

`train.compare` collects `order_rejection_fraction`, `unmatched_action_fraction` and
`maker_fill_ratio_max` beside returns, and was run before and after at three seeds × 8 iterations
of the scaled-down protocol. The dead-action share fell 0.315 → 0.289 with pass and maker
fractions unchanged; nothing is separated by the driver's rule and nothing at that scale is
learning, so this proves plumbing and direction, not the claim. The Hypothesis suite drives
slot-aimed modifies and cancels through every book, escrow and ledger invariant.

### 47.5 S4-19 — the layout stamp

`envs/layout_version.py` writes the observation and action layout versions, the private-field list
and the action-key list into every checkpoint's `league_state.json`, and `build_algo` compares
before restoring. A pre-stamp sidecar is layout 1 by definition, so every checkpoint written before
today is refused by name rather than by tensor shape.

### 47.6 What else moved

`test_cbp` pins the policy head at 31 outputs (was 26). `test_config_sources` sets `private_dim`
alongside `k_rows` when it swaps a depth in. The tokeniser test that said the private block never
reaches a token now says everything but the own-book block never does. Fourteen documents that
stated 193 state 216. Suite: 1,019 unit + 153 integration.


## 48. The hygiene group

The S4 rows that needed no design decision, done in one pass. Two of the group turned out not to
be hygiene and are marked as such rather than done.

- **S4-1, S4-2, S4-3, S4-4 — dead code.** `train/helper/helper.py` and `envs/agent/random_agent.py`
  are deleted, `Trader` no longer inherits from the legacy random agent, the last dead methods
  (`state_diff`, `_set_side`, `_set_type`, `_higher`, `_lower`) and the last ~200 lines of
  commented-out code (the old `step` and space getters, the old `Tuple` action space) are gone.
- **S4-6 — tooling.** `pyproject.toml` with a `ruff` selection matching the pyflakes rules
  `test_lint.py` enforces, a `pytest` block and `coverage` tables; `pytest-cov` in the `dev` extra;
  the unit suite measured at **79.1%** line-and-branch ([16](16_verification_log.md) §16.21); type
  hints on the public API of every `envs/` module. No formatter pass - that is one deliberate
  commit of churn, not a side effect of a hygiene pass - and no coverage threshold yet, because at
  79% it would ratchet the CLI mains first.
- **S4-7 — rendering.** `is_render` defaults to `false`, and `_render` no longer mutates the
  state it prints, so a rendered run and a silent one evolve identically.
- **S4-8 — Docker.** The image installs from `requirements.txt` on its own cached layer.
- **S4-10 — defensive reads.** Every `getattr(self, ..., default)` in `envs/` is gone; the
  attributes are initialised where their mixin is built and read directly. The mixin architecture
  itself stands - unwinding it is a redesign, and the row says so.
- **S4-11 — two hot-path claims, measured.** The counter-party scan cost 0.2 µs and is O(1)
  anyway; the pre-action snapshot cost 5.9% of a step and is now rebuilt only when the book
  changed since the last one, which is exactly after a bankruptcy cancels orders.
- **S4-12 — `train.evaluate`.** The repository can now *use* a checkpoint: restore it, roll
  episodes with its own mapping function and modules through `forward_inference` (unsquashing the
  normalised Box heads the way the env runner does - without that, half the sampled
  `size_sigma`s are negative and the env refuses them), and report per module what the policies
  did. Seven tests, three of them against a real one-iteration checkpoint.
- **S4-18** was already fixed; the row was stale.
- **S4-15 and S4-17 are not done**, and the register now says why: both change the observation's
  representation - its bounds, or the sign convention every encoder is fed - which is a layout
  version bump and a learning-problem change, to be made with `train.compare` in hand rather than
  in a hygiene pass.

Suite: 1,023 unit + 156 integration.

## 49. Positive asks and a finite observation Box (S4-17, S4-15; layout version 3)

The two S4 rows the hygiene pass declined, done as a measured pass ([16](16_verification_log.md)
§16.22). Same 216-float width; different meaning, so `OBSERVATION_LAYOUT_VERSION` is 3 and a
version-2 checkpoint is refused by name (S4-19) rather than silently reading every ask as a bid.

- **S4-17 — the ask sign is gone.** `set_agg_LOB` stores ask prices and sizes as they are;
  `_normalise_frame` emits `(P_ask − M) / M ≥ 0` and `+sqrt(V / limit_max_size)`; `_l1_prices` and
  `own_book` follow; `_set_price` reads the positive row; the probe's `depth_imbalance` is
  `(bids − asks) / (bids + asks)` and the order-book visualizer no longer un-negates. Side is the
  block, which is what lets an encoder share weights between the two halves. Seven tests that
  pinned the old sign now pin the new one.
- **S4-15 — the Box is finite.** `observation_bounds` in `tunable_constants.json` gives one
  `[low, high]` per feature family, exact where the range is an identity and measured with
  headroom where it is not ([18](18_configuration.md) §4.1.1, [05](05_observation_space.md) §1.2);
  `State_Helper.observation_bounds` tiles them over the vector and the env declares the `Box` with
  them. A field without a bound fails construction by name.
- **Every clip is counted.** `set_next_state` clips to the bounds and writes the count to
  `num_obs_clipped_step`: in `info`, in the episode record (`INFO_COLUMNS`), aggregated into the
  `obs_clip_fraction` metric ([11](11_logging_and_observability.md) §1.2) and reported by
  `train.compare`. It reads 0 on every one of the 112,000 agent-steps measured, and it caught the
  first candidate bounds being wrong — older frames' price rows go negative against the newest
  midpoint — before any training run did.
- **A measurement against S3-14.** Deriving the bounds put numbers on the one-sided-book fallback:
  under random play the midpoint falls to a lone quote at the tick floor and the price ratios reach
  20× and more. The row in [15](15_findings_and_recommendations.md) carries them now.
- **Tests.** `test_observation_bounds.py` (12) and two `obs_clip_fraction` tests in
  `test_activity_metrics.py`. `integration/test_evaluate_checkpoint.py` now accepts a promoted
  champion among the checkpoint's opponents - whether the one training iteration promotes one
  depends on the returns drawn, and the first full run on this layout did. Suite: **1,037 unit +
  156 integration**.

## 50. Zero means one thing: occupancy rows and the last-trade reference (S3-14; layout version 4)

The first of the pre-existing S3 rows taken through the measure-first pass
([16](16_verification_log.md) §16.23).

- **Measured first.** Under random play at the shipped config 7.8% of steps had a one-sided book,
  and on every one of them the best quote read exactly `0.0` - the same value as an absent level;
  1.2% of occupied price cells in all, and 22% at a thin-book stress config where 77% of steps
  were one-sided or empty. No other source of ambiguous zeros exists in the newest frame.
- **Two occupancy rows per snapshot** (`bid_occupied`, `ask_occupied`, 0/1), built in
  `set_agg_LOB` beside the price and size rows so every frame in the stack keeps its own, passed
  through normalisation unchanged, bounded on `[0, 1]`. `book_rows` is 6, a snapshot 66 floats,
  the observation 296. The tokenising encoders carry them as two more channels of each level token.
- **The reference price of a one-sided book is the last trade**, not the lone quote
  (`State_Helper.mid_price`; [05](05_observation_space.md) §2.1). The quote then reads its distance
  from the print. This is the chain `Exchg_Helper.mark_price` has used since S2-5, so the price the
  agent sees and the price it is marked at now agree whenever the book is not two-sided.
- **After:** the row equals `size > 0` on every cell of every step; the zeros that remain (0.66%
  shipped, 11.2% stress) are quotes resting exactly at the last print and are labelled occupied.
- **A correction to §49's story.** The extreme price tails found while deriving the S4-15 bounds
  were traced cell by cell: every one sat in a book whose midpoint had random-walked down to one to
  three ticks, mostly two-sided. They are S3-15's additive-tick coordinate, not the one-sided
  fallback; §16.22, [05](05_observation_space.md) §1.2 and the S3-14 row now say so.
- **Layout version 4.** A version-3 checkpoint is refused by name (S4-19).
- **Tests.** `test_occupancy_channel.py` (11); one more branch of the reference chain in
  `test_obs_market_features.py`; the width literals in five test files follow the layout. Suite:
  **1,049 unit + 156 integration**.

## 51. The book as a fixed tick-offset grid (S3-15; layout version 5)

The second pre-existing S3 row taken through the measure-first pass
([16](16_verification_log.md) §16.24).

- **Measured first.** In the `levels` layout the best occupied level sat 3.8 ± 2.5 ticks from the
  reference under random play, its price changed on 35–54% of steps, and the action's price code
  *j* landed anywhere from 0 to 20 ticks out with codes 1–6 indistinguishable. A ±10-tick window
  around the reference held 72.5% of resting volume.
- **`book_mode: "grid"`, the new default** ([05](05_observation_space.md) §1.4). Two size rows over
  `2 k_rows + 1` tick offsets from the reference price `R` (the §2.1 chain snapped to the tick);
  cell *c* is the price `R + (c − k_rows) × tick`; every frame in the stack is re-gridded against
  the newest `R_t`, so a resting order sits in the same cell of every frame. 48 floats per snapshot,
  224 in all. The raw six-row frame is unchanged underneath, which is what makes the re-gridding
  possible and keeps `agg_LOB_raw` and the L1 reads as they were.
- **The action shares the grid** ([06](06_action_space.md) §2.1.1). Price code *j* quotes exactly
  *j* ticks from `R` on the passive side; the offset head still shades by a tick; ghost pricing is
  a `levels`-mode path. After: code *j* lands at *j* ± 0.9 ticks, and the window now holds 93% of
  resting volume because the agents quote on it (99.5% at ±16).
- **`levels` is kept** as the other value of the key, per env instance, so `train.compare --set
  book_mode=levels` runs the comparison. `TrainConfig.book_mode`, the env config and the layout
  stamp carry it; a checkpoint from the other mode is refused by name, which matters because the
  two widths coincide at one `n_hist`.
- **Consumers follow the mode by name.** `ObsLayout` infers the mode from the space (default
  first) and exposes `row_slice`; the tokeniser puts own sizes on the cell their tick offset names;
  the probe's `depth_imbalance`, the visualizer and `print_table` address rows by name.
- **`train.compare --set FIELD=VALUE`** overrides any `TrainConfig` field for every run, coerced to
  the field's type - the switch the remaining S3 comparisons need.
- **Tests.** `test_grid_book.py` (14), two more in `test_layout_version.py`; the `levels`-mode
  tests build that mode explicitly. Suite: **1,065 unit + 156 integration**.

## 52. Episode horizons: fixed, or drawn from a range

`episode_length_mode` in the env config ([18](18_configuration.md) §3.4): `"fixed"` is the
behaviour to date, every episode truncated at `max_step`; `"random"` draws each episode's horizon
uniformly from `[max_step_min, max_step_max]` with the env's seeded generator, reports it once as
`episode_horizon` in the reset infos, and keeps it out of the observation - `time_left` counts
against the latest possible end, so the policy sees a bound but not the draw. Truncation lands on
the draw; bankruptcy termination is unchanged; `TrainConfig.train_batch_size` is sized by the mean
of the range. `test_episode_horizon.py` (14). Suite: **1,079 unit + 156 integration**.

## 53. Action masking: what is impossible is never chosen

The recommendation of the last review, done as asked: mask what is impossible, let the policy
learn what is merely unwise ([06](06_action_space.md) §7, [16](16_verification_log.md) §16.25).

- **The observation carries the mask.** Nine `can_<category>` entries close each agent's private
  block (41 fields; 233 floats in grid mode), set by `Action_Helper.action_mask_for`: a modify or
  cancel needs a resting order on that side, a market or limit order needs to pass the same cash
  check that judges the order, for the minimum size at the reference price. Pass is always
  possible. Layout version 6.
- **The modules honour it.** `CDAPPOTorchRLModule` adds −10⁹ to a masked category's logit on every
  forward pass, and is now the module for the `mlp` path too (stock encoder and catalog, so nothing
  else changes); `RandomRLModule` redraws a masked category among the possible ones. Where the mask
  and the logits sit is derived from the spaces (`train/model/action_mask.py`).
- **Measured.** Unmatched actions under random play: 29.6% → 0.2% of agent-steps (the residue is
  an order filled earlier in the same step's shuffle). Rejections at the thin-cash stress config:
  33.9% → 33.2% - size-driven, out of a category mask's reach, and a pointer at S3-1 to S3-3.
- **`action_mask: false`** makes the env emit all ones, same layout, for the unmasked baseline in
  `train.compare`.
- **Tests.** `test_action_mask.py` (16). Suite: **1,095 unit + 156 integration**.

## 54. Pluggable matching, and fair clearing within a step (S3-25)

As asked: fifo stays the default, the allocation rule and the step's clearing are pluggable, and
orders that cross within the same instant can be cleared without the shuffle deciding
([06](06_action_space.md) §8, [16](16_verification_log.md) §16.26).

- **`matching_rule`** on `OrderBook` (keyword-only): `fifo` or `pro_rata`. `allocate` is the one
  place a level is shared out; `process_order_list` executes its answer. Pro-rata floors to whole
  contracts and hands the residue out in time order, so totals are exact.
- **`step_clearing: "batch"`**: `OrderBook.begin_batch` queues the step's new market and limit
  orders and a modify's re-entered quote; `clear_batch` clears them against the resting book at one
  uniform price - volume-maximising, then least imbalance, then nearest the reference, which is a
  candidate - with resting orders first at the margin and the batch rationed under
  `matching_rule`; leftovers rest or lapse as before. `Exchg_Helper.do_actions` runs it and settles
  each trader through `Trader.settle_batch`, which books a same-batch counter party without an
  escrow release (`counter_party['resting']` on the record). The per-action trade lists stay
  aligned with the shuffled actions for the render path.
- **Measured.** Sequential: the first agent in the shuffle fills 58.1% of its fresh orders, the
  last 49.1%, monotonically; 1.58 prices per trading step. Batch: 57.7% to 57.1%, one price, 43
  contracts a step against 51. NAV conserved exactly under all four combinations.
- **Both are env-config keys and `TrainConfig` fields**, for `train.compare --set`.
- **A settlement bug the clip counter found.** The first batch compare showed `obs_clip_fraction`
  0.02–0.03: `cash_on_hold` a few contracts negative, because a resting order filled at a better
  price than its limit released escrow at the trade price while it had posted it at the limit.
  `settle_batch` re-bases the escrow first; NAV conservation alone had not caught it, S4-15's
  counter did.
- **Tests.** `test_matching_regimes.py` (19) at the book, `test_clearing_env.py` (13) through the
  env. Suite: **1,127 unit + 156 integration**.

## 55. Taking a trained policy out of a checkpoint (`train.export`)

[14](14_perspective_ai_engineer.md) §5.9 listed "no inference/serving path" as a production gap.
`evaluate.py` closed half of it — a checkpoint can be *run*. This closes the other half: a
checkpoint's weights can be taken *out*, and the module to take is chosen for you.

- **`python -m gym_continuousDoubleAuction.train.export --checkpoint <iter_n> --out champion.pt`**
  writes a `torch.save` of one module's `state_dict`, plus what makes those tensors mean anything:
  the module id and class, the checkpoint and iteration, the promotion record, and the
  observation/action layout stamp (§47.5). `--list` prints the checkpoint's modules and its
  champion table without exporting; `--module-id` names a module directly.
- **The default is the league's winner.** With no `--module-id` it reads `champion_history` from
  the `league_state.json` the checkpoint already carries and takes the champion with the best
  recorded return — no unpickling, no `Algorithm` restore.
- **And it says that this is a guess.** A champion's `return` is its score relative to the league
  of the iteration it was promoted in, so two champions' returns are not comparable; `--list` says
  so in its own output and points at `train.evaluate --seed`, whose per-module table settles it on
  shared seeds and names a module id to pass back.
- **A foreign layout warns rather than refuses**, unlike `evaluate`. Nothing here drives the env,
  reading old weights is a reasonable thing to want, and the stamp travels in the file either way.
- **No second path resolution.** The module directory inside a checkpoint is resolved by
  `probe.features.load_module`, which already knew where one lives and already had the error that
  names the modules actually present; `_available_modules` became public as `available_modules` for
  the `--list` output rather than being reimplemented.
- **Deliberately not TorchScript or ONNX.** The architecture is rebuilt from the checkpoint's own
  spec, so reloading needs `ray[rllib]` and this package. A frozen graph would be a second
  definition of the network to keep in step with the first, and §5.9 still names it as open.
- **Tests.** `test_export.py` (17) for the choice and the record, integration
  `test_export_checkpoint.py` (7) for a real train → promote → save → export → reload round trip,
  which asserts the exported tensors equal the source policy's rather than a fresh initialisation.
  Suite: **1,144 unit + 163 integration**.

## 56. Maintenance margin, liquidation in the book, and ADL as the backstop

A bankrupt trader used to keep its position: terminated at NAV <= 0 with its resting orders
pulled, but still short and still marked to market to the end of the episode. In
`CDA_train.ipynb` one went on to -1.9M from a 1M start, and every contract of that loss was
collected by the agents on the other side from a counterparty that could not act and whose policy
was never charged for it ([04](04_accounting.md) §8).

- **Maintenance margin.** At the end of each step, after `mark_to_mkt`, a live trader with
  `nav <= maintenance_margin * |net_position| * mark` is closed out. Default 0.3, the short-stock
  maintenance of FINRA Rule 4210. Positions are fully paid, so only shorts breach; an all-in short
  is closed after a 54% rise rather than run past bankruptcy at 100%.
- **A, the book.** Resting orders cancelled, then an immediate-or-cancel order for the whole
  position limited to the bankruptcy price, so the book stage cannot take NAV below zero. Real
  fills against orders others chose to rest; they print.
- **B, ADL for the remainder.** At the trigger mark, pro rata to the live opposite positions,
  whole contracts. Always completes (positions sum to zero) and moves no NAV. Not printed.
- **After.** Flat; trades on if NAV > 0, terminated flat if not, so a terminated NAV is frozen and
  exact. Liquidations cascade until nobody is in breach, most distressed first. The reward spans
  the whole step including the close-out (`prev_nav` is kept across the re-mark), and forced fills
  are not charged `trade_penalty`.
- **Observable.** Info and episode-record columns `num_liquidations_step`,
  `liquidated_book_qty_step`, `liquidated_adl_qty_step`, `adl_qty_step`; training metrics
  `liquidations` and `liquidation_adl_fraction`. `liquidation: "off"` is the old behaviour for
  `train.compare --set liquidation=off` (not `"none"`, which `--set` parses as null).
- **Measured** at the training config (8 agents, 4,096 steps, random play, 12 seeded episodes):

  | | `off` | `market_adl` |
  |---|---|---|
  | Bankruptcies | 3 | **0** |
  | Terminated still holding a position | 3 | 0 |
  | Liquidations | - | 8 |
  | Lowest final NAV | -175,468 | **+227,775** |
  | Episodes whose reported NAVs miss the ledger | 3 | 0 |
  | Ledger conservation | exact | exact |

- **ADL does most of the closing here: 88% of liquidated contracts.** Not the band - in all 8
  liquidations the depth inside it was the whole opposite side, and all of it filled. The book is
  simply small next to the positions: liquidated shorts of 2,587-4,925 contracts against 0-1,328
  resting on the ask side. That is a property of an 8-agent market under random play; a real venue
  has outside liquidity and ADL is rare. `liquidation_adl_fraction` is the number to watch as
  policies learn to quote.
- **Tests.** `test_liquidation.py` (14): the trigger, the band, book then ADL, a gap past
  bankruptcy, the reward across the close-out, termination flat, the pro-rata split, `"off"`, the
  config. Suite: **1,165 unit + 163 integration**.

## 57. Gradual liquidation (`liquidation: "gradual_adl"`)

§56 closed a liquidated position in one sweep, and the book took only 12% of it: the forced order
emptied the whole opposite side and ADL did the rest. A real engine works a large position over
time so the book can refill; this is that, as a third mode ([04](04_accounting.md) §8.5).

- **Frozen, then sliced.** On breach the margin call pulls the resting orders and the account is
  frozen (`liquidation_steps_left`; `Trader._order_approved` refuses every order, so the action
  mask shows only pass). Each step closes `ceil(remaining / steps_left)` in the book, IOC, inside a
  bankruptcy band recomputed from that step's NAV and mark; the shortfall rolls forward; ADL takes
  what is left on the last of `liquidation_horizon` steps (default 10).
- **Equity runs out midway** -> the remainder is closed at once, book at the mark then ADL, so a
  terminated trader is still always flat. Irreversible once started; counted once, when it starts.
- **`liquidation_horizon: 1` is `market_adl`** exactly, and `market_adl` reproduces §56's numbers
  to the contract, so the refactor that shares the book and ADL stages changed nothing there.
- **Measured** on §56's 12 training-config episodes of random play:

  | | `market_adl` | `gradual_adl`, h=10 | `gradual_adl`, h=30 |
  |---|---|---|---|
  | Liquidations | 8 | 8 | 10 |
  | **Closed by ADL** | **88%** | **48%** | **13%** |
  | NAV change, trigger to flat (mean) | -1,856 | -40,348 | -56,264 |
  | Agent-steps frozen | 0 | 72 | 290 |
  | Lowest final NAV | +227,775 | +222,152 | +182,210 |
  | Bankruptcies / terminated with a position | 0 / 0 | 0 / 0 | 0 / 0 |
  | Ledger conservation, reported = ledger | exact | exact | exact |

  The trade-off real engines weigh, measured. A longer horizon moves the close from ADL into the
  book - 88% -> 13% forced on the other side - but the position stays open for longer, so the
  liquidated trader pays for the price that keeps moving and for climbing the book slice by slice:
  -1.9k to -56k between trigger and flat. The run at h=30 diverges into a different market (10
  liquidations), so its contract totals are not directly comparable with the other two.
- **Default unchanged** (`market_adl`); `train.compare --set liquidation=gradual_adl` and
  `--set liquidation_horizon=N` compare them.
- **Tests.** `test_liquidation.py` 14 -> 22: the exact slice sequence (23, 23, 4, then ADL 40), the
  freeze and the mask, the freeze lifting, equity running out midway, counted once, horizon 1 ==
  market, config. Suite: **1,173 unit**.


## 58. The README stops being the documentation index

The top-level `README.md` had grown into a second copy of the documentation's front matter: the
system diagram, the documentation mindmap, five document tables, eleven reading paths and a status
paragraph, 228 lines in all. Each now lives in one place under `doc/`, and the README is the
orientation page it was meant to be.

| Was in the README | Now in |
|---|---|
| The "system at a glance" diagram | [02](02_architecture.md) §2.0, the canonical copy, now coloured by package. The README keeps a copy marked as such |
| The documentation mindmap, the five document tables, the reading paths | [doc/README.md](map.md), new. Links rewritten relative to `doc/`; a row added for [README_v1.md](https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction/blob/original_v1/README.md) |
| The "Main problems" status paragraph | [15](15_findings_and_recommendations.md) "Status in brief" |
| Summary, v1 pointer, acknowledgements, disclaimer, citation | still the README, verbatim |

The README gained a quick start, with its three commands copied from [26](26_runbook.md) §26.2 and
§26.4.

**New diagrams**, all Mermaid and all coloured with one palette, so a colour means the same package
everywhere: blue `envs/exchg/` and `train/`, green `envs/orderbook/`, red `envs/agent/` and
`envs/account/`.

- [02](02_architecture.md) §2.2: the four layers as a dependency stack, with `config_loader` and
  `logging_setup` cutting across them.
- [25](25_continual_backprop.md) §2.5: how the one Learner class is assembled. The encoder picks
  the base, then Continual Backprop and tuned Adam compose over it as mixins. A table of the
  resolved class for every encoder follows it, and [22](22_jepa_integration.md) §4.2 now links
  there and states the EMA `target_trunk` exclusion, which it had not mentioned.
- [26](26_runbook.md) §26.0.1: every entry point by the goal it serves, each pointing at the section
  with its full invocation.
- [18](18_configuration.md) §8.3: how `train/runtime.py` resolves the platform and the hardware set,
  including the deliberate fallback from `CDA_USE_GPU=true` to the cpu set without CUDA.

**Stale facts corrected where the text moved:**

- The status paragraph said "the agent's own resting orders are still invisible to it, and the
  price level index is still a non-stationary coordinate". Both were closed on 2026-09-18, by §47
  and by the tick-offset grid ([05](05_observation_space.md) §7.4, §7.7). It now says so.
- [01](01_overview.md) §1.4 still gave the observation as 216 floats with a 32-float private block,
  and the action Dict without `order_slot`. It is 233 = 4 × 48 + 41, the private block having
  gained the nine `can_*` action-mask entries (§53), and the Dict has six heads.

Other current-tense mentions of 216 floats or a 32-float private block remain, in 05, 09, 10, 12,
15, 18 and 21. This pass only moved text, so it did not touch them.


## 59. A whole-codebase review, and the docs brought back in line with the code (2026-10-07)

A review of every package — `envs/`, `train/`, `visualize/` and the CLIs — in five slices. 83 raw
findings; each was reproduced before anything was changed, and several did not survive. The ones
that were local and testable are fixed below, one commit each, each with a regression test that
fails on the code before it ([16](16_verification_log.md) §16.27: 39 of 525 tests in the changed
files). Larger ones, which change the game the policy plays or need a design decision, are left
open and written down.

**Fixed, in the simulator**

- A `modify` with nothing to act on no longer cancels the trader's opposite quotes, and is an
  unmatched miss whatever the cash (S3-26).
- Closing escrow is counted in fill order, not time order (S3-27).
- The observation's grid origin and the action's agree at every tick: the stored frame is float64
  (S3-28). Tick 1 was never affected.
- `OrderBook.modify_order` refuses a non-positive quantity (S4-20); liquidation settings refuse
  `null`, booleans and NaN by name (S4-21).

**Fixed, in training and its tools**

- `league.promoted` counts promotions into a full league; `nav_conservation_error` reports an
  iteration's worst episode; the episode account metrics include agents terminated midway (S3-29).
- `train.evaluate` reports a mid-episode bankruptcy, with that agent's fractions over the steps it
  played (S3-30).
- Continual Backprop warns when a module has nothing to replace (it is a no-op on `lstm`), and its
  state stays out of the per-iteration weight sync (S3-32).
- `train.export` handles a champion adopted with no recorded return (S4-22); `train.compare`
  probes its own run's final save and takes list and dict `--set` values as JSON (S4-23);
  `config_loader` hands each reader its own copy (S4-24); the episode recorder never writes a
  fragment marked complete (S4-25); a refused restore stops its algorithm (S4-26); log propagation
  is restored when Ray applies no `LoggingConfig` (S4-27).
- The probe's contiguous split purges the target horizon at its seams (S3-31), and its rank table
  names the threshold it used; the reward charts draw `dead_action_penalty` (S3-33).
- Comments and docstrings that described the code wrongly, including nine that pointed the action
  mask at [06](06_action_space.md) §6 instead of §7 (S4-28).

**Open, recorded:** S2-14, a market order's cash check prices only the touch. Covering the LSTM
in Continual Backprop (S3-32's other half) is open too.

**The docs, synced to the code.** Every present-tense fact was compared with what the code
computes, with a script rather than by eye: test counts, observation widths, the private block,
the action heads, the reward terms, the config keys and values, the package tree, the entry points.
This log and [16](16_verification_log.md) are history and were left as they are.

| Was | Now | Where |
|---|---|---|
| 1,144 unit + 163 integration; `1023 passed`; 112, 153, 156 and 165 integration | **1,214 + 163 = 1,377** | [01](01_overview.md), [02](02_architecture.md), [10](10_testing.md) (header, mindmap, per-file inventory, §6.4.4), [14](14_perspective_ai_engineer.md), [15](15_findings_and_recommendations.md), [26](26_runbook.md) §26.2, re-run |
| a 216-float observation, a 32-float private block | **233 = 4 × 48 + 41** in `grid`, 305 in `levels` | [05](05_observation_space.md), [09](09_distributed_training.md), [10](10_testing.md), [12](12_perspective_rl_researcher.md), [15](15_findings_and_recommendations.md), [18](18_configuration.md), [21](11_logging_and_observability.md#5-distributed-runs-multiple-env-runners-multiple-learners-and-rays-built-ins) |
| `private_dim` 32 = 9 + 2k + 2 + 1 | **41**, with the nine action-mask entries | [05](05_observation_space.md) §1, [18](18_configuration.md) |
| five reward terms | **six**, `dead_action_penalty` included | the system diagram ([README](../README.md), [02](02_architecture.md)), [doc/README](map.md), [11](11_logging_and_observability.md) |
| 44 tokens of 6 channels; `level` is `k_rows + 1` tokens | **88 × 6** in `grid` (22 per snapshot), 44 × 8 in `levels` | [18](18_configuration.md) §5.4, [22](22_jepa_integration.md) |
| the package tree without `liquidation_helper`, `layout_version`, `compare`, `action_mask`, `cbp`, `cbp_learner`, `moe_learner`, the inspect scripts | all listed | [02](02_architecture.md) §2.3 |
| five CLIs missing from the entry points | `evaluate`, `export`, `probe`, `pretrain`, `compare` | [01](01_overview.md) §1.6 |
| "stable rank as the Nature paper defines it" | a threshold rank, not on the papers' scale | [23](23_probe_harness.md) §8, [25](25_continual_backprop.md) |
| `token_embed.token_mlp` covered by CBP | not covered; `lstm` has 0 replaceable layers | [25](25_continual_backprop.md) §3.4 |
| seven `#anchor` links in 15 that resolved nowhere | each points at its heading | [15](15_findings_and_recommendations.md) |
| done steps in 15's suggested sequencing shown as to-do | struck through | [15](15_findings_and_recommendations.md) |
| `cbp_enabled` off "means the learner class is the encoder's, unchanged" | unchanged only when `cbp_metrics_only` is off and Adam is at its defaults | [18](18_configuration.md) §5.6 |

The config tables in [18](18_configuration.md) were checked value by value against the JSON and
agreed already.


## 60. The findings register is mirrored in the GitHub tracker (2026-10-07)

Every documented issue is now a GitHub issue, #91–#225, so the tracker and the docs say the same
thing and an open item can be assigned, discussed and closed by a commit.

- **What was filed:** the 80 S1–S4 findings and the 15 "Resolved since the older documentation
  set" rows of [15](15_findings_and_recommendations.md); its new section of open decisions from the
  2026-10-07 review, R-1 to R-19, which had been only in that review's conversation; the open test
  gaps of [10](10_testing.md) §8; and the logging findings of [21](11_logging_and_observability.md#5-distributed-runs-multiple-env-runners-multiple-learners-and-rays-built-ins) §2, §3 and
  §7. §3.1 of 21 is a statement of what is safe, not an issue, and was not filed.
- **State:** 91 closed as completed, each with a comment quoting how the docs record the
  resolution (and, for the 2026-10-07 fixes, the commit merged in #90); 44 open. A partly fixed
  finding (S2-3, S3-9, S3-32, S4-6, S4-10, and 21 §2.7) stays open for its remaining half.
- **Labels:** `S1-blocking`, `S2-major`, `S3-moderate`, `S4-minor`, `legacy`, `test-gap`,
  `logging` and `needs-decision`; the R items not yet reproduced also carry `question`.
- **Back-links:** each entry in 15, 10 §8 and 21 links its issue. In 15 the link sits on a line
  under the heading rather than in it, so every existing `#anchor` into the register still resolves.


## 61. Exchange fees (S2-3, second half; issue #98)

The reward's cost proxies were fixed earlier (S2-3's first half). What stayed open was a real fee,
charged against NAV rather than the reward, so market making has revenue and crossing the spread has
a cost the ledger sees. It is now there, and **off**.

- **Config.** `maker_fee_bps` and `taker_fee_bps`, in `env_defaults.json` and `train_config.json`,
  both 0, on `TrainConfig` and `train.compare --set`. Basis points of a fill's notional; the taker is
  the aggressing order, the maker the resting one, and a negative maker rate is a rebate.
  `taker_fee_bps >= 0` and the pair must sum to `>= 0`, or two agents trading with each other would
  mint money ([04](04_accounting.md) §9, [18](18_configuration.md) §3.0.4).
- **Settlement.** `Account.process_acc` takes the fee out of cash after booking the fill, exactly
  (a decimal shift, no quotient). A batch counter party that arrived in the same batch is still the
  maker; a self-trade and ADL pay nothing (`fee_role`).
- **The exchange.** Each account keeps `fees_paid`; `env.fees_collected` is their sum, and
  `sum(NAV) + fees_collected == starting cash` holds exactly. The callback's episode-end check adds
  the fees to its sum and its report prints them. Where it cannot read the env's accounts (the carry
  fallback) it assumes none, which is exact at the shipped rates.
- **Cash check.** An order reserves the largest fee on top of its notional, so a fill cannot take
  cash below zero.
- **Unchanged by default.** At 0 every existing test passes untouched; the layout versions and
  checkpoints are not affected, since neither the observation nor the action changes.
- **Review fixes** (PR #227). A resting order escrows its notional but not its maker fee, so a later
  order could spend that cash and a fill then charged it below zero (cash -0.90 in the reproduction);
  the cash check now also counts the maker fee every resting order owes
  (`Trader._resting_maker_fees`). Rates are capped at 1,000 bps. Where the callback cannot read the
  accounts and fees are on, the NAV check is skipped with a warning instead of reporting the fees as
  a violation. In batch mode the same-batch taker is the record's initiator, which is arbitrary
  under unequal rates (R-1); that is documented rather than changed.
- **Second review** (PR #227). `Account` validates the rates itself (`validate_fee_rates`, `MAX_FEE_BPS`)
  instead of only the env, so a caller building accounts directly cannot pass NaN or a negative taker
  rate. An episode the NAV check skipped is counted in its own metric, `nav_conservation_unchecked`,
  rather than passing as clean, and the "fees are on" test accepts any numeric spelling of a rate.
  Two review findings did not reproduce: a closing-only or flipping order drawing cash below zero
  (sequential clearing: 0 negative agent-steps of 2,000, fees on or off). The negative cash seen in
  batch clearing is S2-14's market-sweep gap and occurs with fees off (22 of 12,000 agent-steps).
- **Tests.** `test_fees.py`, 55 (unit 1,214 -> 1,269; suite 1,432). Borrow cost and funding remain
  absent.


## 62. Orders that cannot be paid for no longer fill (S2-14)

A fill could take cash below zero because the cash check priced an order before the price it would
fill at was known.

- **Sequential: the sweep is priced level by level.** A market order was checked at `opening size ×
  the touch`, and a sweep pays every level it takes. `Trader._sweep_cost` walks the opposite book,
  charging the contracts that open at the level they reach, with the closing contracts free and the
  trader's own resting orders skipped (self-match prevention cancels them first). The documented case
  (cash 1,000, buy 10 against 1 @ 100 and 9 @ 200, which left cash at −900) is refused.
- **Batch: re-clear without the orders that cannot pay.** The check runs when an order is queued and
  a batch fills at one price known only afterwards. `OrderBook.clear_batch` now takes an `affordable`
  hook; once a price is chosen it asks, for every order that would trade, whether its owner can pay for
  the fill at that price (`Trader.can_pay_at_clearing`: a market order, a limit sell opening a short,
  and a resting ask that fills above its limit can all cost more). Those who cannot sit out and the
  auction runs again, until everyone left can pay. A market order that sits out lapses and counts as
  rejected, as does a limit order (resting it at its limit would put it beside the orders it could
  not afford to trade with and cross the book; found in review, with the next batch's pairing raising
  on a crossed book), a resting ask stays put, and a leftover limit that would now cross what rests
  lapses uncounted. `Exchg_Helper._clear_batch_and_settle` carries it.
- **Effect.** 11 and 29 overdrawn agent-steps of 51,200 under batch (fees off and at 100 bps; worst
  −278 and −328) become 0 ([16](16_verification_log.md) §16.28). Both changes alter which orders are
  approved, so they alter the game a policy plays under batch clearing and with market orders that
  sweep; sequential runs with orders that do not sweep deeper than cash covers are unaffected.
- **Found and not fixed (S2-15, #228).** Closing a position that is under water realises its loss into
  cash, and the cash check does not reserve for it, so `cash + cash_on_hold` can still go below zero
  with NAV unchanged. Reserving for it changes which closing orders are approved, which is a decision.
- **Tests.** `test_overdraw.py`, 20 (unit 1,269 -> 1,289; suite 1,452).


## 63. Covering a losing short is cash-checked for the loss it realises (S2-15)

Cash moves for the closing part of an order only when the position reaches zero, and then it moves
by the whole `position_val`. A long's is its market value; a short, which posted its notional as
collateral, is worth `2 x cost_basis - |position| x price` and goes negative once the price passes
twice the entry. The cash check returned `True` for an order that only closes and charged a flip only
for what it opens, so covering a squeezed short could take `cash + cash_on_hold` below zero with NAV
unchanged, and the shortfall could surface steps later when a resting bid filled.

- **The reserve.** A buy that takes a short flat or past flat adds `max(0, cost of the covering lots - 2 x
  cost_basis)` to what it must be able to pay (`Trader._loss_on_cover`): at the limit, by the sweep for a
  market order, and at the clearing price under batch (`can_pay_at_clearing`). A partial cover, a short not
  past its collateral and any sell reserve nothing.
- **The consequence, stated.** A trader whose short is under water by more than its free cash can no
  longer flatten it with an order. This is the cash check doing what it is for; the alternative, a
  liquidity margin call, was not built, and `liquidation` (which triggers on NAV) is what removes such a
  trader. Orders that do not cover a squeezed short are not affected.
- **Effect.** 32 and 61 overdrawn agent-steps of 51,200 under sequential clearing (fees off and at 100 bps;
  worst -293 and -340) become 0, with batch at 0 on both sides ([16](16_verification_log.md) §16.29).
  The stress test no longer leaves traders that have been under water out.
- **Review fixes** (PR #229). A resting bid that would cover the short reserved its loss when placed,
  but the reserve is not escrowed, so a later opening order could spend it and the fill then went
  below zero; the loss is now a standing liability across orders (`_resting_cover_loss`), like the
  resting maker fee. The clearing-time check multiplied the loss by the fee rate and the queue-time
  check did not; a fee is charged on a notional, not on a loss, so neither does. Splitting a cover
  was checked and does not escape the reserve: the total realised is the same, and the last piece is
  checked against the basis the first left.
- **Tests.** `test_overdraw.py`, 32 (unit 1,214 -> 1,301; suite 1,464).

## 64. Per-file test counts brought up to date (2026-10-10)

`cda-doc-sync` (`.claude/skills/cda-doc-sync/`) listed 20 lines whose number disagreed with the code.
Fifteen were history and were left: the 168, 193, 216, 224 and 296-float observation widths, each
tied to the layout version or finding it describes, the "five-head" checkpoint note in
[18](18_configuration.md), and the "90 unit tests" in the superseded audit in
[14](14_perspective_ai_engineer.md). Five were current-tense per-file counts and were corrected:
`test_probe.py` 45 to 56 ([10](10_testing.md) §6.5.1), `test_nav_callback.py` 18 to 25,
`test_info_dict.py` 18 to 24 and `test_logging_setup.py` 49 to 61
([11](11_logging_and_observability.md)), and `test_tick_grid.py` 14 to 18
([15](15_findings_and_recommendations.md)). No code changed; the suite is still 1,464 tests.

## 65. `size_mean` is `Box(0, 1)` (S3-1; issue #110)

- **Cause.** `_set_size` takes `abs()` of the Gaussian draw, so `size_mean = +m` and `-m` gave the same size.
  With the range declared as `Box(-1, 1)` half of it was dead, and the best mean was bimodal at `+-m`, which a
  unimodal Gaussian head resolves by drifting to 0, the minimum size. Reproduced before the change: with
  `sigma = 0`, means -1, -0.5, 0, 0.5, 1 gave sizes 50, 25, 0, 25, 50 for market orders and 500, 250, 0, 250, 500
  for limit orders.
- **Fix.** `action_space.size_mean_low` is `0.0` in `config/tunable_constants.json` (a note beside it says why);
  the only Python changes are the version constant below and two comments that named the defect. `abs()` stays, for the tail where a small
  mean plus `size_sigma` can draw below zero.
- **Layout version.** `ACTION_LAYOUT_VERSION` 2 to 3. The head still has the same shape, but a trained mean now
  means something else, so a checkpoint from the signed range is refused at restore instead of loading and acting
  differently. Existing checkpoints must be retrained.
- **Tests.** `TestSizeMeanRange` in `test_new_action_space.py` (4, all of which fail on the signed range), a v2
  refusal in `test_layout_version.py`, and the two version pins moved to 3. PR #270's three validation tests were
  not in the counts either; unit 1,301 to 1,309 (+3 from #270, +5 here); suite 1,472.
- **Not changed.** `size_sigma` (S3-2, #111), which is still inert.

## 66. One `size` head replaces `size_mean` and `size_sigma` (S3-2, S3-3; issues #111, #112)

- **Cause.** The size was two heads, turned into a size by a Gaussian draw inside the env:
  `rint(abs(N(mul * size_mean, size_sigma)))`. Two defects, both reproduced first. S3-2: `size_sigma` is in
  [0, 1] and is an absolute standard deviation against means of 25 to 500, so across its whole range the
  standard deviation of 4,000 limit sizes at `size_mean = 0.5` was 0, 0.37, 0.58 and 1.05 around 250; the head did
  nothing and cost entropy. S3-3: the realised size was not part of the action whose log-probability PPO scores;
  one action under eight env seeds gave sizes 251, 251, 251, 253, 250, 250, 252, 251.
- **Fix.** One head, `size`, `Box(size_low, size_high)` = `Box(0, 1)`: the fraction of the size ceiling. The env turns
  it into `rint(size * mul) + min_size` and draws nothing. The issues offered "scale it, or delete it" for the sigma
  and "emit size directly" for the draw; the second makes the first moot, so the sigma is deleted. A value outside
  the range is clipped, and `Action_Helper` refuses `size_low < 0`. The multipliers are unchanged in value and
  renamed `mkt_size_mul` and `limit_size_mul`, since no mean is left; the config keys `size_mean_low/high` and
  `size_sigma_low/high` became `size_low/high`.
- **Layout version.** `ACTION_LAYOUT_VERSION` 3 to 4, `ACTION_KEYS` loses two keys and gains one, and the policy
  head is 29 outputs instead of 31 (the one Box head's mean and log-std). A checkpoint with the old heads is
  refused at restore. **Existing checkpoints must be retrained.**
- **Random play is unchanged.** 40,000 draws of a uniform policy, old formula against new: market sizes mean 24.81
  and standard deviation 14.26 against 24.81 and 14.25, limit 250.37 and 143.77 against 250.36 and 143.77, the largest
  difference in any one size 4. The baseline opponents and the random-play figures in
  [16](16_verification_log.md) do not move.
- **Seeded runs differ.** Per-step order sizes no longer consume the env's random stream, so a seeded episode is not
  the one it was; nothing that holds for every seed changed (the overdraw and conservation stress tests pass).
- **Tests.** `TestSizeHead` replaces `TestSizeMeanRange` (4 to 8); v2 and v3 refusals in `test_layout_version.py`;
  the action dicts across the suite lose `size_sigma` and rename `size_mean`; the policy-head widths in `test_cbp.py`
  are 29. Unit 1,309 to 1,314; suite 1,477.
- **#113 (S3-4, the `tick_size`) needed nothing.** It was already fixed and closed; `OrderBook(0.0001, 10)` is still a
  `TypeError` and `test_tick_grid.py` still passes (18 tests).

## 68. CI starts again: the allowed-actions list (issue #272)

- **Symptom.** From 2026-10-14 every run of the `tests` workflow ended in `startup_failure` with no jobs, for pull
  requests, pushes to `master` and a manual dispatch alike. The workflow file had not changed since 2026-08-18.
- **Cause.** The run annotation (the API does not return it) said the repository's Actions policy refused
  `actions/checkout@v4` and `actions/setup-python@v5`: only actions owned by the repository's owner or created by GitHub
  are allowed, and all must be pinned to a full-length commit SHA. GitHub refuses the workflow before scheduling a job.
- **Fix.** A repository setting, not a file in the repository. The owner added
  `actions/checkout@11d5960a326750d5838078e36cf38b85af677262` (v4.4.0) and
  `actions/setup-python@a26af69be951a213d495a4c3e4e4022e16d87065` (v5.6.0) to the allowed actions under Settings,
  Actions, General. Those SHAs are what the `v4` and `v5` tags pointed at, taken with `git ls-remote`.
- **Verified.** A manual run on `master` after the change (run 99, `e758d8b`) started both jobs and passed: `test` in
  about five minutes, `packaging` in under one. Runs 96 to 98, before the change, had not started.
- **The workflow still says `@v4` and `@v5`.** It was not edited, and it ran. If the policy is tightened again, pin the four
  `uses:` lines in `.github/workflows/tests.yml` to those SHAs. Pushing a workflow file needs the `workflow` scope on the
  token; the session's token has none.

## 69. Entropy bonus, a reachable champion threshold, and a guard against passive champions (S3-11; issue #123)

- **Reproduced first.** The built `PPOConfig` had `entropy_coeff` 0.0; `std_dev_multiplier` was 0.1; and a league whose
  `policy_0` did nothing (return 0.0) against six modules losing money (−98 to −50) promoted `policy_0` on iteration 1.
- **Entropy.** `ppo.entropy_coeff` 0.01 falling linearly to `entropy_coeff_final` 0.001 over `entropy_decay_iters` 16
  iterations, passed to RLlib as the schedule `[[0, 0.01], [train_batch_size × 16, 0.001]]` (or as a constant when the two
  agree; both 0 is the old behaviour). Checked on a real run: after two iterations of 256 steps each, RLlib reports
  `curr_entropy_coeff` 0.008875, which is the linear value at 512 of 4,096 steps. The values are the usual PPO range, not
  tuned on this env.
- **Multiplier.** 0.1 to 1.5, the bottom of the issue's 1.5 to 2.5. The top of that range is not safe: with n modules no
  module is more than `sqrt(n − 1)` population standard deviations above the mean (2.65 at the default 8, 1.73 at 4), so
  a multiplier at or above it never promotes anyone. `SelfPlayCallback` now warns at construction when it is.
- **Guard.** `league_self_play.min_champion_trades` 1.0. The env runners log each module's trades per episode
  (`module_trades_per_episode`, `reduce="mean"` over the iteration, 0 for an agent that never traded); the driver refuses a
  candidate under the bar, logs a warning, and sets `result["league"]["refused_passive"]`. A refusal starts no cooldown and
  evicts nothing. Missing counts warn and do not block. Without the guard the do-nothing policy is promoted at 0.1 **and
  at 1.5**, so the guard is a separate fix, not a consequence of the multiplier.
- **Behaviour change.** A default run now has an entropy bonus, promotes fewer champions, and promotes none that
  stopped trading. Pre-existing checkpoints still load (none of this is in the layout stamp), but a resume takes its
  config and its pickled callback from the checkpoint, not from the file, so such a resume keeps the old behaviour.
  The review of this change found two things about that, both fixed: a callback pickled before the guard had no
  `min_champion_trades` and raised `AttributeError` at its first champion check (reproduced), so `__setstate__` now
  gives it 0, guard off, with a warning; and `entropy_coeff` was not in the restore's config comparison, so a resume
  silently kept the checkpoint's 0.0, so it now is, and the usual "the restore ignores this edit" warning appears. The
  checkpoint's `std_dev_multiplier` is likewise whatever it was pickled with, as it has always been.
- **Tests.** `test_champion_guard.py` (26) and `integration/test_champion_guard_wiring.py` (3), one more restore test in
  `test_checkpointing.py` and one in `test_distributed_observability.py`, which shows the per-module trade counts
  arrive from a remote env runner. The five
  `test_champion_trigger.py` tests that hand-build leagues of three or four modules now pin `std_dev_multiplier` 0.1,
  since nothing in such a league can sit 1.5 deviations out. Unit 1,314 to 1,341, integration 163 to 167; suite 1,508.

## 70. Continual Backprop covers an LSTM core: `cbp_scope: "recurrent"` (S3-32; issue #141)

- **What was open.** Under the original scope, layer discovery found 0 replaceable layers in the `lstm` encoder (it has no
  two-Linear block), so `cbp_enabled` there trained exactly like CBP off. The state-sync half of S3-32 and a warning had been
  fixed in §59; covering a recurrent core was left open.
- **Fix.** A second scope. `feedforward` is unchanged. `recurrent` adds the hidden units of the top layer of an `nn.LSTM`
  core as a `RecurrentLayer`. PyTorch stacks the four gates, so a unit `i` is: incoming, rows `i, H+i, 2H+i, 3H+i` of
  `weight_ih` and `weight_hh` and of both biases; outgoing, column `i` of `weight_hh` and of each head Linear reading the
  LSTM's output. A replacement resamples the first (biases to 0) and zeroes the second, as for a Linear, with the four
  self-recurrent entries ending at 0. The utility, the Adam-moment reset, the mean weight magnitude, the device and the
  trained check were moved onto the layer classes so the algorithm asks every layer the same questions; the forward hook
  takes the sequence out of the LSTM's `(output, (h, c))`.
- **Result.** `lstm` finds 2 layers per trainable module (the actor's and the critic's; 1 under `vf_share_layers`) under
  `recurrent` and 0 under `feedforward`; `mlp`, `transformer` and `moe_transformer` find the same layers under either. In a
  real PPO update, through RLlib's recurrent connectors, units are replaced and the metrics are logged. The no-layer warning
  now names `cbp_scope "recurrent"`.
- **Checked on the output, not only the weights.** After a replacement, resampling the new unit's incoming weights again
  changes the network's output by nothing, and the output equals the old network with that unit's outgoing weights zeroed.
  Removing the `weight_hh` column zeroing, or the incoming-row Adam reset, each fails tests.
- **Not claimed.** That CBP helps a recurrent policy: the papers do not test one, and doc/25 §3.3 (the effect is not
  detectable at this repo's update count) applies unchanged. Only the top layer of a stacked LSTM is covered; the cell state
  is not reset; the activation statistics are taken over every row the LSTM processes, padding included, and how much
  that matters was not measured; `token_mlp` is still not covered. Review found one thing this does not fix: with
  `encoder_type: "lstm"` a league run fails in sampling at the first iteration after a champion is added, with CBP off as
  well (#278), so recurrent CBP cannot yet run through a full league.
- **Tests.** `test_cbp_recurrent.py` (21), five in `integration/test_cbp_wiring.py` (a real LSTM update, replacements,
  metrics, finite loss, state keyed by layer name and round-tripped), and the device-placement test in `test_cbp.py` now
  checks the property it was only inspecting the source for. Unit 1,341 to 1,363, integration 167 to 172; suite 1,535.

## 71. A league run on `lstm` no longer fails at its first champion (issue #278)

- **What was open.** With `encoder_type: "lstm"`, sampling raised in the first iteration after a champion was added
  (found while reviewing §70, reproducible with CBP off). It needed one stateful module serving two agents in the same
  step, which happens when a champion is drawn for both opponent slots.
- **Cause.** RLlib's `TorchMultiDistribution.logp` squeezes a trailing 1 off a `Discrete` value. For a stateful module at
  inference the trailing 1 is the time axis: the value `(B, 1)` became `(B,)` and broadcast against the `(B, 1)` batch shape
  to `(B, B)`. With one agent that is `(1, 1)` and looks right; with two, each item's `action_logp` had length 2 and the
  connector's `np.squeeze(axis=0)` raised. A stateless module has no time rank; `mlp` gives `(B,)` for any batch (measured).
- **Fix.** `train/model/action_dist.py` adds `time_rank_safe`, a cached subclass whose `logp` squeezes only when the value has
  more dimensions than the distribution's batch shape. `CDAPPOTorchRLModule.get_inference_action_dist_cls` returns it, and
  the exploration and train getters delegate there, so every trainable module and every champion (built from the same
  class) gets it. Measured on the real `lstm` module: two agents gave `(2, 2)` before, `(2, 1)` now; one agent `(1, 1)`.
- **Result.** The reproduction (an `lstm` league with a champion forced in) trains four iterations that previously failed on
  the first.
- **Not claimed.** The training path (sequence length 20) was not changed and was not the failing path. Whether any run's
  learning differs now that a baseline's or champion's `logp` is the right shape was not measured; nothing reads it.
- **Tests.** `test_action_dist.py` (15) and `integration/test_stateful_logp.py` (7); the stateful-module cases fail on the
  previous source. Unit 1,363 to 1,378, integration 172 to 179; suite 1,557.

## 72. Pretraining no longer saves a collapsed or diverged encoder (issue #239)

- **What was open.** Two gaps in `python -m ...train.pretrain`. `main` called `save` before it looked at the report, so a
  collapsed encoder (`latent_std < 0.1`) was on disk with `encoder.pt`, `rl_module/` and a matching fingerprint, which
  `verify_fingerprint` accepts and a `pretrained_path` run would load. And `PretrainReport.collapsed` was
  `latent_std[-1] < 0.1`, which is False for NaN, so a diverged run (or one whose validation batches all returned no stats,
  leaving `latent_std` NaN) exited 0.
- **Reproduced first.** On the previous source: a report with a NaN `latent_std` was not `collapsed`, and `main` with a
  collapsed report exited 1 with the weights and fingerprint already written.
- **Fix.** `PretrainReport.diverged` is true for no `latent_std` reading or any non-finite loss or `latent_std`;
  `collapsed` is now "unusable" (diverged, or `latent_std < 0.1`), and the summary says DIVERGED or COLLAPSED accordingly.
  `main` prints the report, returns 1 and writes nothing when the run is unusable, and saves only otherwise. A checkpoint
  already in `--out` is left as it was.
- **Not claimed.** The 0.1 threshold is unchanged and still a literal in code, not a config value. A run that is finite and
  above it is not thereby shown to be good.
- **Tests.** Ten in `test_pretrain.py` (26 to 36); eight fail on the previous source. Unit 1,378 to 1,388; suite 1,567.

## 73. The comparison driver probes under the run's env config (issue #261)

- **What was open.** `train.compare` trained each run from the overridden config (`--set book_mode=levels`, `n_hist`, the fee
  rates, `--config`) but built the shared probe corpus with `from_rollouts(num_episodes, max_step, num_agents, seed)`, which
  takes no env config, so the corpus was always the default layout (233 floats in `grid` mode). The probe then fed those rows
  to modules trained on another layout: a shape error, or, where the widths matched, scores that meant nothing.
- **Reproduced first.** `from_rollouts` had no `env_config` argument; the compare driver passed none. With the config applied,
  `book_mode=levels` gives 305-float rows and `n_hist=2` gives 137 (2 x 48 + 41).
- **Fix.** `from_rollouts(env_config=...)`. The dict is copied, never modified; `num_agents`, `max_step`, `init_cash` and
  `is_render` still come from the explicit arguments. `train.compare` passes `base.env_config`.
- **Not claimed.** `train.probe` and `train.pretrain` still collect in the default layout; neither takes an env override, and a
  checkpoint probed through `train.probe` is still built from the default env config (R-17, issue #187). `episode_length_mode`
  is passed through, but the rollout loop still runs `max_step` steps and stops early only when the env does.
- **Tests.** `test_probe_corpus_config.py` (8); seven fail on the previous source. Unit 1,388 to 1,396; suite 1,575.

## 74. The liquidation band allows for the taker fee (issue #233)

- **What was open.** `LiquidationHelper` closes a position through `_process_trades`, which charges the taker fee since the exchange fees (issue #98,
  PR #227). `_bankruptcy_price` was sized from the mark and NAV alone, and `_liquidate_one` documented that the final NAV is
  `>= 0` whenever `nav_before` was. A trader closed at its band price therefore paid the fee on top and could end negative,
  with the loss going to nobody (money was conserved; the fee sits on the exchange ledger).
- **Reproduced first** (the issue said "not reproduced"). With `taker_fee_bps=10`, agent_0 short 90 @ 100 and a mark of 210
  has NAV 91 (10,000 less the 9 it paid to open and the 90 x 110 loss). Another trader offering all 90 at 211, the old band,
  filled in full and left NAV at **-17.99**.
- **Fix.** The band is the price at which NAV is zero after the fee: `(mark + cushion) / (1 + rate)` to buy back a short,
  `(mark - cushion) / (1 - rate)` to sell a long, `cushion = NAV / |pos|`, `rate = taker_fee_bps / 10,000`. At a rate of 0
  it is the old band exactly. Whatever the tighter band refuses goes to ADL, which pays no fee, so the guarantee holds for
  the whole close. A partial fill (a `gradual_adl` slice, a thin book) pays a smaller fee at no worse a price, so the
  whole-position band is conservative for it. Fee rates are capped at 1,000 bps, so `1 - rate` cannot reach zero.
- **Chosen over exempting the forced close from the fee,** the issue's other direction: a real venue charges a liquidation
  fee, the fee stays on the exchange ledger, and §9 already said the forced close pays. `doc/04` §8.2 and §9 now say so.
- **Not claimed.** The long-side formula is pinned directly: a fully paid long cannot reach the breach in a real run, so it
  has no end-to-end scenario. A trader already at NAV <= 0 keeps the mark (less the fee) as its band, as before.
- **Tests.** Seven in `test_liquidation.py` (23 to 30); four fail on the previous source. Unit 1,396 to 1,403; suite 1,582.

## 75. The episode record is written at the end of every sample (issue #245)

- **What was open.** `EpisodeRecorder.finish_episode` enqueued a file only once `rows_per_file` (65,536) rows had
  accumulated, and nothing in the callback flushed at a sample or iteration boundary; the tail relied on
  `atexit.register(self.close)`. Ray stops env runners with `ray.shutdown()` or an actor kill, which does not reliably run
  it, so up to `rows_per_file - 1` rows per runner were lost and a short run wrote no Parquet at all. `doc/11` and `doc/21`
  both said a killed run keeps its episodes.
- **Reproduced first** (the issue said "not reproduced"). One env runner, the shipped `episode_rows_per_file`, two iterations
  (eight episodes, about 2,000 rows): **0 Parquet files** after the iterations, and still 0 after `algo.stop()` and
  `ray.shutdown()`. The existing integration test sets `episode_rows_per_file=1`, which writes a file per episode and so
  could not show it.
- **Fix.** `EpisodeRecorder.flush_finished` writes the episodes that have finished, leaves running ones in `_live` (a sample
  boundary is not an episode boundary, and `flush` would have labelled them `episode_complete=False`), and waits up to
  `SAMPLE_END_DRAIN_S` (5 s) for the writer so the file exists when the sample returns. `SelfPlayCallback.on_sample_end`
  calls it, only if a recorder already exists, and a failure there is a warning. Same reproduction: **2 files** after two
  iterations.
- **Cost.** About one file per runner per iteration, each holding the episodes that runner finished in it. `rows_per_file`
  is still the floor within a sample; across samples it no longer is. The byte cap (`episode_max_bytes`) is per file deleted
  oldest first, so many small files are handled as before.
- **Not claimed.** Rows of an episode still running when the runner is killed are still lost until it ends; `close` writes
  them only if `atexit` runs. A runner killed in the middle of a sample loses that sample's unfinished episodes, which is the
  most a periodic write can promise. The 5-second drain is a constant in the module, as `_CLOSE_ENQUEUE_WAIT_S` is.
- **Tests.** Four in `test_episode_record.py` for the recorder, three for the callback hook, and two integration tests in
  `test_distributed_observability.py` at the shipped threshold; six fail on the previous source. Unit 1,403 to 1,410,
  integration 179 to 181; suite 1,591.

## 76. The fourteen S4-minor bugs (issues #230 #232 #234 #235 #236 #237 #240 #241 #242 #243 #262 #263 #265 #275)

Every open issue labelled only `bug` and `S4-minor`. Three more with an extra label (#238, #244, #246) were left alone. Each was
reproduced or its reading checked before the change, and each has a test class in `test_s4_minor_fixes.py` (`test_evaluate_seed.py`
for #243); the unit total goes from 1,410 to 1,486, integration from 181 to 184, suite 1,670.

| Issue | Defect | Fix |
|---|---|---|
| #230 | `validate_fee_rates` refused a `Decimal`, the type `Account` stores | accepts `Decimal` (bool, NaN, infinity still refused); the pair is compared as `Decimal` |
| #232 | `num_orders` decremented before the lookup; `time=0` taken as unset; `OrderList` head/tail left on the removed order | lookup first; `time is not None`; head and tail cleared when the list empties |
| #234 | layout-stamp message said "lacks nothing, has extra nothing" for a reordering | says the order differs and names the first position |
| #235 | `None` module return raised in the best-candidate loop, `_log_iteration` and `export` | `train/returns.py` (`usable_return`, `format_return`) used in all three; `best_champion` also skips NaN |
| #236 | `--set` read any unrecognised boolean as `False` | explicit true and false sets; anything else is an error naming the flag |
| #237 | `$CDA_PLATFORM` was case-sensitive | stripped and lower-cased; empty is unset |
| #240 | an empty recorded observation, or a truncated `progress.jsonl` line, aborted the plots | empty observation is a NaN gap; unparseable lines are skipped with a warning |
| #241 | `config_dir()` took any `<package>/../config` directory | a candidate must contain `train_config.json` |
| #242 | JEPA variance term NaN for a single masked row | hinge skipped for fewer than two rows, `latent_std` NaN meaning not measured; pretraining averages only measured chunks |
| #243 | `evaluate --seed` did not seed sampling | torch and every module's action space seeded per episode |
| #262 | compare table's `seeds` counted non-None returns | counts runs from the rows, `n/N` where they differ, failed runs named |
| #263 | `evaluate --max-step` ignored in `random` episode-length mode | also pins `max_step_min` and `max_step_max` there |
| #265 | cda-doc-sync wrote `/facts.json` when `TMPDIR` was unset | `${TMPDIR:-/tmp}` |
| #275 | `size_high` had no upper bound | refused above 2.0 (the fraction at which an order reaches the maximum) |

- **Reproduced by running.** #230 (the `ValueError`), #235 (the `TypeError` in the best-candidate loop), #237 (the `KeyError`),
  #242 (aux loss NaN with one observation and one masked token, `mask_axis: random`), #243 (two same-seed runs differ). The
  rest were checked by reading the code and are pinned by tests that fail on the previous source.
- **Not claimed.** #242: a NaN `latent_std` can still reach the learner's logged metric for a one-row minibatch (window 1, so it
  affects only that minibatch's value). #243 seeds sampling; it does not make a multi-process run deterministic. #275 chose the
  bound over redefining `mul`, which would change every size. #232's three defects are not reachable from the env today.

## 77. The last three open `bug` issues (#238, #244, #246)

These carried `bug` plus another label (`logging`, `question`) and were left out of §76. After this there is no open issue labelled `bug`.

- **#238, run logging left propagation off.** `configure_run_logging` passed `propagate=None` for an empty `ray_log_encoding`, and
  `configure()` leaves `None` as it found it, so a process that ran once with an encoding (a notebook, a `compare` sweep) kept
  propagation off for every later run without one. Reproduced: `configure(propagate=False)` then `configure(propagate=None)` left
  it False. It now passes `not cfg.ray_log_encoding`, so it is turned back on explicitly. `configure(None)` still means "leave it",
  which `get_logger`'s reconfigure relies on and a test already pins.
- **#246, the byte cap could delete the file it just wrote.** `_enforce_cap` removed files oldest-first until the total fit; one
  file larger than `episode_max_bytes` made the loop remove everything, while `_written_rows` still counted the rows and nothing
  was logged. The newest file is now never a candidate, and a warning (once) says the cap is smaller than one file. The existing
  cap test asserted `<= 1`, which the empty record satisfied; it is `== 1` now.
- **#244, the `apply_env_vars()` contract.** Not reproduced as a failure, and checked rather than assumed: the one configured
  variable, `RAY_DEBUG_DISABLE_MEMORY_MONITOR`, is read in one place in Ray 2.56, `MemoryMonitor.__init__`, which is not run at
  import (only Ray's own `test_utils` constructs one). Every entry point (`train`, `evaluate`, `compare`) calls `apply_env_vars()`
  before `ray.init`. So the code was right and the docstrings in `runtime.py`, the rationale in `logging_setup.py`, the notebook
  comment and `doc/11` were not: they now say before `ray.init`. Tests pin the order in all three entry points and the
  not-read-at-import fact against the installed Ray, so an upgrade that changes it fails there and the call must move ahead of
  the imports.
- **Not claimed.** #244: that variable does not appear to be read by anything in a training run on this Ray at all (the monitor is
  test-only), so it may be inert; that was not investigated further. #246: a cap smaller than one file means the record exceeds the
  cap by up to one file per writer, which is the trade for never writing nothing.
- **Tests.** `test_open_bug_fixes.py` (14); six fail on the previous source. Unit 1,486 to 1,500; suite 1,684.

## 78. S3-moderate: the doc-sync checker (#264) and risk-adjusted metrics (#121)

Two of the five open `S3-moderate` issues. The other three (#122 one resting order per price level, #124 the league ranking signal,
#125 gamma and lambda) are design decisions rather than defects and are not done here; see the end of this section.

- **#264, `claims.py` checked seven number categories, not what the skill promised.** It now also checks the per-file inventory in
  `doc/10` (a wrong count, a stale row, a test file with no row), the code size in `doc/14`, and whether every config key and CLI
  flag in `facts.json` is mentioned in some doc. `facts.py` gains `code` (lines and files of `git ls-files '*.py'`, so a build
  copy or a virtualenv is not counted). `SKILL.md` says what step 2 now covers.
- **It found things on its first run.** The code size in `doc/14` was wrong: it had been kept by adding deltas to a figure of
  unknown origin and read 44,840 lines / 159 files when the repository had 46,352 / 165. It is now the counted value (46,838 /
  168). The inventory was missing two rows and one count was stale (`test_distributed_observability.py`). And 27 config keys and 12
  CLI flags are mentioned in no doc (for example `--env-runners`, `--no-probe`, `cda_compare.probe_seed`,
  `module_id_prefixes.*`, `visualize_paths.*`); those are reported on every run until they are documented, which is the point, and
  were not documented here.
- **#121, no risk-adjusted metrics.** `train/performance.py` (`PerformanceTally`) keeps O(1) state per agent from the exact NAV
  string and net position. The callback logs, per module and meaned over the iteration: `module_sharpe`, `module_sortino`,
  `module_max_drawdown` (over the path; the existing `mean_agent_drawdown` is the last step's), `module_hit_rate`,
  `module_position_turnover`, `module_mean_abs_position`, `module_max_abs_position`. Returns are per step, in `Decimal`, not
  annualised; a metric undefined for an episode is left out rather than logged as 0. Definitions are in the module docstring and
  `doc/11` §1.
- **Not done from #121:** the realised-vs-unrealised P&L split (the account has no realised P&L) and adverse-selection mark-outs.
  Filed as #286. The maker/taker share already existed as `maker_fill_ratio_max`.
- **Tests.** `test_performance.py` (27, against a hand-worked series, plus a real one-runner iteration in
  `test_distributed_observability.py` showing the metrics reach the driver) and `test_doc_sync_claims.py` (13, each check driven
  both ways). Unit 1,500 to 1,540, integration 184 to 185, suite 1,725.

## 79. The three S3-moderate design issues (#122, #124, #125)

These changed behaviour and had more than one reasonable fix, so the choice was put to the owner: raise gamma and set lambda_ (#125),
an opt-in flag (#122), exclude the baselines behind a default-off key (#124). Only #125 changes a default.

- **#125, gamma and lambda_.** RLlib's 0.99 and 1.0 were not config keys at all. `gamma` and `lambda_` are `ppo` keys now (validated:
  gamma in (0, 1], lambda_ in [0, 1]), threaded into `PPOConfig.training`, and part of the restore fingerprint, and ship at **0.999 and
  0.95**: an effective horizon of about 1,000 steps instead of about 100 against a 4,096-step episode, and GAE with its variance
  reduction. **Not tuned and not shown to improve anything**; results at 0.99 / 1.0 are not comparable with these.
- **#122, several orders per level.** `allow_multiple_orders_per_level` (env key, `false` default) makes a limit always a new order.
  One branch in `Trader._get_order_ID`, which `_order_approved` shares through `_replaced_order`, so the cash check charges the
  second order in full instead of crediting a release that does not happen. Checked with random play in both clearing modes (1,440
  steps, 306 price levels holding two or more orders of one trader): escrow equal to the value of what rests, every step.
- **#124, the promotion reference.** The threshold was `mean + k*std` over every module, the frozen baselines included. Measured by
  construction in the tests, the bias runs both ways: baselines just under the learners lower the bar a candidate clears (1.3
  promotes at a pooled 1.27, not at 1.39 over the learners and champions), baselines far below raise it past a learner that is clearly
  ahead (2.0 refused at a pooled 3.33, promoted at 1.86). `promotion_reference: "excluding_baselines"` uses the trainable modules and
  champions. With n modules nobody is more than sqrt(n - 1) deviations above the mean, which two learners and no champion (n = 2) never
  clear at 1.5, so while that set is too small the pooled threshold is used, once warned, and `result["league"]["reference"]` says
  which. A callback saved before the key restores as `pooled`.
- **Not claimed.** That any of the three makes training better. #122 and #124 are off by default and #125 is the usual choice, not
  a measured one; a sweep (`train.compare --set gamma=0.99 --set lambda_=1.0` against the defaults) is the way to find out.
  #124's `excluding_baselines` still compares returns that depend on the role played; it removes the baselines' contribution, not
  the role dependence of the rest.
- **Tests.** `test_s3_moderate_fixes.py` (38). Unit 1,540 to 1,578; suite 1,763.

## 80. S4-minor: the twelve open issues (#286, #273, #268, #267, #266, #251, #250, #249, #248, #247)

Ten of the twelve fixed. **#152** (five mixins sharing one `self`) and **#148** (a formatter pass and a coverage threshold) were not
touched: the first is a redesign of the env, the second a deliberate non-action, and both stay open for the owner to decide.

- **#273, #266, #267, #251.** The layout-version message points at doc/05 "Compatibility"; the CI smoke command quoted in CLAUDE.md and
  doc/27 is the one in `.github/workflows/tests.yml`; doc/27's built skills are links plus evidence; stale texts corrected. Each has a
  test comparing the text with its source (`test_s4_docs_and_tooling.py`).
- **#268.** Config keys and CLI flags that no document mentioned are documented (doc/18, doc/24, doc/26), and a test fails when a key or flag
  is mentioned nowhere.
- **#249, #250.** `test_lint` now covers `tools/` and the skill scripts and checks it reaches the directories it claims to;
  `tools/check_links.py` covers more files and runs as a test (`test_links.py`), since CI cannot be edited.
- **#247.** Hardening: `Account` defaults resolved at call time through a private `UNSET` sentinel; a `RuntimeError` instead of an assert in
  the order book; `settle_batch` checks affordability first; `reset` forwards `seed` and `options`; `config_loader.flat_view` serves
  `TrainConfig` from one cached flattening (23.3 ms to 3.6 ms per instance); one `POOLINGS` for the three encoders.
- **#248.** Profiled first, then only the hot spots: a fast path for plain scalars in `info_helper._plain` and a reference price cached
  per book snapshot. 2.20 to 1.82 ms per step on 8 agents. Left alone: the auction (5%), `_order_approved`'s running totals, `run_all`.
- **#286.** See doc/15 S3-9. Identity checked in 19,200 agent-steps with no violation before it was wired in.
- **Not claimed.** That mark-outs or the split say anything about learning; they are measurements. The speed-ups are on random play with
  8 agents, not on a training run.
- **Tests.** `test_s4_docs_and_tooling.py` (17), `test_links.py` (8), `test_s4_hardening.py` (59), `test_pnl_split_and_markouts.py` (39);
  `test_lint.py` 1 to 3. Unit 1,578 to 1,703; suite 1,888.

## 81. The refactoring review's issues (#252 to #259)

Eight issues from the 2026-10-08 refactoring review, taken in turn. A refactor changes no behaviour, so each was checked against the
previous code as well as the suite.

- **#255, `Account`.** `__init__` keeps the fee rates and calls `reset_acc`; the twelve per-step counters are `STEP_COUNTERS`, zeroed
  by `Account.clear_step_counters`, and a test holds the list to the `*_step` attributes `reset_acc` creates. `reset_acc`'s `cash`
  default is now read at call time (it was an import-time `env_default`).
- **#258, `_plain`.** The array case is one `tolist()` and the dict and list cases test for a plain value before recursing: 127,200
  calls per 300 steps of 8 agents to 24,000. (#248's fast path had already removed most of the cost per call; this removes the calls.)
- **#256, the book.** `OrderBook._side` names a side's own and opposite trees and its crossing test, so market, limit, cancel and modify
  are written once. `Trader.place_order` is guard clauses and a lookup of the placing method (depth 5 to 1); `parse_overrides`
  loops over `_coerce` (depth 6 to 2). `settle_batch`, `_create_order` and `logging_setup.configure` keep their nesting.
- **#252, `clear_batch`.** Four methods (`_clear_round`, `_allocate_side`, `_pair_fills`, `_rest_leftovers`) and a `_Clearing` tuple in
  place of closures over loop variables; `clear_batch` is 24 lines of control flow. Against the previous implementation: 600 random
  multi-step scenarios (both matching rules, with and without the affordability check) gave identical results, tapes and books.
- **#257, `EnvSettings`.** The env constructor reads and validates every key through one frozen dataclass; `TrainConfig.env_config` is
  generated from the same field list and equals the dict it replaces. The mixins keep their keyword signatures, and `Account` and
  `Liquidation_Helper` still validate their own inputs.
- **#254, `train/train.py`.** 2,224 lines became `config`, `build`, `checkpoint`, `progress` and `cli`, with `train.py` holding `train()`
  and re-exporting every name it had, so `from ...train.train import TrainConfig, build_algo, train` and
  `python -m ...train.train` are unchanged. Log lines keep the logger name they had. Eight test patches now target the module a
  name is used in. **Not achieved:** importing `TrainConfig` without Ray, which the issue hoped for; `envs/__init__` and the callback
  module still import it.
- **#253, the callback: partly.** `callbk/nav_audit.py`, `league_stats.py` and `activity.py` hold the ledger reads and NAV sum, the
  idle-and-best-candidate arithmetic and the tally helpers, each with its own tests; the class keeps its method names. The champion
  snapshot, eviction and restore code and the activity logging are still in the class: they are stateful, and moving them changes the
  pickled layout of a callback that Ray ships to every runner. The file went from 1,803 to 1,599 lines.
- **#259, the action mask: not changed.** A per-trader cache of the own-order scans, invalidated by a revision counter on the order
  tree, passed the suite and moved nothing: 1.76 ms/step before, 1.96 after, sequential, 8 agents (the book holds 8.6 orders on
  average, so the scans the issue describes are short). The approval's cost is its own Decimal arithmetic, not the scans. The change
  was reverted. A deeper book, as a trained run may build, was not measured.
- **Tests.** `test_refactors.py` (97). Unit 1,703 to 1,800; suite 1,985.

## 82. Tooling and the mixin design: #148 and #152

Both had been left as deliberate non-actions ("a redesign of the env, not hygiene"; "a formatter pass is one commit of pure churn, to be made on purpose"). They were taken on request, together, because the type checker turned out to measure the second one's problem.

- **The measurement.** `mypy` on `envs/` reported 110 errors, 85 of them one finding: a mixin reading an attribute that another class creates. That is #152 stated as a number.
- **#152, composition.** Four of the six mixins became objects the exchange owns: `RewardModel` (needs nothing from the exchange), `InfoBuilder` (given the mark, the market snapshot, the pass set and the model actions per call), `EpisodeStatus` and `LiquidationEngine` (given a narrow `Venue` protocol: traders, book, tick, step, `mark_price`, `mark_to_mkt`, `is_live`, `invalidate_snapshot`). `Exchg_Helper` keeps the entry points callers use and forwards the old attributes (`env.order_penalty`, `env.done_set`, `env.maintenance_margin`) to their owners, so no caller changed; only the class names in four tests did. The unit suite was unchanged otherwise.
- **#152, what is left.** `State_Helper` and `Action_Helper` still share one `self`. What they share is declared in `SharedState`, and what `Calculate` and `Cash_Processor` share in `AccountState`, for the checker only (nothing exists at runtime). Unwinding the pair into composed objects was not done: they share the observation layout and the book snapshot on every call, and the declaration makes the coupling checkable without that cost.
- **#148, types.** With the shared state declared, `mypy` on `envs/` went from 110 errors to 0. The rest were real: `trade.get('price')` on a required key in the fill path (now `trade['price']`), a `margin_ratio` that returned `None` under a `Decimal` annotation, and untyped dicts. `[tool.mypy]` scopes it to `envs/`; `train/` is not covered. `test_types.py` holds it at zero.
- **#148, format.** One `ruff format` pass over 188 files (6,253 insertions, 3,947 deletions), quotes preserved, notebooks excluded, line length the 100 already configured. The unit suite (1,826 tests at that point) and mypy passed unchanged. `test_types.py` fails if `ruff format --check` finds anything. `ruff` is pinned in the dev extra (formatter output can change between releases), `mypy` is not.
- **#148, coverage.** The unit suite measures **86.4%** line-and-branch (79.1% when the issue was written; the gain is the tests added since). `fail_under = 84` and `__main__` guards are excluded. It applies where `pytest --cov` is run; CI is not changed (no `workflow` scope), so it is a local gate.
- **Not claimed.** That composition makes training better (it changes no behaviour); that the 84% floor is the right number (it is two points under what is measured); that `train/` types are clean (they are not checked).
- **Tests.** `test_composition.py` (24), `test_types.py` (3). Unit 1,800 to 1,827; suite 2,012. Lines of Python 49,399 to 52,193, almost all of it the formatter.

## 83. The five logging issues (#216, #217, #218, #220, #221)

The logging review (doc/21) left five findings about what many processes writing logs do to each other. All five are changes to `logging_setup.py`, the progress broadcast and one callback hook, with four new keys in the `logging` group of `tunable_constants.json`.

- **#216, files.** `prune_worker_logs` runs when a worker opens its log and keeps the newest `file_max_worker_files` (20) worker logs, a log with its backups and head counting as one. `file_keep_head` (on) copies a log to `<name>.head` once, at its first rotation, so the start of a run survives; the existing rotation test now allows that one extra file.
- **#217, learners.** `_broadcast_iteration` also calls `foreach_learner` when the learners are remote. Tested with a fake group only: no profile of this repository runs remote learners.
- **#218, the cluster's own logging.** The broadcast's return value is now each process's run-log path. The driver announces each once and warns, once, when a process meant to write a log has none. `capture_ray_logs` (on) attaches the file handler to `ray`, `ray.rllib` and any other Ray logger with propagation off - found the hard way: RLlib's logger does not propagate, so a handler on `ray` alone saw nothing of its records - with a once-per-record filter so a record reaching two carrying loggers is not written twice.
- **#220, stale tags.** A remote runner clears the iteration in `on_sample_end`; a missed broadcast reads `iter=-`.
- **#221, duplicate console.** A worker writing a file echoes only `worker_console_level` (`WARNING`) and above. **This changes what a console shows**: remote runners' per-episode NAV tables are no longer live there. `INFO` or an empty string restores it.
- **Measured.** A real two-runner, three-iteration run: 0 NAV tables on the console, 6 in each worker's file, `iter=` correct on all but the first (pre-broadcast) line, each file path announced by the driver, and a Ray `DeprecationWarning` present in a worker's log.
- **Not claimed.** That every Ray diagnostic now reaches the run log: capturing does not change what Ray decides to emit, and Ray's own `LoggingConfig` sets `ray.rllib` to the run's level (ERROR in a test process that ran a training), so a warning below that level is never produced. That the pruning count (20) is right for any cluster size (it is a count of logs, not of runners), or anything about multi-node behaviour: nothing here ran on more than one node. The warning for a node that cannot write its log is tested through `_report_runner_logs`, not through a real unwritable node.
- **Tests.** `test_logging_issues.py` (40). Unit 1,827 to 1,867; suite 2,052.

## 84. #253 finished, #259 measured three ways

Section 81 left #253 half done and #259 unchanged. Both were taken again on request.

- **#253, `ActivityLog`.** The per-episode tallies and everything that turns one into metrics (`log_episode`, the module trade and performance metrics, the maker ratio, the reward-term split, the episode account, the prune of episodes that never ended, and the per-step counting that `on_episode_step` did inline) are `ActivityLog` in `callbk/activity.py`. It needs only the mark-out horizons.
- **#253, `League`.** The history, the monotonic id counter, the matchmaking pool and its settings, the champion check (`assess`, which `on_train_result` was 180 lines of), snapshotting, eviction, restore against a sidecar and the mapping function are `League` in `callbk/league.py`. `on_train_result` asks it for an `Assessment` and publishes it. The mapping function closes over the league only, so what is shipped to a runner no longer includes the recorder or the tallies.
- **What the callback keeps.** The RLlib hook signatures, the episode recorder, the NAV audit's orchestration in `on_episode_end`, and every attribute and method name it was reached by (`champion_history`, `available_modules`, `league_state()`, `_activity`, `_create_champion_snapshot_from_policy`, ...) as forwarding properties and one-line wrappers. 1,803 lines became about 750.
- **Old checkpoints.** A callback is cloudpickled into each checkpoint, so this was the risk. `__setstate__` builds a `League` and an `ActivityLog` from a flat state, filling knobs added since (the passivity guard, the promotion reference, the mark-out horizons) as before. Checked against a real pickle written by the previous source, kept as `test/fixtures/callback_before_league.pkl`: the callback loads, keeps its champion history, pool and horizons, its mapping function still maps, and the restored object pickles again. The integration suite (185) passes on the new classes.
- **#259, the action mask: still not changed, and now with the numbers.** The mask is 24% of a step (0.44 of 1.85 ms, timed unprofiled), so the issue is right about the share. Three ways to make it cheaper were built and timed, and none helped:
  1. a revision-keyed cache of each trader's resting orders (section 81): 1.76 to 1.96 ms/step;
  2. a memo around the book-derived helpers, scoped to the mask: 1.64 to 1.76-1.85;
  3. one pass over the book per mask, handed to the helpers, with the cash check memoised through a shared `_ApprovalMemo`: the mask went from 30-32 to 34 microseconds per trader.
  A line-level profile says why: at the shipped settings (fees 0, mostly flat or one-sided traders, about nine orders on the whole book) the scans are a few microseconds of an approval that costs 8-14, and what is left is thirty-odd small Python and `Decimal` operations that sharing does not remove. Stubbing every approval to `True` made a step 32% faster, but that run places orders the real checks would refuse, so it is not a ceiling. All three were reverted. What would help is fewer operations per approval (a float pre-check that proves "clearly affordable" before any `Decimal`), which needs a bound on every term of the check and was not attempted. **The issue is a finding about cost with no cheap fix found; it is closed here as measured, not fixed.**
- **Not claimed.** That the split changes behaviour (the unit and integration suites are unchanged apart from tests that patched a method on the callback now patching it on the league, and tests that built an old-style state now flatten the league first); that the pickled size of a callback changed (it did not matter and was not measured).
- **Tests.** `test_refactors.py` 97 to 117, and the pickle fixture. Unit 1,867 to 1,887; suite 2,072.

## 85. Six test-gap issues (#205, #207, #208, #209, #210, #211)

The test-gap label held six open issues that could be closed without the at-scale `train.compare` run. Five were fixed by tests; one (#208) had been done by #148 and is closed with the figure re-measured. #206 (does an encoder learn) is not touched.

- **#207, a bug found by the test.** All-zero matchmaking weights made every probability NaN and the first episode crashed. `League.get_mapping_fn` now draws uniformly in that case and warns once, and `League.__init__` refuses negative, non-finite, boolean and non-numeric weights by name. 13 of the 20 new tests failed on the previous source.
- **#210, a rotted script.** `envs/orderbook/test/example.py` had been failing its own asserts (they compared the book's printed form and a tape repr, both of which had changed) and `genOrders.py` was Python 2, so its modify and cancel branches could never run. Both are deleted. `test_orderbook_scripts.py` asserts the example's outcomes instead of its output, and runs the generator as a seeded shadow model (25 seeds) that rebuilds the book from trade records alone. The mypy and coverage excludes for that directory are gone.
- **#211.** `test_visualize_scripts.py` runs the loader, the six chart scripts, `run_all` and both inspectors on synthetic Parquet and `progress.jsonl` runs from a temporary working directory and asserts on the data each plot reads. `visualize/` was omitted from coverage; it is measured now (79 to 100% per module).
- **#209.** `test_speed_regression.py`: budgets as multiples of a same-process calibration loop (about 10x over what the code costs), plus two self-scaling checks. Injecting an O(n) scan per insert fails two tests; a 20 ms slower step fails the third. (The file is not `test_performance.py`, which already holds the S3-9 risk-metric tests.)
- **#205.** `test_obs_information.py` (30 tests, both book modes): different resting prices, sizes and sides give different observations, a trade shows in the flow fields, accounts differ by owner, and each field meant to carry information moves under random play. Reintroducing the dead tape loop, dropping the ask row from the grid or zeroing the private block fails 4, 2 and 8 of them. One surprise, recorded and not changed: a short seller's `cash` does not move on a sale; the change is in `cash_on_hold`.
- **#208.** Closed: `fail_under = 84` since #148. The unit suite now measures **86.9%** with `visualize/` included (86.4% without).
- **Not claimed.** That the observation is *sufficient* to trade well, or that an encoder learns (#206); that the speed budgets would catch a 2x slowdown (they are built for 10x on a shared runner).
- **Tests.** `test_matchmaking_edges.py` (20), `test_orderbook_scripts.py` (31), `test_visualize_scripts.py` (32), `test_speed_regression.py` (4), `test_obs_information.py` (30). Unit 1,887 to 2,004; suite 2,189. Lines of Python 53,445 to 54,109, 190 files to 193.

## 86. Six R-issues fixed to their owner's stated preference (#171, #172, #173, #174, #176, #178)

Each issue had options and the owner chose one in its comments. Every fix has a test that fails on the previous source, and the mutation or measurement that motivated it is repeated after the change.

- **#171, auction initiator.** A trade with both sides in the batch is signed by a tick rule: clearing price above the pre-batch mid is buyer-initiated, below is seller-initiated, equal repeats the last direction (buyer before any). Measured on batch-mode random play, both-in-batch trades went from 519 buyer / 0 seller to 294 / 267. **Behaviour change in batch mode:** the taker fee follows the initiator, so the seller now pays it on the trades where the price fell; at the shipped fee of 0 nothing moves.
- **#172, stale book on the bankruptcy step.** A bankrupt trader's orders are pulled in `liquidate()`, before the observation is built, in every mode. The test also caught the same fault in `market_adl` for a flat account with negative NAV, which the issue did not mention.
- **#173, no equity.** At NAV <= 0 the close goes to the touch (that level only) before ADL, instead of everything to ADL. `maintenance_margin: 0` is refused. Two existing expectations changed with it: a gap past bankruptcy buys the 1 offered lot before ADL, and a gradual close whose equity runs out does the same.
- **#174, peak NAV.** `cal_nav` no longer moves `max_nav`; `Account.update_peak` does, once per step after the cascade. **Changes the reward** for episodes with liquidations (the drawdown penalty no longer carries a peak no boundary saw).
- **#176, #178, league.** A snapshot that fails after `add_module` calls `remove_module` with the corrected mapping function (a failing undo only logs). A full league evicts after the snapshot succeeds, in `assess`, and only if a champion was actually added (review finding: a failed attempt used to trim a history already over a lowered `max_champions`); `should_create` no longer evicts.
- **Not claimed.** That the touch-first rule matches any one exchange's engine; that the tick rule's sign is right on any individual trade (it is a convention, as in trade classification generally); a remote-runner integration test for #176 (the stand-in proves the driver side and the call made).
- **Tests.** `test_league_rollback.py` (10); additions to `test_liquidation.py` (30 to 41), `test_matching_regimes.py` (19 to 24), `test_bankrupt_termination.py` (10 to 13). Unit 2,004 to 2,033; suite 2,218. Lines of Python 54,109 to 54,702.

## 87. The remaining R-issues, resolved to the recommendations (#175, #177, #179 to #189)

The first batch (section 86) was the issues the owner had picked an option for. The rest had a recommendation posted in each issue; this resolves them to it. Every code change has a test that fails on the previous source.

- **#186, world model.** `order_slot` is in the action embedding. A test holds the embedded heads equal to `ACTION_KEYS`. World-model weights saved before this will not load (they lack the table).
- **#187, book mode.** `ObsLayout.from_obs_space` raises `AmbiguousObsLayout` for a width that fits two modes instead of reading it as the default (569 floats: `grid` with `n_hist` 11 or `levels` with `n_hist` 8). The run's `book_mode` travels on the model config, through the spec builders and `build.py`; the Parquet probe takes `--book-mode` and builds its encoders against an env with the corpus's mode and `n_hist`. A review of this change found the module builders (`probe.features.build_module`, `pretrained_module`, `pretrain`) did not pass the mode on, so a `levels` corpus at an ambiguous width still failed at encoder build; they do now, and `train.pretrain` gets `--book-mode`. The action mask is unaffected: its offset comes from the end of the vector.
- **#188, probe.** A per-agent corpus is refused for scoring (`report.run`, and the CLI before building anything). Targets shift by rows, which is a step only with one row per step.
- **#184, #183, #182, CBP.** The hook merges a layer's statistics across the calls of one step, exactly (row-weighted). `cbp_compensate_mean` (off) moves a replaced unit's mean contribution into the next bias. `cbp_enabled` with `num_learners > 1` is refused at config time.
- **#185, JEPA.** `compute_values` runs with the objective off. Measured over one real iteration with `vf_share_layers` on: 8 EMA steps before, 6 after, equal to the optimiser steps. Mask sampling has its own generator.
- **#175, layout stamp.** `action_sizes` records each head's width, derived from the config the space is built from and held equal to a real env's space by a test.
- **#179, run lock.** `train()` holds `chkpt/.run.lock`; a second live run on the folder is refused with the way out. A stale lock (dead process here, or our own) is taken over; a holder on another machine counts as live. `train.compare` already gives each run its own folder.
- **#180, recorder.** `episode_max_live_episodes` (floor 8, a config key now) replaces the literal in `EpisodeRecorder`, and the callback raises it to `num_envs_per_env_runner`. Callbacks pickled before the knobs get them on restore.
- **#177, #181, #189, documented.** The restore-repair limit (`doc/08`), what `obs` and `action` mean in a Parquet row (`doc/11`, the schema) and the probe stream's behaviour when its agent terminates (`doc/23`). No code change.
- **Not claimed.** That the CBP compensation helps training (default off until `train.compare` says so); that a restore across a changed `max_own_orders` now fails loudly (the stamp now names the head, but I did not run a restore); that the lock protects against two runs on a shared network folder from different machines beyond refusing them.
- **Tests.** New: `test_world_model_actions.py` (4), `test_obs_layout_book_mode.py` (16), `test_jepa_value_pass.py` (10), `test_run_lock.py` (13). Extended: `test_cbp.py` (55 to 70), `test_probe.py` (56 to 61), `test_layout_version.py` (11 to 16), `test_episode_record.py` (40 to 47). Unit 2,033 to 2,108; suite 2,293. Lines of Python 54,702 to 56,046, 194 files to 199.

## 88. The run lock's stale takeover (#296)

Found reviewing the PR for section 87. `RunLock.acquire` read the lock, judged it stale, removed it and retried the create as separate steps, so two runs that read the same stale lock could both end up holding the folder (reproduced: both `_held` true; the inverse, a second run reading after the first had created its lock, was refused).

- **Fix.** The whole acquire runs under an `flock` on `chkpt/.run.lock.guard`, so the second run reads the first run's fresh lock and is refused. The OS drops the flock if its holder dies, so the guard cannot go stale; the file is left in place and carries no state. Without `fcntl` (Windows) the takeover is as before.
- **Test.** The first run is made to wait inside its read of the stale lock while the second tries; without the guard the second finishes inside it. Fails on the previous source.
- **Not claimed.** That a lock on a network filesystem without `flock` support is serialised; that the lock is a substitute for giving each run its own `log_base_dir`.
- **Tests.** `test_run_lock.py` 13 to 15. Unit 2,108 to 2,110; suite 2,295. Lines of Python 56,046 to 56,131.

## 89. Documentation restructure: `docs/`, an overview-only README, diagrams audited

Asked for: all documentation in one folder except `README.md`, a README that only gives the
overview, and the diagrams revised.

- **`doc/` is now `docs/`.** Every reference followed: code comments, configs, the Docker file,
  the notebook, `CLAUDE.md`, the skills, `tools/check_links.py` and its tests. Not
  `.github/workflows/tests.yml`: two comments there still say `doc/15`, because the session's
  GitHub token could not change workflow files. The history
  in this file and `docs/16` keeps its wording; `docs/README_v1.md` only had its absolute URLs
  updated so its images still resolve on master.
- **`CONTRIBUTING.md` moved to `docs/`** and grew from a paragraph into the development guide:
  set-up, the repository's rules, the checks before pushing, how reviews file issues.
- **New pages.** [00_getting_started.md](00_getting_started.md) (clone to first trained policy)
  and [28_glossary.md](28_glossary.md) (every term, linked to the document that owns it).
- **`README.md`** is an overview: what the project is, highlights, a four-layer diagram, a
  three-command quick start, entry points into `docs/`, history, citation, licence. The detailed
  step diagram it duplicated lives only in [02](02_architecture.md) §2.0.
- **Diagrams.** All 40 Mermaid blocks were rendered with mermaid-cli and checked against the code.
  Corrected: the episode flow in [01](01_overview.md) (each agent has its own observation; the mark
  is the mid, not the last trade; liquidation; per-agent termination; the drawn horizon), the system
  diagram and step sequence in [02](02_architecture.md) (mark, liquidation, self-match prevention,
  `clear_step_counters`), the order routing in [03](03_matching_engine.md) (slot targeting,
  unmatched counting, self-match prevention), the promotion flow in [08](08_self_play_league.md)
  (idle modules, `promotion_reference`, the passivity guard, eviction after the snapshot succeeds),
  the `config/` mindmap in [18](18_configuration.md), and a mindmap in [05](05_observation_space.md)
  that did not parse. New: the liquidation flow in [04](04_accounting.md) §8.2 and the
  save/restore lifecycle in [26](26_runbook.md) §26.7.
- **Prose corrected alongside.** [02](02_architecture.md) §2.5 (mark price, `order_slot`, grid
  pricing, liquidation step), [04](04_accounting.md) §8.2 (the band at NAV ≤ 0, the loop bound),
  [11](11_logging_and_observability.md) (six reward terms per metric family), the integration
  count (172 to 185) in [02](02_architecture.md) and [10](10_testing.md), the unit total in
  [10](10_testing.md) and the expected line in [26](26_runbook.md) §26.2, the code size in
  [14](14_perspective_ai_engineer.md). [09](09_distributed_training.md) records the known issue
  #299 (batch and entropy schedule scale with `num_learners`).
- **Not claimed.** That every number in every document was re-measured: the scanner
  (`cda-doc-sync`) found no other current-tense disagreement, and its remaining hits are historical
  figures left as written.

## 90. CI runs the integration suite once

CI's first step, `pytest gym_continuousDoubleAuction/test`, also collected `test/integration`,
and its third step then ran those 185 tests again: every real RLlib `Algorithm` was built twice per
run, about three minutes of the job. `pyproject.toml` already said the suite is selected explicitly
rather than by default; its `addopts` now ignore `test/integration`, so a plain run is the unit
tests and naming the integration path still runs it. Done in `pyproject.toml` rather than in the
workflow, which the session's token could not change.

- **Tests.** `test_s4_docs_and_tooling.py` 17 to 19: a default run collects no integration test;
  naming the path collects it. Fails on the previous source. Unit 2,110 to 2,112; suite 2,297.
- **Docs.** Every page that called the plain command "everything" now gives the two commands:
  [10](10_testing.md), [26](26_runbook.md), [00](00_getting_started.md),
  [01](01_overview.md), [CONTRIBUTING](CONTRIBUTING.md), the README and `CLAUDE.md`.
- **Not changed.** The smoke run (`CDA_rand.py`) is not duplicated by any unit test and a test
  pins it, so it stays. The packaging job tests an installed wheel, which nothing else does.

## 91. Minimum and recommended hardware, measured

The documentation said which Python and which Docker flags, but never what machine the project
needs. [00](00_getting_started.md) §0.2 now has a minimum and a recommended column (OS, Python, CPU,
RAM, GPU, disk, shared memory, network), and a table of measured wall times and peak RAM.

- **Measured** on a 4-vCPU Intel Xeon at 2.1 GHz with 15 GB of RAM and no GPU, at the shipped config
  and the `cpu` profile:
  - the smoke run: 8 s, 0.6 GB;
  - unit tests: 3 min, 2.9 GB;
  - integration tests: 3.5 min, 3.3 GB;
  - one training iteration: 159 s, of which 146 s sampling 16,384 steps (about 112 steps/s) and 12.5 s
    for the update, at 2.2 GB peak;
  - a checkpoint: 6.5 MB;
  - the CUDA install: 6.2 GB.

  Peak RAM is the whole process tree's resident memory, sampled every 0.5 s.
- **Estimated, and labelled so:**
  - the CPU-only install (about 2 GB), from the CUDA install less its NVIDIA and Triton packages,
    because the CPU wheel index was unreachable from the measuring machine;
  - the 2-runner iteration time;
  - the full 16-iteration run (extrapolated from one iteration).
- **Corrected.**
  - [20](20_colab.md) §20.4 put sampling at ~32 s per iteration on one core, from ~516 steps/s. That
    rate was the environment alone with random actions; with policy inference it is about 112 steps/s
    and 146 s. The run budget there moves from 20–40 to 25–50 minutes.
  - The unit suite was "about a minute" in [00](00_getting_started.md), [26](26_runbook.md) §26.2 and
    [CONTRIBUTING](CONTRIBUTING.md); it is about three.
- **Cross-links.** The README's quick start, [19](19_docker.md) §19.4 and [26](26_runbook.md) §26.1
  point at the table.

## 92. The batch is per iteration, across learners (#299)

RLlib samples `train_batch_size_per_learner × num_learners` env steps per iteration, and
`build_config` passed `train_batch_size` as the per-learner value. With N > 1 learners an iteration
held N × `num_episodes_per_iter` episodes, and the entropy schedule, placed at
`train_batch_size × entropy_decay_iters` env steps of the global count, ended after
`entropy_decay_iters / N` iterations. Measured on the previous source: 2 learners sampled 32,768
steps per iteration and finished the decay in 8 iterations instead of 16; 4 learners sampled 65,536
and finished it in 4.

- **Fix.** `TrainConfig.train_batch_size_per_learner` is `train_batch_size / max(num_learners, 1)`
  and is what RLlib receives. `train_batch_size` keeps meaning the whole iteration, so the schedule
  needed no change. A batch that does not split evenly is refused, naming `num_learners`.
  `num_learners` 0 and 1 build exactly what they built before.
- **Tests.** `test_config_wiring.py` 17 to 26: at 0, 1, 2 and 4 learners, the total batch equals
  `train_batch_size` and the schedule ends after `entropy_decay_iters` iterations. An uneven split
  is refused. The test fails at 2 and 4 learners on the previous source. Unit 2,112 to 2,121; suite
  2,306.
- **Docs.** [09](09_distributed_training.md) replaces the known-issue note with how the batch is
  split; [18](18_configuration.md) says an iteration is `train_batch_size` steps whatever
  `num_learners` is.

## 93. Two start-up messages for multi-learner runs (#304, #305)

Found reviewing PR #303 (section 92). Both cases need non-default settings, and both runs were
already refused at start-up. Only the messages misled.

- **#304.** The uneven-batch refusal told a run with `episode_length_mode: random` to change
  `max_step`, which that mode ignores. It now names the keys that set the expected length in the
  active mode: `max_step`, or `(max_step_min + max_step_max) // 2`.
- **#305.** With `num_learners > 1`, a `minibatch_size` above each learner's share
  (`train_batch_size / num_learners`) was refused only by RLlib, at algorithm build, naming
  `train_batch_size_per_learner`, which no config file sets. `TrainConfig` now refuses it next to
  the even-split check, naming `minibatch_size`, `num_learners` and the share. A config RLlib
  accepted is unaffected.
- **Tests.** `test_config_wiring.py` 26 to 31. The random-mode message and the minibatch refusal
  fail on the previous source; the fixed-mode message, one learner and RLlib's default pass on
  both. Unit 2,121 to 2,126; suite 2,311.
- **Docs.** [09](09_distributed_training.md) lists both start-up checks.

## 94. The share check covers RLlib's default minibatch (#307)

Found reviewing PR #306 (section 93). The #305 check ran only for an explicit `minibatch_size`. With
the shipped `null`, `build_config` passes nothing and RLlib uses its PPO default of 128. A share
below 128 (`max_step` 32 × 4 episodes over 2 learners is 64) still failed late, in RLlib's terms.
The line section 93 added to [09](09_distributed_training.md) said that default "always fits".

- **Fix.** With `minibatch_size: null`, `TrainConfig` checks the minibatch RLlib will use, read from
  RLlib's own `PPOConfig` rather than restated. The message names it as RLlib's default and lists
  raising the batch as a way out. Every config it refuses, RLlib refused too.
- **Tests.** `test_config_wiring.py` 31 to 33: a share of 64 with `null` is refused, and a share of
  128 is accepted. The refusal case fails on the previous source. `test_config_sources.py`'s
  derived-properties fixture built a 30-step batch that RLlib could never train with its default
  minibatch; it now sets `minibatch_size` 10, and what it asserts is unchanged. Unit 2,126 to
  2,128; suite 2,313.
- **Docs.** The `09` line says which shares the default fits.

## 95. Fixed problems in one document

Every problem the documentation recorded as fixed now lives in
[29_fixed_issues.md](29_fixed_issues.md), instead of being spread across the topic documents.

- **The register split.** All 53 S1–S3 entries, the 28 S4 rows, the 14 fixed R-items, the
  "resolved since the older documentation set" table and the ticked-off sequence moved from
  [15](15_findings_and_recommendations.md) to 29 under their original IDs. 15 keeps what is open:
  R-7, R-11, R-12, R-18 and R-19, and six remainders of fixed findings (`grad_clip`, `train/`
  under `mypy`, the state/action mixin pair, frame stacking, the relative tick, `pre-commit`).
- **The topic documents.** 01–14, 18 and 21–25 describe the code as it is and link to 29 for the
  defect a design replaced. History the register entry lacked moved with it, grouped by source
  document at the end of 29. Several passages that still described long-fixed defects as current
  (in 02, 12, 13 and 22) were brought up to date while moving.
- **Code comments.** 203 references of the form `docs/15 S..` / `docs/15 R-n` to a fixed finding
  now name `docs/29`; the open R-items stay on 15. `.github/workflows/tests.yml` carries one more
  (`docs/15 S3-6/S3-18`) and is left for an edit with `workflow` scope.
- **Unchanged.** [16](16_verification_log.md), this changelog and [README_v1](https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction/blob/original_v1/README.md); no
  README_v1 link needed changing.

## 96. The mark-price notes give the order `mark_price` uses

Found while consolidating section 95. The `_note_mark_price_source` notes in `env_defaults.json` and
`train_config.json` said the `mid` mark falls back to a one-sided quote before the last print.
`mark_price` does the reverse: the midpoint of a two-sided book, then the last print, and a
one-sided quote only before anything has printed. The order matters, because a lone quote as the
mark is the manipulation S2-5 removed ([29](29_fixed_issues.md); `test_self_match.py` pins the
behaviour). The code was right; both notes now say so.

- **Test.** `test_s4_docs_and_tooling.py` 19 to 20: the notes name the last print before the
  one-sided quote. It fails on the previous notes. Unit 2,128 to 2,129; suite 2,314.

## 97. Four findings from the review of PR #308 (#309–#312)

- **#309.** [13](13_perspective_financial_trader.md)'s latency row credited the batch clear to
  `matching_rule`, which splits a level between resting orders; the key is `step_clearing: "batch"`.
- **#310.** Text moved into [29](29_fixed_issues.md) cited its source document's sections by bare
  number. Each group in 29 now says that its section numbers and "this document" mean the source.
- **#311.** [15](15_findings_and_recommendations.md)'s remainders table gains two rows that the topic
  documents already marked open: agent identity (from S1-2) and the last traded price (from S2-7).
  The S1-2 entry in 29 no longer lists own resting orders as still open; they arrived with S3-24.
- **#312.** [14](14_perspective_ai_engineer.md) gave `logging_setup` as 523 lines; it was 703. The
  per-module count is dropped, since nothing checks it.
- **Tests.** `test_s4_docs_and_tooling.py` 20 to 24, one per issue; each fails on the previous docs.
  Unit 2,129 to 2,133; suite 2,318.

## 98. An extension point for separately installed learning methods

- **What.** A package registered under the `gym_cda.extensions` entry point can add a Learner mixin,
  an RLModule mixin and an env wrapper without an edit here, and a run uses it only when its name
  is in the new `extensions_enabled` key ([30](30_extensions.md), [18](18_configuration.md) §5.7).
  PPO's own loss moved behind `CDAPPOTorchLearner._policy_value_loss`, so an extension can replace
  it and keep the MoE and JEPA terms.
- **Why.** The DiscoRL integration is to live in its own package (`cda-discorl`, in the
  `disco_rl` repository), installed to turn it on and uninstalled to remove it.
- **Resumes.** The enabled set and every resolved setting are unrestorable, in both directions: a
  default run's config has no extensions group, and its fingerprint still reads as "none
  enabled", so turning an extension off on a resume is refused too. The sidecar records
  each extension's version and a restore without it is refused by name. A default run writes no
  new sidecar key and resolves the same classes as before.
- **Tests.** `test_extensions.py` (30) and `test_loss_seam.py` (5); unit 2,133 to 2,168.
  `integration/test_extensions_wiring.py` (5); integration 185 to 190; suite 2,358.

## 99. Documentation consolidation: one home for each overlapping topic

Asked for: identify markdown files and content in `docs/` that overlap, and consolidate them, with
[README_v1](https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction/blob/original_v1/README.md) and everything it links to unchanged.

- **Open items.** [15](15_findings_and_recommendations.md) gains "Open from the perspective
  reviews": position limits, post-only and IOC orders and an exogenous information process
  ([13](13_perspective_financial_trader.md) §10), `tune.Tuner`, `pre-commit` and the state/action
  refactor ([14](14_perspective_ai_engineer.md) §5.11), and dead-action shaping
  ([12](12_perspective_rl_researcher.md) §5.6). The first four were missing from 15. The three
  agenda sections now link to 15.
- **Install and checks.** [00](00_getting_started.md) §0.3–0.4 is the only copy of the install
  and check commands; [26](26_runbook.md) §26.1–26.2 link to it and keep their runbook-only extras.
  The copy in 26 had drifted: it expected `2128 passed` against 2,133 tests. 26 §26.11's packaging,
  `workflow`-scope and recording notes moved to [CONTRIBUTING](CONTRIBUTING.md) §3–§4, which was
  only appended to.
- **Logging.** `21_logging_review.md` is now §5 of [11](11_logging_and_observability.md), with
  21 §N as 11 §5.N; 11's Continual Backprop metrics section is §6. The page itself is deleted.
  The `docs/21 §N` references in code comments and `config/tunable_constants.json` notes now name
  `docs/11 §5.N`. Links to 21 in 29 and in this changelog now point at 11 (16 had none), and the
  issue and PR descriptions on GitHub that named `doc/21` now name 11.
- **Env key table.** It moved from [02](02_architecture.md) §2.6 to [18](18_configuration.md) §3.
  Three places said a bare env renders (`is_render` true); `env_defaults.json` ships false.
- **Learner seam.** [22](22_jepa_integration.md) §2.4 and [25](25_continual_backprop.md) §2.5
  link to [30](30_extensions.md) §3–§4 for the general mechanism.
- **Reward-free tools.** `24_pretraining.md` is now Part 2 of [23](23_probe_harness.md), with
  24 §N as 23 §(10+N); 24 is deleted, and links to it here and on GitHub point at 23. 23's second `## 8.` (effective rank) is §10, and
  the two links that meant it ([11](11_logging_and_observability.md) §6, [18](18_configuration.md)
  §5.6) now say §10. The `pretrain` CLI's help text and `config/cli_defaults.json` name 23.
- **The index is `docs/map.md`.** `docs/README.md` was renamed so that `docs/` holds one README,
  the 2020 [README_v1](https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction/blob/original_v1/README.md). Links to it in `README.md`, `CLAUDE.md`, CONTRIBUTING and
  three link targets in this changelog's §§ (their wording unchanged) now point at
  [map.md](map.md). Browsing `docs/` on GitHub now shows the file list rather than the index.
- **Unchanged.** README_v1, [05](05_observation_space.md) (its three linked headings), the
  `CONTRIBUTING.md` path, `docs/pic/`, [16](16_verification_log.md). No file was renumbered.

## 100. The 2026-10-20 docs review: one bug and twelve doc fixes (#316–#326, #328)

A correctness review of the docs on PR #315's branch, checked against the code and `config/`,
filed thirteen issues. This section fixes twelve of them; #327 (literal defaults in
`create_multi_agent_config`) is a code refactor and is left open.

- **#316, a bug.** `train.evaluate`, `train.probe`, `train.export` and `train.pretrain` failed on a
  relative path with pyarrow's `URI has empty scheme`; the runbook's commands all use one. The three
  Ray call sites now get an absolute path ([29](29_fixed_issues.md) "From 23"). Three regression
  tests, in `test_evaluate.py` and `test_pretrain.py`, fail on the previous source.
- **#317.** [26](26_runbook.md) §26.2: `CDA_rand --init-cash 0` raises; it does not run with an empty
  book.
- **#318.** `1e-05` is 0.1 basis point, not one ([07](07_reward_function.md) §4.2,
  [18](18_configuration.md) §3 and §3.2).
- **#319.** [06](06_action_space.md) §1's table gains the `order_slot` row; §1.5 no longer calls it a
  sixth head (there are five).
- **#320.** [04](04_accounting.md): dead `modify`/`cancel` actions are counted
  (`num_unmatched_step`, `unmatched_action_fraction`) and agents see their own orders; the paragraph
  saying otherwise predated S3-24 and S4-14.
- **#321.** Test counts: 2,171 unit and 190 integration (2,361) after the three new tests, in 00,
  01, 02, 10, 14 and 15; 00 keeps the counts its timings were measured at. 14's code size is 57,362
  lines. 10's `test_layout_version.py` heading says 16.
- **#322.** [02](02_architecture.md) §2.3's package map drops the deleted `envs/orderbook/test/` and
  adds `settings.py`, `account_state.py`, `run_lock.py`, `extensions.py`, `performance.py`,
  `returns.py` and `model/action_dist.py`.
- **#323.** The last two "a bare env renders" claims ([18](18_configuration.md) §3,
  `env_defaults.json`'s `_note`).
- **#324.** [02](02_architecture.md) §2.6: `CDA_rand --render` raises the level itself; a DEBUG
  `cda_log_level` is the training-side route.
- **#325.** [CONTRIBUTING](CONTRIBUTING.md) §1 links 00 §0.3 for the CPU wheel; §4 lists 00 and 15
  among the docs that quote totals.
- **#326, #328.** [00](00_getting_started.md) §0.3: editable is the expected install, not the only
  working one. §0.4: CI runs `CDA_rand` with no arguments, after the unit suite.
- **Huan's calls on the review's open questions.** The metric count is gone from
  [01](01_overview.md) §1.5, [08](08_self_play_league.md) and [11](11_logging_and_observability.md)
  §1.2, which disagreed (27, 28) and matched no way of counting the table. 08's code example uses the
  shipped `std_dev_multiplier` of 1.5. [23](23_probe_harness.md)'s `--parquet` examples name
  `episode_data/<run_id>`, where the record is written. The two sampling-speed figures (00's ~112
  steps/s, the `rollouts` note's ~60 per runner) are left as they are and tracked as #330.

## 101. Preparing Continual Backprop to move into its own package

The first phase of the CBP extraction plan: no behaviour changes, and CBP still ships here.

- **`learner_order`.** An extension can declare how far out its Learner mixin wraps; mixins compose
  by `(-learner_order, name)`. Every existing composition is unchanged, since all default to 0
  ([30](30_extensions.md) §1, §3). CBP will need the highest order once it is an extension.
- **Tuned Adam moved.** `TunedAdamMixin` and `with_tuned_adam` are in `train/model/optim_learner.py`.
  `cbp_learner` still imports `TunedAdamMixin` under its old name, because a checkpoint pickles its
  composed Learner class with the mixins named by module path; a run that used tuned Adam names
  `cbp_learner.TunedAdamMixin`.
- **Layout contract.** `train/model/layout.py` (`trunk_outputs`) says where each trunk ends (an MLP's
  `nn.Sequential` or the `nn.LSTM`) and which heads read it. CBP's trunk-to-head and recurrent
  discovery use only that, so it no longer knows the model's attribute paths.
- **Tests.** `test_learner_class_compat.py` (7) loads Learner classes cloudpickled on master at
  f7c1353; `test_model_layout.py` (26) pins `trunk_outputs` for every encoder; `test_cbp.py` 70 to
  71 checks discovery against the layers recorded at f7c1353; `test_extensions.py` 30 to 33. Unit
  2,171 to 2,208. The four tuned-Adam tests that use no CBP setting moved from
  `integration/test_cbp_wiring.py` (46 to 42) to `integration/test_tuned_adam.py`; integration stays
  190; suite 2,398.

## 102. Continual Backprop moved to the cda-cbp package

The last phase of the CBP extraction plan; §101 was the first. CBP is now the `cbp` extension in
[cda-cbp](https://github.com/ChuaCheowHuan/cda_cbp) (`extensions_enabled: ["cbp"]`, settings under
`extension_settings.cbp` without the `cbp_` prefix). Before the removal, that package's equivalence
test ran the built-in CBP and the extension from the same state on the same episodes and found
identical weights, optimiser state, CBP state and metrics, with units replaced, for `mlp`, `jepa`,
`lstm` under `recurrent` scope, `metrics_only`, and `fire_on: "iteration"` with `compensate_mean`.

- **Removed.** `train/model/cbp.py`; the twelve `cbp_*` TrainConfig fields and their
  `continual_backprop` group in `train_config.json`; the CBP learner group and composition in
  `build`; the `num_learners > 1` check (the package's `validate` makes it now); and
  `UNRESTORABLE_WHEN_ACTIVE_KEYS`. Tuned Adam (`optim_learner.py`) and the layout contract stay.
- **Old configs.** A `cbp_*` key in a `--config` file, a `--set` override, or a `$CDA_CONFIG_DIR`
  copy of `train_config.json` raises at load, naming cda-cbp. The last one would otherwise have
  been ignored, and a run that asked for CBP would have trained without it.
- **Old checkpoints.** `cbp_learner.py` is now a shim: `TunedAdamMixin`, and `CBPLearnerMixin`
  resolved from cda_cbp on demand, or an ImportError naming the package. The restore check reads an
  old checkpoint's `continual_backprop` group as the `cbp` extension's settings, so it resumes with
  `extensions_enabled: ["cbp"]` and the same values; a changed value is refused, as it was before.
  Checked on a real CBP checkpoint (16 replacements, `utility: "contribution"`): with cda-cbp
  installed it resumed with every unit's age and the replacement count intact and kept replacing;
  without it, it stopped naming the package.
- **One resume gap, found by that check and fixed.** RLlib's `from_checkpoint` catches any error
  unpickling the checkpoint's classes and builds with no config, failing later with "'NoneType'
  object has no attribute 'to_dict'". `build_algo` took that for a corrupt save and fell back to
  older checkpoints and finally to a fresh run, so a CBP checkpoint resumed without the package
  would have quietly started over. `build_algo` now unpickles the classes itself first
  (`checkpoint.check_pickled_classes_load`) and stops on an ImportError with its own message. Any
  extension whose package is missing gets the same. (A config that leaves CBP out is refused by
  the `extensions_enabled` check #314's resume fix made, which reads a default run's config as
  "none enabled".)
- **Findings.** R-12 (CBP with `num_learners > 1`) left the open register in
  [15](15_findings_and_recommendations.md) with CBP: the package refuses the combination, and
  synchronising the choice is work for it.
- **Tests.** `test_cbp_moved.py` (19, 16 failing on the previous source); `test_learner_class_compat.py`
  7 to 10. Moved to cda_cbp: `test_cbp.py` (71), `test_cbp_recurrent.py` (21),
  `integration/test_cbp_wiring.py` (42), the layer fixture, and the four checks that pinned CBP
  against this repository (`test_probe.py` 61 to 59, `test_s4_docs_and_tooling.py` 24 to 22). Unit
  2,208 to 2,134; integration 190 to 148; suite 2,398 to 2,282. Python code 57,690 lines in 208
  files to 54,515 in 205. Unit coverage 89.5%.
- **Docs.** [25](25_continual_backprop.md) is a pointer to the package's docs, whose
  `continual_backprop.md` keeps this document's section numbers, so every "25 §n" in these docs
  still names the right text. [18](18_configuration.md) §5.6 keeps only tuned Adam;
  [30](30_extensions.md) §8 has CBP as the second worked example.

## 103. The policy helpers read their network settings from the file (#327)

`create_multi_agent_config` and `build_multi_rl_module_spec` declared `fcnet_activation="tanh"`
and `vf_share_layers=False`, a second copy of the `ppo` group. Both now default to `None`, which
`default_model_config` reads from `train_config.json`, as `fcnet_hiddens` already did. A training
run is unchanged, since TrainConfig always passes both; a direct call, such as
[08](08_self_play_league.md)'s example, now follows the file ([29](29_fixed_issues.md) "From 18").

- **Test.** `test_config_sources.py` 27 to 29: with `relu` and `true` in an edited config tree, a
  bare call to either helper builds that network. Both fail on the previous source. Unit 2,134 to
  2,136; integration 148; suite 2,284.
- **Wording.** [18](18_configuration.md)'s intro said there is no `.get(key, default)` anywhere,
  which is false of runtime dicts (actions, orders, `info`). It now says no *configured* value is
  read that way or taken as a literal keyword default.

## 104. One sampling-speed figure: about 90 env steps/s per runner (#330)

The `rollouts` note in `train_config.json` and [18](18_configuration.md) §5.1 said a remote env
runner samples at roughly 60 env steps/s; [00](00_getting_started.md) §0.2 measured 112 in the
driver; [09](09_distributed_training.md) §5 and [18](18_configuration.md) §8 still quoted ~500, the
random-action figure [20](20_colab.md) had already retired.

Measured on 2026-10-21 on a 4-vCPU Intel Xeon at 2.8 GHz, at the shipped configuration with the
episode record off, one iteration's 16,384 steps sampled in 190 s in the driver (86 steps/s), 182 s
with one remote runner (90) and 96 s with two (about 90 each). A remote runner is as fast as the
driver, so the two figures were never two setups: 60 was stale. The note and 18 §5.1 now say about
90 per runner; 09 and 18 §8 cite 86–112 measured; 00 §0.2 has the table, replacing its "estimate,
not a measurement" for two runners; 20's 2-runner row cites it. `sample_timeout_s` (600 s) is
unchanged: two runners need about 90 s for their share and one about 190 s.

## 105. Market variety: the market's rules redrawn per episode

A new env key, `market_variety` ([18](18_configuration.md) §3.5), maps any of `matching_rule`,
`step_clearing`, `maker_fee_bps` and `taker_fee_bps` to a list of values; each reset draws one per
key from the env's seeded generator. The default, `{}`, draws nothing, so no run changes. The
choices, including every fee pair they can produce, are checked at construction. The key is in
both JSON files and `TrainConfig`.

It moves into the env what the `cda-discorl` extension's `env_variety` wrapper did from outside:
that wrapper replaced `reset`, kept its own generator and set the env's attributes directly, so it
depended on the env's internals. As an env option it uses the env's own generator and validation
and is available to every run. `test_market_variety.py` (20 tests) brings the unit total to 2,156
and the suite to 2,304.

## 106. One reader of the Adam settings, one effective rank; tuned Adam inside the extensions; the β claim corrected

Part of making gym-CDA, cda-cbp and the authors' `loss-of-plasticity` code share rather than copy.
cda-cbp now builds the authors' `AdamGnT` when it replaces units, and it needs the same betas and
weight decay `TunedAdamMixin` reads. Its `cbp_batch_effective_rank` metric kept a torch copy of
`train/probe/rank.py`'s `effective_rank`, held equal only by a test in cda-cbp.

- **Code.** `optim_learner.adam_settings(learner_config_dict)` returns the Adam keyword arguments
  the `optimizer` group sets, and nothing at the defaults; `TunedAdamMixin` builds torch's Adam
  from it, unchanged in behaviour. `probe.rank.effective_rank` accepts a tensor (detached and moved
  to the CPU) and a `too_few_rows` value, 0 by default as before; cda-cbp passes NaN.
- **Tests.** `test_optim_learner.py` (new, 4) and `test_probe.py` 59 to 62
  (`TestEffectiveRankIsTheOneDefinition`); all seven fail on the previous source. Unit 2,156 to
  2,163; integration 148; suite 2,311. Python code 54,863 lines in 207 files.
- **Tuned Adam inside the extensions.** `_learner_class` wrapped tuned Adam around the composed
  extensions. `TunedAdamMixin.configure_optimizers_for_module` builds torch's Adam without calling
  `super()`, so a CBP run that also set `adam_betas` or `adam_weight_decay` trained with torch
  Adam instead of cda-cbp's `AdamGnT`, silently (found in this PR's review). Tuned Adam now wraps
  the encoder's Learner and the extensions wrap it. `test_extensions.py`'s order test is reversed
  (it fails on the previous source); cda-cbp's `test_adam_gnt.py` checks the built optimiser's
  type with and without the settings. [30](30_extensions.md) and [18](18_configuration.md) §5.6.1
  say where it sits.
- **The β claim.** The `optimizer` note in `train_config.json`, the `TrainConfig` comment,
  `TunedAdamMixin`'s docstring and [18](18_configuration.md) §5.6 said both continual-backprop
  papers tune Adam to β₁ = β₂ = 0.99. Only the Nature paper does; arXiv 2108.06325v3 Appendix D
  runs PPO, PPO+L2 and Continual PPO at torch's (0.9, 0.999). The defaults were already torch's,
  so no run changes.

## 107. Four findings from the 2026-10-22 review: evaluate's restore guards, lazy extension loading, heads an extension adds, version 2.1.0

The 2026-10-22 review of gym-CDA, cda-cbp and cda-discorl found five moderate (S3) problems, each
reproduced before it was filed. Four are fixed here; the fifth, cda-cbp's `arxiv` count rule, is
cda-cbp's own (its issue #2). The history of each is in [29](29_fixed_issues.md#from-30--extensions).

- **#336 · evaluate.** `train.evaluate` runs `extensions.check_installed` and
  `check_pickled_classes_load` before `Algorithm.from_checkpoint`, as a training resume does. A
  checkpoint trained with an extension not installed here used to fail with
  `'NoneType' object has no attribute 'to_dict'`.
- **#337 · lazy loading.** `extensions.available()` lists entry points without importing them and
  `load(name)` imports one. The training path loads only enabled or recorded names, so with
  cda-discorl installed `TrainConfig()` no longer imports JAX, and a package whose import fails
  breaks only a run that enables it. `discover()` still loads them all, and
  `discover.cache_clear()` still resets the listing.
- **#338 · extra heads.** A module class declares `extra_trunk_heads = {trunk: (attribute, ...)}`;
  `layout.trunk_outputs` merges the declarations across the MRO and reports them as
  `TrunkOutput.extra_heads`, so cda-cbp can reset the input weights of cda-discorl's `aux_pi` and
  `disco_heads` with the unit it replaces.
- **#339 · version.** 2.1.0 in `setup.py`, `CITATION.cff` (released 2026-10-22) and the README
  citation. The extensions pin `>=2.1,<3`.
- **Tests.** `test_evaluate.py` 7 to 9, `test_extensions.py` 33 to 38, `test_model_layout.py` 26 to
  30; each new test fails on the previous source. Unit 2,163 to 2,174; integration 148; suite
  2,322. Python code 55,087 lines in 207 files. [30](30_extensions.md) §1, §5 and §8 describe the
  new behaviour; [10](10_testing.md), [14](14_perspective_ai_engineer.md) and the overview counts
  move with it.

## 108. Tests no longer put the working directory's parent on `sys.path` (#341)

Found by the independent review of #340. Seven test files (`test_accounting`, `test_cash_check`,
`test_modify_order`, `test_orderbook_new`, `test_orderbook_crossed_book`,
`test_orderbook_volume_sync`, `test_resting_exposure`) ran `sys.path.append("../")`. From the
repository root that is the parent folder, so a sibling `cda_cbp` checkout shadowed the installed
extension: `test_extensions.py` after `test_cash_check.py` gave 25 errors with both extensions
installed. The appends are removed. A new lint test in `test_lint.py` (3 to 4) fails on the
previous source, listing the seven. Unit 2,174 to 2,175; suite 2,323. Python code 55,076 lines in
207 files. History in [29](29_fixed_issues.md#from-30--extensions).

## 109. Docs pass after 2.1.0 and the extension packages' fixes

A documentation review across gym-CDA, cda-discorl and cda-cbp, checked against the code on each
`master`/`main` after #340, cda_disco_rl #7 and cda_cbp #5. No code changes.

- **Counts.** The unit total in [10](10_testing.md) (the command comment, the "[verified]" line
  and the inventory's total row) and in [00](00_getting_started.md) §0.2 still said 2,156; the
  inventory rows already summed to 2,175, the current total.
- **DiscoRL** ([30](30_extensions.md) §7). It said cda-discorl imports nothing from `disco_rl` and
  lists `env_variety` as a component. Since cda-discorl 0.2.0 it imports `disco_rl` from a pinned
  submodule of the fork, its five components are `target_policy`, `adv_ema`, `value_norm`,
  `policy_prediction` and `disco103` (the last two experimental), and the per-episode market draw
  is the `market_variety` env key. The install note says what the submodule brings, and the
  metrics table gains Disco103's. [18](18_configuration.md) §3.5 puts `env_variety` in the past.
- **Continual Backprop** ([25](25_continual_backprop.md)). cda-cbp added `optimizer` (default
  `adam_gnt`) and `count_rule` (default `arxiv`) after the move, so old settings without them no
  longer repeat a built-in run; the page says which values do.
- **evaluate** ([26](26_runbook.md) §26.9.1, §26.10). The runbook names the restore guards
  `train.evaluate` gained in #336, and the troubleshooting table has the missing-extension message.

## 110. Encoders from installed packages, and a generic pretrained-weights format (version 2.2.0)

First step of moving JEPA into its own package, `cda-jepa` (the plan is in the project files,
`jepa/jepa_extraction_plan.md`). JEPA is still built in and behaves exactly as before; this adds
what an extension needs to bring an *encoder*, which the extension point of
[30](30_extensions.md) could not do.

- **`gym_cda.encoders` entry points** ([30](30_extensions.md) §3.1). A package lists the module that
  registers its encoder; the module is imported on the first lookup of the name, in whichever
  process asks, so remote env runners and learners need no setup. `@register` gains `extension`
  (a run must enable it to select the encoder; `TrainConfig` checks) and `needs_next_obs` (the
  encoder says whether its train batch needs `Columns.NEXT_OBS`; `jepa` answers from
  `world_model`, as `needs_next_obs` did before).
- **Pretrained weights.** The checkpoint format (`encoder.pt`, `encoder_fingerprint.json`,
  `rl_module/`) moved from `train.pretrain` to `train/model/encoders/pretrained.py`, for any encoder
  whose config has a `pretrained_path` field. `train.pretrain` re-exports it, so existing imports
  and pretrained directories keep working.
- **Tests.** `test_encoder_plugins.py` (16). Unit total 2,191; suite 2,339.
- **Version** 2.2.0 in `setup.py`, `CITATION.cff` and the README.

## 111. JEPA moves to the cda-jepa package (version 2.3.0)

The second gym-CDA step of moving JEPA out (§110 was the first). The `jepa` encoder, its RLModule
and Learner, the offline pretrainer and their tests now live in the cda-jepa package
([cda_jepa](https://github.com/ChuaCheowHuan/cda_jepa)), which gym-CDA finds through the
`gym_cda.encoders` entry point and which builds on the I-JEPA and LeJEPA authors' code, installed
unchanged. Before this step, cda-jepa's equivalence test showed its encoder trains bit for bit like
the one removed here: same weights, EMA target, optimiser state and `jepa_*` metrics from the same
state on the same episodes, with the world model on and off and the trunk shared or not.

- **Removed:** `train/model/encoders/jepa.py`, `train/pretrain/pretrain.py`, the
  `encoder_specs.jepa` block of `train_config.json` (the package carries the defaults) and
  `cli_defaults.cda_pretrain`. `test_pretrain.py`, `test_jepa_value_pass.py`,
  `test_world_model_actions.py`, the JEPA classes of `test_encoder_architectures.py` and
  `integration/test_encoder_wiring.py`, and the JEPA checks in `test_s4_minor_fixes.py` (#242),
  `test_s4_hardening.py` and `test_obs_layout_book_mode.py` (#187) moved to cda-jepa.
- **Kept for what was written before:** `train/model/jepa_learner.py` forwards `CDAJEPALearner` and
  `JEPARLModule` to the package (PEP 562, like `cbp_learner.py`), so an old checkpoint resumes with
  cda-jepa installed and fails naming it without. `encoder_type: "jepa"` without the package names
  it (`MOVED_ENCODERS`). The restore guard counts an encoder's extension as enabled, so an old
  `jepa` checkpoint (no extension listed) resumes under a config listing `"jepa"`; checked by hand
  on a checkpoint written at 98c4900 with tuned Adam and the world model. `python -m
  gym_continuousDoubleAuction.train.pretrain` says where the pretrainer went and exits 2.
- **Config:** `cda_probe.pretrained_encoder` (`jepa`) is the default of the probe's
  `--pretrained-encoder`, which was a literal.
- **Docs:** 22 is a stub pointing at cda-jepa's `docs/jepa.md` (same section numbers); 23 Part 2
  points at its `docs/pretraining.md`; 30 gains §9; 18, 26, 01, 02, 10, 11, 28 and the map reworded.
- **Tests.** `test_jepa_moved.py` (18), written first: 13 of them failed on the previous source.
  Unit total 2,087; integration 132; suite 2,219. Four encoders ship here.
- **Version** 2.3.0 in `setup.py`, `CITATION.cff` and the README.

## 112. An installed encoder package that fails to import is named

`ensure_registered` let the ImportError of an installed encoder package through bare. A run that
selected `jepa` with cda-jepa installed but a dependency of it missing failed with, for example,
`No module named 'scipy'`, and nothing said which package needed it. That happened both when the
config was validated and when a checkpoint was restored (the restore fingerprint looks the encoder
up, and `_encoder_extension` catches only `ValueError`). The lookup now raises an `ImportError`
naming the package and its module, chained to the original. 30 §3.1 says so.

- **Tests.** `test_encoder_plugins.py` gains `TestAPackageThatFailsToImport` (3), written first:
  all three failed on the previous source. Unit total 2,090; integration 132; suite 2,222.

## 113. Docs pass: one home for each fact, extensions on one page

A docs-only pass after JEPA moved out (§111). No code, config or test changed.

- **Extensions.** 30 is the one page in this repository about the three extension packages. It
  gains §0, a diagram of gym-CDA, cda-cbp, cda-discorl and cda-jepa and the forks each ships as a
  pinned submodule (loss-of-plasticity, disco_rl, ijepa, lejepa), with a table of the three. §7
  keeps only the steps on this side; the DiscoRL metric table and component list are the package's
  (its `docs/components.md`). §8 gains what 25 said stayed here, including how old CBP configs and
  checkpoints are handled.
- **22 and 25** are one-paragraph pointers to the moved notes (their section numbers still hold,
  for code comments and these history files) and to 30 §8–9.
- **11 §6** was a copy of cda-cbp's `docs/metrics.md`; it is now a table of where each extension
  documents its metrics. **18 §5.6** keeps tuned Adam and points at 30 §8 for CBP. **23** drops
  "and Offline Pretraining" from its title; Part 2 is a one-line pointer (17 links its heading).
  **10** merges the two "moved" sections into §6.6 and corrects §6.5's effective-rank note: cda-cbp
  calls `train/probe/rank.py`, it keeps no torch copy (cda-cbp 0.2.0).
- **Test totals** are stated only in 10's file inventory, whose two total rows said 2,191 and 148
  (2,090 and 132). 01, 02, 14 and 15 link to it instead of quoting a number; CONTRIBUTING §4 and
  the cda-doc-sync skill say so. 00 keeps the counts its timings were measured at.
- **Legacy notes removed:** 10 §1.3 (a test file deleted long ago), 11 §1.4 (`g_store`, which 29
  covers), 02's list of deleted `train/` folders, 18's `env_variety` and `plot_defaults` asides,
  10's list of stale file names.
- **18** puts §5.4–5.7 back under §5: the `lstm`, `moe_transformer` and shared-key subsections of
  §5.4 had ended up after §8. Headings 3.4, 3.5 and 5.4–5.7 take the level and form of their
  siblings; their anchors are unchanged.
- **Diagrams.** The layer maps in the README and 02 §2.2 show the extension packages; 02's
  environment box says two mixins and four components. The docs map groups 23 and 30 under
  Research with the three extensions, and its reading paths for JEPA, pretraining and CBP start at
  30. The glossary gains **Extension**, and its **Encoder** row says four ship here.

## 114. Review, triage, skills and test pruning (2026-11-08)

A code and security review of master `7f35535`, with the issue triage, skills and tests it led to.
No code under `envs/` or `train/` changed.

- **Review.** The unit suite passed (2,084 passed, 6 skipped), `bandit -ll` found nothing at medium
  or high, and `pip-audit` found one known vulnerability, msgpack 1.2.1 in the lockfile
  (#366; the fix is Dependabot PR #352). The new ledger scan was clean on every row
  (160 seeds x 80 steps, and 60 x 150 at 8 agents and 300 cash). New issues: #358 (helper
  defaults read at import), #359 (visualize output paths), #360 (lint beyond pyflakes), #361
  (test files named by review batch), #365 (no lockfile audit in CI).
- **Triage.** Every open issue carries `agent` or `human` (`req_human` was renamed `human`).
  #351, a request for a security review, was closed with its findings as sub-issues. #357 was
  split into #362-#364, #353 into #367-#369 (the Python-version pin is a decision, `human`), and
  #206 into the run (#370, `human`: it needs compute) and its write-up (#371).
- **Skills.** Added `cda-ledger-invariants` (with `scripts/scan_ledger.py`), `cda-issue-triage`
  and `cda-add-config-key`. `cda-verify-finding` points at the triage skill instead of carrying a
  second copy of the filing rules, and `cda-doc-sync` drops a guardrail about #249/#250, which
  are closed. 27 marks the three as built, replaces `cda-findings-sync` (its bulk import is done)
  with `cda-issue-triage`, drops `cda-cbp-check` (it belongs in cda-cbp) and the skeleton that
  was §4, and shortens §1 to a pointer at `CLAUDE.md`. `CLAUDE.md` rule 8 names the `agent` /
  `human` split.
- **Tests.** Eleven removed, 2,090 to 2,079 unit: three that only asserted a deleted name stays
  deleted, a rollout that `test_observation_bounds` repeats, two line-count limits, and five
  checks that a sentence is absent from a document. The 5-second check that naming the
  integration suite collects it is gone too; CI's own integration step would fail on an empty
  collection.
- **Removed:** `docs/README_v1.md` and `docs/pic/`. Both are on the `original_v1` branch, whose
  README the top-level README and the docs map now link. The four links to it in this file now
  point at that branch; the text is unchanged.

## 115. msgpack 1.2.3 in the lockfile (2026-11-08)

Dependabot PR #352 merged, closing #366. `requirements-lock.txt` pins `msgpack==1.2.3` (was
1.2.1), which fixes GHSA-j586-36cw-2gc2 (CVE-2026-114613) and the C-extension use-after-free
bugs in `Unpacker.skip()` and `unpackb()`. msgpack comes in through Ray, which allows
`msgpack>=1.0.0,<2.0.0`; the repo's own code does not import it. No code under `envs/` or
`train/` changed. msgpack 1.2.4 was already on PyPI at merge time; Dependabot has not opened a
bump for it yet.

## 116. The 2026-11-08 review: order-shape validation, the bid mask, and hardening (2026-11-08)

The code, security and documentation items from the review of master `7f35535`, plus the
Python-version failures the review's own test runs exposed. Nine issues: #354-#357, #362-#365,
#367 and #368. #353/#369 (pin 3.12 or support 3.13) remain a decision.

- **Order-shape validation (#354).** `EnvSettings.__post_init__` now checks `tick_size > 0`,
  `min_size >= 1`, `mkt_max_size >= min_size`, `limit_size_multiple >= 1`, `n_hist >= 1` and
  `initial_price_min >= tick_size`, each naming the key, and `from_config` refuses unknown keys
  rather than silently using the default. Before this, `min_size: 0` crashed at step 74,
  `tick_size: -1` rested orders at price -1, `tick_size: 0` raised `DivisionByZero` at
  construction, and `n_hist: 0` raised a numpy concatenate error - none naming the key.
- **Fractional ticks through `--set` (#355).** `TrainConfig.tick_size` is annotated `float` (the
  type fractional ticks already had), so `train.compare --set tick_size=0.5` parses; a failed
  `int()`/`float()` now exits through `SystemExit` naming the field, as every other `--set` error
  does.
- **The bid-limit mask (#356).** A limit bid was judged at the reference price, so a trader whose
  cash covered a deeper bid but not one at the reference had every limit bid masked. It is now
  judged at the cheapest price the price head can produce (`_cheapest_limit_bid`), through the
  same `_set_price` the action uses. The ask side keeps its documented residue.
- **Checkpoint code execution (#357/#362).** docs/18, docs/26 and the `--help` of `--restore`,
  `--from-checkpoint`, `evaluate`/`export`/`probe --checkpoint` now say that loading a checkpoint
  unpickles code from it and that only checkpoints you produced or trust should be loaded. The
  pretrained-encoder path is named as the safe exception (`torch.load(..., weights_only=True)`).
- **CI hardening (#363, #365).** `tests.yml` has `permissions: contents: read`, every action is
  pinned to a full commit SHA with its tag in a trailing comment, `.github/dependabot.yml` updates
  the `github-actions` pins weekly, and the `test` job audits `requirements-lock.txt` with
  `pip-audit --no-deps --disable-pip`, failing the build on a known vulnerability.
- **Docker notes (#364).** Both Jupyter run commands, in `docker/ml/dockerfile_ray_torch` and
  docs/19, publish `127.0.0.1:8888:8888`; the socket-mount example in
  `docker/gemini/dockerfile` carries a warning that the mount is root-equivalent on the host.
- **Python version stamp (#367).** Every save writes `sys.version_info[:2]` into
  `league_state.json`; `build_algo`, `train.evaluate` and `probe.features.load_module` (which
  serves `train.export` and the probe) refuse another minor before anything is unpickled, naming
  both versions and the way out. An unstamped checkpoint loads with a one-line warning.
- **The 3.12 fixture (#368).** `test_refactors.py` records that
  `fixtures/callback_before_league.pkl` was written by Python 3.12 and skips its three fixture
  tests under another minor, so the 3.13 segfault in
  `test_its_mapping_function_still_maps` can no longer end the suite. The two class-by-reference
  fixtures need no skip, and their test modules say why.
- **Tests and docs.** The unit suite grows from 2,079 to 2,100 and the suite from 2,211 to 2,232.
  docs/29 gains a 2026-11-08 group; docs/06 §7, docs/10 §7-8, docs/18 §5.2 and §7, docs/19 and
  docs/26 §26.7 describe the new behaviour. The code size in docs/14 is re-measured.

## 117. Config defaults, visualize output paths, ruff and the test-file split (2026-11-09)

The code-review items from the 2026-11-08 review that were not part of §116: #358-#361. #371
(the at-scale encoder write-up) is still blocked on the run in #370, so it is not in this
section.

- **Helper defaults are read when the helper is built (#358).** `Exchg_Helper`, `State_Helper`
  and `Action_Helper` used `env_default(...)` in their signatures, which Python evaluates once at
  import, so a `config_loader.reload()` reached `EnvSettings` and not a directly built helper.
  They now use the `UNSET` sentinel and resolve it in the body, as `Trader`, `RewardModel` and
  `LiquidationEngine` already did. A reload test builds `Action_Helper()` from a tree with
  `min_size: 7`.
- **`visualize/` writes where the config says (#359).** `visualize_paths.chart_dir` and
  `dump_dir` were added and resolved against the package directory unless absolute; `run_all`
  gained `--out-dir`, and each chart and inspector takes `out_dir`. Running the command from the
  repository root no longer creates a second `./visualize/chart/`. docs/26 §26.8 documents the
  flag, and `test_visualize_scripts.py` pins the default and the override.
- **Ruff beyond pyflakes (#360).** `[tool.ruff.lint]` now selects `F`, `E9`, `B`, `PLE`,
  `SIM115`, `RUF012` and `RUF013` (`B905` is ignored: adding `strict=` everywhere is a
  behavioural change of its own). The 82 findings were fixed - nine unclosed files, three
  unused loop variables, ten mutable class attributes, four implicit `Optional`s and the
  import-time defaults of #358 - and `test_lint.py` runs `ruff check` instead of pyflakes.
  pyflakes left the `dev` extra.
- **Test files named by subject (#361).** The seven batch-named files were split into subject
  files: `test_account_refactor.py`, `test_batch_clearing_hardening.py`,
  `test_callback_refactor.py`, `test_ci_configuration.py`, `test_config_refactor.py`,
  `test_docs_coverage.py`, `test_logging_multi_runner.py` and the rest. Class names and
  docstrings keep the issue numbers. The move changes no test count; #358 and #359 add one and
  two tests, so the unit suite is 2,103 and the suite 2,235. The split's shared import headers
  move the code size in docs/14 to 54,022 lines across 224 Python files.
- **Still blocked.** #371 is the write-up of the at-scale encoder comparison; it needs the run
  in #370 (16 iterations x 3 seeds x every encoder, `jepa` included), which has not been done.
  docs/10 §8 keeps the gap open.

## 118. Triage and test pruning across the four repositories (2026-11-09)

A review of gym-CDA, cda-jepa, cda-cbp and cda-discorl (the last three are their own
repositories). Nothing new was found in the simulator or the training stack: the unit suite
(2,112 passed, 6 skipped), the integration suite (132) and the three extension suites (153, 212,
120) pass on Python 3.12.3 with torch 2.13.0; `scan_ledger.py` is clean at both sizes (51,200 and
72,000 agent-steps per row, every row 0); `bandit` reports nothing above low severity (two
`try/except/pass` in `checkpoint.py`, one `try/except/continue` in `progress.py`, and `#2a78d6`, a
chart colour, read as a password); `pip-audit` of `requirements-lock.txt` reports no known vulnerabilities. The issues
filed are hardening, listed in the register.

- **Tests that pinned the shape of the source, not behaviour, were removed (24 tests, one file).**
  `test_docs_and_dead_code.py` (a docstring's wording, a source string, an AST walk with an
  `if False else` in it); the prose pins in `test_docs_pointers.py` (notes in
  `cli_defaults.json`, doc 29's headings); the refactor-size pins (`the callback is a quarter of the
  size it was`, `clear_batch` at most 30 lines, `place_order` nesting depth at most 2, `train.py`
  defines only two names, `reset` source contains a string); five source greps
  (`"cal_profit" in getsource(...)`, `"_find_agent" in ...`, `clear_step_counters()` in the
  exchange, no `== 'bid'` in the book, `install_excepthooks()` indented eight spaces); one
  docstring-wording test in `test_runtime_env_contract.py`; and one duplicate
  (`test_a_matching_resume_says_nothing` repeated `test_identical_config_says_nothing`). Each had a
  behavioural test beside it that stays. Tests that guard an invariant by reading source stay (no
  bare `assert` in `clear_batch`, the order of `apply_env_vars()` and `ray.init`, the Ray
  memory-monitor contract).
- **Dead helpers removed.** Section 117's split copied one block of AST helpers (`_stored`,
  `_depth`, `_function`, `_MOVED`, `_REPO`) into six files, and 14 more files carried a private
  helper nothing called; 49 definitions and the imports they left unused are gone.
- **docs/10** has the new counts (unit 2,094, suite 2,226), a row for `test_pretrained_format.py`
  (15 tests, which had none) and no row for the deleted file; docs/11 and docs/14 follow
  (60 tests in `test_logging_setup.py`, 53,374 lines across 224 files). docs/26 §26.8 names
  `visualize_paths.dump_dir`, which no document did.
- **Filed.** #377 (the Docker images run as root and are unpinned), with #378 (the change,
  `agent`) and #379 (build and smoke-test on a GPU host, `req_human`). #353 lost its `agent`
  label: its code and test halves are fixed, and #369 is the only part left.

## 119. End-of-episode liquidation value: `terminal_valuation` (2026-11-30)

cda_rsi's Phase 0 evaluator found that the PPO league's profit exists only at the mark: 11 of 16
modules ended 512-step episodes long 3,000 to 7,500 contracts in a book that bid for a few
hundred, worth +35.7% per episode at the mark and −15.7% valued against the final book. The
reward paid for it because the last step's `nav_term` uses the marked NAV
([29](29_fixed_issues.md) S2-16).

- **New keys** `terminal_valuation` (`"mark"`, the default and the old behaviour, or
  `"liquidation"`) and `terminal_haircut` (0.5), in `env_defaults.json` and `train_config.json`,
  validated at construction ([18](18_configuration.md) §3.0.5).
- **`envs/exchg/terminal_value.py`**: `terminal_nav` values an open position against the book
  without trading (bids for a long, asks for a short, own orders skipped, taker fee paid, the
  rest at the deepest price reached moved by the haircut). On the episode's last step under
  `"liquidation"`, `set_step_outputs` passes it to `RewardModel.set_reward` as the end NAV.
  Accounts, the book and NAV conservation are unchanged ([07](07_reward_function.md) §2.2).
- **`test_terminal_valuation.py`** (10 tests): a scripted two-agent episode with hand-worked
  numbers for both sides, the haircut at 0 and 1, the taker fee, earlier steps unchanged, a flat
  trader, and refused values. Six of them fail on the previous source.

## 120. Training values the final position at liquidation by default (2026-11-30)

`train_config.json` sets `terminal_valuation: "liquidation"` (haircut 0.5), so a training run
no longer pays for a final position the book could not absorb ([29](29_fixed_issues.md) S2-16).
`env_defaults.json` keeps `"mark"`: a bare env (`CDA_rand`, unit tests) reads as before. The old
behaviour is `--set terminal_valuation=mark`.

Measured before the switch with section 119's key (4 agents, 512 steps, 30 iterations, 8 seeds,
scored by cda_rsi's validation panel): the mean absolute final position fell from 6,700 to 2,256
contracts, the seed spread at liquidation value from 8.3 to 2.1 points, and the score from −15.7%
to −4.6% per episode (+35.7% to +8.8% at the mark). A checkpoint trained under `"mark"` still
restores: the key changes the reward, not the layout.

`test_terminal_valuation.py` gains one test (11): `TrainConfig`'s default and the env it builds.

## 121. The exogenous market: a hidden fundamental and background traders (2026-11-30)

The open item 12 of [13](13_perspective_financial_trader.md) §10, and Phase 1 of cda_rsi's
research plan: a market whose book has something to discover. New doc:
[31_exogenous_market.md](31_exogenous_market.md).

- **New key `exogenous`** in `env_defaults.json` and `train_config.json`, `enabled: false` by
  default, a nested group laid over its default and validated by dotted name
  ([18](18_configuration.md) §3.6). Off, nothing is built and nothing is drawn.
- **`envs/exchg/exogenous.py`**: the fundamental (`ou_jump`, or the mid of a replayed book),
  market makers whose quotes move against their inventory, informed traders who see the
  fundamental late and noisy, noise traders, and a replay trader that reposts a recorded book
  (a CSV of `bid_px_k`, `bid_sz_k`, `ask_px_k`, `ask_sz_k`). Each is a `Trader` after the agents,
  with its own cash (`Exchg_Helper.start_cash`); `agent_traders` is the agents alone, and only
  they get observations, rewards and infos. Every agent's `info` carries `fundamental`.
- **`terminal_valuation: "settlement"`**: the last step pays the position at the fundamental
  (`terminal_value.settlement_nav`), refused without `exogenous.enabled`
  ([07](07_reward_function.md) §2.2).
- **`test_exogenous.py`** (34 tests): off by default and drawing nothing, the merge and every
  refused value, background accounts after the agents with the spaces unchanged, NAV
  conservation on every step under both clearing modes with fees, seeded repeats, a fundamental
  independent of the agents' actions, the book tracking the fundamental and the informed trader
  profiting, hand-worked settlement for a long and a short, and the replay book, its scaling,
  start and refusals. All fail on the previous source.

Measured with the agents passing (2 agents, 512 steps, 24 seeds, defaults): the mid's correlation
with the fundamental 0.83, the informed trader +919 ± 323 per episode at settlement, the makers
+3,450 ± 221, each noise trader about −2,000. The informed `max_size` default is 50, not 10: at
10, two agents trading at random drowned the informed flow out ([31](31_exogenous_market.md)
§2.1).

## 122. Training's NAV audit counts the background traders (2026-11-30)

Fixes [29](29_fixed_issues.md) S2-17: with `exogenous.enabled`, every training episode read as a
NAV conservation violation, so a strict run stopped on iteration 1.

- **`train/callbk/nav_audit.py`**: `_traders` splits the env's traders into the agents and the
  `num_background` traders after them; `ledger_fees` counts every account's fees; `background`
  returns the background accounts' NAV and starting cash (`start_cash`), which the callback adds
  to both sides of the check. `background_configured` skips and counts the check when the market
  is on and the accounts cannot be read.
- **`test_exogenous.py`** gains `TestTrainingNavAudit` (3 tests, 37 in the file): an intact
  ledger passes with and without fees, and cash created in a background account is caught. The
  first two fail on the previous source.


## 123. The algorithm menu: PPO, APPO and IMPALA (version 2.4.0, 2026-11-30)

`train/build.py` always built a `PPOConfig`. The research plan's Phase 3 (cda_rsi) compares
learning algorithms, which needs the algorithm to be a config key ([32](32_algorithms.md)).

- **New keys `algorithm`** (`"ppo"` by default, `"appo"`, `"impala"`) **and
  `algorithm_settings`** (extra `.training()` arguments per algorithm, checked against RLlib's
  signatures; a key another group sets is refused), in `train_config.json`
  ([18](18_configuration.md) §5.6.3). The default builds exactly what a run built before.
- **`train/algorithms.py`**: the menu, its config classes, Learners and module classes.
  **`train/model/vtrace_learner.py`**: `CDAIMPALATorchLearner`, `CDAAPPOTorchLearner` and
  `CDAAPPOTorchRLModule`, whose target network is masked like the live one, because V-trace
  reads its log-probabilities.
- **`moe_learner.CDALossMixin`**: the MoE term and the `_policy_value_loss` seam, now a mixin
  ahead of each algorithm's Learner. `CDAPPOTorchLearner` keeps its name and module.
- **`Extension.algorithms`**: the algorithms an extension works under, `("ppo",)` by default,
  checked when the `TrainConfig` is built ([30](30_extensions.md) §1).
- **Resumes**: `algorithm` is unrestorable, read from the checkpoint's config class; every
  checkpoint from before reads as `ppo`.
- **New key `init_weights_from`** (`{}`): where a fresh run's trainable modules start, a saved
  RLModule directory per module id, for population-based training ([32](32_algorithms.md) §5).
- **Tests**: `test_algorithms.py` (35) and `integration/test_algorithms_wiring.py` (3). Unit
  total 2,177, integration 135, suite 2,312.
- **Version** 2.4.0 in `setup.py`, `CITATION.cff` and the README, for the extension field
  packages pin against.

## 124. Hybrid-action SAC on the algorithm menu (version 2.5.0, 2026-11-30)

Issue #386. RLlib's SAC takes one `Box` or one `Discrete` action space, and gym-CDA's action is a
`Dict` with a continuous `size`, so the menu's only off-policy entry was APPO's circular buffer.
`algorithm: "sac"` adds a parameterised-action SAC ([32](32_algorithms.md) §6).

- **`train/model/sac_learner.py`**: `CDASACTorchRLModule` (an MLP policy whose head gives every
  `Discrete` head's logits and a tanh-squashed Gaussian for `size`, masked like PPO's; twin
  critics over the observation and the one-hot action, with targets), `CDASACTorchLearner`
  (RLlib's continuous SAC loss over those terms, and the "auto" target entropy for the `Dict`),
  and `CDASACConfig`, whose default module is the hybrid one so a restore can rebuild the
  league's champions.
- **`algorithms.py`**: `sac` on the menu; `rollout_fragment_length` accepted in any
  `algorithm_settings` block and passed to `.env_runners()`. Under SAC `lr` becomes `actor_lr`
  and `critic_lr` unless the block sets them, no entropy schedule is passed, and one iteration
  samples `train_batch_size` env steps.
- **`train_config.json`**: the `sac` block ships a uniform multi-agent episode replay buffer of
  100,000 timesteps and `rollout_fragment_length` 64 ([18](18_configuration.md) §5.6.3).
- **Refused**: SAC with an encoder other than `mlp`, or with a replay buffer that is not
  `MultiAgent` (an override that replaces the shipped block loses it).
- **Tests**: `test_sac.py` (11) and `integration/test_sac_wiring.py` (5); `test_algorithms.py`'s
  unknown-algorithm case now names `dqn`. Unit total 2,189, integration 140, suite 2,329.
- **Version** 2.5.0 in `setup.py`, `CITATION.cff` and the README.

## 125. Review and clean-up: five findings filed, 19 tests removed, the overview docs caught up (2026-12-01)

A code and security review of `321104d`, an issue triage, a pass over the unit suite and the
overview documents.

- **Findings filed, not fixed** (CLAUDE.md rule 8), each reproduced in a scratch script with the
  inverse case beside it: #390 (a save after a resume from an older checkpoint deletes the good
  `iter_<n>` before the new one is written), #391 (`init_weights_from` that does not fit leaves
  the built algorithm's actors running), #392 (liquidation valuation credits every holder on one
  side with the same visible book; split into a decision, #394, and a change, #395), #393 (CI and
  the install docs fetch torch with `--extra-index-url`; split into docs, #396, and the workflow,
  #397), #400 (the package name is unregistered on PyPI while every extension depends on it,
  from the cda_disco_rl review; `req_human`). Listed in [15](15_findings_and_recommendations.md). The rest of the review (pickle and
  `torch.load` use, subprocesses, file deletion, config parsing, the exogenous market, the
  algorithm menu and SAC) found nothing new.
- **Triage**: every open issue has a severity and a type; #206 and #370 had no severity, #371 none
  either. #369's decision got its follow-on change as #398 (`agent`), so #369 and #353 carry both
  `req_human` and `agent`. No duplicates and nothing already done among the eight open issues.
- **Tests**: 19 removed, none of them the only check of anything. Ten in `test_encoder_registry.py`
  repeated `test_encoder_architectures.TestEveryEncoder` over the same two encoders; seven only
  checked that a name exists or restated an assertion made beside them; the three
  `test_cli_defaults_exist` became `main(['--help'])`, which builds the real parser; the
  module-split import checks run in one interpreter, not three, and `--help` in process. Unit
  total 2,170, integration 140, suite 2,310; the unit run went from about 155 s to 115 s here.
- **Docs**: the README, [00](00_getting_started.md) and [01](01_overview.md) no longer say the
  market has no outside data or that training is PPO only (the `exogenous` key, [31](31_exogenous_market.md),
  and the algorithm menu, [32](32_algorithms.md)); [07](07_reward_function.md) §2.2 says training
  defaults to `liquidation` and that each holder is valued against the whole book (#392).

## 126. Stateful modules in `train.evaluate.act` (2026-12-02)

- **#401 · evaluate.** `act` can play an `lstm` module: the caller passes `memory`, a per-agent
  dict emptied at each episode start, and the recurrent state is carried in it step to step.
  Stateless modules are unchanged. `roll_episode` passes one per agent. cda_rsi's evaluator calls
  `act` for its module seats, so scoring an `lstm` candidate there also needs its seat to pass
  `memory` (a cda_rsi evaluator change). Unit total 2,174 (4 new in `test_evaluate.py`),
  integration 140, suite 2,314 ([29](29_fixed_issues.md)).

## 127. An optional recent-trade block in the observation (version 2.6.0, 2026-12-04)

Asked for by cda_rsi's priorities plan (its Approval 3, 2026-12-04): the L0 agents converged to not
trading, and the observation carried order flow only as per-frame sums.

- **`trade_history`** (env and training key, default `0`, off): the newest N prints between the
  book stack and the private block, newest first, three floats each: aggressor-signed size on the
  book's `sqrt(q / limit_max_size)` scale, distance from mid in `ticks / k_rows`, and `log1p` of the
  age in steps ([05](05_observation_space.md) §3.6, [18](18_configuration.md) §3.0.1a). A plain tape
  rather than hand-built features. Bounds in `observation_bounds.trade_history`, the cap in
  `observation_layout.trade_history_max_length` (64).
- **Layout.** `OBSERVATION_LAYOUT_VERSION` stays 6: at 0 the vector is unchanged. A non-zero length
  travels in the layout stamp and is a structural restore key. `mask_slice` now reads the mask from
  the end of the vector; `ObsLayout` takes `tape_dim`; the probe corpus passes it. `TrainConfig`
  refuses a non-`mlp` encoder with the block on.
- **Tests**: `test_trade_history.py` (16). Unit total 2,190, integration 140, suite 2,330.

## 128. The NAV check reads an empty iteration as no violation (2026-12-05)

- **train/progress.** `nav_violations` returns 0 for a non-finite count. RLlib 2.56 reduces a
  `sum` metric whose window got no value to NaN, so an iteration in which no env runner ended an
  episode (9 runners x 4 envs at 512-step episodes, in cda_rsi's L0 runs) stopped a strict run
  with "NAV conservation was violated in nan episode(s)". A runner with a real violation still
  counts beside an idle one. `test_nav_callback.py` 25 to 28. Unit total 2,193, integration 140,
  suite 2,333 ([29](29_fixed_issues.md)).

## 129. A failed re-save keeps the checkpoint; weights that do not fit stop the run (2026-12-05)

- **train/checkpoint.** `save_checkpoint` removes an existing `iter_<n>` only after the new save
  is written and stamped, just before the rename, so a save that fails after a resume from an
  older checkpoint no longer loses the good one (#390).
- **train/build.** A fresh run whose `init_weights_from` does not fit stops the built algorithm
  before re-raising, as the restore path does, so its actors free their CPUs (#391).
- **Docs.** The install guide and `requirements-lock.txt` fetch torch with `--index-url`, not
  `--extra-index-url` (#396).
- **Tests**: `test_checkpointing.py` 56 to 58. Unit total 2,195, integration 140, suite 2,335
  ([29](29_fixed_issues.md)).

## 130. `step_valuation`: the liquidation charge felt while a position is held (version 2.7.0, 2026-12-05)

- **envs.** New env key `step_valuation` (default `"mark"`, the behaviour so far). `"liquidation"`
  values the position against the book on every step for the reward (`terminal_value.terminal_nav`),
  so each step's `nav_term` is the change in that value; the last step still ends at
  `terminal_valuation`'s value, and the episode total is unchanged. The exchange keeps each trader's
  previous step value and clears it with the accounts. No account moves, so NAV conservation is
  untouched ([07](07_reward_function.md) §2.3, [18](18_configuration.md) §3.0.5).
- **Why.** cda_rsi's L0 arms A3 and A4, trained with liquidation at the end, still finished
  no-information episodes holding 85 to 360 lots and lost 0.2 to 1.4% at liquidation value while
  about breaking even at the mark: one charge on the last of 512 steps was not learned.
- **Tests**: `test_terminal_valuation.py` 11 to 15. Unit total 2,199, integration 140, suite 2,339; code size 56,722 lines ([14](14_perspective_ai_engineer.md)).

## 131. `python_requires` pinned to 3.12 (2026-12-05)

- **setup.py.** `python_requires=">=3.12,<3.13"` until 3.13 is tested: pip installed on 3.13,
  which CI does not run and where a 3.12 checkpoint cannot load (#353). Huan chose the pin over a
  3.13 CI job (#369); the change is #398. The interpreter stamp on every checkpoint (#367) stays.
- **Docs.** `docs/00` and `requirements.txt` state the pin; the open item leaves 15.
- **Tests**: `test_ci_configuration.py` 8 to 9. Unit total 2,200, integration 140, suite 2,340
  ([29](29_fixed_issues.md)).

## 132. Holders share the book pro rata: `liquidation_sharing` (2026-12-05, v2.8.0)

- **Env.** Huan chose pro rata on #394. `terminal_value.terminal_navs` values every agent's
  position against the book together: the longs close into the bids and the shorts into the
  asks, each resting order split between the holders still closing in proportion to what each
  has left, its owner left out. The exchange calls it once per valued step, for the last step
  under `terminal_valuation: "liquidation"` and every step under `step_valuation: "liquidation"`.
  `terminal_nav` is one trader alone, as before.
- **Config.** New key `liquidation_sharing`, `"pro_rata"` (default) or `"independent"` (the
  valuation before, each holder against the whole book), in `env_defaults.json` and
  `train_config.json`. The default changes what a run under `"liquidation"` optimises when
  several agents end on one side; a lone holder is valued exactly as before.
- **Version** 2.8.0 (setup.py, CITATION.cff, README), so cda_rsi's evaluator can require it.
- **Tests**: `test_liquidation_sharing.py`, 12. Unit total 2,212, suite 2,352. #392 moves from
  15 to [29](29_fixed_issues.md).

## 133. Docker images unprivileged and pinned; the NAV report's exact gap (2026-12-06)

- **Docker (#378, part of #377).** The ML image runs Jupyter as `ubuntu` (uid 1000) without
  `--allow-root`, with only `/workspace` owned by it instead of `chmod -R 777`; its base is
  `nvidia/cuda:12.9.1-cudnn-runtime-ubuntu24.04` by digest, torch comes from the `cu129` index
  alone (`cu128` has no torch 2.13 wheel, so the old extra index installed PyPI's), `torchvision`
  and `torchaudio` are dropped (unused), and `jupyterlab` and `notebook` are pinned. The Gemini
  image is `node:22-bookworm` by digest, `@google/gemini-cli@0.72.0`, `USER node`. Not built here:
  #379. `docs/19`, `00`, `02` and `14` say CUDA 12.9; the item in 15 now covers only the build.
- **NAV check (#409).** A violation's report prints the exact Decimal gap instead of rounding it
  to cents (A5 seed 1's stop read "difference 0.00"), and a `Market:` line with the curriculum's
  `regime_name` and the env's matching, clearing, fees, valuation, sharing, liquidation and
  exogenous settings. The cause of #409 is still open: 300 s each of skewed play (market-heavy,
  persistent long or short, sizes 0.5 to 1) in the exogenous taker-10bps market at the panel's
  protocol, default and dial settings, checked exactly every step, found no gap in about 460
  episodes per market. No liquidation fired at those sizes, so ADL was not exercised.
- **Tests**: `test_ci_configuration.py` 9 to 10, `test_nav_callback.py` 28 to 30. Unit total
  2,215, integration 140, suite 2,355 ([29](29_fixed_issues.md)).

## 134. `discard_moe_stats`: a public call for an extra forward pass (2026-12-06)

- **Extension contract.** `train/model/moe_learner.discard_moe_stats(encoder)` throws away the
  MoE routing stats a Learner's own extra forward pass left behind, documented in docs/30 §4.
  cda-discorl's `policy_prediction` and `disco103` called the private `_collect` for this, which a
  rename would have broken without the version range noticing; Huan chose a public helper on
  cda_disco_rl #26.
- **Tests**: `test_loss_seam.py` 5 to 7. Unit total 2,217, integration 140, suite 2,357.


## 135. The stale-lock check no longer signals on Windows (2026-12-10)

- **Fix** (#414): `run_lock._process_alive` asks Windows whether the lock's pid is alive
  (`OpenProcess`, `GetExitCodeProcess`) instead of calling `os.kill(pid, 0)`, which sends Ctrl+C
  there. A process that started after the lock's `started` time is taken as a reused pid, so the
  lock is stale. On POSIX an unexpected `OSError` from the probe means stale.
  [29](29_fixed_issues.md).
- **Tests**: `test_run_lock.py` 15 to 21 (one runs only on Windows). Unit total 2,223, integration 140, suite 2,363.

## 136. Ray 2.56.1 to 2.57.2 (2026-12-11)

- **Dependency**: `ray[rllib]` 2.56.1 to 2.57.2 in `setup.py`, `requirements.txt`,
  `requirements-lock.txt` and the runtime profiles. CI's `pip-audit` began failing on 2026-12-10
  on CVE-2026-126195 in Ray 2.56.1 (fixed in 2.57.0); Huan chose the smallest release that clears
  it. Ray 2.57.2 still pins `gymnasium==1.2.2`, and no other locked package changes.
- **Checked on Linux**: unit 2,220 passed (2 skipped), integration 140 passed, `CDA_rand` 1,000
  steps; cda_rsi 633 passed and the evaluator's predictor seat scored the same on both versions to
  every digit; cda_cbp 216 passed. In cda_disco_rl, `test_cbp_targets.py`'s
  `test_it_catches_up_over_the_next_steps` fails in the full suite on 2.57.2 but passes alone; its
  gap follows CBP re-drawing the same unit every step, so it depends on the random stream
  (cda_disco_rl #53).

## 137. The informed trader's order size can be drawn (2026-12-12)

- **Config** `exogenous.informed_traders.size_mode` (both config files): `max`, the default and the
  behaviour so far, asks for `max_size`; `uniform` asks for a size drawn from 1 to `max_size`, as a
  noise trader does, on a generator seeded beside the episode's, so the fundamental and every other
  draw are unchanged. With the default makers every informed print under `max` is 20 lots and every
  noise print at most 10, so print size alone named the informed trader. cda_rsi's panel v5
  predictor leaned on that and its stress test failed without it (cda_rsi PRs 100, 101); Huan
  approved panel v6, which needs the setting. [31](31_exogenous_market.md).
- **Tests**: `test_exogenous.py` 37 to 41. Unit total 2,227, integration 140, suite 2,367.

## 138. Docs: cda_rsi's extensions and results, the open register (2026-12-13)

- **[30](30_extensions.md) §10** lists all thirteen `rsi_*` extensions cda_rsi registers (nine
  added for its L0 arms and L2 search since 2026-12-04: `rsi_mispricing`, `rsi_anchor`,
  `rsi_flatten`, `rsi_selfsup`, `rsi_activity`, `rsi_quiet`, `rsi_flow`, `rsi_poslimit`,
  `rsi_privileged`), the keys of this repository it relies on, and a short note of what it has
  found so far.
- **[15](15_findings_and_recommendations.md)**: the 2026-12-01 review is closed (#393 and #400
  moved to [29](29_fixed_issues.md)); the python pin decision is gone from the mind map (fixed,
  §131); #418 (the largest order is about half of `mkt_max_size`) is the new open decision.
- **[01](01_overview.md)** names Ray 2.57.2 as the current version.
- Docs only; no code, config or test changed.

## 139. The extension packages move into this repository (2026-12-17)

- **PR 420** merged cda_jepa, cda_cbp, cda_disco_rl and cda_rsi into `packages/<name>/`, each
  with its full commit history (rewritten with `git filter-repo`; the old-to-new commit maps and
  every issue and PR of the four repositories are in `docs/history/`). The submodules are
  declared in the top-level `.gitmodules`, and the forks they point at are unchanged.
  `docs/history` is excluded from ruff, so `ruff format --check .` leaves the exported
  discussions alone.
- **Install text and links follow the code.** The messages that name a package
  (`MOVED_ENCODERS`, the CBP and JEPA checkpoint guards, `TrainConfig`) give
  `git+https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction#subdirectory=packages/<name>`;
  [30](30_extensions.md) §7-9 and [26](26_runbook.md) install from the checkout
  (`pip install -e packages/<name>`); links to the packages' docs are relative.
  `test_jepa_moved` checks the new URL.
- **The packages' CI runs here.** `.github/workflows/cda_jepa.yml`, `cda_cbp.yml` and
  `cda_discorl.yml` moved from `packages/*/.github/` (where GitHub never runs them) to the root,
  each limited to changes under its package; the root `dependabot.yml` keeps their action pins.

## 140. One venv for gym-CDA and the four packages; cda_rsi's PC tooling follows (2026-12-17)

- **`dev` installs ruff 0.17.4** (was 0.17.1), the version cda_jepa, cda_cbp, cda_disco_rl and
  cda_rsi pin, so one venv with all of them holds one ruff. `ruff format --check .` is unchanged.
- **cda_rsi runs on the PC from this checkout.** Its Windows scripts and docs name the checkout's
  `.venv`, `packages\cda_rsi` and `gym_CDA\runs` instead of the retired `rsi_venv`, `rsi_src` and
  `rsi_runs`; its `docs/runner.md` says how that venv is built, and the run watchdog that ran on
  the PC is now `packages/cda_rsi/scripts/windows/rsi_watchdog.py`, with a test.

## 141. Local CI for the whole repository (2026-12-17)

- **`scripts/local_ci.py` and `.githooks/pre-push` are in the repository** (they were untracked
  copies in one checkout, one per former repository). Before a push, the hook runs the CI of what
  the push changes: gym-CDA's `test` and `packaging` jobs on every push, and each package's
  workflow steps when its folder, its workflow or `.gitmodules` changes. cda_cbp also runs when
  cda_jepa changes. cda_rsi, which has no workflow, runs its rule-4 checks with the packages it
  offers as methods installed. [10](10_testing.md) §7 and [CONTRIBUTING](CONTRIBUTING.md) §3 say
  how to enable and use it.
- **It tests the pushed commit in a clone outside the checkout, and in WSL on Windows**, which is
  Linux like the runners. Natively on Windows, gym-CDA has 4 tests that assume POSIX paths or
  Linux locking, and cda_rsi has 7 that need Linux sandboxing; in WSL all five areas pass. Run
  from the Windows checkout through `/mnt/c`, `test_instantiating_one_is_cheap` was too slow
  (83 ms against 12 ms), which is why the run uses its own clone.
- **cda_rsi's `test_watchdog`** read the default runs folder (a Windows path) with `os.path`,
  which fails on Linux; it reads it with `ntpath` now.
- `test_local_ci.py` (17 tests) brings the unit suite to 2,244 and the suite to 2,384.
  [14](14_perspective_ai_engineer.md)'s code size counts the packages under `packages/` (since
  PR 420), now 124,196 lines across 552 files.

## 142. The local CI's test clone drops deleted branches (2026-12-17)

- `scripts/local_ci.py` fetches the checkout's branches into its clone under
  `~/.cache/gym-cda-local-ci` with `--prune`, so a branch deleted from the checkout leaves the
  clone too; before, the clone kept every branch it had ever fetched. A new test in
  `test_local_ci.py` checks it on a throwaway repository (unit suite 2,245, suite 2,385; code size in [14](14_perspective_ai_engineer.md) 124,238 lines).

## 143. The packages are tested against the gym-CDA beside them; cda_rsi gets CI (2026-12-17)

- **Each package's workflow also runs when gym-CDA's own code changes** (`gym_continuousDoubleAuction/`,
  `config/`, `setup.py`, `pyproject.toml`, `MANIFEST.in`), **and installs gym-CDA from the commit
  under test** (`GYM_CDA_REF` `tree`, `pip install ../..`), so a gym-CDA change that breaks a
  package fails its own pull request instead of waiting for someone to edit the package. cda_jepa
  tests `tree` where it tested `master`; cda_cbp runs `tree` beside its pinned 2.7.0; cda_disco_rl
  runs `tree` beside its `v2.3.0` gate, in place of the non-blocking `master` job. Every job gates.
- **`cda_rsi.yml`** runs cda_rsi's rule-4 checks (pytest, ruff format, pyflakes) on Linux against
  the commit's gym-CDA, with cda_jepa, cda_cbp and cda_disco_rl installed from it; cda_rsi had no
  CI before. Its `tests/test_ci.py` checks the workflow.
- `scripts/local_ci.py` follows: a gym-CDA change runs every package locally too.
- `test_ci_configuration.py` checks that every package has a workflow wired this way (19 tests),
  `test_local_ci.py` the new trigger (23): unit suite 2,259, suite 2,399;
  [14](14_perspective_ai_engineer.md)'s code size 124,323 lines.

## 144. One command for the whole dev environment (2026-12-17)

- **`scripts/dev_env.py`** builds (or updates) `.venv` with gym-CDA and every package under
  `packages/`, all editable: the four fork submodules checked out LF, torch (`--torch cpu`, 2.13.0
  as the lock file and CI, or `cu132`, 2.15.0 as on the GPU PC), `requirements-lock.txt` without its
  torch line, then gym-CDA `[dev,plot]` and each package with its extras in one pip call. It then
  checks that every package imports from the checkout, `pip check` and cda_rsi's evaluator freeze.
  pip runs with `PIP_NO_CACHE_DIR` and git with `core.autocrlf=false`, the two fixes the PC's
  first build needed. A fresh CPU build took under four minutes and passed its checks.
- [CONTRIBUTING](CONTRIBUTING.md) §1 starts from it; cda_rsi's `docs/runner.md` calls it instead
  of a twelve-line PowerShell recipe.
- `test_dev_env.py` (6 tests): unit suite 2,265, suite 2,405;
  [14](14_perspective_ai_engineer.md)'s code size 124,385 lines across 553 files.

## 145. The suite passes natively on Windows; pins in one place; tools/ only (2026-12-17)

- **A stale-lock takeover is serialised on Windows too.** `run_lock`'s guard was an
  `fcntl.flock`, which Windows does not have, so there it did nothing and two runs that found
  the same stale lock could both take it over (the race #296 closed on POSIX). On Windows it now
  takes a byte-range lock on the same guard file (`msvcrt.locking`), waiting as `flock` does.
  `TestTwoRunsFindingTheSameStaleLock` failed on Windows and passes now.
- **Three tests passed only on POSIX.** `tools/check_links.py` printed `docs\CONTRIBUTING.md` on
  Windows; it prints repo-relative paths with `/` everywhere now. `test_an_absolute_root_is_respected`
  and `test_output_roots_are_applied` expected `/content/...` and `/tmp/...` back from paths that are
  made absolute with `os.path.abspath` on purpose (`C:\content\...` on Windows); they expect
  `abspath`'s result now. With these four, the unit suite has no Windows-only failures.
- **`tools/` is the one tooling folder:** `scripts/local_ci.py` and `scripts/dev_env.py` moved
  there (with their history), and `test_lint` now covers them.
- **Pins** ([CONTRIBUTING](CONTRIBUTING.md) §3): torch is pinned only in `requirements-lock.txt`,
  which the workflows and `tools/` read; pyflakes is pinned (4.1.0) wherever it is installed;
  gym-CDA's `dev` extra pins mypy 2.4.1, as cda_cbp does; cda_jepa's local `--ci-pins` ref is the
  commit's own gym-CDA, as its workflow. `test_pins.py` (9 tests) keeps every copy equal: unit
  suite 2,274, suite 2,414; [14](14_perspective_ai_engineer.md)'s code size 124,817 lines across
  556 files.

## 146. cda_rsi converts orderflow_rec's IBKR sessions to the replay format (2026-12-18)

- **orderflow_rec stays independent.** It records IBKR depth as its own process; cda_rsi installs
  it through a new `orderflow` extra pinned to a commit (`4648cd0`), only to read the session
  folders it saves ([recorder.md](../packages/cda_rsi/docs/recorder.md)).
- **`python -m cda_rsi.market.convert orderflow SESSION_DIR OUT.csv`**: one symbol's day through
  orderflow_rec's own reader (`iter_book_states`), sampled on a grid of `--interval` seconds by
  `sample_book_states`. A book is labelled at its bucket's end (no row holds a later edit), held
  while no edit arrives, and nothing is sampled from a reset (reconnect, new run, dropped edits)
  to the next book; crossed books are left out. A session still recording or with unrecovered
  journals is refused unless `--allow-incomplete`. The calibration series from its trades is not
  built yet (plan priority 6).
- **Tests:** seven in `test_market.py` (`TestOrderflowRec`): five on the sampling, one converting
  a session made by orderflow_rec's `replay` (skipped without `orderflow_rec` and `ib_async`) and
  one refusing an unrecovered session. [14](14_perspective_ai_engineer.md)'s code size is 125,019
  lines across 556 files; gym-CDA's unit and suite totals are unchanged (2,274 and 2,414).

## 147. Review and triage pass; CI checks in one place; the `req_human` label (2026-12-18)

- **Review.** A code and security review of master `9f75577` filed three issues, each reproduced
  first ([15](15_findings_and_recommendations.md), "Open from the 2026-12-18 review"): #432
  (`S2-major`, `security`: cda_rsi's source guards accept `numpy.testing`, whose `runstring` is a
  plain `exec`, so one import runs any code past both guards), #433 (`S4-minor`: three workflows
  set no job `timeout-minutes`), #436 (`S4-minor`: cda_rsi's `MirrorAdapter` never removes its
  temp directory) and, found when pushing this pass, #437 (`S3-moderate`: on Windows the pre-push
  hook's local CI fails from a `git worktree`, whose `gitdir:` WSL cannot follow; this branch was
  pushed with `--no-verify` after the same checks were run by hand). The doc-sync scan found no current-tense count out of step; the link check
  reported 0 broken links.
- **Triage.** No open issue was a duplicate or already done. #418 (the action-size decision) was
  split into #434 (the decision, `req_human`, `needs-decision`) and #435 (the change that follows,
  `agent`), with the options and a recommendation posted on #418. #377 lost its `agent` label: its
  code half (#378) is merged and only the GPU build (#379) is left.
- **One label for "needs a person": `req_human`.** The tracker has used it all along; CLAUDE.md
  rule 8, cda_jepa's CLAUDE.md and the skills `cda-issue-triage` and `cda-verify-finding` said
  `human`. They say `req_human` now. `cda-issue-triage` also gains the `gh` commands that set an
  issue's type and link a sub-issue (the REST create call does set `type` now), the decision
  comment step, and dropping a split parent's label once its side is done.
- **CI checks in one place.** `test_ci_configuration.py` checks the read-only token and the
  SHA-pinned, tag-commented actions of every workflow in `.github/workflows/` (one case each,
  `cda_cbp.yml` covered for the first time), and the packages' `test_ci.py` no longer repeat it:
  three tests each removed from cda_disco_rl, cda_jepa and cda_rsi (the token, the pins and the
  Dependabot config, which all three read from the repository root). Unit suite 2,278, suite
  2,418; cda_rsi 709, cda_jepa 141, cda_disco_rl 123 tests.
- **cda_cbp's `test_docs.py` reads UTF-8**, so it passes on Windows.
- **Skills.** New: `cda-branch-and-pr` (doc 27's sixth skill, built). Updated: `cda-issue-triage`,
  `cda-verify-finding`, and cda_rsi's `rsi-judge-and-record` and `rsi-new-experiment`, which now say
  where a PR and a pre-registration go since cda_rsi moved into this repository, and
  `cda-ledger-invariants` records a clean scan of `9f75577` (every row 0 at the default size).
  None was obsolete.
- **Docs.** [02](02_architecture.md), [30](30_extensions.md) and [CONTRIBUTING](CONTRIBUTING.md)
  no longer call the extension packages separate repositories. [14](14_perspective_ai_engineer.md)'s
  code size is 124,971 lines across 556 files.

## 148. The owner's decisions applied; four fixes; the Docker images checked without a GPU (2026-12-18)

- **Decisions** (Huan, 2026-12-18, the recommendations posted on each issue): #434 option 2, keep
  `size_high` at 1.0 and expose the reachable maximum (#418 closes with #435); #379 option B, check
  the images without a GPU now (#439) and leave only the CUDA check for the GPU PC; #377 and #206
  stay open as umbrellas; #370 re-scoped (A+C): the encoder comparison runs once an RL arm passes
  cda_rsi's sanity gate, each encoder scored by the frozen evaluator, and #370 and #371 were
  rewritten to say so ([10](10_testing.md) §8).
- **#435:** `env.mkt_order_max` and `env.limit_order_max`, the largest order the `size` head can
  reach (51 and 501 at the defaults, 5 and 11 at cda_rsi's panel settings), through the same
  `_set_size` an order takes; a `_note_mkt_max_size` in both config files and
  [06](06_action_space.md) §3 say to read them rather than `mkt_max_size`.
- **#432:** cda_rsi's guard refuses `numpy.testing`, whose `runstring` ran any code past both the
  Phase 4 guard and the bot guard. Red-team cases G38 to G40 (63 attacks, all stopped).
- **#436:** cda_rsi's `MirrorAdapter` removes its temp directory on `close()` or when collected.
- **#437:** `tools/local_ci.py` clones and fetches a worktree from its own git dir, through WSL's
  `/mnt/<drive>`, so the pre-push hook works from a worktree on Windows.
- **#433** (job timeouts) needs a change to `.github/workflows/`, which this token cannot push; the
  patch (timeouts of 30 minutes for test jobs, 15 for lint and packaging, sized from the last green
  runs, and a root test over every workflow) is in the PR's description for Huan to apply.
- **#439:** both Docker images built in WSL2 and checked without a GPU: non-root users (uid 1000),
  Jupyter without `--allow-root` and published on loopback only, `CDA_rand` passing, and the unit
  suite passing in the mount (2,274 passed, 7 skipped). pytest is not in the image;
  [19](19_docker.md) now says how to run the suite there.
- **Tests:** `test_new_action_space.py` 20 (+2), `test_local_ci.py` 24 (+1): unit suite 2,281,
  suite 2,421; cda_rsi 713 (+3 in `test_phase4.py`, +1 in `test_live.py`).
  [14](14_perspective_ai_engineer.md)'s code size is 125,132 lines across 556 files.

## 149. Every CI job has a timeout (2026-12-18)

- **#433:** `tests.yml` (`test` 30 minutes, `packaging` 15), `cda_cbp.yml` (`lint` 15, `test` 30)
  and `cda_jepa.yml` (`test` 30) set `timeout-minutes`, as `cda_rsi.yml` and `cda_discorl.yml`
  already did. The longest recent green run was about 6 minutes. The change touches
  `.github/workflows/`, which the agent's token cannot push, so Huan pushed it.
- **Tests:** `test_ci_configuration.py` checks every job of every workflow for a timeout (28 tests,
  +5). cda_rsi's and cda_disco_rl's own `test_every_job_has_a_timeout` repeated it for one workflow
  each and are removed; cda_disco_rl's `tests/test_ci.py` held nothing else and is deleted. Unit
  suite 2,286, suite 2,426; cda_rsi 712, cda_disco_rl 122 tests.
  [14](14_perspective_ai_engineer.md)'s code size is 125,114 lines across 555 files.

## 150. The hardened Docker images run on the GPU (2026-12-18)

- **#379 and #377 closed.** With `--gpus all` on Huan's PC (NVIDIA GeForce RTX 4060, 8 GB, Docker 29
  in WSL2), the ML image built for #439 sees CUDA (`torch.cuda.is_available()` True, CUDA 12.9),
  and `python -m gym_continuousDoubleAuction.train.train --iters 1`, with master `20a2d21` mounted,
  exits 0 in 102 s: 16,384 env steps, NAV conserved, the `gpu` profile's learner
  (`num_gpus_per_learner` 0.25), `results/` and `episode_data/` written into the mount as uid
  1000. With #439's checks, everything #379 listed passes; the hardening of #378 is verified
  ([29](29_fixed_issues.md), [19](19_docker.md)).

## 151. Stage 0 of the self-play plan: specifications only (2026-12-18)

- **New folder `packages/cda_selfplay/`, specifications only.** The owner's self-play RSI design and build plan (kept outside this repository) replace cda_rsi's L0 track (decision 16) and are built here (decision 17). Stage 0 writes every test and rule before any code: the judge (profit accounting, known-truth markets, the population split, cross-play scoring, the pass bar, the exploiter test, the sealed split, the panel refresh), the instruments (behaviour census, probes, plasticity monitors, alarms, stylized-fact bands, trade floor), the core loops, the statistics (each stage's primary test, the seed plan, counting, an e-value pacing rule, a provisional power calculation), and the L3 research process. Provisional numbers and the stage that fixes each are listed in its `docs/stage0.md`. No code, tests or configuration changed, so no count moves.
- **`packages/cda_rsi/docs/stage1b.md` marked superseded.** Neither option will be built; the draft is kept as written.
- **Issues #206, #370 and #371 retargeted** to the self-play plan's Probe 2 and its first encoder comparison.

## 152. Stage 1a of the self-play plan: where a training run spends its time (2026-12-18)

- **Profiled on the owner's PC** (`packages/cda_selfplay/docs/stage1a.md`, numbers in `docs/stage1a_results.json`, script `scripts/profile_env.py`). The env alone steps 1,151 times a second with 8 agents; the order book is 4.5% of the env's time and the exchange's observation and action handling 44%. In training at the defaults, sampling is 70.4 s and the learner 17.3 s of an 88 to 106 s iteration (16,384 env steps), and inference plus the action connectors take three times the env's own time per step. 4 env runners × 2 envs reach about 480 to 500 env steps a second end to end, 2.9 times the defaults; the CPU learner is 13% faster than the GPU one on these small networks.
- **Decisions it settles.** A faster CPU order book would save under 2% and is not built. Projected PC hours per stage (provisional step budgets) stay under twice the build plan's estimates, Stage 4 the closest at 1.4 times, so decision 22's JAX trigger does not fire. Starting training from Claude's shell on this PC needs `RAY_ENABLE_UV_RUN_RUNTIME_ENV=0` and a writable `USERPROFILE`.

## 153. A JAX version of the market, benchmarked against gym-CDA (2026-12-18)

- **New `packages/cda_selfplay/jax_bench/`** (benchmark code, not the core market): a fixed-size JAX order book with gym-CDA's price-time matching, an 8-agent market sized like the default run (233-float observations), and PPO in pure JAX matched to gym-CDA's settings. Five tests in `packages/cda_selfplay/tests/`: the book's fills match gym-CDA's `OrderBook` one for one on 1,800 random orders, and the market trades and conserves positions and cash up to fees.
- **Measured on the RTX 4060 in WSL2** (`packages/cda_selfplay/docs/jax_benchmark.md`): the market alone 74,000 to 703,000 env steps a second (64 to 4,096 markets) against gym-CDA's 1,151; PPO end to end 26,469 at matched settings, 53 times gym-CDA's 500, and up to 107,436 with larger batches. CPU JAX: 12,109 alone and 2,434 end to end. The JAX market is lighter than gym-CDA's env, so a full port would be slower than these figures. Decision 22 is unchanged; whether to port is the owner's call.

## 154. The self-play core market in JAX: Stage 1b part 1 (2026-12-18)

- **Decision 25:** the core is built in JAX on the GPU; gym-CDA and its RLlib route are preserved unchanged as the reference implementation, the equivalence oracle for the JAX order book, and a fallback. No file outside `packages/cda_selfplay/` changes except this changelog.
- **`packages/cda_selfplay/cda_selfplay/` is a Python package folder**, not yet pip-installable (a package with a `pyproject.toml` must have its own CI workflow, which only the owner can push): the verified JAX book moved into it (`cda_selfplay/book.py`), the core market's every value is in `cda_selfplay/config/core_market.json` with a range-checked loader, and `cda_selfplay/market.py` implements the market of the design's core (signals of sampled quality about a hidden value, need traits, retail fees, the target-plus-quote action under a position cap, random seats, settlement at the value).
- **Stage 1b's market checks pass** (`packages/cda_selfplay/docs/stage1b.md`, 6 tests, on CPU and GPU): conservation and the cap after every step; a told-value seat earns +2,684 ticks an episode (±502, after fees) while every other seat loses; a random seat loses about its fees (its +991 of spread capture is 17% of them); the fee-to-edge rule holds. The core market runs 41,909 env steps a second with 64 markets and 199,792 with 512 on the RTX 4060.

## 155. Variable seat counts in the self-play core market, off by default (2026-12-18)

- `packages/cda_selfplay`: `learning_seats_min` and `random_seats_min` join the core market's config, with `learning_seats` and `random_seats` now the most seats of each kind. At each reset the number of each kind taking part is drawn from its range and the seats chosen at random (`State.active`); a seat that sits out sends no orders and gets no reward. Each minimum equals its maximum by default, so the market is unchanged. Four tests (15 in the package), two of which fail without the masking; `docs/stage1b.md` section 5.

## 156. Per-episode settings, starting capital and pro-rata matching in the self-play core market, off by default (2026-12-18)

- `packages/cda_selfplay`: the core market's config gains `episode_ranges`, one entry per setting that may vary per episode (25 settings, from the value process and signal mix to fees, tick size, caps, episode length, the random seats and the need traits), each `null` by default. Drawn values go to `State.ep` at reset, and the step reads them from there.
- **Starting capital per seat** (`capital_mult`): a seat's position cap is its capital multiple times `position_cap`. **Volatility regimes**, **per-seat fee tiers** and a **tick-size grid** join the base settings, each set so that nothing changes by default.
- **Pro-rata matching** in the JAX book, checked against gym-CDA's `OrderBook(matching_rule="pro_rata")` on 1,800 random orders per seed; an episode uses it with probability `pro_rata_prob` (0 by default).
- 35 new tests (50 in the package); with every range on, accounting, each seat's own cap and the tick grid hold after every step. The default market gives the same measurements as before. It runs about a quarter slower on the GPU (31,079 and 144,162 env steps a second with 64 and 512 markets) because the book computes the pro-rata allocation on every order. `docs/stage1b.md` section 6.

## 157. The self-play instruments: Stage 1b part 2 (2026-12-18)

- `packages/cda_selfplay/cda_selfplay/instruments.py`: accounting and position alarms, P&L attribution by counterparty, the behaviour census and its pass rule, the five gated stylized facts, the trade floor, ridge probes against shuffled baselines, Probe 3's lean-move and pos-gap, plasticity monitors and learned-model alarms. The market keeps a per-episode `Record` of counters for them, which changes no trade.
- 11 tests on cases whose answer is known (61 in the package). On the default market with random agents: accounting holds; the census fails, as it should (every learning seat looks like a maker, no informed taker or executor appears); Probe 1 reads the value for high-signal seats and not for no-signal ones; volatility clustering is in band in only 19% of markets.
- Four definitions changed from the Stage 0 text after measuring, recorded in `docs/stage1b.md` section 7 and an amendment to `docs/instruments.md`: two-sided quoting counts posted quotes, information alignment uses position, the census is judged against a random baseline, and probes floor held-out scores at zero. Need targets are now drawn from each seat's action grid so they can be met.

## 158. The self-play core PPO loop and the K1 check: Stage 1b part 3 (2026-12-18)

- `packages/cda_selfplay`: `config/ppo.json` (PureJaxRL defaults) and `config.load_ppo`; `ppo.py`, the core loop L0.1 in pure JAX (one shared network for the controlled seats, random actions for the rest, sat-out and uncontrolled seats left out of the loss); `known_truth.py`, the told-value market K1 and its check; `scripts/train_k1.py`. Five tests (66 in the package).
- **The K1 check passes on two seeds** (`docs/stage1b.md` section 8): after 2,000 iterations (16.4 million env steps, about 12 minutes on the RTX 4060), the trained told seat earns +4,607 ± 225 and +4,479 ± 255 ticks an episode after fees with its greedy policy, 130% and 140% of the scripted told seat. The first runs failed until K1 stopped giving seat 0 need traits and the greedy policy was judged; one run crashed natively once in the JAX/CUDA stack and finished when started again. Stage 1b is complete.

## 159. Stage 2 of the self-play plan: pre-registered run failed (2026-12-18)

- `packages/cda_selfplay`: the Stage 2 runner (`stage2.py`, `scripts/stage2.py`; resumable, with checkpoints as npz plus JSON), the L1.1 curriculum (`config/curriculum.json`), and the frozen plan `docs/stage2_plan.json` (sha-256 96056d5c…), committed before training. Three tests (69 in the package).
- **The run failed** (`docs/stage2.md` section 2, `docs/stage2_results.json`): all 8 seeds stalled in curriculum phase a, with need-driven target completion at 0.14 to 0.34 against the 0.9 needed to advance, so no seed reached the judged phase. Diagnosis, to be confirmed: the per-step inventory penalty outweighs the one-step target penalty, so staying flat beats meeting a target. Core fixes come next, each a counted arm reported to the owner first.

## 160. One set of agent files for Claude Code and Codex (2026-12-19)

- **`AGENTS.md` holds the rules; `CLAUDE.md` is the one line `@AGENTS.md`.** Either app may build a
  task while the other reviews it, so no rule may live where only one of them looks. Rules 1 to 8
  keep their numbers, so text citing "CLAUDE.md rule N" still holds. New sections: the roles
  (`claude/*` and `codex/*` branches, the builder named on the PR, the reviewer only comments, the
  owner merges), no skill, plugin or MCP server installed without asking the owner,
  avoiding clashes between open PRs, what to run before a push, the folder outside
  the repository, and review rules. The packages' own `CLAUDE.md` files are unchanged.
- **The project skills moved to `.agents/skills/`**, where Codex looks. `tools/sync_skills.py` copies
  them to `.claude/skills/`, and `test_sync_skills.py` (6 tests) fails when the two differ. The script stops
  before copying if `.claude/skills/` holds a skill, a file or a newer edit that `.agents/skills/`
  does not, since Claude Code writes new skills there by default.
  `check_links.py` reads `AGENTS.md` (+1 test). Unit total 2,286 to 2,293.
- **`tests.yml` gains two jobs on every pull request:** `lint` (ruff over the whole repository) and
  `selfplay` (cda_selfplay's 69 tests on CPU JAX, which no workflow ran). No job calls an AI
  service.

## 161. A `handoff` skill, both ways between Claude Code and Codex (2026-12-19)

- **New project skill `handoff`** (`.agents/skills/handoff/`, copied to `.claude/skills/`): the app
  that stops writes `.handoff/<topic>.md` on its branch (goal, done, left, decisions, commands and
  results, open questions), commits it with the work and pushes; the other checks the note against
  the repository, takes the branch over and deletes the note before the merge. `AGENTS.md` (Roles)
  says who owns the branch. No code or test changed, so no count moves.

## 162. Local research workspace relocation (2026-12-20)

- The primary checkout now contains the local `cda_research/`, `runs/`, `wt-option-b/`,
  `wt-stage0/` and Ruff cache directories. `AGENTS.md` records the Windows/WSL root, the pinned
  research checkout and the local Git exclusions. Docker contexts exclude the moved research
  data, run outputs and worktrees. The frozen simulator, experiment registrations and run
  digests are preserved.
- The Windows RSI queue example, watchdog, launch documentation and isolation setup use the
  current checkout and run paths. The watchdog default-path regression was strengthened. The
  local Stage 1c reproduction guide and verifier use the relocated layout, including historical
  evidence checks and a CPU regression entry point. Training stays paused; no launchers or
  scheduled tasks were started.

## 163. Archive superseded research plans and historical output (2026-12-20)

- `cda_research/Self-play RSI design and implementation plan.md` is the active research roadmap.
  The four superseded design/build documents and eight complete evidence bundles are grouped
  in its local archive. The frozen Stage 1c protocol links through an archival pointer, preserving
  all registered digests and raw panels.
- The older August–September RLlib outputs were relocated under the local research archive,
  retaining their original repository-root and package-root directory layout. The generated
  December chart snapshots are retained in `docs/history/visualization-snapshots/2026-12-17/`;
  newly generated PNGs at the existing output path are ignored. The visualization source,
  configuration, runtime output conventions and fallback simulator remain available.
- Relocation checked all seven Stage 1c digests, the saved arrays and historical G/H evidence,
  all eight ZIP bundles, and the eight original chart blobs. The 34 visualization tests passed.
  Training stays paused.

## 164. Consolidate research documentation and local run output (2026-12-20)

- The current plan, Stage 1c reports, paper v3 proposal and archived notes are consolidated
  in `docs/research/`. Registered protocols, plans, reproduction scripts and checksums
  are tracked under `runs/research/`, with exact registration bytes preserved by Git.
- Saved raw arrays, generated CSVs, output archives, linked worktrees and developer caches
  are ignored. The historical Stage 2 launchers are versioned for provenance. New default
  RLlib output and visualization paths use `runs/`.
- Package source and reference fixtures are retained. Verification passed all seven Stage 1c
  digests (3,024 saved batches), 77 research regression tests and 66 visualization/configuration
  tests. Training remains paused.

## 165. The matching engine, ledger and traders import without Ray (2026-12-21)

- `gym_continuousDoubleAuction/envs/__init__.py` no longer imports the Gymnasium env when the
  package is imported. The env subclasses RLlib's `MultiAgentEnv`, so importing
  `envs.orderbook`, `envs.account` or `envs.agent` loaded Ray as a side effect. The class is now
  loaded on first use of the name `continuousDoubleAuctionEnv` (a module `__getattr__`), which is
  what `gymnasium.make("continuousDoubleAuction-v0")` and
  `from gym_continuousDoubleAuction.envs import continuousDoubleAuctionEnv` ask for.
- `test_envs_import_without_ray.py` (4 tests, each import in a fresh interpreter) fails on the
  previous source. The unit total in `docs/10_testing.md` is 2,297.
- Not changed: `setup.py` still lists `ray[rllib]` in `install_requires`, and the env still needs
  Ray. A Ray-free install is a separate change.

## 166. Worktrees under `.worktree/`, saved runs under `runs/archive/` (2026-12-21)

- The local worktrees `wt-option-b` and `wt-stage0` moved into `.worktree/`, and everything that
  was in `runs/` moved into `runs/archive/`. The 77 tracked files (the registered research
  source, checksums and the historical launchers) moved with `git mv`, so their bytes and every
  run digest are unchanged. New run output still goes to the other folders in `runs/`.
- The frozen Stage 1c runners address run data as `../../../runs/...` from a worktree's package
  folder, and their bytes feed the run digests, so they were not edited. `.worktree/runs` is a link
  to `runs/archive`, which makes those paths resolve. The link is local and ignored by Git; the
  workspace guide gives the commands.
- Updated for the new layout: `.gitignore`, `.gitattributes`, `.dockerignore`, `pyproject.toml`
  (ruff excludes), `AGENTS.md`, the eight launchers (one `ROOT` line each), `verify_reproduction.py`
  (workspace, link and depth checks), the report and replay helpers that counted directory depth,
  and the research documents' paths and links. Archived plans had their link targets updated only.
- Checked with the new verifier against the real data: both pinned revisions, the eight
  launchers, 48 G/H inputs, 126 saved replay arrays, all seven Stage 1c digests (3,024 batches)
  and 425 local Markdown links. Not run: `--tests` (needs JAX in WSL) and the link under WSL.

## 167. The RLlib extension packages and the RSI judge are removed (2026-12-21)

- Removed `packages/cda_jepa`, `packages/cda_cbp`, `packages/cda_disco_rl` and `packages/cda_rsi`,
  with the four submodules under them (`.gitmodules` is gone) and their four workflows. They stay
  in the git history. `packages/cda_selfplay`, the JAX simulator, is the only package left.
- Tests: `test_cbp_moved.py` and `test_jepa_moved.py` are deleted, the cases that need a removed
  package are out of `test_learner_class_compat.py` and `test_pins.py`, and the tests that listed the
  four packages or their workflows (`test_ci_configuration.py`, `test_local_ci.py`) now cover what
  is left. The unit total in `docs/10_testing.md` is 2,219.
- Tools: `tools/local_ci.py` has the one area `gym-cda`; `tools/dev_env.py` installs no package
  extras; the `tests.yml` lint step is plain `ruff check .`. `tools/check_links.py` skips a missing
  link target under `packages/`, or one of the deleted documents, in `docs/16` and `docs/17` only,
  because those files are history (AGENTS.md rule 2).
- Documents: `docs/22_jepa_integration.md`, `docs/25_continual_backprop.md` and `docs/packages.md`
  are deleted, and links into the removed packages are plain text in the others. Not changed:
  the sections of `docs/30_extensions.md` and others that describe those packages in prose, and the
  gym-CDA code that supports them (the extension loader's package names, the `jepa` encoder lookup).
- Also restored LF line endings in `.gitignore`, `docs/10_testing.md` and `stage1b.md`, which earlier
  edits on Windows had saved with CRLF.
- `tools/local_ci.py` cleans its test clone with `git clean -ffd`: a single `-f` skips a directory that
  holds another repository, so the removed packages' submodule checkouts stayed in the clone and
  `ruff format --check .` failed on them. `test_local_ci.py` has 7 tests; the unit total is 2,220.

## 168. A plan for a JAX version with gym-CDA's behavior and structure (2026-12-21)

- Added `packages/cda_selfplay/docs/parity_plan.md`, linked from the package README: the target
  layout mirroring `envs/`, `config/`, `train/` and `test/`; seven phases; verification by
  one-to-one differential tests against golden fixtures from gym-CDA; the risks; a divergence
  register for every place the JAX version differs, with the reason; and the owner's decisions
  (a new top-level package; the current research market kept as Phase 7 overlays; a faithful port
  of the league; RLlib-only features not ported unless needed; the money scale: `int64` counts of
  10^-8 of a tick-contract). It is a
  proposal: no code was written and no behavior changed.

## 169. The JAX port of gym-CDA, Phase 0 (2026-12-21)

- Added `gym_continuousDoubleAuction_jax/`, a top-level package following
  `packages/cda_selfplay/docs/parity_plan.md`. Phase 0 is the scaffold: a config loader that reads
  the root `config/*.json` through gym-CDA's loader with no copy; money as `int64` counts of
  10^-8 of a tick-contract (`envs/account/money.py`, the scale is `jax_money.decimals` in
  `config/tunable_constants.json`); a golden-fixture harness that generates fixtures from gym-CDA
  and checks them in both directions; and the divergence register
  (`gym_continuousDoubleAuction_jax/docs/parity_divergences.md`).
- Checked: an integer fee equals the `Decimal` fee `Account._charge_fee` books, over 600 seeded
  fills and 400 stored fixture cases, with maker rebates included. 421 tests in the new package.
  Measured on the GPU: `int64` money costs about 0 to 10% on the per-fill settlement operation
  (`docs/phase0.md`; the full-step cost is for Phase 4).
- A new CI job, `jax-port`, runs the package's tests; `setup.py` keeps the package out of the wheel
  for now. The package turns JAX's 64-bit mode on at import, so it must not share a process with
  `cda_selfplay`. No existing behavior changed.

## 170. The JAX port, Phase 1a: the order book (2026-12-21)

- Added `gym_continuousDoubleAuction_jax/envs/orderbook/orderbook.py`: gym-CDA's sequential order
  book as pure functions on a fixed-size array book. Process (limit and market, FIFO and pro rata),
  cancel, modify (in place, or removed and reprocessed under the same id), and the own-order
  ranking. Equal to gym-CDA on 4,000 seeded operations and on 600 stored ones; the clock and the
  last order id match after every operation. Planted bugs in five rules each failed the tests.
- The multiple-orders-per-level flag is the trader's, not the book's, so it moves to Phase 2;
  batch clearing is Phase 1b. The divergence register has six new entries (8 to 13). The package
  has 448 tests. The local CI (the pre-push hook) is off: `core.hooksPath` is unset.

## 171. The JAX port, Phase 1b: batch clearing (2026-12-21)

- `gym_continuousDoubleAuction_jax/envs/orderbook/orderbook.py` now has `queue_order`,
  `queue_modify` and `clear_batch`: gym-CDA's call auction over the queued orders and the resting
  book, with the loop that turns away orders that cannot pay, the pro-rata or FIFO rationing of the
  marginal level, the tick rule for a trade between two queued orders, and the leftover rules.
  Prices inside the auction are half-ticks, because the reference price is a midpoint.
- Equal to gym-CDA's `clear_batch` on 240 seeded batches (trades, rests, who sat out, clock, ids,
  tick-rule state, final book) and on 40 stored ones. Eight planted bugs each failed the tests. The
  divergence register has entries 14 to 17; entry 13 is closed. The package has 494 tests.

## 172. The JAX port, Phase 2a: the account ledger (2026-12-21)

- Added `gym_continuousDoubleAuction_jax/envs/account/`: `account.py`, `cash_processor.py` and
  `calculate.py`, gym-CDA's ledger on arrays with `int64` money. A fill opens, adds to, reduces,
  closes or flips a position; a resting order escrows its notional and a cancel releases it; fees,
  marking, NAV and the peak follow gym-CDA's rules. `money.validate_fee_rates` ports the fee-schedule
  checks.
- Equal to gym-CDA's `Account` to the unit on 15 fields over 15 seeded streams; `entry_vwap` and
  `realised_pnl` (a quotient) are held to a bound. Ten planted bugs each failed the tests. The
  divergence register has entries 18 to 20. The package has 535 tests. The trader is Phase 2b.

## 173. The JAX port, Phase 2b-i: the trader's decisions (2026-12-21)

- Added `gym_continuousDoubleAuction_jax/envs/agent/trader.py`: which resting order a limit,
  modify or cancel is aimed at, every term of gym-CDA's cash check, `order_approved`,
  `can_pay_at_clearing` (the batch auction's affordability rule, with `make_affordable` to hand it
  to `clear_batch`), `prevent_self_match` and `cancel_all_orders`.
- Equal to gym-CDA's `Trader` on 8 seeded worlds (every term, the approvals, the order choice,
  the affordability rule), on two built scenarios (the cover-loss terms; the fee reserve at its
  boundary) and on self-match prevention and cancel-all over 5 worlds. Twelve planted bugs each
  failed the tests. The divergence register has entries 21 to 23. Placing an order end to end
  and settling a batch are 2b-ii.

## 174. The JAX port, Phase 2b-ii: placing an order and settling a batch (2026-12-21)

- `gym_continuousDoubleAuction_jax/envs/agent/trader.py` gains `place_order` (gym-CDA's
  `Trader.place_order`: the checks, self-match prevention, the four order types, booking the fills
  for both parties, escrowing what rests), `place_order_batched` (the same while a batch is open,
  queueing instead of matching) and `settle_batch` (each queued order's trades in queue order, the
  rebase of a counter party filled away from its limit, the maker fee for a same-batch counter
  party, the escrow of the leftover, and the rejection count). `Accounts` gains
  `num_unmatched_step`. Phase 2 is complete.
- Equal to gym-CDA's traders on 12 seeded streams of 200 orders, five scripted sequences, 12 seeded
  batch runs of 14 rounds and a coverage run, with every account field compared to the unit after
  every order; the divergence register has entries 24 to 28. Fifteen of seventeen planted bugs
  failed the tests (the two others are equivalent or unreachable, see phase2.md). The package has
  587 tests.

## 175. The JAX port, Phase 3a: action decoding (2026-12-21)

- Phase 3, gym-CDA's exchange layer, is split into 3a to 3f (action decoding, the observation,
  reward and bankruptcy, liquidation, info and exogenous traders, the step). 3a is done:
  `gym_continuousDoubleAuction_jax/envs/exchg/action_helper.py` decodes the five heads of every
  agent's action into side, type, size, price and slot, builds the action mask from the cash check,
  and orders the step's arrivals. Only the `grid` book mode is ported; `levels` needs the
  observation (3b).
- Equal to gym-CDA's `Action_Helper` on 600 random actions, a whole step, and the mask over 3 seeds
  and a cash sweep. Eight planted bugs each failed the tests. The divergence register has entries 29
  to 31. The package has 596 tests.

## 176. The JAX port, Phase 3b-i: the public observation (2026-12-21)

- `gym_continuousDoubleAuction_jax/envs/exchg/state_helper.py` ports the public part of gym-CDA's
  observation in the `grid` book mode: the book snapshot, the L1, mid and reference prices, the
  trade flow, the frame, the normalised frame and the stacked history. The private block, the
  trade tape, the bounds and the `levels` mode are 3b-ii.
- Equal to gym-CDA on three seeds of 40 steps, the reset state and a hand-built 150-order book:
  frames and snapshots to 1e-12, the float32 stack to 1e-6. Twelve of thirteen planted bugs failed
  the tests (the thirteenth is equivalent at the default tick of 1). The divergence register has
  entries 32 and 33.

## 177. The JAX port, Phase 3b-ii: the private observation, the trade tape and the bounds (2026-12-21)

- `gym_continuousDoubleAuction_jax/envs/exchg/state_helper.py` gains `private_state` (the 41-float
  block of one agent, with `own_book` and the action mask), the trade tape (`trade_history`,
  `trade_block`), `bounds` and `observation` (the clip to the bounds, with its count). The `levels`
  book mode moves to 3b-iii.
- Equal to gym-CDA's `set_private_state` for every agent after each of 40 random steps, plus a
  crowded hand-built book and a step past the horizon; the tape over 40 steps with the buffer
  overflowing; the bounds for 0 and 3 prints. Nineteen of nineteen planted bugs failed the tests.
  The divergence register has entries 34 and 35.

## 178. The JAX port, Phase 3c: reward, bankruptcy and terminal valuation (2026-12-21)

- `gym_continuousDoubleAuction_jax/envs/exchg/` gains `reward_helper.py` (the six-term reward and
  the drawdown carried to the next step), `done_helper.py` (bankruptcy with its cancels, the
  episode's end) and `terminal_value.py` (NAV against the book under both sharing rules, and the
  settlement NAV).
- Equal to gym-CDA's `RewardModel` (1e-12), `EpisodeStatus` and `terminal_value` (one money unit)
  on real traders and books, including the cases the walk can meet. Twenty-nine of twenty-nine
  planted bugs failed the tests. The divergence register has entries 36 and 37.

## 179. The JAX port, Phase 3d: liquidation (2026-12-21)

- `gym_continuousDoubleAuction_jax/envs/exchg/liquidation_helper.py` ports `LiquidationEngine`: the
  maintenance-margin trigger, the bankruptcy price, the margin call, the immediate-or-cancel close
  in the book, pro rata auto-deleveraging at the trigger mark, the gradual mode, the re-marking
  cascade, and the mark price. The engine's per-account state is `Liq`, carried by the caller.
- Equal to gym-CDA's engine on real worlds in six configurations (books, ledgers, counters, last
  print), with the mark, trigger, bankruptcy price and pro rata split compared on their own.
  Thirty-two of thirty-two planted bugs failed the tests. The tests found that gym-CDA breaks exact
  ties in the pro rata split by `Decimal` rounding noise rather than by ID; the port uses the ID.
  The divergence register has entries 38 and 39.

## 180. The JAX port, Phase 3e: the info record and the exogenous market (2026-12-21)

- `gym_continuousDoubleAuction_jax/envs/exchg/` gains `info_helper.py` (the per-step info as one
  record of arrays) and `exogenous.py` (the hidden fundamental, market makers, informed and noise
  takers and the replay trader; a step's random numbers are one `Draws` record).
- Equal to gym-CDA's `InfoBuilder` field by field, and to `ExogenousMarket` given the same draws
  (the generator wrapped in a recorder), on real envs with the key on, including a replay of a
  recorded book. Thirty-one of thirty-one planted bugs failed the tests. The divergence register has
  entries 40 to 42.

## 181. The JAX port, Phase 3f: the step (2026-12-21)

- `gym_continuousDoubleAuction_jax/envs/exchg/exchg_helper.py` wires Phase 3 together: `reset` and
  `step` as one pure function of an `EnvState`, an action and a step's random numbers (decode,
  background traders, orders in arrival order under sequential or batch clearing, marking,
  liquidation, the next frame, then each agent's observation, reward, bankruptcy and info).
  `tape.py` replaces the book's tape; the exogenous and liquidation functions take it. The action
  mask and the private block now know a frozen account.
- Equal to a real gym-CDA env over whole episodes in six configurations (observations, rewards,
  flags, info, books, every account), with cash taken mid-episode so each has margin calls and
  bankruptcies. Twenty of twenty-six planted bugs failed the tests (the other six are equivalent
  or covered elsewhere). The divergence register has entries 43 to 45. Phase 3 is done except the
  `levels` book mode (3b-iii).

## 182. The JAX port, Phase 4: the environment wrapper (2026-12-21)

- `gym_continuousDoubleAuction_jax/envs/continuousDoubleAuction_env.py` is the configured
  environment: `reset`, `step`, `step_auto` (a fresh episode when one ends, the last observation
  kept), `sample_action`, batching under `vmap`, a scanned `rollout`. `envs/layout_version.py` is
  gym-CDA's layout stamp, and `CDA_rand.py` the random-agent smoke run, with `--envs N`.
- Checked against a real gym-CDA env: the layout stamp, the observation width, the action head
  sizes, the horizon and the step an episode ends on; a batch of environments equals the same ones
  run singly across the auto-reset; a rollout conserves money. Ten of twelve planted bugs failed
  the tests (the two others are equivalent). The divergence register has entry 46.

## 183. The JAX port: the environment's speed, and no run-time need for gym-CDA's env modules (2026-12-21)

- `gym_continuousDoubleAuction_jax/bench/env.py` times the environment on the GPU, the CPU and
  against gym-CDA. On an RTX 4060 (8 GB): about 20,000 environment steps/s at 16,384 environments,
  about 11 times gym-CDA on one core; one environment on the GPU is slow (72 ms a step), and the
  JAX CPU run is about gym-CDA's speed. The liquidation rounds are 60% of a step, and batch
  clearing needs about 3.6 MB an environment. The numbers and the reading are in `phase4.md`.
- `exogenous.py` now validates and reads its own config and replay files, so the package needs
  nothing from gym-CDA's env modules at run time (the CUDA venv has no `tabulate`); a test holds the
  validation and the reader equal to gym-CDA's.

## 184. The JAX port: the speed pass (2026-12-21)

- The liquidation loops run while someone is due, not for a fixed number of rounds; a batch of
  environments builds fresh episodes only on a step at which one ended (`step_batch`,
  `rollout_batch`); the book holds 64 orders a side (`tunable_constants.json` ->
  `jax_exchange.book_capacity`), not 256, and the exchange refuses a capacity too small for the
  agents. `bench/profile.py` times the pieces of a step.
- On an RTX 4060: 134,808 environment steps/s at 4,096 environments (it was 16,809), 154,643 at
  16,384, 74 times gym-CDA on one core; batch clearing now fits (1.1 GB at 4,096). The JAX CPU run
  is 2.4 times gym-CDA. Every differential test is unchanged and passes. The divergence register has
  entry 47.

## 185. The JAX port, Phase 5a: the policy (2026-12-21)

- Phase 5, gym-CDA's `train/`, is split into 5a to 5f (`phase5.md`). 5a:
  `gym_continuousDoubleAuction_jax/train/model/` holds the default `mlp` network (actor and critic
  trunks or a shared one, the policy and value heads, torch's layer initialisation), the Dict action
  distribution (four categoricals and a Gaussian over the size: sample, mode, log-probability,
  entropy) and the action mask.
- Equal to gym-CDA's RLlib module with its weights copied in, on real observations with real masks
  and on random ones: logits, value, log-probability and entropy. Eighteen of eighteen planted bugs
  failed the tests. The divergence register has entry 48.

## 186. The JAX port, Phase 5b: PPO (2026-12-21)

- `gym_continuousDoubleAuction_jax/train/gae.py` and `train/ppo.py`: GAE and the advantage
  standardisation, the PPO loss (clipped surrogate, clipped value loss, entropy bonus, adaptive KL
  penalty), the entropy schedule and the KL coefficient's adaptation, and Adam as torch's, with
  `jax.grad` and `optax`. The settings RLlib's `PPOConfig` supplies are
  `tunable_constants.json` -> `jax_ppo`, documented in `docs/18_configuration.md`.
- Equal to a real RLlib `CDAPPOTorchLearner`: the loss and every gradient on real observations and
  masks, six training steps with weight decay, GAE on random episodes, the schedules. Twenty-four of
  twenty-four planted bugs failed the tests. The divergence register has entry 49.

## 187. The JAX port, Phase 5c: rollouts and the update loop (2026-12-22)

- `gym_continuousDoubleAuction_jax/train/rollout.py` (a batch of environments played under a seating
  of modules, the random baseline, a `Trajectory` with the bootstrap values and flags),
  `update.py` (a seat's PPO batch, RLlib's cyclic minibatch stream as one `lax.scan`, the KL and
  entropy hooks) and `trainer.py` (one iteration: collect, update every trainable module). The
  number of environments is `tunable_constants.json` -> `jax_train`; the minibatch size defaults to
  RLlib's 128.
- Checked by replaying a rollout's actions through the environment, by RLlib's
  `compute_value_targets` on the collected episodes, and against RLlib's `MiniBatchCyclicIterator`.
  Twenty-four of twenty-four planted bugs failed the tests. The divergence register has entry 50.

## 188. CI: the lockfile audit ignores CVE-2026-137940 in pillow, for now (2026-12-22)

- `pip-audit` began failing on 2026-12-22 on `pillow 13.0.0` (CVE-2026-137940, GHSA-rr9w-vmjp-9cg9:
  `ImageMath` integer divide and modulo overflow on `INT32_MIN / -1`, reachable by running an
  `ImageMath` divide or modulo on a crafted TIFF). It was published with no fixed version, and
  13.0.0 is the newest Pillow on PyPI, so there is nothing to bump to. Pillow is in the lockfile as
  matplotlib's dependency; matplotlib does not use `ImageMath` and nothing in this repository imports
  PIL. The audit step in `.github/workflows/tests.yml` and `tools/local_ci.py` now pass
  `--ignore-vuln CVE-2026-137940`, with the reason beside it as the workflow's own rule asks, and
  `test_ci_configuration` holds every ignore to a reason and the local CI to the same list. Remove
  both when Pillow ships a fix. Checked: with the flag `pip-audit` reports "No known
  vulnerabilities found, 1 ignored"; without it, the one finding.

## 189. The JAX port, Phase 5d: the league (2026-12-22)

- `gym_continuousDoubleAuction_jax/train/callbk/league.py` (the champion check, snapshots, eviction,
  the sidecar and its reconciliation, the opponent pool), `league_stats.py`,
  `policy/policy_handler.py` (module ids) and `returns.py`. A `ChampionStore` of fixed slots holds
  the frozen modules, and the pool goes into the jitted iteration as arrays, so a promotion
  recompiles nothing.
- Equal to gym-CDA's `League` through 160-iteration runs in three settings (assessment, history,
  pool, counters, sidecar, modules held), on random restores, and against its mapping function's
  draws. Twenty-three of twenty-four planted bugs failed the tests (the other is equivalent). The
  divergence register has entry 51.

## 190. The JAX port, Phase 5e: checkpoints and the episode record (2026-12-22)

- `gym_continuousDoubleAuction_jax/train/checkpoint.py` (saves staged and renamed, retention by
  modification time, the league sidecar with the layout stamp and the structural settings, the
  restore checks, `restore_candidates`) and `train/episode_record.py` (gym-CDA's Parquet recorder,
  the same schema, fed per step; `info_dicts` turns the exchange's `Info` record into its rows).
  `layout_version.check_layout_stamp` is ported.
- Equal to gym-CDA's listing, retention, foreign-checkpoint warning, restore candidates and layout
  check on random trees and sidecars, and to its recorder's Parquet output on the same episodes;
  resuming from a restore equals not stopping. Twenty-six of twenty-nine planted bugs failed the
  tests (one is equivalent). The divergence register has entry 52.

## 191. The JAX port, Phase 5f: the run driver, evaluation, activity and the NAV audit (2026-12-22)

- `gym_continuousDoubleAuction_jax/train/train.py` (`RunConfig` from `train_config.json`, `build`,
  `restore`, `train`: iteration, league check, promotion, progress record, NAV decision, checkpoint
  cadence), `callbk/activity.py` (per-module episode returns and activity from a trajectory),
  `callbk/nav_audit.py`, `progress.py`, `evaluate.py` and `cli.py`. The exchange now returns an exact
  integer `nav_residual` with every step (`AutoOut`), and `trainer.iteration` can return the trajectory.
- Equal to gym-CDA's `_json_safe`, iteration line, evaluation summary and table; the statistics equal an
  explicit replay of real trajectories across an iteration boundary; a run trains, promotes, checkpoints
  and restores (a strict run stops on a violation). Twenty of twenty planted bugs failed the tests (three
  survived at first and each got a case). The divergence register has entry 53.
- The `jax-port` CI job's time limit goes from 30 to 45 minutes: the suite passed 17 minutes in CI before
  this phase and the driver's tests compile a few iterations.

## 192. The JAX port, Phase 6a: `visualize/` (2026-12-22)

- `gym_continuousDoubleAuction_jax/visualize/`: the per-episode charts are gym-CDA's modules re-exported (the
  JAX run writes the same episode record), `visualize_modules` is a copy without the RLlib import,
  `visualize_training` reads the JAX `progress.jsonl`, and `run_all` draws everything. No Ray or torch import.
- Checked end to end: a JAX training run and an evaluated league go through the JAX recorder and the shared
  reader and every chart is drawn. The divergence register has entry 54.

## 193. The JAX port, Phase 6b: the probe harness, and a reset fix (2026-12-22)

- `gym_continuousDoubleAuction_jax/train/probe/` (corpus from JAX rollouts or the episode record, features
  for the `mlp` and checkpoints, the CLI) and `train/model/obs_layout.py`. `targets`, `probe`, `rank` and `report`
  are gym-CDA's code with the imports changed, asserted equal on the same arrays; no Ray or torch import.
- Fix: the JAX `reset` omitted the recent-trade block when `trade_history` > 0, so such a run failed at its
  first step; the block (zeros) is now in the first observation, as in gym-CDA's.
- Fourteen of fifteen planted bugs failed the tests (one is equivalent). The divergence register has entry 55.

## 194. The JAX port, Phase 6c: the docs (2026-12-22)

- `gym_continuousDoubleAuction_jax/docs/`: `map.md` (each gym-CDA numbered document against the JAX package, and the file structure
  side by side), `00_getting_started.md`, `10_testing.md`, `11_logging_and_observability.md`, `18_configuration.md`. `docs/map.md`
  links to it. Documentation only; no code changed.

## 195. The JAX port, Phase 7a: the research layer's hidden value (2026-12-22)

- `gym_continuousDoubleAuction_jax/envs/research/value.py`: `cda_selfplay`'s hidden value (a random walk with jumps and calm/volatile
  regimes) as pure `float32` functions, reproducing recorded `cda_selfplay` paths bit for bit; settings in `tunable_constants.json`
  -> `jax_research` (the research market's values). Not yet used by the step. `docs/phase7.md` splits Phase 7 into 7a to 7h.
- `test/golden/generate_research.py` and `research_value.json`: the oracle for Phase 7, generated from `cda_selfplay` in a process of its own,
  regenerated and compared by the test. The divergence register has entry 56.

## 196. The JAX port, Phase 7b: signals, and the research overlay mechanism (2026-12-22)

- `envs/research/overlay.py` (the `research` env-config key, `EnvState.res`, the overlay's step and reset hooks) and `envs/research/signals.py`:
  each agent draws a signal quality per episode (none, low, high) and sees the hidden value plus noise of that quality, as four observation
  channels placed before the action mask. Off by default; with the value alone or with signals the exchange's own observation (minus the
  channels), rewards and dones are bit-identical to a run without an overlay. The layout stamp gains an `overlays` entry only when an overlay
  adds fields, and a checkpoint trained under another set of overlays is refused.
- Equal to `cda_selfplay`'s qualities, signals and observation channels on recorded episodes (golden fixture, regenerated and compared);
  twenty of twenty planted bugs failed the tests. The divergence register has entry 57.

## 197. The JAX port, Phase 7c: need traits (2026-12-22)

- `envs/research/need.py` and the `research.need` overlay: each agent draws a risk aversion and, with a probability, a target position and a
  deadline per episode; its reward loses `risk x position^2` a step and `target_penalty x |target - position|` at its deadline, applied after the
  exchange's reward in the research market's order; four more observation channels after the signals'. Off by default; with it on the exchange's own
  observation (minus the channels) and dones are bit-identical to a run without it. Settings in `jax_research` (docs/18).
- Equal to `cda_selfplay`'s traits and channels on recorded episodes and to its rewards to the last place (golden fixture, regenerated and compared);
  twenty-one of twenty-one planted bugs failed the tests. The divergence register has entry 58.- The `jax-port` CI job's time limit goes from 45 to 60 minutes: the suite takes about 25 minutes locally now (the research layer's tests compile many
  environments).

## 198. The JAX port, Phase 7d: settlement at the hidden value (2026-12-22)

- `envs/research/reward.py` and the `research.reward` overlay: positions settle at the hidden value, an agent's NAV is its cash with its position paid at the
  value (the exchange's `settlement_nav`, applied every step), and a step's reward is `reward_scale x` the change in it, replacing the six-term reward (the need penalties
  come off it in the research market's order). Profit plus fees sums to zero over the agents. No escrow change was needed: with the research market's cash the exchange's escrow and
  margin never bind. Adds no observation field.
- Checked against the ledger: the reward is the scaled change in NAV at the value, money is conserved at the value, an agent that does not trade is paid its position times
  the value's move in ticks (tick sizes 1 and 2), the overlay changes only the reward; fourteen of fourteen planted bugs failed the tests. The divergence register has entry 59.

## 199. The JAX port, Phase 7e: the three-head action (2026-12-22)

- `envs/research/action.py` and the `research.action` overlay: each step an agent cancels its quotes, sends a market order toward a target position, then quotes a bid and
  an ask, as `cda_selfplay`'s agents do; the agent's slot in the arrival order is its whole turn. Categorical-only policy heads with no action mask
  (`action_dist.ResearchHeads`), a generic rollout, random baseline and model, `env.action_from`, and an `action` entry in the layout stamp (a checkpoint under the other
  action is refused). The quotes use the research market's reference price (the mid rounded down) and last price (the last order's VWAP, rounded).
- Fed the same actions and arrival order as recorded `cda_selfplay` episodes, the exchange reaches the same positions, the same book (price, size and owner of every
  order in priority order) and last price after every step, and cash and fees equal to the research market's accounting; twenty-six of twenty-seven planted bugs failed
  the tests (one is equivalent). The divergence register has entry 60.

## 200. The JAX port, Phase 7f-i: per-episode ranges and per-agent capital (2026-12-22)

- `envs/research/episode.py` and `research.ranges`: settings of the value, signals, need and action overlays can be drawn afresh each episode, uniformly in a range; each agent draws a
  capital multiple that sets its own position cap (and so its target grid and quote sizes). The overlays read an `effective` config with the episode's draw laid over the configured one;
  seven observation channels tell the agent the episode's market (time left, fees, capital, cap share, tick, matching). Off by default. The fees, ticks, episode length, matching draw and
  random seats are refused by name until 7f-ii and 7f-iii.
- Equal to `cda_selfplay`'s drawn settings, traits, signals and observation channels on recorded episodes (golden fixture, regenerated and compared); twenty-five of twenty-five planted bugs
  failed the tests. The divergence register has entry 61.

## 201. The JAX port, Phase 7f-ii: per-episode fees, fee tiers and the matching draw (2026-12-22)

- `research.ranges` takes `maker_fee_bps`, `taker_fee_bps`, `fee_tier_spread` and `pro_rata_prob`: an episode's fee rates are drawn afresh, each agent's own rate is that times its tier (the accounts get
  them at each reset), and the episode matches pro-rata with the drawn probability, first-in first-out otherwise (the matching rule is a per-episode value in the step). The episode channels show the tiered
  fees and the matching. Batch clearing with a pro-rata range is refused. `fee_tier_spread` and `pro_rata_prob` join `jax_research` (docs/18).
- Fed the research market's reset key, actions and arrival order, the exchange draws the same fees and matching and reaches the same positions, book and last price after every one of 60 steps of recorded
  episodes (one pro-rata, with a crowded book), with cash and fees equal to its accounting; eighteen of eighteen planted bugs failed the tests. The divergence register has entry 62.

## 202. The JAX port, Phase 7f-iii: random seats and sitting out (2026-12-22)

- `envs/research/seats.py` and `research.seats`: scripted random accounts after the agents, each with a slot in the arrival order and the research market's random turn (with a per-episode probability it cancels its
  orders and sends one random limit or market order within its cap, from its own key); each episode a count of each kind of seat takes part, drawn with the seats chosen at random, and an agent that sits out is out of the
  episode from the start (zero observation, not reported, no orders or reward). The offset, size and rate settings can have per-episode ranges. Random seats are refused with the exogenous market and with batch clearing.
- Reset from the research market's key and given its actions, arrival order and step keys, the exchange reaches the same positions of every seat, the same book and last price after every step of recorded episodes (random seats
  trading, seats sitting out, ranges on their settings, on capital and on fees), with cash and fees equal to its accounting; thirty-one of thirty-one planted bugs failed the tests. The divergence register has entry 63.- The `jax-port` CI job runs in three shards (`tools/jax_test_shards.py`, a matrix of `core`, `train` and `research`; `gym_continuousDoubleAuction/test/test_jax_shards.py` checks them): PR 493's single job took
  57 of its 60 minutes, and the suite has grown since. A new test file is in `core` unless it is `test_research_*.py` or named in the `train` list.

## 203. The JAX port, Phase 7g-i: the instruments that read arrays (2026-12-22)

- `gym_continuousDoubleAuction_jax/train/instruments.py`: the part of `cda_selfplay`'s instruments that needs no record of an episode (stylized facts and bands, ridge probes with a shuffled baseline, lean-move, position gap, dormancy, gradient norms, the fixed-probe fit,
  the collapse and model-exploitation alarms, the census pass, rule P&L and P&L by counterparty class), numpy on the host. Thresholds are `jax_instruments` in `config/tunable_constants.json` (rule 1).
- Every function matches `cda_selfplay.instruments` on the seeded inputs of `golden/instruments.json` (`generate_instruments.py`); forty planted bugs failed the tests but two equivalent mutants. Divergence register entry 64. The census over a finished episode, the accounting and attribution
  and the known-truth markets are 7g-ii.

## 204. The JAX port, Phase 7g-ii: the record of an episode and the known-truth markets (2026-12-22)

- `research.instruments` and `envs/research/record.py`: the exchange keeps `cda_selfplay`'s record of an episode (flows between seats, maker/spread/quote/slip counters, alignment and inventory sums, deadline positions, mid/imbalance/fill histories), updated in the order loop by agents and random seats alike.
- `train/instruments.py`: `snapshot`, the accounting and position alarms, `attribution`, `census`, `market_facts`, `trade_floor`; `train/known_truth.py`: the told-value market (`reset_told`, `told_actions`, `scripted_episodes`). Eight thresholds join `jax_instruments`.
  `xh.reset` takes `res_edit` and `res_key`.
- Recorded `cda_selfplay` episodes replayed in the exchange give the same record, accounts and instrument outputs; recorded K1 episodes give the same scripted actions, positions and NAV. Divergence register entry 65.

## 205. The JAX port, Phase 7h-i: the K1 training check (2026-12-23)

- `research.told` (seat 0 told the value at every reset), `train/research_ppo.py` (the research PPO settings over the trainer's `PPOConfig`; group `jax_research_ppo`) and `train/k1.py` (`k1_check`, `k1_verdict`, `play_trained`, a command line).
- Tested end to end for two iterations and by hand; whether the trained seat passes is a GPU run. Divergence register entry 66. The Stage 2 runner is 7h-ii.


## 206. The JAX port, Phase 7h-ii: the Stage 2 runner (2026-12-23)

- `train/stage2.py`: the frozen plan and curriculum (group `jax_stage2`), the Stage 2 market of each phase, one shared network in every learning seat on the Phase 5 rollout and update, resumable seeds (npz and JSON checkpoints), the evaluation (greedy, random share zero), the strict census cells, `final_measures`, the random baseline, `judge`, and a command line.
- Checked against recorded `cda_selfplay` episodes (the strict cells, target metrics, presence and the whole of `final_eval`) and a fixture of judged results; the schedule and the checkpoints with the training stubbed; one small seed through the real trainer. The evaluation's first version read the auto-reset state of a finished episode: a test of the episode's length caught it. Divergence register entry 67. Whether the population passes Stage 2 is a GPU run.

## 207. The JAX trainer's market presets: a realistic market beside the closed one (2026-12-23)

- `config/tunable_constants.json` `jax_market_presets`: named markets for the JAX trainer, merged key by key over
  `train_config.json`'s `environment` group before a run's `env_overrides`, never naming a layout key.
  `closed` (empty) is today's market and stays the default, because `config/` is shared with gym-CDA and the parity
  tests. `realistic` is the market decided on #514: opening prices 1,000-2,000 at tick 1, the background market on
  with settlement at the fundamental, every cash 20x. Selected by `RunConfig.market_preset` or `--market-preset`.
- The decision also named `mkt_max_size`, `position_scale` and `k_rows` for rescaling. They are layout keys, which the
  JAX exchange reads from `env_defaults.json` only (register entry 53), so the preset scales cash with the price
  instead: an order of a given size is about the same share of an account as before, and the layout is unchanged.
- Measured over 32 environments x 512 steps of random play, closed then realistic: one tick 1.15% then 0.072% of the
  mid (median); the book two-sided on 91.6% then 98.4% of steps; median spread 4 then 3 ticks; median move per step
  1.80% then 0.12%; prices ending 0.48-6.2x then 0.99-1.05x their opening; no book overflow, dropped print,
  liquidation or bankruptcy in either.
- Five tests in `test_run_driver.py` (JAX suite 893 to 898), all failing on the previous source. Training on the
  preset is a GPU run. Issue #515 (parent #513); docs/15 S3-4 stays open, for the default market.

## 208. The episode horizon is a termination, in gym-CDA and the JAX port (2026-12-23)

- **What was wrong.** The horizon was reported as a truncation (`truncateds["__all__"]`, the JAX `all_truncated`). The last step of every
  episode then bootstrapped from the value of an observation no agent ever acts on: the terminal valuation is taken on that step and
  nothing follows it. Measured on the JAX port (#504): the last step's value target was 0.01742 where the true end gives −1.96e-5.
- **What changed (#505 option A, #506).** On the horizon's last step `EpisodeStatus.set_all_done` and the JAX `set_all_done` terminate every
  agent still in the episode and set `__all__` terminated; the env truncates nothing (the JAX `all_truncated` is always false, kept for its
  shape). Both change together, so the parity tests compare the per-agent flags as before. RLlib and the JAX trainer still truncate where
  their own sampling stops.
- **Evaluation.** Both `train/evaluate.py` files reported any termination as bankrupt. They now count one only when the agent's NAV reached
  zero, the env's own rule; otherwise every agent would read as bankrupt at the horizon.
- **Tests.** New: gym-CDA's last step (fixed and random horizons, an agent out earlier), the horizon not a bankruptcy in evaluation, the JAX
  rollout's last-step target equal to the reward; the JAX parity check of `set_all_done` compares the per-agent flags. Tests that asserted a
  truncation at the horizon now assert a termination. Unit suite 2,222 to 2,227 (with the `test_ci_configuration.py` row corrected to 13);
  JAX suite 898 to 899.
- **K1 and Stage 2.** Their runners train on the same flags, and `cda_selfplay`, their parity target, already ends an episode
  without a bootstrap (`(1 - done)` in its GAE). Until this change the JAX runners bootstrapped there; they now match it.
- **Found by the parity tests.** The first version still passed the newly bankrupt flags to the step's output, so the per-agent flag
  stayed false at the horizon; `test_exchg_helper`'s step-by-step comparison with gym-CDA caught it.
- **Not comparable.** Checkpoints and results trained before this change learned a different last-step target. The effect on training is a
  GPU run.

## 209. The JAX trainer staggers its environments at the start (2026-12-23)

- **What was wrong (#501).** The run driver reset all `num_envs` environments together. With a fixed horizon they ended their episodes on
  the same iteration, every `num_envs / num_episodes_per_iter` iterations: 16 at the defaults. `League.assess` had results on one
  iteration in 16, and each update saw one stretch of an episode (openings, then middles, then ends).
- **What changed (#502 option A, #503).** `trainer.stagger` sets each environment's step clock to a random point of `[0, its horizon)`.
  The run driver's `build` applies it when `jax_train.stagger_start` is on (the default). Both a fresh run and a restore go through
  `build`, and environment states are not checkpointed, so a restore is staggered too.
- **A clock, not played steps.** The decision described a burn-in of played steps. Advancing the clock ends the first episode at the same
  point without playing, trading or valuing anything. So there is nothing to keep out of training or the NAV audit, no compute is spent,
  and the first episode doesn't start from positions random play built up. The first observation's `time_left` still reads the start;
  it is right from the next step.
- **Partial first episodes are not counted.** The episode tally (`callbk/activity.py`) carries `whole`, which says whether it has seen
  each environment's episode from its start. A staggered environment's first, shorter episode is left out of the league's statistics.
  So the first assessment comes one episode length into the run, as before, and from then on every iteration has one. A restore's first
  episodes, which used to be counted from mid-episode, are left out too.
- **Measured.** In `test_run_driver` (16-step episodes, 8 environments, 8 steps of each per iteration), the league is assessed on
  iterations 2, 4, 6 and 8 in lockstep and on every iteration from the third on when staggered.
- K1 and Stage 2 build their own states and are not staggered: `cda_selfplay`, their parity target, runs in lockstep. Register entry 50
  is extended. Three tests in `test_run_driver.py` (JAX suite 899 to 902), all failing on the previous source. The effect on learning is
  a GPU run.

## 210. The JAX exchange reports what its fixed-size buffers drop (2026-12-23)

- **What was wrong (#519).** A side of the JAX book (`jax_exchange.book_capacity`, 64), the batch queue and the tape (512 trades a step)
  are fixed-size where gym-CDA's are unbounded, and each silently discarded what did not fit; nothing read their counters. A limit
  remainder that found its side full vanished. It counted as placed (so it paid the order penalty), not as rejected, and nothing was
  escrowed, while worse-priced orders kept resting. Register entries 44 and 47 say results equal gym-CDA's only while the counters stay
  0, and no run reported them.
- **What changed (#520, A and B; #521).**
  - Each step's `Info` carries `book_overflow_step`, `batch_dropped_step` and `tape_dropped_step`.
  - The rollout keeps them (`Trajectory.capacity`), and the run driver sums them per iteration into `progress.jsonl` (`book_overflow`,
    `batch_dropped`, `tape_dropped`).
  - On a non-zero count it warns, and a strict run (`strict_nav_check`) stops with `CapacityError` (`train/callbk/capacity.py`).
  - A dropped remainder is a rejection the agent sees (`num_rejected_step`), counted as placed only if part of it traded, with nothing
    escrowed.
  - In batch clearing the queue holds one order per trader, so it cannot drop (register entry 26). A remainder that overflows while the
    clearing rests it is counted but not attributed to its agent.
- **Measured.** One agent bidding one level further away each step on a book of 8 slots a side: the ninth bid was placed and silently
  dropped before (placed 1, rejected 0), and is a rejection now (placed 0, rejected 1, cash on hold unchanged). Under random play at the
  training settings all three counters stay 0 (the most orders resting on one side were 17 of 64).
- Three tests (JAX suite 902 to 905), all failing on the previous source. Register entries 44 and 47 and the JAX logging doc say what is
  reported. Whether a trained league reaches the limit is a GPU run, which now reports it.

## 211. The JAX policy's size head is a Beta with a logarithmic mapping (2026-12-23)

- **What was wrong (#516).** The size head was RLlib's diagonal Gaussian, whose raw sample the env clips to `[0, 1]`.
  - At initialisation 66% of the draws were clipped, to exactly 0 or 1.
  - The log-probability PPO trains on was that of a number the env never sent.
  - The entropy bonus, `log_std` plus a constant, rewarded a wider spread without bound, while a wider spread only clips more draws.
- **What changed (#517, revised and amended; #518).**
  - The two size outputs are a Beta on (0, 1), with `alpha` and `beta` each 1 + softplus. Sample, mode, log-probability, entropy and KL
    are exact, and the entropy is never above 0.
  - The policy maps the draw `u` to the fraction the env's unchanged decoding reads (`rollout.size_fraction`), so an order sends
    `round(min x (M / min)^u)` contracts: 1 to 51 for a market order, 1 to 501 for a limit order. The batch keeps `u`.
  - Random seats keep RLlib's uniform draw.
  - The settings are the `jax_policy` group. `model_config(size_dist="gaussian")` is RLlib's head, which the comparisons with RLlib now ask
    for.
  - A checkpoint records the size distribution, and one of the other kind is refused (one without the key played the Gaussian).
- **Not bumped.** The decision named `ACTION_LAYOUT_VERSION`. After the amendment the env's action layout and decoding are unchanged, so
  the version stays; the checkpoint guard refuses a policy of the other kind instead.
- **Measured** at initialisation over 512 observations, for a limit order:

  | | clipped | at 1 contract | at 501 | median | 10th–90th percentile |
  |---|---|---|---|---|---|
  | Gaussian | 66.1% | 51.5% | 14.8% | 1 | 1–501 |
  | Beta + log | 0% | 2.1% | 0% | 21 | 3–165 |

- Four tests in `test_policy.py` (JAX suite 905 to 909), all failing on the previous source. Register entry 48. Whether trained policies
  size better is a GPU run.

## 212. The JAX league gates promotions head to head and records a payoff matrix and Elo (2026-12-23)

- **What was wrong (#507).** The league promoted the best trainable module whenever one iteration's return cleared mean +
  `std_dev_multiplier` x std. That measure is noisy and doesn't ask whether the candidate beats the champions it would join. Recomputed
  on a recorded gym-CDA run, the best trainable cleared the threshold in 14 of 16 iterations, the first (untrained) one included. Nothing
  measured whether later champions were stronger than earlier ones.
- **What changed (#508, B and C; #509), JAX only.**
  - `League.assess` takes an optional `gate`, asked last before a promotion. Without one the state is gym-CDA's, so the parity tests are
    unchanged.
  - The run driver's gate (`train/callbk/league_eval.py`) plays `gate_episodes` episodes with the candidate in seat 0 and the champions
    in the other seats. It passes when the candidate's mean NAV change beats theirs by more than `gate_margin`, and with no champion it
    passes.
  - A refusal is logged and recorded in the league state (`refused_head_to_head`, with the gate's numbers in `gate`).
  - Every `payoff_every` iterations, with two champions or more, every pair of champions plays `payoff_episodes` episodes in alternate
    seats. `progress.jsonl` gets the payoff matrix (`league_payoff`) and an Elo rating per champion (`league_elo`: every pair one game,
    won by the higher payoff, k-factor `elo_k`).
  - The episodes are one compiled scan with every seat fixed and nothing trained, sent through the policy's size mapping (#518, on
    which this change is stacked).
  - Settings: `jax_league` in `config/tunable_constants.json`.
- Six tests (JAX suite 909 to 915), all failing on the previous source. Register entry 51, `docs/08` section 5.1, `docs/18`, the JAX
  logging doc. A league trained with the gate, and whether its Elo rises over a run, is a GPU run.

## 213. The JAX CI suite runs in four shards, balanced by measured time (2026-12-24)

- **What was wrong (#525).** Every PR waited about 25 minutes for the `jax-port (core)` job; on #529's run it was still going after 29.
  `tools/jax_test_shards.py` put a file in `research` only when its name started with `test_research_`, so the K1 and Stage 2 runners,
  the told-value market and the instruments sat in `core`.
- **Measured first (#526).** The whole JAX suite with `--durations=0` on one CPU: 905 tests, 77.7 minutes of test time. With three shards
  `core` took 29.5 minutes and `research` 29.0, so moving the four files into `research`, as #526 first proposed, would have made it
  42.8, and the best three-way split is 25.9.
- **What changed.** A fourth shard, `runners` (the `RUNNERS` list: `test_stage2.py`, `test_k1.py`, `test_known_truth.py`,
  `test_instruments.py`, `test_research_record.py`, `test_research_value.py`, `test_research_reward.py`). Measured on one CPU: `core` 15.7
  minutes, `train` 19.2, `research` 20.3, `runners` 22.4. `core` stays the default for a new file.
- **The workflow.** The matrix in `.github/workflows/tests.yml` becomes `[core, train, research, runners]`. An agent's token cannot push
  that file, so the owner applies it (the PR gives the line); until then `test_jax_shards` fails on purpose, because the matrix must be
  the shards. One new test (unit suite 2,227 to 2,228), failing on the previous source.

## 214. The JAX ledger takes an initial margin: leverage, exact to the unit (2026-12-24)

- **What was wrong (#510).** Every account was fully funded. An opening order escrowed its whole notional, so a long could never breach
  `maintenance_margin`, and a short needed a 54% rise. Measured under random play at the training settings, nobody was ever liquidated, so
  the margin engine was untested by play.
- **What changed (#511 option A, #512).**
  - **The key:** `initial_margin`, in `env_defaults.json` and `train_config.json`, default 1.0. Below 1.0 the JAX exchange posts that
    share of a position's notional (and a resting order's) and lends the rest.
  - **The ledger:** the borrowed part is `(1 - initial_margin) x cost_basis`. `money.borrowed` computes it exactly: the margin is held in
    even money units, and every notional is a multiple of half a unit, so no account state is added. A position's value to its holder is
    its fully funded value less the borrowed part.
  - **Cash:** fills, escrows, releases, cancels, self-trades and the batch rebase move the posted part, and fees stay on the whole
    notional.
  - **The cash check** approves against the margin on the opening part. Cover losses and the closing escrow count the borrowed part.
  - **Valuation:** the terminal valuation adds the borrowed part back to recover the mark.
  - **Who:** the background traders stay fully funded. gym-CDA accepts the key only at 1.0.
- **Unchanged at 1.0.** The borrowed part is 0 and every formula is the one it was: field for field on random fills, and through every
  parity test against gym-CDA.
- **Measured** over 32 environments x 200 steps of random play, 4 agents, maintenance margin 0.05: 0 liquidations at `initial_margin` 1.0
  and 0.5, 0.16 per 1,000 agent-steps at 0.1, and NAV plus fees equal to the starting cash to the unit on every step in all three.
- Fourteen JAX tests (suite 915 to 929) and one gym-CDA test (unit 2,228 to 2,229), all failing on the previous source. Register entry 68,
  `docs/04` section 8, `docs/18` section 3.0.3. Training with leverage is a GPU run.

## 215. The JAX trainer sizes an iteration by the expected episode length (2026-12-24)

- **What was wrong (#522).** gym-CDA's `TrainConfig.train_batch_size` is `num_episodes_per_iter` episodes of the expected length: under a
  random horizon, the mean of `[max_step_min, max_step_max]`. The JAX `RunConfig.train_batch_size` was `max_step x num_episodes_per_iter`
  in both modes, so in random mode at the default range of 2,048-4,096 an iteration collected 16,384 steps against gym-CDA's 12,288. That
  is a third more data per update, and the entropy schedule decayed over a different number of steps. The default fixed mode was not
  affected.
- **What changed.** `RunConfig.train_batch_size` is `expected_episode_length x num_episodes_per_iter`, the length read from the run's own
  env config, so `env_overrides` and a market preset count.
- Two tests in `test_run_driver.py` (JAX suite 929 to 931), the random case failing on the previous source.

## 216. The JAX exchange redraws the matching rule and the fees at every reset (2026-12-24)

- **What was wrong (#536).** The JAX `from_config` refused any `market_variety`, so a run could not train across markets as gym-CDA
  can.
- **Decided (#537, option A).** `step_clearing` stays fixed per run: it is a static branch of the compiled step, and varying it would cost
  every step both clearings or a second compiled step. A variety that lists it is refused with a message naming #537.
- **What changed (#538).**
  - **The draw:** `matching_rule`, `maker_fee_bps` and `taker_fee_bps`, each listed key uniformly over its list at every reset, from a key
    folded out of the reset key. The opening price and the horizon do not move when a variety is switched on.
  - **Where it goes:** the drawn market is in `EnvState.market` and the reset info's `market`. Its fees are on every account, the
    background traders' too, as gym-CDA sets them. Its rule and taker fee reach matching, batch clearing and the terminal valuation.
  - **Checks:** the config is checked as gym-CDA checks it. A variety with the research overlay is refused, since that layer draws its own
    market.
- **Unchanged with `{}`.** Nothing is drawn and the state carries no market.
- 23 JAX tests (suite 931 to 954), all failing on the previous source. An episode under a one-value variety equals one configured with
  that market, step for step, under both clearing modes. Register entry 43, `docs/18` section 3.5.

## 217. The RLlib implementation moves to `deprecated/` (2026-12-24)

- **Why.** The JAX port (`gym_continuousDoubleAuction_jax/`) is gym-CDA now. The RLlib package is kept, because the JAX parity tests
  run it as their reference, but it is no longer the implementation. This is step 1 of 3. Step 2 moves the RLlib-only documents and
  diagrams into `deprecated/docs/`, and step 3 rewrites the current documents for the JAX implementation.
- **What moved.** `gym_continuousDoubleAuction/` is now `deprecated/gym_continuousDoubleAuction/`, under the same import name:
  `setup.py` maps it with `package_dir`, and the new root `conftest.py` puts this checkout's `deprecated/` first on `sys.path`. Twelve
  repository-wide test files moved from its test folder to a new `tests/`. [deprecated/MOVED.md](../deprecated/MOVED.md) lists every
  move and every command that changed.
- **What changed with it.** `config_dir()` also looks two levels up for `config/`. The visualizers resolve their `../runs/` paths
  against `deprecated/`. `pyproject.toml`'s `testpaths` are `tests` and the deprecated test folder, and its mypy, coverage and ignore
  paths follow the package. `facts.py` counts both folders as the unit suite. `tools/check_links.py` does not report a link from a
  history file into the old path. The current documents, skills, config notes and tools name the new paths.
- **Counts.** Unchanged: 2,229 unit tests (77 in `tests/`, 2,152 in the deprecated package) and 140 integration tests. The JAX suite
  stays at 954.
- **Not in this change.** The workflow (`.github/workflows/tests.yml`) runs the old paths. Its edit is in the PR description, for a
  token with the workflow scope. After pulling, run `pip install -e .` again: an existing editable install points at the old folder.

## 218. The RLlib-only documents, their diagrams and the RLlib Docker image move to `deprecated/` (2026-12-24)

- **Why.** This is step 2 of 3 of the deprecation (section 217). A document moved if it describes something the JAX implementation
  does not have. The JAX package's documentation map marks each of them "not applicable" or "not ported".
- **What moved.** Docs 09 (distributed training), 19 (Docker), 20 (Colab), 30 (extensions) and 32 (algorithms) moved to `deprecated/docs/`,
  with their Mermaid diagrams. `docker/ml/` moved to `deprecated/docker/ml/`. Each moved document has a deprecation note, and
  `deprecated/docs/README.md` indexes them. [deprecated/MOVED.md](../deprecated/MOVED.md) has the table.
- **What changed with it.** Every link into the moved files was recomputed. `docs/map.md` marks the five rows deprecated.
  `tools/check_links.py` checks `deprecated/*.md` and `deprecated/docs/*.md`, and exempts history links to the moved documents. The docs
  coverage test reads `deprecated/docs/`. `test_pins.py` and `test_ci_configuration.py` read the Dockerfile at its new path.
- **Counts.** Unchanged. Step 3 rewrites the current documents for the JAX implementation.

## 219. The entry documents describe the JAX implementation; the RLlib versions are kept (2026-12-24)

- **Why.** This is step 3a of the deprecation (sections 217 and 218). The documents a reader starts from now describe gym-CDA as it is,
  the JAX package. Before any shared document is rewritten, the RLlib implementation's version is kept.
- **What was copied.** 21 RLlib copies, made at once: `README.md` to `deprecated/README.md`, and `docs/` 00 to 08, 10 to 14, 18, 23, 26,
  28, 31 and `map.md` to `deprecated/docs/` under the same names. Each has a note under its title. Its links were recomputed, so it
  leads to the other RLlib copies, the deprecated code or the shared registers. [deprecated/MOVED.md](../deprecated/MOVED.md) has the table.
- **What was rewritten.** The README, 00 and 01 describe the JAX package: install with `jax` and `optax`, `CDA_rand.py --envs`,
  `train.cli`, integer money, the fixed-slot book, the measured times, and the divergence register. The README's layer diagram and 01's
  episode flow were redrawn. `docs/map.md` leads with the JAX package, lists the deprecated documents in a section of their own, says
  which documents are still to be rewritten (02 to 08, 10 to 14, 18, 23, 26, 28: steps 3b and 3c), and drops the reading paths
  for the extensions, Colab and Docker. `AGENTS.md` describes the JAX package, gives its test and smoke commands, and lists its facts
  before the reference package's. `CONTRIBUTING` installs JAX, runs its suite and adds the divergence-register rule.
- **Counts.** Unchanged.

## 220. The architecture, the market, the learning problem and the league describe the JAX implementation (2026-12-24)

- **Why.** Step 3b of the deprecation (sections 217 to 219). The RLlib versions were copied into `deprecated/docs/` in step 3a.
- **What changed.** 02 (architecture), 03 (matching engine) and 08 (the league) are rewritten for the JAX code: state as arrays and a
  step as a function, the book as fixed slots, the six phases of `step_core`, batching with `vmap`, the training iteration, and the
  league's parameter stack, its head-to-head gate (#509), matchmaking inside the rollout and the payoff matrix with Elo. 04 to 07 and
  31 describe behaviour the JAX implementation reproduces unchanged, so their implementation parts are rewritten: integer money and
  `nav_residual`, the JAX function names, `ObsState`, key-driven draws, the mask in the JAX policy, `RewardConfig`. 04 drops two stale
  claims (no per-agent termination on bankruptcy, no self-match prevention). The `levels` mode is marked as the RLlib reference's.
- **Diagrams.** Six new (02: the system, the state, the step, the batch, the iteration; 08: one iteration of the league), two
  redrawn (03), and the rest kept with their labels changed to the JAX functions. The table is in
  [deprecated/MOVED.md](../deprecated/MOVED.md).
- **Counts.** Unchanged.


## 221. Testing, logging, configuration, the perspectives, the probe, the runbook and the glossary describe the JAX implementation (2026-12-24)

- **Why.** Step 3c, the last of the deprecation (sections 217 to 220). The RLlib versions were copied into `deprecated/docs/` in step 3a.
- **What changed.** 10, 11, 14 and 26 are rewritten for the JAX code; 12, 13, 18, 23 and 28 have their implementation parts
  rewritten and their RLlib-only passages marked *reference package only*, with 18's section numbers kept. The JAX package's own 10,
  11 and 18 are merged into them and left as pointers. The reference package's test inventory stays in
  `deprecated/docs/10_testing.md`. References to sections of 11 that no longer exist now point at the JAX sections (04, 05, 07) or
  the RLlib copy (18, 29). The table, with the diagrams, is in [deprecated/MOVED.md](../deprecated/MOVED.md).
- **Tools.** `cda-doc-sync`'s `claims.py` reads the inventory in `deprecated/docs/10_testing.md` and the keys documented in
  `deprecated/docs/`; `tools/check_links.py` accepts a history file's anchor into a section left only in an RLlib copy. Each change
  has tests: 3 in `test_doc_sync_claims.py`, 3 in `test_links.py`.
- **Counts.** 2,235 unit tests (2,229 before), 140 integration, 2,375 in all; the JAX suite is unchanged at 954.

## 222. gym-CDA runs without the deprecated package (2026-12-24)

- **Why.** gym-CDA re-exported the deprecated RLlib package's config loader and seven of its charts, so that package was a
  run-time dependency and could not be removed. It was the first item of [14](14_perspective_ai_engineer.md) §5.11.
- **What changed.** `gym_continuousDoubleAuction_jax/config_loader.py` is gym-CDA's own loader, with the reference's rules and
  API; it looks for `config/` beside the package (the repository root), then inside it (a wheel). The reference keeps its copy
  until it is removed, since it cannot import gym-CDA's without turning on JAX's 64-bit mode. The episode charts (`episode_data`,
  `visualize_nav`, `visualize_orderbook`, `visualize_rewards`, `visualize_execution`, the two `inspect_latest_episode*`) are
  copies with their imports pointed at gym-CDA; `visualize_orderbook` reads the layout from gym-CDA's `state_helper`, and
  `visualize/_shared.py` is gone. `bench/` no longer stubs gymnasium. `setup.py` packages `gym_continuousDoubleAuction_jax`
  beside the reference, stages `config/*.json` into both packages, and adds the `jax` extra (`jax==0.12.1`, `optax==0.2.9`);
  the `packaging` job checks that each package carries its config. Register entry 54 and
  [deprecated/MOVED.md](../deprecated/MOVED.md) (step 4) record the change.
- **Tests.** `test_runtime_independence.py` (6) imports every non-test module of gym-CDA in a fresh interpreter and fails if
  any `gym_continuousDoubleAuction` module is loaded, checks that the two loaders find the same `config/` and read the same
  values, and pins the new loader's search order. `test_visualize.py` replaces the test that the charts were the reference's
  objects with one that they import neither Ray, torch nor the reference, adds one for the order book chart's layout, and
  checks that a JAX episode loads identically through both packages' readers. All of them fail on the previous source.
- **Counts.** The JAX suite is 961 tests (954 before); the unit suite is unchanged at 2,235.

## 223. The `levels` book mode in gym-CDA (2026-12-25)

- **Why.** Issue #535: the JAX exchange refused `book_mode: "levels"`, so a JAX run could not compare the two book layouts as the
  reference package can, and it was the last reference feature without a JAX counterpart (register entry 30).
- **What changed.** `state_helper` emits the snapshot's six rows in `levels` mode (prices as their fractional distance from the
  newest mid, sizes square-rooted and scaled, occupancy as taken), lines the own-book block up with the snapshot's levels, and
  bounds the six rows from `observation_bounds.book`. `action_helper.set_price` names a level of the start-of-step snapshot, or a
  ghost price `code + 1` ticks behind the last trade, in half-ticks so a batch price rounds half up as the reference's
  `_snap_price` does; the mask's cheapest bid follows. The exchange takes `book_mode` from the env config. `ObsLayout` reads a
  `levels` state, and `from_width` tries both modes and refuses a width that fits both (`AmbiguousObsLayout`), as the reference's
  `from_obs_space` does. An unknown mode is a `ValueError` naming the two.
- **Tests.** `test_levels_mode.py` (9): whole episodes against the reference in `levels` mode (sequential with liquidations and
  bankruptcy, batch clearing, pro rata with the trade tape), the space and bounds, the layout stamp, the widths, and the ghost
  price by hand. All nine fail on the previous source. The two tests that asserted the refusal are removed.
- **Docs.** Register entry 30 closed and 55 no longer says `grid` only; 05, 06, 10, 14 (agenda), 23, 28, AGENTS.md and the
  package map.
- **Counts.** The JAX suite goes from 961 to 969.

## 224. `cda_selfplay` stops importing the RLlib package (2026-12-25)

- **Why.** Issue #549, stage 2 of the RLlib package's removal (#547): two of `packages/cda_selfplay`'s tests and one script
  imported `gym_continuousDoubleAuction`, so the package could not be removed. The tests also skipped wherever it was not
  installed.
- **What changed.** `test_jax_book.py` and `test_accounting_vs_envs.py` compare `cda_selfplay` against the RLlib order book and
  ledger's outputs frozen in `packages/cda_selfplay/tests/fixtures/` (`book_reference.json`, `accounting_reference.json`), made
  from that package at `efc4c53`; the fixtures' README holds the generator and how to rerun it. Fixtures were chosen over gym-CDA's
  JAX book and ledger because importing `gym_continuousDoubleAuction_jax` turns on JAX's 64-bit mode for the whole process
  (register entry 5), which `cda_selfplay` does not assume, and the reference stays the same independent implementation the tests
  were written against. The accounting test fails if `market.reset` no longer draws the frozen fee rates or the order stream
  changes. `scripts/profile_env.py`, which only timed the RLlib env (Stage 1a), is removed; `stage1a.md` and the package README
  point to it in the git history.
- **Tests.** The old tests, run against the RLlib package, and the new ones, with that package blocked from import, pass on the
  same cases. Each file gains a test that the fixture holds every case. `cda_selfplay`'s suite is 76 tests (74 before).
- **Docs.** `packages/cda_selfplay`: the README, `stage1a.md`, `stage1b.md`, `jax_benchmark.md`, `parity_plan.md`.

## 225. Installing gym-CDA no longer pulls in Ray and torch (2026-12-25)

- **Why.** Issue #550 (stage 3 of the RLlib removal, #547): since §222 the wheel carried `gym_continuousDoubleAuction_jax`,
  but its `install_requires` were still the deprecated RLlib package's, so `pip install` of gym-CDA installed Ray, torch and
  gymnasium, which gym-CDA does not import. It was the first item of [14](14_perspective_ai_engineer.md) §5.11.
- **What changed.** `setup.py`'s `install_requires` is gym-CDA's own: numpy, `jax==0.12.1` and `optax==0.2.9`, what
  `gym_continuousDoubleAuction_jax` imports at module level outside `test/`, `bench/` and `visualize/`. The charts are the
  `plot` extra (matplotlib and scipy as before, plus pandas and pyarrow, which `visualize/episode_data.py` reads Parquet with),
  and the per-step episode record is the new `parquet` extra (pyarrow, imported only when a file is written or read). The
  deprecated package's whole stack (ray[rllib], gymnasium, pandas, sortedcontainers, pyarrow, tabulate, torch, tensorboardX)
  is the `rllib` extra. The `jax` extra is kept, empty, so `pip install -e ".[jax]"` still works. `requirements.txt` gains
  jax and optax, and `requirements-lock.txt` gains jax, jaxlib, ml_dtypes, opt_einsum and optax at the versions they resolve
  to, so the lockfile audit covers them. The repository's own installs are unchanged in effect: the `test` job,
  `tools/local_ci.py` and `tools/dev_env.py` install `requirements.txt` or the lock, which carry the reference's stack.
- **Workflow.** The `selfplay` and `jax-port` jobs install `pip install -e .` without `requirements.txt`, so they install the
  `rllib` extra now. The `packaging` job installs the wheel without extras, fails if `pip show` finds ray, torch or gymnasium,
  runs `python -m gym_continuousDoubleAuction_jax.CDA_rand` from a directory with no checkout and imports the trainer, then
  checks the reference from the wheel with `[rllib]`. Huan applied the change to `.github/workflows/tests.yml` (188d3f6),
  because the agent's token cannot push workflows.
- **Checked.** In a clean Python 3.12 venv (WSL2 Ubuntu), the wheel with no extras installs numpy, jax, jaxlib, ml_dtypes,
  opt_einsum, optax, scipy and absl-py; `pip show ray torch gymnasium` finds none; `CDA_rand --steps 50 --envs 8` completes and
  the trainer imports with none of the three loaded. The same wheel with `[rllib]` and the CPU torch wheel steps the
  reference env. No pytest test is added: the regression check is the `packaging` job.
- **Docs.** [00](00_getting_started.md) §0.3, [14](14_perspective_ai_engineer.md) §5.3 and §5.11,
  [26](26_runbook.md) §26.1.
- **Counts.** Unchanged.

## 226. The ledger, book, trader and world tests read frozen reference outputs (2026-12-25)

- **Why.** Issue #548, stage 1 of removing the RLlib reference (#547): 27 JAX test files ran
  `gym_continuousDoubleAuction` beside the JAX code, so they could not outlive `deprecated/`. This is the
  first part: the order book, the ledger, the trader and the world of traders (seven files and `worldkit.py`).
- **What changed.** Four generators under `test/golden/` run the reference and write the fixtures:
  `generate_ledger.py` (`account_runs.json`: 11 stored fill streams of 160 steps, the events and a digest of
  every exact account field per step; `ledger_cases.json`: half-tick fees, the self-fill, the settlement
  order, the refused fee schedules), `generate_book.py` (`book_cases.json`: four 500-operation streams and the
  small book cases; `trader_checks.json`: stored books and accounts at checkpoints of six cash-check runs, five
  self-match worlds and the short-cover scenario, with each trader's candidate orders and a digest of the
  reference's answers), and `generate_world.py` (`world_tapes.json`: a digest per call of 41 scripted worlds,
  the place-order and batch-flow runs). A stream or world is written once, as a script over an interface both
  sides implement (`worldkit.World`, `generate_world.GymWorld`; `test_orderbook.JaxBook`,
  `generate_book.GymBook`; `test_trader.JaxQueries`, `generate_book.GymQueries`). `test/frozen.py` reads
  fixtures and computes the digests (12 hex digits of the SHA-256 of an answer's canonical JSON).
  `generate.py`'s batch scenarios no longer import `test_orderbook_batch.py`; their bytes are unchanged. The
  new fixtures are about 360 KB.
- **Tests.** `test_golden_fixtures.py` regenerates every generator's fixtures (eight, was three) and skips that
  check when the reference cannot be imported, and asserts that no file under `test/` but a generator imports
  the reference; the 20 files still to convert are listed in it (`PENDING`). Dropped as covered by a stored
  fixture already: `test_money`'s 300-case integer fee comparison (`fees.json`, 400 cases) and
  `test_orderbook_batch`'s 240 random auctions against the reference (`batch_scenarios.json`, 40 auctions);
  the auctions with no affordability rule became a JAX-only invariant (no rule clears exactly as a rule that
  never refuses). Fewer seeds: the ledger runs 0 to 2 (was 0 to 3), the book streams 0 and 1 (was 0 to 3),
  the cash check 0 to 2 (was 0 to 3). A planted one-unit change to the peak NAV, and one to a fill's new book
  quantity, each fail the converted tests. With the reference blocked from import, the seven files and
  `test_golden_fixtures.py` pass, the eight regeneration checks skipped.
- **Docs.** [10](10_testing.md) sections 1 and 2; the counts in 02. The counts in 00 and 14 (961) wait for #555, which edits both.
- **Counts.** The JAX suite goes from 969 to 961.

## 227. The env and step tests read frozen reference outputs (2026-12-25)

- **Why.** Issue #548, part 2 (after section 226): the ten env-level JAX test files ran gym-CDA's env beside the JAX
  code.
- **What changed.** `test/golden/generate_env.py` runs real gym-CDA envs through each file's seeded scenarios and
  writes nine fixtures, about 1 MB in all: `action_cases.json`, `state_cases.json`, `exo_cases.json`,
  `exchg_episodes.json` (the episodes of `test_exchg_helper` and `test_levels_mode`: per step the actions, the
  shuffled order and the background draws going in, and a digest of the book, the accounts and the done set, the
  rewards, flags and info coming out, the observations every fourth step), `reward_cases.json`,
  `terminal_cases.json`, `info_cases.json`, `liquidation_cases.json` (with gym-CDA's `_pro_rata` patched to break
  exact ties by ID while it generates, as the test used to patch it) and `interface_cases.json` (spaces, stamps,
  horizons). A state the reference reached is stored packed (`frozen.pack`, `worldkit.state_from_packed`), floats
  whole and held to the old tolerances. Every scenario that samples random actions seeds the action spaces, so a
  fixture regenerates byte for byte. `generate_common.py` holds what the generators share. `worldkit`'s
  `book_from_gym` and `accs_from_gym` are gone; `test_exogenous.Rec` moved to the generator.
- **Tests.** Fewer seeds and shorter runs, to keep the fixtures small: the state helper's runs 0 and 1 (was 0 to 2);
  the exogenous runs two seeds of 20 steps per size mode (was three of 30) and one seed per replay process (was two);
  the episodes' pro rata seeds 2 to 5 (was 2 to 7); the engine's liquidation seeds 0 to 5 and 133 (was 0 to 9 and
  133); 15 reward trials a seed (was 30); every other step for the mask and the private block. The loss multiplier,
  flat-trader and exact-margin tests are JAX invariants on states gym-CDA reached. With the reference blocked from
  import, the ten files pass. `test_golden_fixtures.py` regenerates the nine fixtures too, and `PENDING` drops to
  the ten training files.
- **Docs.** [10](10_testing.md) sections 1 and 2; the counts in 02.
- **Counts.** The JAX suite goes from 961 to 967: nine regeneration checks, less one state-helper seed and two
  exogenous runs.

## 228. The training tests read frozen reference outputs; no JAX test imports the reference (2026-12-25)

- **Why.** Issue #548, part 3 (after section 227): the ten training-side JAX test files ran gym-CDA's RLlib code
  beside the JAX code. With them converted, no file under `gym_continuousDoubleAuction_jax/test/` but a generator
  imports `gym_continuousDoubleAuction`, which closes #548.
- **What changed.** `test/golden/generate_train.py` writes seven fixtures, about 200 KB:
  - `train_cases.json`: checkpoint listing, retention and restore candidates on the same trees; layout-stamp
    refusals as digests; the order book chart's layout; the reference loader's public functions.
  - `record_cases.json`: the recorder's schema, and digests of its rows.
  - `league_cases.json`: a digest of each iteration's assessment and league state; restores; stats;
    the mapping function's frequencies.
  - `probe_cases.json`: a corpus of gym-CDA's own observations, with its targets, scores, rank table and
    report.
  - `run_cases.json`: `_json_safe`, the iteration line, the evaluation summary.
  - `policy_cases.json` and `ppo_cases.json`: gym-CDA's RLlib module and `CDAPPOTorchLearner`, given this
    network's initial weights (`generate_train.into_torch`), with the observations, batches, losses, gradients,
    six Adam steps, GAE targets and schedules.

  A gradient or weight array of more than 2,048 numbers is stored as a sketch (`frozen.sketch`): its norm and
  its projections on 16 fixed random unit directions, held to the old elementwise tolerance through a bound
  (`frozen.sketch_tolerance`). A 5% scale of any sketched gradient, and a single large element, fail it. The
  RLlib stand-ins (`FakeAlgorithm`, the `RLModuleSpec` patch) and the Ray and torch imports moved into the
  generator. `test_golden_fixtures.py` regenerates the seven too. `PENDING` is gone: the guard asserts that no
  test file imports the reference.
- **Tests.**
  - **Changed reference:** the policy and PPO comparisons now start from this network's initial weights,
    copied into torch, instead of torch's seeded ones.
  - **Fixed inputs:** the masked-loss invariant uses the stored batch of seed 0 (was its own batch of seed 3).
  - **Dropped:** the tests that gym-CDA's readers loaded a JAX episode and a JAX record the same as this
    package's do, because both read this package's own output and the readers are copies. The test that the two
    config loaders read the same values went for the same reason: both read the one root `config/`. It is now a
    check that the loader offers every function the reference's did and reads every file.
  - **Counts:** every file keeps its test count.
- **Across platforms.** On Linux CI, four regeneration checks (`state_cases`, `policy_cases`, `ppo_cases`,
  `train_cases`) failed against fixtures written on Windows, though every comparison of the JAX code with them
  passed. The floats from libm, BLAS and torch differ in their last bits, and the checkpoint test's error
  messages held the platform's path separator. The check now falls back, when the bytes differ, to comparing
  number by number: integers, strings, digests, dtypes and shapes exactly, float64 to round-off, float32 and the
  sketches to the PPO test's tolerance (`test_golden_fixtures._differences`). The checkpoint test's paths are
  written with `/`.
- **Docs.** [10](10_testing.md) sections 1 and 2; the count in 02.
- **Counts.** The JAX suite goes from 967 to 974: seven regeneration checks.

## 229. The skill scripts and the benchmark run without the RLlib package (2026-12-25)

- **Why.** Issue #552, stage 5 of the removal plan (#547). The tools that must outlive `deprecated/` read the RLlib package
  to work, so they would break when #553 deletes it.
- **What changed.**
  - `cda-doc-sync`'s `facts.py` computes the observation widths, action heads, reward terms, encoders, config keys and CLI
    flags from gym-CDA (`RunConfig`, the JAX env, `layout_version`, `train.cli`, `train.probe`, `visualize.run_all`,
    `CDA_rand`). It counts the reference package's unit and integration tests only while that folder exists. The numbers
    are the same as before (233 and 305 floats, five heads, six reward terms); the encoders are gym-CDA's, `mlp`.
  - `cda-ledger-invariants`' `scan_ledger.py` plays the same grid on the JAX exchange, every seed of a config at once
    under `vmap`, and checks `nav_residual` == 0 exactly, no solvent overdraft, no crossed book, and nothing dropped
    for lack of room (a compiled step cannot raise). Clean at 16 seeds x 40 steps; a fee planted one money unit too
    high fails every fee row.
  - `bench/env.py` loses `--gym`, the RLlib env's timing baseline; its numbers stay in `phase4.md`.
  - The `cda-ledger-invariants` and `cda-verify-finding` skills name gym-CDA's source for the before-and-after stash.
- **Scope change.** The rest of what #552 listed (the CI job's reference steps, `pytest`'s testpaths, coverage and mypy
  settings, the config groups only the reference reads, `runtime_profiles.json`, `tools/local_ci.py` and
  `tools/dev_env.py`'s reference parts, `conftest.py`) serves the package itself, and the fixture generators still run
  it for the drift checks, so it goes with the package in #553 rather than leaving it present but untested.
- **Tests.** `tests/test_tools_without_reference.py` (3): no skill script and nothing in `bench/` imports the
  reference; it fails on the previous sources, naming all five files.
- **Counts.** 2,238 unit tests (2,235 before), 140 integration, 2,378 in all; the JAX suite is 974.

## 230. The RLlib implementation is deleted (2026-12-25)

- **Why.** Issue #553, the last stage of the removal plan (#547). Nothing needed the package any more: gym-CDA ran
  without it (section 222), every feature had a JAX counterpart (223), the wheel installed without its stack (225),
  and the JAX and `cda_selfplay` tests compared against its outputs frozen as fixtures (224, 226 to 228). Huan chose
  to let the RLlib-only features go (#551).
- **What changed.**
  - `deprecated/` is deleted: the package and its 2,292 tests, its documents and its Docker image. Its last state is the
    tag `rllib-final` (on `4d34236`). `deprecated/MOVED.md` moved to `docs/history/rllib/MOVED.md`, with a step 5.
  - `setup.py` packages gym-CDA only (no `deprecated` mapping, no `rllib` extra). `conftest.py` is gone.
    `pyproject.toml` runs `tests/` by default, type-checks gym-CDA's `envs/account`, `envs/agent` and `envs/orderbook`,
    and measures gym-CDA's coverage: 94.7% line-and-branch over the JAX suite, floor 92%.
  - Config: `runtime_profiles.json` and the groups and keys only the RLlib implementation read are removed; every
    note names gym-CDA's modules.
  - `tools/check_links.py` treats a history file's link into `deprecated/`, or anchor into a document rewritten for
    JAX, as not a finding. `tools/local_ci.py` and `tools/dev_env.py` check gym-CDA. The skills name gym-CDA's commands.
  - Tests: the CI-configuration test checks gym-CDA's smoke command and that nothing in gym-CDA loads a pickle;
    `test_rollout.py` compares GAE with a numpy version of RLlib's `compute_value_targets` and the minibatch count
    with counts measured from Ray 2.57.2, so it needs no Ray. The fixture generators that ran the reference are kept
    as the record of each fixture, runnable only from a checkout of the tag.
  - Docs: links into `deprecated/` became paths at the tag; doc 18's RLlib-only sections are stubs that keep the
    section numbers; AGENTS.md, README, CONTRIBUTING, the map and docs 00, 10, 14, 23, 26 and 28 describe a
    repository without it.
- **Not in this change.** `requirements.txt` and the lock still carry Ray, torch and gymnasium, which nothing imports;
  the workflows and `tools/` still install a CPU torch wheel (doc 14 section 5.11, item 1). The CI workflow edit is
  Huan's to push (the token has no workflow scope).
- **Counts.** 85 repository checks (the suite's 2,152 unit and 140 integration tests went with the package); the JAX
  suite is 974.

## 231. Ray, torch and gymnasium leave the requirements (2026-12-25)

- **Why.** Nothing imports them since the RLlib implementation was deleted (section 230), but `requirements.txt`, the
  lock, three CI jobs, `tools/dev_env.py` and `tools/local_ci.py` still installed them (doc 14 section 5.11, item 1).
- **What changed.**
  - `requirements.txt` drops `ray[rllib]`, `gymnasium` and `torch`, and `tensorboardX`, `GPUtil`, `sortedcontainers`
    and `tabulate`, which only Ray or the RLlib order book used. `requirements-lock.txt` keeps the closure of what is
    left (jax, optax, numpy, pandas, pyarrow, scipy, matplotlib): 21 pins, at the versions the previous lock had.
  - The `selfplay`, `jax-port` and `test` jobs no longer install a CPU torch wheel from the PyTorch index.
  - `tools/dev_env.py` loses `--torch` and `--torch-version` and installs the lock as it is; its check prints jax's
    devices instead of torch's. `tools/local_ci.py` installs no torch and leaves torch out of its cache key.
  - Tests: `test_pins.py` checks that neither requirements file pins Ray, torch or gymnasium, that no setup extra,
    workflow or tool installs one and that no workflow uses the PyTorch index, in place of the checks that torch was
    pinned once; `test_dev_env.py` checks the lock is installed as it is. PyYAML came with Ray, so `test_pins.py`
    imports it only once a package has a workflow of its own.
  - Docs: 00, 10, 14, 26, 27 and CONTRIBUTING no longer describe a torch install.
- **Not in this change.** The CI workflow edit is Huan's to push (the token has no workflow scope).
- **Counts.** 86 repository checks; the JAX suite is 974.

## 232. mypy covers all of gym-CDA's `envs/` (2026-12-26)

- **Why.** Only the ledger, traders and book were type-checked; the exchange step, the layout and the research
  overlays had 55 mypy findings (doc 14 section 5.11). None was a wrong result: they were state typed `object`,
  one name holding two types, and invariants the config guarantees but the code did not state.
- **What changed.**
  - `EnvState.res` is `Optional[ResState]` and `EnvState.market` `Optional[Market]`, in place of `object`; the
    liquidation result's `book` and `accs` have their types. `step` takes `AnyAction`, gym-CDA's five heads or the
    research overlay's three, and each branch checks which it has.
  - Where a config setting guarantees a field (seats on, so the state has who takes part; need on, so reset drew
    the traits; ranges on, so the episode's settings were drawn), an `assert` says so; `_res` and `_active` in
    `exchg_helper.py` do it for the overlay's state. The checks are on static structure, so they cost nothing
    under `jit`.
  - The step's liquidation result is `closed`, no longer `res`, the research state's name.
  - `[tool.mypy] files` is `envs/`; `test_types.py` checks it stays so.
- **Counts.** 87 repository checks; the JAX suite is 974.

## 233. mypy covers gym-CDA's `train/` (2026-12-26)

- **Why.** `train/` was the last of gym-CDA's code mypy did not check (doc 14 section 5.11); over it mypy reported
  69 findings in 15 files. None was a wrong result: they were the policy's heads typed `object`, config-filled
  fields declared `int` with a `None` default, and invariants the code relied on but did not state.
- **What changed.**
  - `action_dist.AnyHeads` is gym-CDA's five-head `Heads` or the research `ResearchHeads`, and every function there
    and `ModelConfig.heads` takes it. `discrete`, `has_size` and `masked` are properties, so the type checker reads
    them as the class's own; `is_beta` (public now: the rollout calls it) tells the checker a Beta head is a `Heads`.
  - `TrainState.states` is an `EnvState`; the PPO settings are a `Dict[str, Any]`; `RunConfig`'s fields that
    `__post_init__` fills from `config/` default to `FROM_CONFIG`, so each keeps the type it has once filled.
  - Where the code relied on an invariant, an `assert` says so: a head with a size is gym-CDA's, the update's batch
    has its mask, an evaluation took a step, an unseeded corpus's OS entropy is one int. The probe's split unpacks
    its three masks, so a different count fails there.
  - `[tool.mypy] files` is `envs/` and `train/`; `test_types.py` checks both stay in.
- **Counts.** 88 repository checks; the JAX suite is 974.

## 234. The research runners and instruments are removed from `train/` (2026-12-26)

- **Why.** Huan is starting the research portion again from scratch, keeping gym-CDA's JAX port (the exchange, the
  accounting, PPO and the league self-play). This is the first of two steps: the research code in `train/`, which
  nothing else imports. The research overlays in `envs/research/` and their hooks in the exchange step, the env, the
  layout stamp and the policy heads go next.
- **What changed.**
  - Removed `train/instruments.py`, `k1.py`, `known_truth.py`, `stage2.py` and `research_ppo.py`, their tests
    (`test_instruments`, `test_k1`, `test_known_truth`, `test_stage2`, `test_research_record`: 53 tests), the fixtures
    only they read (`instruments.json`, `research_record.json`, `stage2_judge.json`) and those fixtures' generators.
  - Removed the config groups only they read: `jax_instruments`, `jax_research_ppo` and `jax_stage2`.
  - The `runners` CI shard keeps `test_research_value` and `test_research_reward` until the research layer goes.
  - `test_research_record` also covered the record overlay (`envs/research/record.py`), which stays untested until
    the next step removes it.
  - Kept: `docs/research/`, `packages/cda_selfplay`, `runs/archive/` and `.worktree/wt-option-b`. `phase7.md` and
    the divergence register's entries 64 to 67 say what was removed; every file is in the git history.
- **Counts.** The JAX suite is 921 (974 before); 88 repository checks.

## 235. The research layer is removed: `envs/research/` and its hooks in the exchange (2026-12-26)

- **Why.** The second of the two steps of [§234](17_changelog.md): Huan is starting the research portion again from
  scratch, keeping gym-CDA's JAX port. After §234 removed the runners in `train/`, this removes the overlays themselves.
- **What changed.**
  - Removed `envs/research/` (the hidden value, signals, need traits, settlement reward, three-head action,
    per-episode ranges and fees, random seats, the record and the told seat) and the config group `jax_research`.
  - The exchange step (`exchg_helper.py`) no longer carries the overlay: `EnvState.res`, the three-head action and
    `AnyAction`, the random seats' turns, the overlay's observation channels, reward terms and fees, and the
    research key's salt are gone. With every overlay off by default, gym-CDA's step is what was left; the whole
    suite, the frozen reference outputs among it, is the check that nothing else moved.
  - The env has gym-CDA's five-head action only (`action_kind` is gone), and the policy gym-CDA's heads only:
    `ResearchHeads` and `AnyHeads` are removed, with the branches for a head set that had no size head or no mask.
  - The layout stamp has no `overlays` or `research` argument. A checkpoint whose stamp names research overlays is
    refused, and an env config with a `research` key is refused as a key not ported (two new tests in `test_env.py`,
    shown failing on the previous source).
  - Removed the nine `test_research_*.py` files (64 tests), their fixture and generator, and
    `test_market_variety`'s refusal of a variety with the overlay.
  - CI: the `jax-port` matrix is two shards, `core` and `train`; `tools/jax_test_shards.py` and `test_jax_shards.py`
    follow.
  - Kept, as decided: `docs/research/`, `packages/cda_selfplay`, `runs/archive/` and `.worktree/wt-option-b`.
    `phase7.md`, the package README and the divergence register's entries 56 to 65 say what was removed.
- **Counts.** The JAX suite is 858 (921 before); 88 repository checks.

## 236. A GPU container for the JAX package (2026-12-26)

- **Why.** Doc 14's agenda (section 5.11): the only training image was the RLlib implementation's, deleted with it.
- **What changed.**
  - `docker/gpu/Dockerfile`: a digest-pinned `python:3.12-slim-bookworm`, a venv with the lock file, then the CUDA
    wheel of the lock's own `jax` (`jax[cuda12]`, its version read from the lock at build time), and gym-CDA installed
    editable at `/workspace/code`, run as uid 1000. The default command is the smoke check (`CDA_rand.py`, then the
    devices JAX sees). The CUDA libraries come with the wheel, so the host needs only the driver and the NVIDIA
    Container Toolkit.
  - `.dockerignore` leaves out `.claude` (a session's worktrees are whole checkouts), `.codex`, `.agents`,
    `.handoff` and `packages`.
  - `test_pins.py` checks that the image reads its jax version from the lock, installs the lock, pins its base by
    digest and installs none of Ray, torch or gymnasium.
  - Runbook section 26.1.1 says how to build and run it.
- **Measured** on an RTX 4060 in WSL2: the build took 8 minutes (7.6 GB); the smoke check ran 1,000 steps on
  `CudaDevice(id=0)`; two training iterations (`--num-envs 16 --max-step 256`) wrote their checkpoints and
  `progress.jsonl` to a host mount in 2 minutes.
- **Counts.** 89 repository checks; the JAX suite is 858.

## 237. The self-play research material is removed (2026-12-26)

- **Why.** Huan is starting the research again from scratch on the JAX version, and said the new research needs none of
  the old material. After §234 and §235 removed the research code, this removes what it rested on.
- **What changed.**
  - Removed `docs/research/` (54 files: the self-play RSI plan, the Stage 1c and Stage 2 reports, the workspace guide
    and the archived plans), `packages/cda_selfplay` (the research simulator and its tests) and the tracked part of
    `runs/archive/` (77 files: the registered adapters, protocol inputs, checksums, the evidence verifier and the Stage
    2 launchers), with their `.gitignore`, `.gitattributes`, `.dockerignore` and ruff entries.
  - `parity_plan.md`, the plan the JAX package was built to, moved from `packages/cda_selfplay/docs/` to
    `gym_continuousDoubleAuction_jax/docs/`, beside the phase documents it links to, with a note that it is finished;
    every link to it follows.
  - CI: the `selfplay` job, which ran `cda_selfplay`'s tests, is removed. `packages/` is now absent, and
    `test_pins.py`, `test_dev_env.py` and `test_ci_configuration.py` accept that, so a package added later is still
    picked up.
  - AGENTS.md's workspace section describes the checkout as it now is.
- **Removed outside the repository, on Huan's PC, the same day:** the 8,515 untracked run outputs under `runs/archive/`
  (4.3 GB), the Stage 1c worktree `.worktree/wt-option-b` and its `.worktree/runs` link, and the WSL venv
  `~/venvs/jaxbench` the reproduction used. On GitHub the branches `codex/stage2-option-h` and
  `revert-532-claude/ci-shard-rebalance` were deleted; the first's last commit is at the tag `stage2-option-h-final`.
- **Counts.** 89 repository checks; the JAX suite is 858.

## 238. The RLlib fixture generators and their skipped check are removed (2026-12-26)

- **Why.** The seven generators under `gym_continuousDoubleAuction_jax/test/golden/` ran the RLlib implementation to
  write the frozen fixtures, and `test_golden_fixtures.py` held each stored fixture to a fresh run of them. With that
  implementation deleted (#553) none of them could run on master: the check skipped all 24 of its cases on every run.
  Huan asked for them to go.
- **What changed.**
  - Removed `golden/generate.py`, `generate_book.py`, `generate_common.py`, `generate_env.py`, `generate_ledger.py`,
    `generate_train.py` and `generate_world.py` (all at the tag `rllib-final`, six of them byte for byte; the seventh,
    `generate_common.py`, as it stood before the research layer's removal changed it).
  - `test_golden_fixtures.py` loses the regeneration check (24 skipped cases), the guard that no test but a generator
    imported the reference, and their helpers; its fixture replays stay (447 tests). The suite's other tests keep
    every comparison with the stored fixtures; their docstrings now say the generator they name is at the tag.
  - `frozen.py`'s writing side (`pack`, `freeze_tree`, `render_cases`) stays, for a fixture added later.
  - `test_runtime_independence.py` stays: besides finding no RLlib import, it imports every module of the package in a
    fresh interpreter, the only test that does.
- **Counts.** The JAX suite is 833 (858 before, 24 of them always skipped); 89 repository checks.

## 239. The merged repositories' trackers, the Gemini CLI image and stale notices are removed (2026-12-26)

- **Why.** Huan asked for the files that no longer serve the repository to go, after §238.
- **What changed.**
  - Removed `docs/history/cda_jepa`, `cda_cbp`, `cda_disco_rl` and `cda_rsi` (270 files: the merged repositories'
    exported issues and PRs and their commit maps). They are at the tag `rllib-final`, unchanged, and
    `docs/history/README.md` now says so and lists what is left there.
  - Removed `docker/gemini/dockerfile`, a Gemini CLI container unrelated to gym-CDA, with `test_ci_configuration.py`'s
    check of its socket warning. The check that an image runs unprivileged from a digest-pinned base now covers
    `docker/gpu/Dockerfile`, the one image left, and fails if another appears unchecked.
  - `THIRD_PARTY_NOTICES` keeps OrderBook's entry and its licence text; the entries for the submodules of the packages
    removed on 2026-12-21 (I-JEPA, LeJEPA, loss-of-plasticity, disco_rl) go, with a note on where they are.
  - On Huan's PC the untracked `gym_continuousDoubleAuction/` folder (bytecode caches and two notebook autosaves of
    the RLlib implementation) was deleted.
- **Counts.** 88 repository checks; the JAX suite is 833.

## 240. CI: a shard for the training runs, and JAX's compilation cache kept between runs (2026-12-26)

- **Why.** CI's longest check was the `train` shard, about 30 minutes, then `core`, 19. A timed run of the suite on one
  CPU (2026-12-26, 34 minutes in all) put 13 minutes in `test_run_driver.py`'s 23 whole training runs, each compiling
  its own programs, against under a minute for every comparison with the frozen RLlib outputs. Timed twice, the
  slowest test took 279 s with an empty JAX compilation cache and 115 s with a filled one (14 MB).
- **What changed.**
  - `tools/jax_test_shards.py` has a third shard, `runs`, holding `test_run_driver.py` alone (`RUNS`); `train` keeps
    the rest of the training stack's tests. The `jax-port` matrix is `[core, train, runs]`.
  - Each `jax-port` job restores JAX's persistent compilation cache (`actions/cache` v6.1.0, pinned by SHA, under
    `runner.temp`) keyed by the shard and `requirements-lock.txt`, caches every program however quick to compile,
    and saves the cache under a new key at the end, so the next run of that shard starts from it.
  - `test_jax_shards.py` checks the three shards and the cache step.
  - Doc 14's agenda drops experiment tracking: Huan will ask for it with the new research's code.
- **Counts.** 89 repository checks; the JAX suite is 833.

## 241. `requirements.txt` removed: `setup.py` is the one list of direct requirements (2026-12-26)

- **Why.** After the RLlib stack went (§231), `requirements.txt` named exactly `setup.py`'s `install_requires` and
  its `plot` extra, a second copy of the same pins to keep in step. Huan asked whether the two requirements files
  could be merged; the lock stays, as the resolved set CI audits, and the direct list is `setup.py`'s alone.
- **What changed.**
  - `requirements.txt` is deleted. The development install is `pip install -e ".[dev,plot]"` in the `test` CI job,
    `tools/local_ci.py` and `.claude/hooks/session-start.sh`, and in README, docs 00, 14, 26, 27 and CONTRIBUTING.
  - `requirements-lock.txt`'s header says to regenerate it from `pip install ".[plot]"`.
  - `test_pins.py` checks that the file is gone and that no install names it; its RLlib-stack check reads the lock.
- **Counts.** 89 repository checks; the JAX suite is 833.

## 242. `docs/history/` removed, and the coverage figure dropped from the docs (2026-12-26)

- **Why.** Huan deleted `docs/history/` from the main checkout and asked for it to go. What was left there after
  §239 was `MOVED.md` (where every file of the RLlib implementation went) and the 2026-12-17 chart snapshots of
  the RLlib runs. Huan also asked for the coverage figure to be dropped for now: 94.7% was measured on 2026-12-25
  over a suite of 950 tests, before §238 and the research removal brought it to 833.
- **What changed.**
  - `docs/history/` is deleted (11 files). The current documents' links to `MOVED.md` (README, AGENTS.md, docs 01,
    10, 14 and 28, `map.md`, and four of the JAX package's docs) point at it on GitHub at `c12f7a0`, the last
    commit that has it. The changelog's own links into the folder stay as written.
  - `tools/check_links.py` lets a history file link into `docs/history/`, as it already did for `packages/` and
    `deprecated/`; `test_links.py` checks that, and that a current document's link there is still reported.
  - `pyproject.toml` no longer excludes `docs/history` from ruff. The `cda-issue-triage` skill searches
    `docs/29` and says the old trackers are at the tag `rllib-final`.
  - The coverage figure is gone from AGENTS.md rule 3, doc 10 §7, doc 14 and `pyproject.toml`; the 92% floor stays.
    Doc 14 §5.8 no longer says the RLlib stack and the fixture generators are left.
- **Counts.** 91 repository checks; the JAX suite is 833.

## 243. Lead and Maker seats for any agent harness (2026-12-26)

- **What changed.** `AGENTS.md`'s roles name two seats, Lead and Maker, in place of Claude Code and Codex, and
  branches are `<app>/<topic>`. The new skill `cda-seats` holds the task brief, the review verdict and the
  experiment protocol (`experiments/<id>/plan.md` before a run, `report.md` after, by the seat that did not run
  it). `handoff` and `cda-branch-and-pr` name any app.

## 244. Redundant and trivial tests removed; CI installs what it audits (2026-12-26)

- **Why.** CI audited `requirements-lock.txt` and then installed whatever was newest (#581). Lint, format and the
  random-agent smoke run each ran twice, and several tests could not fail or only restated a config file (#582).
- **What changed.**
  - `jax-port`, `test`, `tools/local_ci.py` and the session hook install with `-c requirements-lock.txt`.
  - The `test` job's smoke step is gone: `test_env.py` runs `CDA_rand`, and `packaging` runs it from the wheel.
  - Ruff runs in the `lint` job and in `tools/local_ci.py`, not inside `pytest`.
  - `test_tools_without_reference.py` is deleted; `test_runtime_independence.py` is now `test_config_loader.py`
    and keeps the three config directory tests.
  - `claims.py` no longer reads `deprecated/`, which does not exist.
- **Counts.** 62 repository checks; the JAX suite is 830.

## 245. One documentation folder, rewritten (2026-12-27)

- **Why.** There were two folders. `gym_continuousDoubleAuction_jax/docs/` was left from the time when the JAX code
  was a port beside the RLlib package. Most pages also mixed what the code does now with how it came to be.
- **What moved.** The package's folder is gone. `parity_divergences.md` is now `docs/33_divergence_register.md`, with
  the same entry numbers. The port's plan and its phase pages are condensed into `docs/34_port_build_record.md`; the
  full text is in git history before this section. The package's guides had already become links to `docs/`.
- **What was rewritten.** Docs 00 to 08, 10 to 14, 18, 23, 26 to 28, 31, `CONTRIBUTING.md`, `map.md` and the README, in
  shorter and plainer words, with new diagrams. They describe the current code only. Doc 15 had small corrections.
- **What was not.** Docs 16 and 17, and the text of 29, are records. Nine links in 29 lost the name of a heading that
  no longer exists. Older sections here cite section numbers as they were then.
- **Code.** Only comments and docstrings that named a moved page or section changed.
- **Counts.** Unchanged: 62 repository checks, 830 JAX tests.

## 246. The open issues fixed: settings, restore, coverage, position limit, gradient clip (2026-12-27)

- **Why.** Huan asked for every open issue to be closed or fixed. Each decision took the option recommended on
  its issue. #589 and #590 (observation additions) were closed as not planned.
- **Settings (#578).** `exchg_helper.from_config` refuses a word, whole number or range it does not know, by name.
- **Restore (#579, #580).** An unreadable `league_state.json` raises `UnreadableSidecar`, and the save before it is
  tried. The league loads the sidecar before it is reconciled, so a clean restore reports no repairs.
- **Coverage (#587, #588).** `.github/workflows/coverage.yml` runs the covered suite on Mondays and on request.
- **Position limit (#591, #592).** `position_limit`, 0 (off) by default, for the trader seats. No post-only or IOC orders.
- **Gradient clip (#593, #594).** `jax_ppo.grad_clip` is 0.5, was null. `dead_action_penalty` stays 0. The clip is
  outside the optimizer's state, so older checkpoints restore. No long run has compared the two.
- **Repository settings (#585, #586).** Secret scanning and push protection are on, and the `master` ruleset is active.
- **Counts.** 65 repository checks (was 62), 877 JAX tests (was 830).

## 247. Each epoch's shuffle is made once an update (2026-12-27)

- **Why.** `update.minibatch_indices` drew and sorted the orders of three epochs, over the whole batch, for every
  minibatch of 128. The cost of an update grew with the square of the batch.
- **What changed.** `update.epoch_orders` builds every epoch's order once, before the minibatch loop, and
  `minibatch_indices` looks them up. The orders are the same, from the same keys.
- **Measured** on an RTX 4060 with 262,144 samples: one module's update went from 33 to 35 s to 1.7 to 1.9 s, with
  bit-identical parameters, optimizer state and metrics. A whole iteration with 1,024 markets went from 81 to 83 s to 21
  to 38 s. At the shipped 64 markets the gain is small (about 14 to 13 s, measured on a prototype).
- **Tests.** The indices equal the old definition's, with fewer valid samples than half a minibatch too, and no sort
  is left inside the minibatch loop.
- **Also.** The covered suite took 38 minutes in its first run on GitHub (93.9%); doc 10 and `coverage.yml` said about 95.
- **Counts.** 884 JAX tests (was 877); 65 repository checks.

## 248. A plan to compare gradient clipping at 0.5 with none (2026-12-27)

- `experiments/20261227-grad-clip/` holds the plan, its settings and the script that runs and scores it: two arms, five
  seeds, 9.96 million steps a run. Nothing has been run. The result will be `report.md` beside the plan.

## 249. A plan for a serious training run (2026-12-27)

- `experiments/20261227-serious-training/` holds the plan, its settings and the script that runs and scores it: the
  `realistic` market, three seeds, 104.9 million steps a run. The defaults in `config/` are unchanged. Nothing has been run.
  The result will be `report.md` beside the plan.

## 250. A limit on resting orders, and a new plan for the clip comparison (2026-12-28)

- **Why.** The comparison of §248 stopped in its first run, at iteration 18 and again at 20 after the restart: trained
  agents filled a side of the book (64 slots). Replayed without training, eight of them filled 192. Random play, from which
  64 was chosen, never passed 19. The pilot had ended at iteration 14. There is no result.
- **What changed.** `max_resting_orders`, an environment key, 0 (off) by default: at the limit a trader's new limit order on
  that side is refused and counted as rejected. With 7, the same eight agents peaked at 55 of 64 slots and dropped nothing.
- **The plan.** `experiments/20261228-grad-clip-order-limit/` is the plan of §248 with the limit at 7. Nothing has been run.
  `experiments/20261227-serious-training/` still has no limit and needs one before it can run.
- **Counts.** 889 JAX tests (was 884); 65 repository checks.

## 251. The clip comparison ran: inconclusive, 0.5 stays (2026-12-28)

- All 10 runs of `experiments/20261228-grad-clip-order-limit/` finished with no order dropped. Head to head, `clip` less
  `none` is +0.055 of starting NAV, 95% interval -0.373 to +0.483 over five seeds; both arms beat random traders clearly.
  By the plan `jax_ppo.grad_clip` stays 0.5. The numbers are in `report.md` beside the plan.

## 252. The serious-training plan, revised: the agents only bought (2026-12-28)

- **What was seen.** Replays of the runs of §251: all ten agent pairs mostly buy and hold. With only trained agents in the
  closed market, a side of the book was empty in about 98% of the steps.
- **Why.** Every step but the last pays a position at the middle of the book, which the agent's own orders move. The charge
  for it comes on the last of 4,096 steps, where `gamma` 0.999 leaves under 2% of it. Two scripted seats that only buy, in
  the `realistic` market, lose 11.2% of starting NAV and look to the learner like a gain of 7.2%.
- **The plan.** `experiments/20261227-serious-training/` now has episodes of 1,024 steps, `position_limit` 2,000, 4,096
  markets, and `run.py check`, which stops a seed whose agents trade one way at iteration 40. The defaults in `config/`
  are unchanged. Nothing has been run.
- **Still open.** `league_eval` scores matches at the market price, not at the hidden value, so the champion test and the
  scoring still reward a pushed price, as did the scores of §251. The plan waits for that fix.

## 253. Matches are scored at what the last step pays (2026-12-28)

- **Why.** `terminal_valuation` decides what an open position is worth on an episode's last step, but only the reward used it.
  The champion test, the payoff matrix, the experiments' scores (`league_eval.Evaluator`) and the evaluation report
  (`evaluate.roll_episode`) read the account at the market price, so an agent that pushed the price up won its matches.
- **What changed.** The step returns the NAV its reward counts up to, as `StepOut.end_nav`, and all four use it. With
  `terminal_valuation` `mark` nothing changes. Rewards, observations, `info.nav` and checkpoints are the same.
- **Measured.** A trained agent of §251 among seven random ones, the same 24 matches of 768 steps scored both ways: +98%
  before and +6% (±10) after in the closed market, +6.3% before and -3.0% (±0.6) after in `realistic`.
- **Effect on earlier results.** The scores of §251 were counted at the market price. They are kept as they are.
  "Both arms beat random traders" there is not evidence of skill. `experiments/20261227-serious-training/` can now start.
- **Tests.** With the reward's charges at 0, a match's score and a report's NAV change equal the sum of the rewards, under
  `settlement` and `liquidation`. Both failed before the change.
- **Counts.** 891 JAX tests (was 889); 65 repository checks.

## 254. Plan B for staged self-play (2027-01-01)

The [staged plan](../experiments/20261231-closed-staged/plan.md) keeps the original protocol and adds
a three-arm Stage 1 comparison of reward settings and lambda. Plan B requires positive returns against
random traders and relative gains at both valuations. The selected arm must pass again on fresh episodes.
This changes the experiment design only. No training was run.

## 255. The staged plan is cut to one learner and one opponent (2027-01-01)

The [plan](../experiments/20261231-closed-staged/plan.md) now covers one learner only, for simplicity. Its opponent is a random
trader, and once a champion (a frozen copy of the learner) exists, each new game draws one or the other, half and half. The later
stages, champions replacing learners, and Plan B (§254) are removed; they are in git history at `6f8bf03`.

Found while planning: a full champion store refuses every new champion ("no free champion slot"). The plan needs that fixed
before its run.

Short test runs at the plan's prices (1,000 to 3,000) and cash (1,000,000): the learner won 71% and 83% by driving the price to about
0.1% of its opening. The plan gives the numbers and warns that a PASS may show only this. The experiment itself has not run.

## 256. A full league takes new champions (2027-01-01)

[#616](29_fixed_issues.md): `ChampionStore` holds `max_champions + 1` slots, and a removed champion's weights stay in
its slot until the slot is used again. The parameter stack the rollout plays is one module wider. The sidecar of a new
save carries `spare_champion_slot`; `checkpoint.load_run_state` reads a save without it, and `probe` uses the same
function.

- **Tests.** Six new ones failed before the change. 897 JAX tests (was 891); 65 repository checks. CPU only; not run on
  a GPU.

## 257. The runner of the one-learner experiment (2027-01-01, #613)

`experiments/20261231-closed-staged/` now has `run.py`, `config.json` with every value of the plan, and `smoke.json`, a
tiny copy for the CPU. `train` runs the early check, keeps each champion's weights and stops a seed at the time limit or
an audit; `score` gives the plan's two checks, the verdict and the reported numbers. The package is unchanged.

- **Tests.** `test_closed_staged.py`, 14 tests. 911 JAX tests (was 897).
- **Not run.** The experiment itself has not run. Only the smoke configuration has, on a CPU.

## 258. Roadmap for recursive improvement (2027-01-01)

[Page 35](35_recursive_improvement_plan.md) proposes a sequence from the one-learner baseline through
independent evaluation, adaptive research, market replay and release controls to a supervised pilot.
The roadmap leaves the experiment and its runner unchanged. No training or trading was started.

## 259. Three cooperating RSI systems (2027-01-01)

[Page 35](35_recursive_improvement_plan.md) separates trading performance, simulator fidelity and
research productivity. It specifies their handoffs, independent comparisons and rollback rules,
including a worked example where more realistic fills reverse an apparent trading gain.
The first study uses synthetic self-play for model and learning-rule discovery. The roadmap
separates frozen transfer, memory, test-time training and continual RL in offline replay before calibration.

## 260. Master roadmap and synthetic qualification (2027-01-02)

[Page 35](35_recursive_improvement_plan.md) groups core implementation, advanced research and
real-world transfer. The new study requires positive net returns at home and a mean loss limit of
0.10% per episode away, with separately calibrated drawdown and severe-loss limits. Unusual activity
alone triggers warnings. The existing experiment is unchanged.

Issues #652–655 cover qualification and early replay. #656–661 cover optional research branches.
The first roster closes at baseline qualification, before any empirical calibration. No experiment
or deployment was started.

## 261. First historical evaluation safeguards (2027-01-02)

[Page 35](35_recursive_improvement_plan.md) distinguishes standalone replay fixtures from admission
to period A. Admission requires the #653 qualification record and #654 replay contract through
#655. Only the declared adaptive arms may update isolated copies during replay. The primary stays
frozen. Simulator calibration starts on B after the complete A report is locked (#663, #664).
The issue guide now distinguishes the #619 proposal from the revised roadmap in #662 (#665).

## 262. Historical baseline artefact fixtures (2027-01-02)

Issue #620 pins the closed-staged runner at c1f3899 and records its CLI, hooks, checkpoint
layout, stop rules and midpoint verdict. The synthetic fixture bundle covers complete,
stopped, failed and incomplete attempts, missing champions, smoke, invalid NAV and price
collapse. Four offline repository checks exercise the historical verdict, record lifecycle,
activity rules and collapse diagnostics. No experiment was started.


## 263. Baseline fixture review corrections (2027-01-02)

Issues #667 and #668 correct the first champion's ID and integer promotion count, add the missing
case's slot projection, and verify separate synthetic and smoke-ID exclusion reasons. Two new
offline regression checks bring the repository suite to 71. The original runner is unchanged.

## 264. Versioned research records (2027-01-02)

Issue #632 adds a fixture-only versioned JSON record contract and in-memory integrity checks.
Nine repository checks exercise round trips, component isolation, streams, receipts, rollback
and synthetic legacy scores. No experiment was started.

## 265. Research contract review corrections (2027-01-02)

Issues #670–#672 bind comparison inputs and immutable component identities, propagate rollback
through reference links, and reject non-finite values on every ingress. Three offline regression
checks bring the repository suite to 83. No training or experiment was started.

## 266. Read-only research registry (2027-01-02)

The first part of #621 imports closed-staged artefacts into versioned ineligible evidence events.
A transactional SQLite event log supports idempotent publication and index rebuild. Nine
repository checks use synthetic fixtures. Economic scoring and controls remain later work.

## 267. Registry review corrections (2027-01-02)

Issues #674–#676 add planned-seed lifecycle diagnostics, checkpoint and champion consistency
checks, and a transactional rollback validity view. Three synthetic regression checks bring the
repository suite to 95. No training or experiment was started.

## 268. Registry validity read snapshot (2027-01-02)

The legacy validity fallback uses one SQLite read snapshot across schema, event and record reads
(#676). A synthetic WAL interleaving test covers a concurrent rollback and migration.

## 269. Independent economic evaluator (2027-01-02)

Part 2 of #621 adds trajectory valuation, activity and path metrics, price diagnostics and
separate development summaries. Nine synthetic repository checks cover the evaluator.
No training or experimental run was started.

## 270. Economic evaluator review corrections (2027-01-02)

Issues #678–#680 preserve observed insolvency drawdowns, normalize ledger collateral and escrow,
and guard development summaries by split and component identity. Three synthetic regression
checks bring the repository suite to 108. No training or experimental run was started.

## 271. Synthetic controls and market diagnostics (2027-01-02)

Part 3 of #621 adds control decisions, paired price diagnostics and independent synthetic fidelity
and trading evidence. Seven repository checks use fixed synthetic inputs. No experiment was started.

## 272. Market diagnostic review corrections (2027-01-02)

Issues #682–#685 guard development streams, persist distinct simulator evidence, use a coherent
short-sale collapse and distinguish reference movement from control deviation. Four synthetic
regression checks bring the repository suite to 119. No experiment was started.

## 273. Bind synthetic evidence to registered comparisons (2027-01-02)

Issue #683 binds fixture evidence to the canonical authoritative comparison during event replay.
The regression covers mismatched and missing dependencies, idempotency, rollback and rebuild.
The repository suite has 120 checks. No experiment was started.
