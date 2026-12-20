# 10. Testing

Every test file, what each case pins down, how to run the suite, what CI enforces, and what is
not covered.

Related: [03_matching_engine.md](03_matching_engine.md), [04_accounting.md](04_accounting.md),
[05_observation_space.md](05_observation_space.md), [06_action_space.md](06_action_space.md),
[07_reward_function.md](07_reward_function.md), [08_self_play_league.md](08_self_play_league.md).

---

## 0. Running the suite

Every suite is pytest-native: plain classes (no `unittest.TestCase`), `assert` statements instead
of `self.assertX(...)`, and pytest's built-in xunit-style hooks (`setup_method` / `setup_class` /
`teardown_class`) instead of `setUp` / `setUpClass` / `tearDownClass`. Converted from a
`unittest`-based suite; see [17_changelog.md](17_changelog.md).

```bash
# the unit tests. pyproject.toml's addopts ignores test/integration by default,
# so this never runs the slow RLlib suite as well
python -m pytest gym_continuousDoubleAuction/test -q

# then the integration suite, named explicitly - everything is these two.
# RLlib wiring, the real save/restore, the progress log and a real remote
# runner (builds real Algorithms)
python -m pytest gym_continuousDoubleAuction/test/integration -q

# a single file
python -m pytest gym_continuousDoubleAuction/test/test_orderbook_new.py -v
```

**pytest is now required to run any of this**, not just a convenient runner. Two things that used
to work no longer do, because there is no `unittest.main()` call left to trigger them:

- `python gym_continuousDoubleAuction/test/test_orderbook_new.py` — exits immediately with no
  output; it only *defines* the test classes now.
- `%run ../gym_continuousDoubleAuction/test/test_observation_history.py` from a notebook — same
  no-op. Use `%run -m pytest -- ../gym_continuousDoubleAuction/test/test_observation_history.py`
  (or a shell cell) instead.

`python -m unittest discover` also no longer finds anything here — `unittest`'s loader only
collects `TestCase` subclasses, and none of these classes are one any more. **[verified]**:
`python -m unittest discover -s gym_continuousDoubleAuction/test -p "test_*.py"` reports
`Ran 0 tests`.

The totals of both halves are in the file inventory below, the one place this repository states
them. There is no xfail.

### File inventory

Counts re-measured with `--collect-only`.

| File | Tests | Area |
|---|---|---|
| `test_orderbook_new.py` | 23 | Matching engine components and integration; malformed input raises `ValueError`, never `SystemExit` (S3-7); the constructor takes no tick (S3-4) |
| `test_market_variety.py` | 20 | `market_variety` ([18](18_configuration.md) §3.5): off by default and drawing nothing, a seeded reset repeating its market, every choice drawn, the draw reaching the book, the clearing mode and every account, the spaces unchanged, money conserved across drawn markets, bad choices refused at construction |
| `test_matching_regimes.py` | 24 | The allocation rule (fifo, pro-rata with exact largest-remainder rounding) and batch clearing at the book: the uniform price and its tie-breaks, resting-first rationing, position independence off the margin, deferred modifies, settlement that conserves NAV, and price improvement on a resting order re-basing its escrow so `cash_on_hold` never goes negative (S3-25) |
| `test_clearing_env.py` | 13 | The regimes through the env config: defaults, validation, the rule on every episode's book, a crossing pair clearing at the reference whatever the shuffle, passive-fill accounting, render alignment, NAV conservation under random play in every combination |
| `test_orderbook_properties.py` | 4 | Hypothesis: every book, escrow and ledger invariant, for any order sequence and under random env play at three ticks (S4-13) |
| `test_orderbook_crossed_book.py` | 1 | Crossed-book invariant |
| `test_orderbook_volume_sync.py` | 1 | Volume cache synchronization |
| `test_accounting.py` | 13 | Cash, position, NAV, position flips |
| `test_overdraw.py` | 32 | A fill never takes cash below zero (S2-14, S2-15): a market order is priced level by level (the documented -900 case is refused, only the opening part of a flip is charged, own orders are not part of the sweep, a thin book costs what it fills); under batch clearing an order its owner cannot pay for at the clearing price sits out and the auction re-runs (a market buy clearing above its touch price, a limit sell opening a short, a resting ask that cannot cover a better fill), the rest clear at their own price, and random play on seeds that overdrew before never does, with fees off and on |
| `test_fees.py` | 55 | Exchange fees (04 section 9, S2-3): the taker pays the taker rate and the maker the maker rate, a negative maker rate is a rebate, the fee comes out of NAV exactly, a self-trade and ADL pay nothing, the cash check reserves the fee, bad rates are refused by name, and money is conserved with the exchange's ledger through random play (sequential and batch), a liquidation run, and the callback's episode-end check |
| `test_cash_check.py` | 20 | Order approval and cash gating; a cancel is never cash-checked, a modify may spend the escrow it releases (S2-13); escrow against a closing order is spendable (S1-5) |
| `test_unmatched_actions.py` | 15 | A `modify` / `cancel` on a side with nothing resting is counted, per step, in `info` and the record (S4-14); a slot past the count clamps rather than misses |
| `test_own_book_obs.py` | 10 | The own-book block: this agent's resting size at each public level, positive on both sides and on the public scale, the counts, alignment with the public book, and the dead-action flag (S3-24 phase 1, 3) |
| `test_observation_bounds.py` | 12 | The Box is finite and laid out as the vector is; identity bounds are exact; a missing or inverted bound fails construction by name; every emitted observation is inside the space; ordinary play clips nothing; an older frame's negative price entry is not clipped; a clip is counted per step in `info` and has a record column (S4-15) |
| `test_order_slot.py` | 17 | `order_slot`: cancel by slot, cancel-all, modify by slot and by FIFO, clamping, the cash check on the slotted order, the head in the action space, and a random-play hit-rate floor (S3-24 phase 2) |
| `test_dead_action_penalty.py` | 3 | The sixth reward term: zero by default and bit-for-bit neutral, charged per miss when set, forwarded by `TrainConfig` |
| `test_layout_version.py` | 16 | The layout stamp: written beside every checkpoint, passes for the current layout, refuses a version, field or `book_mode` mismatch by name (S4-19, S3-15) |
| `test_evaluate.py` | 14 | `train.evaluate`'s pure half: unbatching a Dict action, per-module means, the rendered table, the CLI defaults (S4-12), a relative checkpoint path reaching Ray absolute (#316), the extension and class guards before a restore (#336), the Python-minor refusal before unpickling (#367), and `act` on a stateful `lstm` module: its state carried step to step in a per-agent `memory`, a clear refusal without one, a stateless module unchanged, and `roll_episode` playing it (#401) |
| `test_tick_grid.py` | 18 | Every action price sits on the `tick_size` grid; upsert and cancel find their order on a fractional tick (S3-4) |
| `test_modify_order.py` | 6 | The six modify-order accounting scenarios |
| `test_new_action_space.py` | 20 | Action decoding, ghost pricing, `tick_size` reaching the action layer, price levels matching book depth, the largest reachable order exposed (#435) |
| `test_obs_normalization.py` | 12 | Price/volume normalization (both sides positive since S4-17), action unnormalization |
| `test_observation_history.py` | 6 | Temporal stacking, and the shared-book / private-tail split (S1-2) |
| `test_obs_market_features.py` | 18 | `log_mid` under every branch of the reference-price chain, `log1p_spread_ticks`, observation shape across `n_hist` |
| `test_action_mask.py` | 19 | The action mask (06 section 7): its place in the private block and in the logits is derived from the spaces; nothing resting masks modify and cancel, no cash masks opening orders, a position can still be closed, a near-broke trader keeps the limit bid it can afford at a deeper price (#356), the mask agrees with the cash check at the judged price under random play; the PPO module penalises masked logits and never samples them, the random baseline redraws, a masked random episode has no unmatched actions; the flag emits all ones |
| `test_episode_horizon.py` | 17 | Fixed horizons truncate at `max_step` as before; random ones are drawn inside the range, reproduce under a seed, truncate on the draw, and keep `time_left` against the upper bound; validation; batch sizing by the expected length |
| `test_grid_book.py` | 13 | The fixed tick-offset grid (S3-15): a quote sits in the cell of its tick offset, the same price lands in the same cell of every frame, out-of-window levels are not shown, price code j is j ticks from the reference whatever rests, own block and tokeniser alignment, `ObsLayout` reads both modes |
| `test_occupancy_channel.py` | 11 | The two occupancy rows equal `size > 0` on every cell of every step and ride with their frame; an absent level and a quote at the reference price differ; a one-sided book is referenced to the last trade, agreeing with `mark_price`; layout version 4 (S3-14) |
| `test_reward_logic.py` | 8 | Reward formula components: normalisation by `init_nav`, scale invariance, the signed drawdown telescoping, zero-sum symmetry |
| `test_liquidation.py` | 41 | Maintenance margin and close-out (04 section 8): the trigger, the book inside the bankruptcy band (priced to include the taker fee, #233) then ADL, the counters, a bankrupt trader terminated flat, the pro-rata ADL split, `gradual_adl` slices and freeze, and refusing a non-numeric margin or horizon by name |
| `test_visualize_reward_terms.py` | 3 | Every reward term is drawn in the charts, each in its own colour, so the plotted terms still sum to the total |
| `test_env_lifecycle.py` | 10 | The bare env is tradable (S1-4) and truncation lands exactly on `max_step` (S3-19) |
| `test_envs_import_without_ray.py` | 4 | `envs.orderbook`, `envs.account` and `envs.agent` import without loading Ray, in a fresh interpreter each; the env class is still reachable by name from the package and through `gymnasium.make`, and a missing name raises `AttributeError` |
| `test_seeding.py` | 11 | `reset(seed=...)` really seeds the episode: anchor, sizes, queueing order; the global NumPy stream is not the source; `sklearn` is not imported (S3-5, S3-6) |
| `test_nav_callback.py` | 30 | Episode-end NAV conservation, in both halves: the hook counts a violation without raising, the driver stops the run from the count, tolerance, exactness at a scale `float` cannot resolve, a missing metric or RLlib's NaN for an iteration in which no episode ended reading as "nothing seen", a violation beside an idle runner still stopping the run, and the report giving the exact gap and the market it broke in (#409) |
| `test_logging_setup.py` | 60 | Level resolution and export, handler setup, no `print` in `envs/` or `train/`, the rotating run log, per-worker files, the `iter=` tag, dated stamps, concurrent configuration, two-process isolation, unhandled exceptions, warning capture, propagation control and `ray.LoggingConfig` |
| `test_probabilistic_mapping.py` | 1 | League matchmaking distribution |
| `test_config_loading.py` | 17 | `train_config.json` → `TrainConfig` → env |
| `test_config_sources.py` | 30 | No literal copy of a configured value survives in Python; a reloaded tree reaches a bare `Action_Helper` too (#358) |
| `test_config_wiring.py` | 32 | Config keys reaching their consumers; `episode_data_path` absolute and run-scoped; an iteration samples `train_batch_size` steps and the entropy schedule ends after `entropy_decay_iters` iterations at any `num_learners` (#299); the uneven-batch refusal names the keys of the active mode (#304); `minibatch_size` fits each learner's share, RLlib's default included when it is null (#305, #307) |
| `test_runtime_profiles.py` | 28 | `runtime_profiles.json` → hardware sets, platform paths |
| `test_checkpointing.py` | 58 | Checkpoint retention, restore selection, league state across a save, the Python-minor stamp refused before unpickling (#367), a failed re-save keeping the old checkpoint (#390), and weights that do not fit stopping the fresh algorithm (#391) |
| `test_action_dist.py` | 15 | A stateful module's log-probability for two agents in one step: RLlib's `(B, B)` result pinned as the bug, the corrected `(B, 1)`, `(B,)` and `(B, T)` shapes, the old squeeze case, the wrapper cached and idempotent (#278) |
| `test_champion_guard.py` | 26 | The entropy schedule and its validation; the promotion guard (a passive candidate refused, a trading one promoted, the bar inclusive, off at 0, missing counts warn and do not block); the shipped multiplier; the `sqrt(n - 1)` warning; the per-module trade counts (S3-11) |
| `test_league_rollback.py` | 10 | A failed champion snapshot undoes `add_module` (the corrected pool reaches the runners; a failing undo only logs) and a full league evicts its oldest only after the new champion exists, so a failure never shrinks it, even an over-limit history (#176, #178) |
| `test_obs_layout_book_mode.py` | 15 | A width that fits two book modes (569 floats) raises `AmbiguousObsLayout` unless the mode is given; the run's `book_mode` reaches the encoder spec, the policy builder and the probe (`--book-mode`); the action mask is unaffected; the probe builds its encoders in the corpus's mode (#187; pretraining's check moved to cda-jepa) |
| `test_run_lock.py` | 21 | One live run per checkpoint folder: the lock's contents, release, refusal of a live or other-machine holder, takeover of a dead one, and `train()` holding it from before the restore until it returns or raises (#179), and two runs finding one stale lock taking it one after the other (#296), and on Windows a liveness check that asks the OS and never signals, a reused pid taken as gone (#414) |
| `test_matchmaking_edges.py` | 20 | League matchmaking at its edges: an all-zero pool draws uniformly (with one warning), a champions-only pool, an empty pool, reproducibility per episode and agent, the draw share following 3:1 weights, bad weights refused by name (#207) |
| `test_orderbook_scripts.py` | 31 | The worked example of the retired `example.py` asserted by outcome (who traded with whom, at what price, what rests), and `genOrders.py` as a seeded shadow model over 25 seeds: the book must agree with a picture rebuilt from trade records alone (#210) |
| `test_champion_trigger.py` | 20 | League statistics with modules that played no episodes; promotion, pool size, idle count and time-since-champion as metrics |
| `test_progress_log.py` | 35 | `progress.jsonl` writer, numpy/NaN handling, `vf_explained_var` extraction, per-run directory isolation, the iteration broadcast to env runners |
| `test_info_dict.py` | 24 | Per-step `info`: back-compat, reward terms summing exactly, live counters, spread, pass/rejection fields, JSON, and 0-d numpy arrays — which only a *recurrent* module produces |
| `test_type_policy.py` | 15 | Decimal money/prices, int sizes, no field changing type mid-episode, book boundary |
| `test_activity_metrics.py` | 34 | `pass_action_fraction` / `order_rejection_fraction` / `obs_clip_fraction`: the S1-3 detector, per-episode tallies, pickling; the reward-term variance split, the maker-ratio metric and the end-of-episode account metrics |
| `test_speed_regression.py` | 4 | The matching engine and the env step against a same-machine calibration loop (about 10x margin), plus two self-scaling checks that an O(n) scan per order or a quadratic sweep would fail (#209) |
| `test_performance.py` | 27 | Risk-adjusted performance (S3-9): Sharpe, Sortino, max drawdown, hit rate, turnover and inventory against a hand-worked series, undefined metrics left out rather than logged as 0, bad NAVs skipped, and the callback logging them per module (#121) |
| `test_doc_sync_claims.py` | 13 | `cda-doc-sync`'s `claims.py` checking the inventory table, the code size and that every config key and CLI flag is mentioned in some doc, each in both directions (#264) |
| `test_episode_record.py` | 47 | The Parquet per-step record: declared schema and its drift guard against `InfoBuilder`, identity columns, sampling rate, byte cap, eviction of episodes that never end, the ways it must fail without raising, and the end-of-sample flush that gets finished episodes to disk without waiting for exit (#245) |
| `test_encoder_registry.py` | 36 | The selectable-encoder seam: registry, `CDACatalog`, the `mlp` pass-through staying byte-for-byte what it was, `ObsLayout`, tokenisation |
| `test_encoder_plugins.py` | 18 | An encoder an installed package lists under `gym_cda.encoders`: listed without importing, imported on first lookup, a failed import named by package and chained to its cause, refused unless its extension is enabled, says for itself whether it needs `NEXT_OBS`; the pretrained-weights format in `encoders.pretrained` |
| `test_encoder_architectures.py` | 111 | The contract every registered encoder must meet, run over all of them automatically, plus each one's specifics |
| `test_visualize_scripts.py` | 34 | `visualize/` end to end on small synthetic Parquet and `progress.jsonl` runs: the loader's complete-episode rule, the data in each chart's lines, `run_all`, both inspectors (#211), and the output paths resolved against the package with `--out-dir` overriding them (#359) |
| `test_visualize_orderbook.py` | 12 | The newest book snapshot is read from the middle of the observation, never off the end — the only arithmetic in `visualize/` that can be wrong without raising |
| `test_probe.py` | 62 | The reward-free probe harness's arithmetic on synthetic observations: target definitions, episode-boundary masking, the splits, the metrics, unscoreable cells, and that `snapshots` reads the book rather than the private tail |
| `test_bankrupt_termination.py` | 13 | A trader whose NAV reaches zero is terminated, and the episode ends when too few solvent traders remain |
| `test_resting_exposure.py` | 8 | Escrow against live orders: what a resting order commits, and the layered-closing-order exploit that left a trader short (S1-5) |
| `test_self_match.py` | 14 | A trader cannot trade with itself: the crossing leg is withdrawn before the matcher, and the resting leg cannot become the mark (S2-5) |
| `test_entry_vwap.py` | 11 | `entry_vwap` is the price actually paid and stays positive while a position is open, where the rolled `carrying_vwap` can go negative |
| `test_obs_pipeline.py` | 13 | The raw-frame deque and the one-normaliser-per-stack property: a resting order reads the same in every frame (S2-6) |
| `test_obs_information.py` | 30 | What the observation can tell apart, in both book modes: different resting prices, sizes and sides give different observations, a trade shows in the flow fields, accounts differ by owner, and every field meant to carry information moves under random play (#205) |
| `test_obs_feature_scales.py` | 10 | Every observation block lands on one scale — the size/price ratio and the centred `log_mid` (S2-2) |
| `test_entry_points.py` | 6 | The two documented entry points work: `gymnasium.make("continuousDoubleAuction-v0")`, and `visualize/` being importable from a wheel |
| `test_probe_corpus_config.py` | 8 | The probe corpus follows the run's env config: `book_mode` and `n_hist` change its width, explicit arguments win, the caller's dict is untouched, and `train.compare` hands its overridden config to the corpus (#261) |
| `test_compare.py` | 20 | The encoder comparison driver's aggregation: means and standard deviations across seeds, the separation rule and its three-seed floor, the rendered table and its caveats; `--set` coerces a fractional `tick_size` to float and names the field on an unparseable scalar (#355) |
| `test_export.py` | 20 | `train.export`'s pure half: which module is the winner, the no-champion and foreign-layout messages, and what the written record carries (docs/26 §26.9.2) |
| `test_lint.py` | 4 | The package, `tools/` and the skill scripts are ruff-clean under the `pyproject.toml` rule set (`F`, `E9`, `B`, `PLE`, `SIM115`, `RUF012`, `RUF013`), and the lint reaches the directories it claims to; any message fails the suite (S4-6, #249, #360); no test puts a working-directory-relative path on `sys.path` (#341) |
| `test_links.py` | 9 | `tools/check_links.py` reports no broken link in the docs, `AGENTS.md`, `CLAUDE.md`, the skills and the repo files they name (#250) |
| `test_sync_skills.py` | 6 | `CLAUDE.md` only imports `AGENTS.md`; `.claude/skills` is in step with `.agents/skills` (`tools/sync_skills.py --check`); an edited skill is reported, then copied; a skill, a file or a newer edit only in `.claude/skills` stops the sync before anything is copied |
| `test_pnl_split_and_markouts.py` | 39 | Realised and unrealised P&L against the NAV identity in random play, fill counters, forced fills excluded, mark-outs, and the callback and config wiring (#286) |
| `test_composition.py` | 23 | Reward, episode status, info and liquidation as composed components: out of the MRO, usable alone with explicit inputs, the env's old attributes still forwarded, and `SharedState` / `AccountState` naming real attributes (#152) |
| `test_trade_history.py` | 16 | The recent-trade block (`trade_history`, [05](05_observation_space.md) §3.6): off by default with the width unchanged, placed before the private block with the mask still the tail, empty at reset, the newest print equal to the last tape entry and shared by every agent, ageing on a quiet step, keeping the newest N and clearing on reset, no clipping under random play, every refused length, `ObsLayout` reading past it, the layout stamp, and `TrainConfig` |
| `test_types.py` | 3 | `mypy` finds nothing in `envs/`, `ruff format --check` finds nothing to change, and the coverage floor stays configured (#148) |
| `test_extensions.py` | 38 | The extension point ([30](30_extensions.md)): discovery through real entry points, nothing enabled changing nothing, validation of names and settings, composition order under CBP and by `learner_order`, the resume guards, an installed extension that is not enabled never imported (#337), and the version strings agreeing (#339) |
| `test_loss_seam.py` | 7 | PPO's own loss sits behind `_policy_value_loss`, so an extension that replaces it keeps the MoE term and an encoder Learner's term added through `super()`; `discard_moe_stats` empties an extra pass's MoE stats (cda_disco_rl #26) |
| `test_optim_learner.py` | 4 | `adam_settings` reads the `optimizer` group once: only the keys a run sets, betas as a tuple, nothing for the defaults so RLlib's own Adam is built. cda-cbp builds the authors' `AdamGnT` from the same function |
| `test_learner_class_compat.py` | 10 | Learner classes cloudpickled on master (f7c1353) for the default, tuned-Adam and CBP compositions still load: a checkpoint names its mixins by module path. The CBP ones load with cda-cbp installed and fail naming it without |
| `test_model_layout.py` | 26 | The model-layout contract: `layout.trunk_outputs` reports each encoder's MLP or LSTM trunk output and the heads reading it, with and without `vf_share_layers`, plus the `extra_trunk_heads` a module declares (#338) |
| `test_cbp_moved.py` | 19 | Continual Backprop moved to cda-cbp ([30](30_extensions.md) §8): an old `cbp_*` key names the package, an old checkpoint's group reads as the `cbp` extension's settings, the old mixin name resolves or names the package, and a restore without the package stops instead of falling back |
| `test_jepa_moved.py` | 18 | The `jepa` encoder moved to cda-jepa ([30](30_extensions.md) §9): selecting it without the package names the package, no JEPA config, code or pretrainer ships here, old checkpoints' pickled JEPA classes resolve through `jepa_learner` or fail naming the package (`fixtures/jepa_classes_98c4900.pkl`), an encoder's extension counts as enabled in the restore guard, and the old pretrainer command says where it went |
| `test_pretrained_format.py` | 15 | The shared pretrained-encoder format, tested without cda-jepa: the fingerprint merge and the checkpoint writer and loader, against a test encoder that has a `pretrained_path` field but no self-supervised objective ([22](22_jepa_integration.md), cda-jepa #28) |
| `test_config_and_visualization_fixes.py` | 21 | `$CDA_PLATFORM` case, a foreign `config/`, the doc-sync `TMPDIR` default, and the visualizers on bad records (#237, #241, #265, #240) |
| `test_compare_and_evaluate_fixes.py` | 24 | `--set` booleans, the compare table's failed run, and `evaluate`'s `--max-step` under a random horizon (#236, #262, #263) |
| `test_orderbook_and_accounting_fixes.py` | 15 | `Decimal` fee rates, order-book bookkeeping, and the layout-stamp order message (#230, #232, #234) |
| `test_league_and_action_fixes.py` | 11 | A `None` module return, and the `size_high` upper bound (#235, #275) |
| `test_ppo_objective_fixes.py` | 10 | `gamma` / `lambda_` reaching PPO with validation and the restore warning (#125) |
| `test_orderbook_and_league_fixes.py` | 27 | Several orders per level, default replace-in-place, escrow and clearing modes (#122); and `promotion_reference` (#124) |
| `test_batch_clearing_hardening.py` | 6 | Batch clearing checks its volume without an `assert`, `settle_batch` refuses before booking, and a fresh book has no unaffordable batch (#247) |
| `test_market_and_accounting_hardening.py` | 6 | One definition of a market price, mark-to-market through the profit rule, one agent lookup and one pooling definition (#247, #248) |
| `test_config_and_env_hardening.py` | 11 | Defaults read when the object is built, `TrainConfig`'s cached `flat_view`, and env reset forwarding `options` (#247, #248) |
| `test_info_and_reference_cache.py` | 30 | `_plain`'s fast path, and the reference price cached per snapshot (#248) |
| `test_run_logging_records.py` | 4 | An earlier `ray_log_encoding` run no longer leaves `propagate=False` (#238) |
| `test_episode_record_cap.py` | 5 | The byte cap never deletes the newest episode file, and warns once (#246) |
| `test_runtime_env_contract.py` | 4 | `apply_env_vars()` runs before `ray.init` in every entry point (#244) |
| `test_account_refactor.py` | 4 | `Account` initialised in one place and its step counters listed once (#255) |
| `test_info_fast_path_refactor.py` | 12 | `_plain`'s call count and its fast path (#258) |
| `test_orderbook_refactor.py` | 26 | One order-book routine per operation and `clear_batch` as four steps (#252, #256) |
| `test_config_refactor.py` | 22 | `EnvSettings` and the generated `env_config` (#257), including the order-shape validation (#354) |
| `test_train_module_split.py` | 13 | The `train/` module split, its re-exports and import order (#254) |
| `test_callback_refactor.py` | 31 | The callback as a `League` plus an `ActivityLog` plus the NAV audit and league statistics, a real pickle from before that split still loading (skipped on another Python minor, #368), and the league and activity log working alone (#253) |
| `test_docs_pointers.py` | 4 | The layout-version pointer and doc 27's built skills (#273, #267) |
| `test_ci_configuration.py` | 28 | The CI smoke command, the integration suite collected once, and the 2026-11-08 hardening: read-only token, SHA pins and a `timeout-minutes` on every job, in every workflow under `.github/workflows/` (one case each; the packages' suites no longer repeat them, #433), Dependabot, the lockfile audit, loopback Jupyter, the Docker-socket warning and the checkpoint code warning (#266, #363-#365, #357/#362); `python_requires` admitting only the minor CI tests (#398); the Docker images running unprivileged from digest-pinned bases with versioned tools (#378); every package under `packages/` has a workflow that runs when gym-CDA's own code changes and installs gym-CDA from the commit under test (§7) |
| `test_docs_coverage.py` | 3 | Every config key and CLI flag is mentioned in some document (#249, #250) |
| `test_logging_multi_runner.py` | 40 | The logging review's issues under multiple env runners: the kept start of a run log, pruning of worker logs, Ray's own records in the run log (once per record), the driver learning each process's log path, the iteration broadcast to remote learners, a missed broadcast reading `-`, and a worker's console not repeating its file (#216-#221) |
| `test_terminal_valuation.py` | 15 | `terminal_valuation: liquidation`: the last step's `nav_term` valued against the final book, hand-worked for a long and a short, the haircut at 0 and 1, the taker fee, earlier steps and accounts unchanged, and training's default (S2-16); `step_valuation: liquidation`: every step valued against the book, hand-worked, the same episode total, reset between episodes |
| `test_liquidation_sharing.py` | 12 | `liquidation_sharing`: two longs sharing one bid (#392's case), shares by position size, a holder never taking its own order, longs and shorts on separate sides, one holder valued as before, the fee on each share, an empty side, `"independent"` as the old valuation, the env using the configured rule, `"pro_rata"` the default (#395) |
| `test_exogenous.py` | 41 | The `exogenous` key: off by default and drawing nothing, the merge and every refused value, the informed trader's `size_mode` (`max` sends the cap, `uniform` draws 1 to `max_size` and leaves every other draw unchanged), background accounts after the agents with the spaces unchanged, NAV conservation on every step under both clearing modes with fees, seeded repeats, the fundamental independent of the agents, the book tracking it and the informed trader profiting, settlement hand-worked for a long and a short, the replay book, its scaling, start and refusals ([31](31_exogenous_market.md)) |
| `test_algorithms.py` | 36 | The `algorithm` menu ([32](32_algorithms.md)): PPO builds what it did, APPO and IMPALA their own config, Learner and module, APPO's target network masked like the live one, settings reaching the algorithm and nulls keeping RLlib's default, every refused key, the algorithm unrestorable and read from the config class, extensions PPO-only unless they list another, and `init_weights_from` checked |
| `test_sac.py` | 11 | Hybrid-action SAC ([32](32_algorithms.md) §6) on the env's spaces: heads in the Dict's order and the "auto" entropy target, no masked category ever sampled, the actor's one-hot sample carrying gradients, replayed actions encoded, `_forward_train` giving RLlib's continuous loss its keys with the critic frozen for the actor, target networks, the menu entry, settings split between `.training()` and `.env_runners()` with SAC's learning rates, and the refusals (a non-`mlp` encoder, a key SAC does not take, a single-agent replay buffer) |
| `test_local_ci.py` | 24 | `tools/local_ci.py`, the pre-push local CI (§7): gym-CDA's checks run on every push, a package's when its folder, its workflow or `.gitmodules` changes (cda_cbp also when cda_jepa changes; cda_rsi when its folder or a package it installs changes), a push that only deletes refs runs nothing, on Windows the run is handed to WSL, and a branch deleted from the checkout is pruned from the test clone, and a gym-CDA change runs every package; a worktree is cloned and fetched from its own git dir, through `/mnt/<drive>` in WSL (#437) |
| `test_dev_env.py` | 6 | `tools/dev_env.py`, the one-venv setup (CONTRIBUTING §1): every package under `packages/` is installed, all editable in one pip call with the lock file, the lock file's torch line left out, the CPU and CUDA torch builds, and pip's cache off with git checking out LF |
| `test_pins.py` | 9 | Each pin has one value (CONTRIBUTING §3): torch read from `requirements-lock.txt` by the workflows and `tools/` (and the same in the Docker image), ruff and pyflakes pinned to one version each, the same mypy for gym-CDA and cda_cbp, the local CI's `--ci-pins` refs equal to the workflows' pinned jobs, and cda_cbp's CI pin equal to its `gymcda` extra |
| **unit total** | **2,297** | |
| `integration/test_league_wiring.py` | 13 | RLlib wiring, 3 topologies |
| `integration/test_checkpoint_roundtrip.py` | 7 | One real save and restore: weights, league, iteration, optimizer |
| `integration/test_evaluate_checkpoint.py` | 3 | Train one iteration, save, and roll episodes with the checkpoint's own mapping fn and modules; determinism; the layout stamp refusing a foreign checkpoint (S4-12) |
| `integration/test_export_checkpoint.py` | 7 | Train, force a champion, save, export and reload: the default picks the winner, and the exported tensors are the source policy's rather than a fresh initialisation |
| `integration/test_progress_and_vf.py` | 6 | A real short run's `progress.jsonl`; `vf_explained_var` reported, finite, and **above 1e-3** — a live guard on S1-1 |
| `integration/test_evaluate_seed.py` | 3 | `train.evaluate --seed` repeats sampled actions on a real module set, a different seed does not, and an unseeded run is not claimed to (#243) |
| `integration/test_distributed_observability.py` | 14 | A real `num_env_runners=1` iteration: every episode-hook metric arrives on the driver, the episode record is written by the *worker* into the driver's absolute run-scoped path, and at the shipped `episode_rows_per_file` it is on disk when the iteration returns (#245) |
| `integration/test_encoder_wiring.py` | 35 | Champions inherit the encoder; a restore cannot change it; the recurrent and MoE paths train end to end; a real checkpoint round-trip with a custom encoder |
| `integration/test_probe_harness.py` | 25 | The probe against the real env: a usable rollout corpus, every registered encoder frozen and read, the LSTM's state reset per episode, a real checkpoint restored with its weights |
| `integration/test_stateful_logp.py` | 7 | The real `lstm` and `mlp` modules: log-probability shape for 1, 2 and 3 agents, and every distribution getter returns the corrected class (#278) |
| `integration/test_champion_guard_wiring.py` | 3 | A real run: every trainable module's trade count reaches the driver, the league state says whether a candidate was refused, and RLlib applies the decaying entropy bonus (S3-11) |
| `integration/test_tuned_adam.py` | 4 | Tuned Adam on its own: it composes alone, and the configured betas and weight decay land on the built optimiser |
| `integration/test_extensions_wiring.py` | 5 | An enabled extension inside a real `Algorithm`: its Learner replaces PPO's loss for one iteration, its module mixin is only on the module it selected, the sampled env is wrapped, and a checkpoint round-trips and records it |
| `integration/test_algorithms_wiring.py` | 3 | One real APPO and one real IMPALA iteration: the trainable modules train, the baselines do not, and APPO samples with its masked module; a fresh APPO run started from saved weights holds them in the Learner, the sampler and the target network |
| `integration/test_sac_wiring.py` | 5 | A real SAC league: only the trainable modules update, a champion joins as a SAC module, the checkpoint restores and trains on, a PPO resume of it is refused, and a fresh run started from saved weights holds them |
| **integration total** | **140** | |

> **Side effects.** The suite writes no `runs/episode_data/` into the working tree:
> `test_nav_callback` builds its callback with `episode_data_dir=None`, and `test_episode_record`
> writes into `tmp_path`. Both `episode_data` and `gym_continuousDoubleAuction/episode_data` are
> in `.gitignore`, since a *training* run still writes there by default.

### Coverage at a glance

```mermaid
mindmap
  root((2,430 tests))
    Simulator
      orderbook 88
        the demo scripts as tests, a shadow model
        components, matching, invariants
        crossed book, volume cache
        bad input raises, not exits
        fifo or pro-rata, sequential or batch
      properties 4
        Hypothesis: any order sequence
      accounting 72
      exchange fees 55
      no overdraw 32
        covering a losing short reserves its loss
        sweeps priced level by level
        batch re-cleared without unaffordable orders
        maker and taker rates, rebates, the exchange ledger
        cash reserve, ADL and self-trades free, conservation
        escrow, flips, cash gating
        cancel and modify never trap cash
        closing escrow is spendable
        modify scenarios, resting exposure
        entry VWAP, self-match prevention
      types 15
        Decimal money, int sizes
      tick grid 18
        on-grid prices for any tick
    Learning problem
      observation 125
        different markets and accounts look different
        normalization, stacking
        one normaliser per stack
        the six market scalars
        feature scales on one range
        finite bounds, clips counted
        occupancy rows, last-trade reference
        the tick-offset grid
      action 28
        decoding, ghost and grid pricing
        the action mask
      reward 8
        the terms, loss aversion
      dead actions 18
        unmatched modify and cancel
        the sixth reward term
      own book and slots 27
        own resting orders observed
        modify and cancel aimed by slot
      env lifecycle 68
        bare env tradable
        truncation on max_step, or on a drawn horizon
        seeded episodes, bankruptcy
        margin, liquidation in the book, ADL
      market variety 20
        rules redrawn per episode, seeded
      exogenous market 34
        fundamental, settlement, background traders, replay
    Training
      config 88
        loading, wiring, no literals
        runtime profiles
      checkpointing 60
        layout stamp, book mode
        retention, restore, league sidecar
      league 49
        a failed snapshot is undone; evict after success
        matchmaking, promotion triggers
        empty pool, zero and bad weights
      encoders 162
        registry, catalog, mlp pass-through
        obs layout, tokenisation
        the contract every encoder meets
        transformer, lstm, MoE specifics
      tooling 57
        speed regression against a calibration loop
        lint enforced, comparison driver
        evaluate a checkpoint, export its weights
      observability 227
        logging, progress log, info dict
        activity metrics, episode record
        NAV conservation, book rendering
      probe 62
        targets, episode masking
        splits never shuffled
        unscoreable vs zero
        effective rank on a fixed corpus
        the one effective rank, cda-cbp's included
      algorithm menu 36
        ppo unchanged, appo and impala wired
        target network masked, settings checked
      hybrid-action sac 11
        masked sampling, one-hot actor gradients
        RLlib's continuous loss keys, settings split
      optimiser settings 4
        read once, for torch Adam and AdamGnT
      moved to packages 37
        old configs and checkpoints name cda-jepa or cda-cbp
      extensions 43
        found through entry points
        learner_order decides the wrapping
        nothing enabled changes nothing, nor is imported
        PPO loss replaceable, MoE and encoder terms kept
      checkpoint and layout contracts 36
        old pickled Learner classes load
        trunk outputs per encoder, extra heads declared
      visualize 32
        the loader and every chart script on synthetic runs
      packaging 6
        gymnasium.make, visualize importable
    Integration 140
      league wiring, 3 topologies
      real save and restore
      real progress.jsonl, live vf_explained_var guard
      real remote env runner
      champions inherit the encoder
      recurrent and MoE train end to end
      every encoder frozen and probed
      a real checkpoint restored, not re-initialised
      an extension trained and restored
      hybrid-action SAC trained and restored
```

---

## 1. Matching engine

### 1.1 `test_orderbook_new.py`

**Group A — component validation (`TestOrderComponents`)**

| Test | Verifies |
|---|---|
| `test_order_init` | `Order` parses a quote dict, casting every field to the right type (`Decimal` for price/quantity) |
| `test_order_list_append_remove` | FIFO time priority: first order is head *and* tail; a second becomes the new tail; `Order1.next` points at `Order2`; removing the head promotes `Order2` |
| `test_order_tree_insert_remove` | Prices map to `OrderList` objects, total volume increments on insert, and the price level is removed entirely when its last order leaves |

**Group B — trading logic (`TestOrderBookIntegration`)**

| Test | Verifies |
|---|---|
| `test_limit_order_placement` | A passive bid below every ask generates no trade and becomes the best bid |
| `test_limit_order_full_match` | An aggressive bid at 100 against a resting ask at 100 produces exactly one trade and empties the ask |
| `test_limit_order_partial_match` | A bid for 15 against a resting ask for 10 trades 10 and rests the remaining 5 on the bid side |
| `test_market_order_execution` | A market bid larger than the top level sweeps 100 then 101 |
| `test_cancel_order` | Cancelling by `order_id` returns that price level's volume to zero |
| `test_modify_order_quantity_decrease` | Reducing 10 → 5 updates book volume without losing priority |
| `test_modify_order_price_change` | Moving an order from 100 to 101 leaves `get_best_bid() == 101` — the order is correctly removed from one level and inserted into the other |

**Group C — invariants (`TestOrderBookInvariants`)**

| Test | Verifies |
|---|---|
| `test_empty_book_market_order` | A market order against an empty book returns zero trades instead of crashing |
| `test_order_id_uniqueness` | Every processed order gets a unique, incrementing ID |

### 1.2 Crossed-book invariant — `test_orderbook_crossed_book.py`

`test_modify_order_does_not_cross_book`:

1. Place an ask: limit, 10 @ 100, `S1`. Best ask = 100.
2. Place a bid: limit, 10 @ 90, `B1`. Best bid = 90, spread = 10. Capture the `order_id`.
3. **Modify the bid to 110 @ 10** — a price well above the best ask.
4. Read back `best_bid` and `best_ask`. If both exist, assert `best_bid < best_ask`.

Either the engine matches the crossing modification immediately, or it must at minimum refuse to
leave `best_bid >= best_ask` resting. A failure here means the matching engine corrupted market
state during modification — and the `log1p_spread_ticks` sentinel would stop being unambiguous.

### 1.4 Volume synchronization — `test_orderbook_volume_sync.py`

`test_partial_fill_volume_sync` verifies that `OrderTree`'s **cached** volume stays equal to the
**actual** sum of order volumes after a partial fill. A helper, `get_calculated_volume(side)`,
iterates `price_map` and sums every `OrderList` to produce ground truth.

1. Place an ask: limit, 10 @ 100. Assert `OrderTree.volume == 10` **and**
   `get_calculated_volume('ask') == 10`.
2. Place a bid: limit, 4 @ 100 — a marketable limit that partially fills the ask.
3. Assert `OrderTree.volume == 6` **and** `get_calculated_volume('ask') == 6`.

If the cached figure stays at 10, the cache has desynchronized from reality.

---

## 2. Accounting

### 2.1 `test_accounting.py` (13 tests)

Concepts under test are described in [04_accounting.md](04_accounting.md). Starting NAV is 1000
in most scenarios.

| # | Test | Verifies |
|---|---|---|
| 1 | `test_limit_order_placement_hold` | A limit buy 1 @ 100 moves 100 from cash to hold, NAV unchanged at 1000. A limit **sell** 1 @ 102 does the same with 102 as margin — shorts are cash-collateralised |
| 2 | `test_limit_order_cancellation` | Cancelling returns cash to its original balance and hold to zero, long or short |
| 3 | `test_market_short_matching` | A market sell hitting a passive bid: the maker's hold releases, position becomes +1, value 100; the taker pays 100 margin, position −1, value 100. Both NAVs stay 1000 |
| 4 | `test_market_long_matching` | The mirror image — a market buy against a passive ask |
| 5 | `test_partial_fill` | A bids 2 @ 100 (200 held), B sells 1. One unit stays held (100), one becomes position value (100) |
| 6 | `test_mark_to_market_long` | Long 1 @ 100: price → 110 gives NAV 1010; price → 90 gives 990 |
| 7 | `test_mark_to_market_short` | Short 1 @ 100: price → 110 gives NAV 990; price → 90 gives 1010 |
| 8 | `test_insufficient_funds` | **Empty `pass`** — see §7 |
| 9 | `test_market_order_empty_book` | No accounting changes when a market order finds no liquidity |
| 10–13 | `test_position_flip_{long_to_short,short_to_long}_{aggressor,passive}` | Flipping closes one position and opens the other atomically. Long 1, sell 2 → the first unit closes the long (releasing capital), the second opens the short (locking capital). `net_position` moves +1 → −1 (or the reverse) with cash and NAV preserved |

### 2.2 `test_cash_check.py` (20 tests)

Covers `Trader._order_approved` specifically ([04_accounting.md](04_accounting.md) §3). In the
first class a trader is initialised with only $100.

| Test | Verifies |
|---|---|
| `test_limit_buy_insufficient_cash` | A limit buy is blocked when `cash < size × price` |
| `test_limit_buy_sufficient_cash` | The same order is approved when cash suffices |
| `test_market_buy_insufficient_cash` | Market buys are gated too, using an estimated price |
| `test_cover_short_no_cash` | Covering an existing short needs **no** cash — `opening_size` is 0 |
| `test_sell_long_no_cash` | Selling out of an existing long likewise needs no cash |
| `test_position_flip_insufficient_cash` | On a flip, only the *opening* portion beyond flattening is cash-checked |
| `test_price_estimation_fallback_to_tape` | With no opposite-side quote, the market-order price estimate falls back to the last tape price |

`TestCancelAndModifyNeverTrapCash` (7 tests) starts a trader with every unit of its 1,000 cash
escrowed in one bid, the state S2-13 is about:

| Test | Verifies |
|---|---|
| `test_cancel_with_zero_free_cash_is_approved` | The cancel reaches the book and the escrow returns to cash; `num_rejected_step` stays 0 |
| `test_cancel_ignores_its_own_size_and_price` | A cancel with a 10⁶ size is not cash-checked |
| `test_shrinking_modify_with_zero_free_cash_is_approved` | 10 → 5 at the same price is approved and re-escrowed at 500 |
| `test_repricing_modify_spends_the_released_escrow` | 10 @ 100 → 10 @ 90 passes on `0 cash + 1000 released` |
| `test_modify_beyond_cash_plus_released_is_still_refused` | 10 @ 100 → 20 @ 100 is refused and the original order is untouched |
| `test_limit_upsert_at_same_price_spends_the_released_escrow` | A limit at an occupied own price upserts rather than being refused |
| `test_bankrupt_trader_still_cannot_act` | The `nav > 0` gate stays ahead of the cancel shortcut |

`TestClosingEscrowIsSpendable` (5 tests) is S1-5's tail: a trader long 10 with its exit ask
resting and no free cash may still open a bid backed by that ask's escrow; only the portion of a
resting ask that actually closes counts (30 resting against a long of 10 backs 1,000, not 3,000);
a flat trader has none; the order a modify replaces is not counted twice; and when both orders
fill against a real counterparty the two NAVs still sum to what they started at.

### 2.2.2 `test_unmatched_actions.py` (15 tests)

[29](29_fixed_issues.md#s4--minor) S4-14's other half. At the `Trader`: a cancel or modify
with nothing resting, or at the wrong price, increments `num_unmatched_step`; matched actions and
ordinary new limits do not; `reset_acc` clears it. Through the env: the field is in `info` as an
`int`, is per step, and has a column in the episode record.

### 2.4 The own book and the order slot — `test_own_book_obs.py` (10), `test_order_slot.py` (17), `test_dead_action_penalty.py` (3), `test_layout_version.py` (16)

[29](29_fixed_issues.md#s3-24--modify-and-cancel-cannot-be-aimed-so-they-are-mostly-dead-actions-verified-fixed) S3-24 and S4-19. `test_own_book_obs.py`: the private
block's layout (`private_fields`, 41 at depth 10, own book at offset 9, the action mask last); the
env declares the 305 width of its `levels` config; the own book is empty at reset; an own bid at the touch shows to its owner only, at the
public book's scale; an own ask is negative and equals the public ask size when alone; two agents
at different levels each see their own at its level; orders past the shown depth are in the count
only, which saturates at the cap; a cancel clears it; the dead-action flag is set on the step of
a miss and only then. `test_order_slot.py`: cancel slot 1 is the touch, slot 3 the deepest, slot 0
every own order on the side and nobody else's, a slot past the count clamps, an empty side is the
only miss, asks count from the touch too, oldest first within a level, a cancel releases exactly
its order's escrow; modify slot 0 is the oldest, slot k moves the k-th, the cash check counts the
slotted order's release; the head is in the action space with `max_own_orders + 1` codes, an
absent slot decodes as 0, the env routes it on a fractional tick, and a random-play cancel hit
rate above 25% (it was 7%). `test_dead_action_penalty.py`: the sixth term exists, is zero and
bit-for-bit neutral by default, charges per miss when set, and is forwarded by `TrainConfig`.
`test_layout_version.py`: the stamp, the pass, the refusals by version and by field (including a checkpoint from the
`size_mean`/`size_sigma` heads, action layouts v2 and v3), and that `_write_league_state` writes it.

### 2.5 `test_orderbook_properties.py` (4 Hypothesis tests)

The invariants §8 had listed as untested for three passes, asserted for *any* order sequence.
`TestBookInvariants` drives 60-order sequences of limit, market, modify and cancel from three
traders through `Trader.place_order` into one `OrderBook` and, after every order, walks both
trees: `num_orders`, `depth` and `volume` against the walk, every level's list length and volume,
timestamps ascending within a level, no locked or crossed book, every trade on the tape positive.
Two further properties: each trader's `cash_on_hold` equals the notional of its own resting
orders, and positions net to zero across traders. `TestEnvInvariants` steps the whole env with
random actions under a Hypothesis-chosen seed at ticks {1, 0.5, 0.1}: NAV conservation **exactly**
(`==`; S3-23), `cash + cash_on_hold >= 0`, every price-map key on the grid, every `info["NAV"]`
parsing back to the ledger exactly, finite rewards. Its first run found S3-23 and the modify
timestamp defect ([16](16_verification_log.md) §16.18).

### 2.7 `test_overdraw.py` (32 tests)

[29](29_fixed_issues.md#s2-14--a-market-order-is-cash-checked-at-the-touch-but-pays-every-level-it-sweeps-verified-fixed) S2-14, [04](04_accounting.md) §3, [06](06_action_space.md)
§8.2. A market order is priced by walking the book: the old documented case (cash 1,000, buy 10
against 1 @ 100 and 9 @ 200) is refused, the exact cost is approved and a unit less is not, a sweep
that stays at the touch costs the touch, a thin book costs only what fills, the trader's own
resting orders are skipped, and only the opening part of a flip is charged. Under batch clearing,
through `_clear_batch_and_settle`: a market buy that would clear at 110 against a 100 estimate sits
out and is counted as rejected (and fills when the cash is there), dropping it re-clears the rest
at their own price, a limit sell opening a short that would clear above its limit lapses as rejected
rather than resting under a bid, a limit bid left over by a resting ask that sat out lapses instead
of crossing it (and the next batch still clears), and a resting ask that cannot cover a better fill
stays put (or gets it, with the cash). S2-15 adds the loss a cover realises: a short squeezed past its
collateral (bought at 10, worth `2 × 100 − 10 × 30 = −100` at 30) cannot be covered, whole or as part
of a flip, without the cash for that loss on top of what the flip opens; a partial cover, a short not
past its collateral and a long reserve nothing; and under batch a market cover is checked at the
clearing price. A resting bid that would cover keeps its loss from later orders, a cover in two pieces
realises the same loss as one, and the queue-time and clearing-time checks agree at the boundary with
fees on. Last, random play at 3,000 cash on seeds that overdrew before the fix: with fees off
and at 100 bps, under both clearings, no trader has `cash + cash_on_hold` below zero and the book is
never crossed.

### 2.6 `test_fees.py` (55 tests)

[29](29_fixed_issues.md#s2-3--transaction-cost-proxies-are-10⁵-too-small-verified-fixed) S2-3, [04](04_accounting.md) §9. At the account: the shipped
rates are 0; the taker pays `taker_fee_bps` and the maker `maker_fee_bps` of the notional, exactly;
the fee comes out of NAV; a negative maker rate is a rebate; a self-trade and a forced transfer
(`fee_role="none"`) pay nothing; `reset_acc` clears what was paid and keeps the rates. At the cash
check: a fee is reserved on top of the notional, so cash cannot be overdrawn. Through the env: the
rates reach every account; money is conserved as `sum(NAV) + fees_collected` through random play
under sequential and batch clearing and through a liquidation run; a bad rate (negative taker, a
rebate larger than the taker fee, `None`, a boolean, NaN) is a `ValueError` naming the key;
`TrainConfig` carries both keys; a rate past 1,000 bps is refused. A resting order owes its maker fee
to later orders, so a second order may not spend it and cash stays whole when everything fills,
under random play too. And the callback's episode-end check counts the fees, so a NAV shortfall
they explain is conserved and one they do not is still a violation; where it cannot read the
accounts and fees are on, it skips the check and counts the episode as unchecked, a state of its own
rather than a pass. `Account` and `Trader` refuse a bad schedule themselves (not a number, NaN, a
boolean, past the cap, a negative taker rate, a rebate larger than the taker fee), since they are
built directly as well as by the env.

### 2.2.1 `test_tick_grid.py` (18 tests)

[29](29_fixed_issues.md#s3-4--the-order-books-tick_size-is-inert-verified-fixed) S3-4's float-grid caveat, which turned out not to be a
caveat. `TestSetPriceIsOnTheGrid` asserts that `_set_price` lands on the `tick_size` grid for every
level and offset, on both sides, for ticks {1, 0.5, 0.1, 0.05, 0.01, 0.3, 0.0001} — both the ghost
path and, with orders resting, the level path — and that `agg_LOB_raw` holds prices exactly
(float64). `TestFractionalTickBookStaysConsistent` runs a bare env at `tick_size` 0.1: re-quoting
the same level five times leaves one order at one level, a cancel at a fractional price finds and
removes its order with the escrow returned, and sixty steps of random play conserve NAV exactly
with every price-map key on the grid.

### 2.3 `test_modify_order.py` (6 tests)

Mathematically verifies all six modify-order accounting scenarios — price cross, price move,
quantity increase, quantity decrease, and the two cross-plus-quantity combinations — for both the
initiator and the counter-party, asserting exact `cash`, `cash_on_hold` and `net_position` after
each. The scenario table with expected figures is in
[03_matching_engine.md](03_matching_engine.md) §3.4.

---

## 3. Action space

### `test_new_action_space.py` (20 tests)

| Test | Verifies |
|---|---|
| `test_initial_price_integrity` | Across repeated resets, `last_price` is a `float` (Gym compatibility), is a whole number so ghost levels start on tick boundaries, and falls inside the configured `[min, max]` range |
| `test_bid_ghost_pricing` | With an empty book, sweeping `price` 0–9 with `price_offset=1` (join) gives `Anchor − (index + 1) × tick` |
| `test_ask_ghost_pricing` | The symmetric case: `Anchor + (index + 1) × tick` |
| `test_price_offsets_bid` | With `last_price` pinned, passive is 1 tick **lower** than the ghost level (98 vs 99), join matches exactly (99), aggressive is 1 tick **higher** (100) |
| `test_price_offsets_ask` | Passive is 1 tick **higher** (102 vs 101), join matches (101), aggressive is 1 tick **lower** (100) — validating the inverted sense of aggression on the sell side |
| `test_market_order_mapping` | A market category submitted with a deliberately "dirty" price level 9 and offset 0 still produces `type: 'market'` and `price: -1.0` |
| `test_trading_updates_anchor` | With `last_price` set to 100, an aggressive sell limit at 100 followed by a market buy updates `env.last_price` to the actual trade price on `LOB.tape` |
| `test_neutral_action` | `category: 0` leaves `env.LOB_actions` empty — neutral agents are filtered out before any price calculation or matching |
| `TestSizeHead::test_there_is_one_size_head_in_zero_to_one` | The Dict has `size` on `Box(0, 1)` and no `size_mean` or `size_sigma` (S3-1, S3-2) |
| `TestSizeHead::test_every_point_of_the_range_is_a_different_size` | For market and limit orders, eleven values across the range give eleven different sizes, so no part of the range is dead |
| `TestSizeHead::test_the_same_action_gives_the_same_size_whatever_the_env_seed` | Eight env seeds, one action, one size: the env draws nothing (S3-3) |
| `TestSizeHead::test_the_size_is_the_fraction_times_the_multiplier_plus_the_minimum` | `rint(size * mul) + min_size`, with the market and the limit multiplier |
| `TestSizeHead::test_the_largest_reachable_order_is_exposed` | `env.mkt_order_max` and `env.limit_order_max` equal the contracts `size_high` gives a market and a limit order, below the configured maxima: 5 and 11 at cda_rsi's panel settings, and at the defaults (#435) |
| `TestSizeHead::test_a_value_outside_the_range_is_clipped_not_folded` | -0.7 gives the size of 0.0 and 9.0 the size of 1.0, not the size of 0.7 |
| `TestSizeHead::test_a_sampled_size_is_in_the_range` | 200 samples from the space lie in [0, 1] |
| `TestSizeHead::test_a_negative_lower_bound_is_refused` | `size_low < 0` raises, naming the key |

Modify and cancel accounting (categories 3, 4, 7, 8) is verified separately in
`test_modify_order.py`.

---

## 4. Observation

### 4.1 `test_obs_normalization.py` (12 tests)

**Group 1 — `agg_LOB_raw`**

| Test | Verifies |
|---|---|
| `test_agg_LOB_raw_exists_after_reset` | The attribute exists, is an `ndarray`, and has shape `(BOOK_DIM,)` after `reset()`. Without it `_set_price()` would silently fall back to normalized values and place orders at wildly wrong prices |
| `test_agg_LOB_raw_updated_after_step` | It refreshes after an order changes the book |

**Group 2 — sign preservation**

| Test | Verifies |
|---|---|
| `test_obs_signs_empty_book` | An empty book yields an all-zero **book block** with no NaN |
| `test_bid_obs_non_negative_with_orders` | After 4 bid orders, `snapshot[0:10]` and `snapshot[10:20]` are all `>= 0` |
| `test_ask_obs_non_negative_with_orders` | After 4 ask orders, `snapshot[20:30]` and `snapshot[30:40]` are all `>= 0` — the side is the block, not a sign (S4-17; before 2026-09-18 this test asserted `<= 0` and caught a dropped negation) |

**Group 3 — midpoint correctness**

| Test | Verifies |
|---|---|
| `test_midpoint_price_normalization_correctness` | With `last_price` pinned to 100, a bid at 99 and an ask at 101 give `M = 100`. Level-1 bid = `(100 − 99)/100 = 0.01`; level-1 ask = `−((101 − 100)/100) = −0.01` |
| `test_level1_bid_ask_symmetric_distance` | Same book: `\|norm_bid[0]\| == \|norm_ask[0]\|` |

**Group 4 — volume**

| Test | Verifies |
|---|---|
| `test_volume_normalization_sqrt` | `snapshot[10] == +sqrt(raw_bid_size)` and `snapshot[30] == −sqrt(raw_ask_size)`, read back against `agg_LOB_raw` |

**Group 5 — division-by-zero safety**

| Test | Verifies |
|---|---|
| `test_empty_book_uses_last_price_anchor` | With an empty book and `last_price = 50.0`, no NaN or Inf appears; the `np.where` mask prevents division on empty levels |
| `test_zero_last_price_fallback` | With a corrupted `last_price = 0.0`, `M` clamps to `100.0` and no NaN or Inf appears |

**Group 6 — action unnormalization**

| Test | Verifies |
|---|---|
| `test_action_price_from_populated_book_is_raw` | With a bid resting at 99, selecting level 0 (join) resolves to `agg_LOB_raw[0]` = 99, **not** the normalized 0.01 |
| `test_action_price_is_positive` | Over 10 random multi-agent steps, every resolved non-market price is strictly positive |

### 4.2 `test_observation_history.py` (6 tests)

Shape across `n_hist` values, including the default 4, moved to
`test_obs_market_features.py::test_observation_shape_across_n_hist`; the MRO health check —
asserting `mkt_size_mul` is initialised, which it is not if `Action_Helper.__init__` aborts
mid-body — moved to `test_config_wiring.py`. What is left here is the stacking behaviour and the
shared/private split.

| Test | Verifies |
|---|---|
| `test_reset_padding_identical_copies` | All *N* segments after reset are identical copies of *O₀* — no zero-padding artefacts |
| `test_sliding_window_updates` | After each `step()`, the last *book* frame matches the newest snapshot and the total shape is unchanged |
| `test_the_book_prefix_is_shared_across_agents` | The public book is public — every agent sees the same one |
| `test_agents_see_distinct_private_state` | After trading, no two agents have the same private tail |
| `test_the_private_block_is_the_declared_width` | `PRIVATE_FIELDS` and `private_dim` agree, and the observation is `n_hist × SNAPSHOT_DIM + PRIVATE_DIM` |
| `test_the_private_block_is_bounded_and_finite` | It shares a `tanh` MLP with the book, so an unbounded field would saturate it (S2-2) |

> The two tests above split one claim: the book prefix is shared by every agent and the private
> tail is not. They replace a test that asserted the whole vector was identical, which was S1-2
> ([29](29_fixed_issues.md#s1-2--observation-contains-no-private-state-verified-fixed)).

> **`test_sliding_window_updates` is the one that would have caught the slicing trap.** The newest
> frame no longer ends where the vector does, so it indexes `book_dim - SNAPSHOT_DIM : book_dim`.
> Slicing off the end returns the private block plus a truncated snapshot — right shape, every
> field misaligned.

### 4.3 `test_obs_market_features.py` (18 tests)

Covers the two market-level scalars ([05_observation_space.md](05_observation_space.md) §3):

- Constant arithmetic: `SNAPSHOT_DIM == BOOK_DIM + EXTRA_DIM`.
- Observation shape across `n_hist ∈ {1, 2, 4, 6, 10}`.
- `agg_LOB_raw` stays `(BOOK_DIM,)` before and after book changes
  (`test_agg_LOB_raw_still_book_sized`).
- `log_mid` correctness for two-sided, bid-only, ask-only and empty books, plus the non-positive
  `last_price` fallback to 100.0.
- `log1p_spread_ticks` correctness on a known two-sided book, the 1-tick floor, and monotonicity
  across widening spreads.
- The sentinel is exactly `0.0` for one-sided and empty books, and every real spread is
  `>= log1p(1)`, so the sentinel is separable.
- Both scalars appear in **every** frame of the stack, not just the last.
- Existing block slicing and sign conventions are unaffected.
- No NaN or Inf across a random multi-agent rollout.

These tests build books by inserting directly via `env.LOB.process_order(...)` at known prices
rather than going through the action pipeline, so expected values are exact rather than dependent
on stochastic size sampling.

---

## 5. Reward

### `test_reward_logic.py` (8 tests)

| Test | Verifies |
|---|---|
| `test_max_nav_high_water_mark` | The peak NAV is maintained correctly through gains and losses |
| `test_trade_and_passive_counters` | Aggressive versus passive fills are counted separately |
| `test_reward_formula_components` | The full multi-factor formula against a known scenario |
| `test_asymmetric_loss_reward` | Losses are penalised more heavily than equivalent gains |

The suite instantiates a bare `RewardModel()` with a `MockTrader`. The reward is a composed object
(issue #152) that takes its inputs explicitly, so that is all it needs.

---

## 6. Training and league

### 6.1 Unit level

`test_probabilistic_mapping.py` (matchmaking distribution) and `test_nav_callback.py`
(episode-end NAV conservation: raising by default, the tolerance, the metric, and the non-strict
path) are described in [08_self_play_league.md](08_self_play_league.md) §9.

Note `test_probabilistic_mapping.py` is a bare module-level function rather than a class — it was
already pytest-native before the rest of the suite was converted, and needed no changes. It
collects the same way as everything else under `pytest`, but — like every file in this suite now
— running it directly (`python test_probabilistic_mapping.py`, or `%run` from a notebook) does
nothing, since there is no `unittest.main()` call left anywhere to trigger execution. See §0.

### 6.1.1 `test_checkpointing.py` — 13 classes, 58 tests

What survives a save/restore, and what a restore is allowed to change. RLlib's loader and the
env build are stubbed, so these run in seconds; the same behaviours were also exercised against
real checkpoints in [16 §16.8.1](16_verification_log.md). The stubbing is what §6.2.1 exists to
complete: nothing here touches RLlib's own serialisation.

| Class | What it pins |
|---|---|
| `TestCheckpointDiscovery` | Saves are ordered oldest-first; `iter_N.tmp` (an interrupted save) and non-checkpoint directories are skipped; a checkpoint in the old single-directory layout is still found, and sorts oldest |
| `TestRetention` | Each save is its own directory; `chkpt_keep` prunes the **least recently written**; `<= 0` keeps all; a stale higher-numbered save from an earlier run never prunes a fresh one (S3-17); the old-layout checkpoint is never pruned; the save is staged then renamed; re-saving an iteration replaces it, and a re-save that fails keeps the old one (#390) |
| `TestLeagueSidecar` | `league_state.json` is written beside every checkpoint; `algo_callback` finds the live instance |
| `TestPythonVersionStamp` | Every save records the writing interpreter; another minor is refused naming both; an unstamped sidecar warns and loads; `build_algo` refuses before RLlib's loader is called (#367) |
| `TestLeagueStateReconciliation` | Agreement repairs nothing; a callback that lost its history is rebuilt from the sidecar; a champion with no module is dropped; a module with no champion entry is adopted; the ID counter never goes backwards |
| `TestRestoredConfigCheck` | Identical configs say nothing; ignored edits are reported; a shape-changing or unrestorable edit is fatal and names the keys |
| `TestRestoreCandidates` | `restore_path` null means every checkpoint; a path narrows it to that one; not restoring ignores the tree; a path without `is_restore` raises; a path that is not a checkpoint raises and lists the ones that are, newest first |
| `TestCommandLine` | `--from-checkpoint` implies `--restore`; `--restore` alone leaves the path unset |
| `TestForeignCheckpoints` | A fresh run names the checkpoints it found and did not write, newest first, and deletes none of them; a restoring run is not warned; `build_algo` warns on the scratch path |
| `TestRestoreSelection` | The newest checkpoint is picked; an unreadable one falls back to the previous; a **pinned** one raises instead of falling back; the **algorithm's own** callback is returned, not the fresh one; a refused restore and `init_weights_from` that does not fit both stop the built algorithm (#391); no checkpoint starts from scratch |
| `TestIterationAccounting` | `num_iters` is a target, not an amount; `num_iters_is_delta` counts from the restore point; a completed run trains nothing; checkpoints land on true iteration numbers; the final save is not duplicated |
| `TestTrainReturnsTheLastResult` | `train()` returns the final iteration's result beside the algo, so inspecting the league costs no extra `algo.train()`; a run with nothing to do returns an empty one |
| `TestEmptyIterationIsReported` | An iteration whose result has no `env_runners` block trained on no samples and warns, naming `sample_timeout_s` and the batch; silent when `num_env_runners=0`, where there is no timeout to miss |

Two of these encode bugs that were live in the codebase rather than hypothetical:

- **`test_counter_never_goes_backwards`** — the monotonic champion ID counter lives on the
  cloudpickled callback. If it restarts, `add_module` re-mints `champion_1` over a champion that
  is already playing.
- **`test_returns_the_algorithms_own_callback`** — S3-8. Training was never affected, which is
  what made it survive: only code *inspecting* the returned league saw the empty one.

### 6.2 `integration/test_league_wiring.py` — 3 classes, 13 tests

The module docstring names the three real bugs the suite exists to prevent:

1. Baseline opponents declared as `PolicySpec(RandomPolicy, ...)` built as
   `DefaultPPOTorchRLModule` instead.
2. Champion snapshots getting their trained weights written into the LearnerGroup but never
   synced to the EnvRunners.
3. The champion trigger reading old-API-stack metric keys that no longer exist.

| Class | Topology | Covers |
|---|---|---|
| `TestLeagueWiring` | local (0/0) | Module classes, `policies_to_train` exclusion, champion creation, weight equality, mapping-fn draws, metric keys |
| `TestLeagueWiringRemoteEnvRunners` | `num_env_runners=1` | Module presence on the remote actor, weight equality across the process boundary, `config.policy_mapping_fn` draw distribution |
| `TestLeagueWiringRemoteLearner` | `num_learners=1` | Champion snapshotting through `learner_group.get_state` rather than `_learner` |

Both remote classes **guard their own premise** — `test_sampling_actually_happens_remotely`
asserts `num_healthy_remote_workers() == 1`, and `test_learner_group_is_actually_remote` asserts
`not learner_group.is_local`. Without those, a silently-degraded remote setup would make every
other assertion pass vacuously over an empty list. That is a level of test discipline most
codebases lack.

The remote probe is also written with real care: the nested closure in
`TestLeagueWiringRemoteEnvRunners.setUpClass` carries a comment explaining both pickling traps —
closing over `cls`, and module-level helpers being pickled by reference into a worker that cannot
import `test_league_wiring`.

These tests build real `Algorithm`s and run real training iterations, so they take minutes.

### 6.2.1 `integration/test_checkpoint_roundtrip.py` — 1 class, 7 tests

`test_checkpointing.py` (§6.1.1) pins the driver logic around checkpointing against a `FakeAlgo`
whose `save()` writes a one-key marker file and whose loader is monkeypatched out. That left the
thing checkpoints exist for untested: whether a restored run resumes with its learned weights or
quietly starts over from a random initialisation. This module does **one real save and one real
restore** through `save_checkpoint` and `build_algo`, on a PPO sized for speed (~26s).

| Test | What it pins |
|---|---|
| `test_the_checkpoint_is_where_the_driver_expects_it` | The save lands at `chkpt/iter_NNNNN` with its `league_state.json` sidecar |
| `test_trained_weights_survive` | Every LearnerGroup parameter of `policy_0` is bit-identical after the restore |
| `test_the_champion_module_comes_back_and_acts_the_same` | The champion is present **on the EnvRunner** with the acting weights it was saved with — a champion restored only into the LearnerGroup leaves the league matchmaking against a random network |
| `test_league_bookkeeping_comes_back` | The returned callback is the algorithm's own; champion history, pool membership and the monotonic ID counter all survive |
| `test_iteration_count_comes_back` | `num_iters`-as-a-target depends on this |
| `test_optimizer_betas_are_plain_floats` | `_fix_checkpoint_optimizer_betas` — stubbed out everywhere else in the suite, so this is its only execution |
| `test_the_restored_algorithm_trains_further` | The resumed run takes another gradient step, gets an `env_runners` block, and moves its weights |

Two things this suite had to get right, and which are worth preserving in any edit:

- **Weights are compared on the LearnerGroup, not the EnvRunner.** RLlib syncs only the acting
  path to runners, so a runner's `critic_encoder` and `vf.*` tensors sit at their initial values
  even in a run that never restarts. The first draft compared runner state and "failed" against a
  perfectly good checkpoint. `_acting_only()` names the subset a runner does keep current, and the
  champion test uses it.
- **The iteration under test creates a champion of its own**, so the assertions record whatever
  champion IDs exist at save time rather than a hardcoded `champion_1`.

Verified to fail for the right reason: flipping the restore to `is_restore=False` fails 5 of the
7, the two survivors being the ones that do not depend on the restore.

### 6.2.2 `integration/test_progress_and_vf.py` — 1 class, 6 tests

`test_progress_log.py` (§6.1) covers the `progress.jsonl` writer and the `vf_explained_var`
extraction against a `FakeAlgo` whose results are hand-built, which leaves the assumption
underneath both untested: that a *real* PPO iteration on this env produces a `learners` block
containing that key, and that a real result dict survives the JSON round trip. A rename in RLlib
would sail past every unit test and leave the run logging nothing. This trains a real PPO for
three iterations (~15s) and reads the file back.

| Test | What it pins |
|---|---|
| `test_one_line_per_iteration` | The file exists and `training_iteration` runs 1..N with no gaps |
| `test_a_real_result_survives_the_json_round_trip` | The nested `env_runners` and `learners` blocks are still *in* the line, not merely that it parses |
| `test_vf_explained_var_is_reported_for_every_trainable_module` | The key RLlib really emits, for exactly the modules in `policies_to_train` |
| `test_the_metric_is_finite` | A NaN is a diverged value loss |
| `test_the_critic_actually_explains_something` | **A live assertion** — `\|vf_explained_var\| >= 1e-3`. Guards S1-1; its history as an xfail is in [29](29_fixed_issues.md#10-622--the-critic-test-was-an-xfail) |
| `test_the_file_carries_it_too` | The on-disk record, not just the returned result, has the metric for every iteration |

The one thing worth preserving in any edit here is the assertion that is deliberately *absent*.
`!= 0.0` is the obvious guard against a critic that never received a gradient, and it is worthless
on this repository: while S1-1 was open a run reported values around 1e-5 — the signature
[17](17_changelog.md) §17.3 records as "0.0 to 1.8e-07" — and every one of them is nonzero, so it
would have passed on a critic that was entirely dead. Floating-point noise is not evidence of
learning, which is why the threshold is `1e-3` and not "nonzero". That threshold is now the guard
that stops [17](17_changelog.md) §29.1 silently regressing.

### 6.3 `test_runtime_profiles.py` — 28 tests

Covers [`config/runtime_profiles.json`](../config/runtime_profiles.json) and
[`train/runtime.py`](../gym_continuousDoubleAuction/train/runtime.py), the pair that lets
`CDA_train.ipynb` run unchanged on Colab and in the docker image
([18_configuration.md](18_configuration.md) §8). Four groups:

| Group | Asserts |
|---|---|
| `TestHardwareProfiles` | Exactly the two sets `gpu` / `cpu` exist; both stay inside the stated bounds (≤2 CPUs, ≤1 GPU, ≥1 CPU); the gpu set asks for a GPU and the cpu set does not; every override names a real `TrainConfig` field, and one that does not raises |
| `TestResolution` | The `USE_GPU` toggle in all three states; `$CDA_PLATFORM` / `$CDA_USE_GPU` pinning; an unknown platform raising by name; `ray_init_common` merging; a platform missing a required key raising |
| `TestApply` | Profile fields land on the `TrainConfig`; output roots are applied and `null` ones are not; `episode_data_dir=None` is never re-enabled by a root |
| `TestEnvVars` | `apply_env_vars()` exports the configured names, and an already-exported value wins |

Two of these are the ones that would actually catch a regression:

- **`test_env_runners_fit_the_cpu_budget`** — asserts
  `num_env_runners × num_cpus_per_env_runner ≤ ray_init.num_cpus` for both sets. Env runners are
  Ray actors: ask for more CPUs than `ray.init()` was given and they sit **pending forever**
  rather than failing, which reads as a hang with no error.
- **`test_training_values_are_untouched`** — asserts a profile moves no field that changes the
  learning problem (agent counts, batch sizes, `lr`, reward coefficients, `seed`). This is the
  property that makes a Colab run and a docker run comparable; without it, "runs anywhere" would
  quietly mean "trains differently anywhere".

Both fixtures monkeypatch `runtime.cuda_available`, so the suite tests both hardware paths on a
machine with no GPU — and gives the same result on one with a GPU.

---

### 6.4 Selectable encoders

Three files, added with the `encoder` group ([18](18_configuration.md) §5.4). What makes them
worth reading is the shape of the problem: the shipped default, `mlp`, is a **pass-through** that
touches none of the new code, so it can pass while every line of the custom path is broken. The
suite is built around that gap.

### 6.4.1 `test_encoder_registry.py` — 36 tests

The seam itself, not the architectures.

| Group | Pins |
|---|---|
| Registry | `mlp` is selectable but not registered; an unknown `encoder_type` raises naming the alternatives; `_passthrough` is buildable yet refused from config |
| `ObsLayout` | The `(time, level, field)` grid derives from the declared observation space; a space that is not a whole number of snapshots raises; a non-flat space raises |
| Tokenisation | All three tokenisations match their declared shape; `time` is a pure reshape that loses nothing; a level token really is that level's four fields — which is what pins the field-major transpose the right way round; the market scalars ride on their own global token |
| `mlp` pass-through | No `catalog_class`, a plain `DefaultModelConfig`, and a spec equal to `default_model_config()` — the compatibility guarantee for every checkpoint written before encoders existed |
| Review regressions | Token width fits both kinds of token, so a fifth market scalar is not silently dropped; an `mlp` spec block is validated rather than ignored; `model_config_get` has one definition |

**`_passthrough` is the load-bearing idea here.** It is a registered *test fixture* — an encoder
too simple to be the cause of a failure — that `validate_encoder_type` refuses from a config file
but `known_encoder_type` allows a test to build. It exists solely to travel the whole custom route
(`CDAModelConfig` → `CDACatalog` → `build_encoder_config` → `ActorCriticEncoderConfig` → the stock
pi/vf heads) so that route is covered without shipping an architecture nobody asked for.

### 6.4.2 `test_encoder_architectures.py` — 7 classes, 111 tests

`TestEveryEncoder` is parametrised over **every registered encoder**, so a new one is covered the
moment it is registered rather than when someone remembers to write its tests. What it pins is the
contract the rest of RLlib depends on:

| Test | Why it exists |
|---|---|
| `test_produces_usable_policy_and_value_outputs` | Real spaces, finite outputs; a recurrent module emits one value per timestep, not per row |
| `test_state_out_is_emitted_only_when_stateful` | A stateless encoder must not pretend to carry state, and a recurrent one must |
| `test_state_round_trips` | Checkpointing and champion snapshots both depend on it |
| `test_vf_share_layers_is_honoured` | `compute_values` reaches for `encoder.critic_encoder`; an encoder that lost it would silently recompute the shared path |
| `test_non_inference_attributes_contract` | The inference-only optimisation strips by *name*; a hand-rolled wrapper would break it silently rather than fail |
| `test_eval_forward_is_deterministic` | PPO's ratio compares a rollout log-prob against a recomputed one — a live dropout shows up as noise in the gradient, not as an error |
| `test_gradients_reach_the_encoder` | An encoder detached from the loss trains as a constant and reports nothing |

`sample_batch` builds `(B, T, obs)` with a `STATE_IN` tree for a stateful module and `(B, obs)`
otherwise. Without that the harness could not cover a recurrent encoder at all — it would just
fail on shape.

The per-architecture classes then cover what is specific: `TestTransformer` (every tokenisation
and pooling, the mandatory input LayerNorm, `d_model` divisibility, a misspelled knob raising),
`TestPositionalIndex` (that `positional_index` and `tokenize` *agree* on what token *i* is — a
mismatch would give every token the wrong position, silently), `TestLSTM` (statefulness, the
stateful wrapper, `inference_only` forced off, separate actor/critic states, and that memory
actually carries — an LSTM wired so `STATE_IN` never reached it would still train and simply have
no memory), `TestMoETransformer` (the auxiliary loss reaching `fwd_out` and carrying gradient,
routing fractions summing to `top_k`, stats cleared when taken, and that the term does not scale
with `num_layers` or `vf_share_layers`), and `TestCommonSpecKeys`.

### 6.4.3 `integration/test_encoder_wiring.py` — 7 classes, 35 tests

The claims that only hold once a real `Algorithm` exists.

| Class | Covers |
|---|---|
| `TestChampionsInheritTheEncoder` | `RLModuleSpec.from_module` clones the module class, catalog and model config, so a league running a custom encoder does not quietly fill with stock-MLP champions |
| `TestRestoreCannotChangeTheEncoder` | `encoder_type` / `encoder_spec` are structural, so changing one alongside `is_restore` is a hard error — and an *unchanged* one still restores cleanly |
| `TestRecurrentEncoderTrainsEndToEnd` | Sampling, the env steps and the learner update all survive a stateful module |
| `TestMoEAuxLossReachesTheOptimiser` | The load-balancing term is computed three layers from the loss; every link is invisible from either end |
| `TestCustomEncoderCheckpointRoundTrip` | A real save and `from_checkpoint`, which `get_state`/`set_state` cannot show because it never leaves the process |

`TestTheBuiltInEncodersNeedNoClassesOfTheirOwn` pins that every encoder shipped here resolves to
the default module and Learner classes, and `TestTheNextObsConnectorIsConditional` that none asks
for `Columns.NEXT_OBS`. The JEPA classes that used to sit here moved with the encoder to
[cda-jepa](../packages/cda_jepa/)'s `tests/test_wiring.py`.

Two of these were written *because* the unit tests could not have caught what they found.
`test_the_fingerprint_survives_a_champion_snapshot` pins a live bug: `add_module` normalises every
`model_config` to a plain dict, so a `getattr`-based read reported the `mlp` default from the first
champion onward — silently disabling the structural restore check for the rest of the run, on the
normal path, since every real run creates champions. And the recurrent class exists because
selecting `lstm` broke the **info dict** — `_plain` could not handle the 0-d arrays the
time-dimension connectors produce, so every env step failed nowhere near the model.

---

### 6.5 The probe harness

Two files, added with `train/probe/` ([23](23_probe_harness.md)). The harness produces *numbers
people will cite*, so what these pin is not that it runs but the handful of properties that decide
whether its numbers mean anything.

#### 6.5.1 `test_probe.py` — 62 tests

Runs on synthetic observations built by hand, not on env rollouts: the arithmetic is the subject,
and a target checked against the same expression that computes it checks nothing.

| Area | What it pins |
|---|---|
| Snapshot readers | `snapshots` is the *newest* frame of the stack; `depth_imbalance` uses the `+sqrt(V)` / `-sqrt(V)` sign convention rather than working around it (a balanced book is exactly 0, a one-sided one exactly ±1); an empty book is neutral, not a sentinel |
| Targets | `mid_return` is the `log_mid` difference; `realized_vol` of a constant drift is exactly zero and refuses `horizon` 1; every registered target builds and is finite |
| `horizon_mask` | **Never crosses an episode boundary.** A return read across a reset is a jump between unrelated random price anchors — the largest "signal" in the corpus and entirely artificial |
| Splits | No episode appears in two splits; the fallback below three episodes is contiguous; **no split is ever shuffled**; the three partition the rows |
| Metrics | R² of the mean predictor is 0 and of a constant target is 0 (not 1); balanced accuracy of a constant predictor is 0.5 — the reason it is balanced, since `two_sided` is true in almost every step |
| `fit_and_score` | A linearly readable target scores > 0.99; pure noise does **not** score hugely negative, because the alpha grid reaches far enough to decline the overfit; a single-class or constant target is *unscoreable* rather than a floor value; the intercept is not penalised |
| Report | Every feature set is scored on identical rows with an identical split; a misaligned set raises; a target below its `min_horizon` is skipped, not fatal; a tie names no winner |
| Effective rank | The one definition: cda-cbp's `cbp_batch_effective_rank` calls it rather than keeping a torch copy, so it takes a tensor (one that requires grad included) and, with `too_few_rows=nan`, returns NaN rather than 0 for fewer than two rows |
| Parquet | One row per `(episode, step)` by default, and `per_agent=True` keeps them all. The rows at one step are **no longer identical** — §4.2 gave each agent its own private tail — so the default now *drops* N-1 agents' private state rather than dropping duplicates, and the tests pin both halves of that. See [17](17_changelog.md) §34.5 |

The two most load-bearing are `test_pure_noise_does_not_score_above_zero` and the row-selection
tests. Both pin the difference between a harness that reports representation quality and one that
reports overfitting while looking identical.

#### 6.5.2 `integration/test_probe_harness.py` — 25 tests

The parts that can only break where the harness meets the rest of the system.

| Class | Covers |
|---|---|
| `TestRolloutCorpus` | The stream is `max_step + 1` per episode (the reset observation is a real book state), matches the env's width, is seed-reproducible, and **the book is not empty** — a corpus of empty books scores every feature set at the floor and says nothing, which is exactly what `init_cash: 0` produces (S1-4) |
| `TestEveryEncoderIsProbeable` | Parametrised over every registered encoder: latents are one per observation and finite, **deterministic** (a live dropout makes the score irreproducible rather than wrong), and probing does not change a single weight |
| `TestStatefulEncodersSeeTheirEpisode` | The LSTM's latent moves along its episode and its state resets at every boundary — batched like a stateless encoder it would silently score a memory re-initialised at every row, which would look completely normal in the report |
| `TestCheckpointRestore` | A checkpoint is found in RLlib's layout, restores **its weights** rather than a fresh initialisation, and a missing module id raises naming what is there |
| `TestEndToEnd` | The matrix scores `raw` against a real encoder on identical rows and renders |

`test_restores_the_weights_not_a_fresh_initialisation` is the one worth reading. A re-initialised
encoder produces perfectly good latents and a perfectly plausible score — the report would simply
credit the run's training with its initialisation, and nothing would look wrong. The missing-module
test found a live bug while being written: the path resolver fell back to loading the checkpoint
*root* as a module, so a mistyped `--module-id` surfaced as a missing-file error about an internal
pickle instead of naming the modules that were there.

### 6.5.1 `test_probe.py::TestEffectiveRank` — 7 tests

The rank measurement the probe harness gained after the Learner's own turned out to be
confounded (cda-cbp's docs/continual_backprop.md §3.8). Rank-one and collapsed matrices score as
expected; degenerate inputs report **0** rather than 1, since an empty or all-zero matrix has no
directions at all; a corpus too short for the feature width is flagged rather than reported
straight, because rank is bounded by `min(rows, width)` and a short corpus caps every set at the
same number.

This is the only implementation: cda-cbp's `cbp_batch_effective_rank` calls it on its torch
activations with `too_few_rows=nan`, because there a `0.0` in a metric series would read as total
collapse. The `Effective rank` row of §6.5.1 pins both.

---

### 6.6 The extensions that moved out

Continual Backprop and the `jepa` encoder were built in until they moved to
[cda-cbp](../packages/cda_cbp/) and
[cda-jepa](../packages/cda_jepa/) ([30](30_extensions.md) §8–9), and their
tests moved with them; each package runs them against this repository. Their history, including
the bugs they found, is in [17](17_changelog.md) and [29](29_fixed_issues.md).

What stays here is what this repository promises the packages and the people who used them:

| File | Pins |
|---|---|
| `test_model_layout.py` (26) | Where each encoder's trunk ends and which heads read it, the contract CBP finds its layers through |
| `test_extensions.py::TestLearnerOrder` (3) | A higher `learner_order` wraps further out, whatever the names, so CBP sees every other mixin's step |
| `test_learner_class_compat.py` (10) | Learner classes pickled before the move, CBP ones included, still load, or fail naming cda-cbp |
| `test_cbp_moved.py` (19) | Old `cbp_*` keys name the package; an old checkpoint's `continual_backprop` group reads as the `cbp` extension's settings, so resuming it with the same settings passes, a changed setting or a config that leaves CBP out is refused; a restore without the package stops before RLlib, instead of falling back to a fresh run |
| `test_jepa_moved.py` (18) | A config selecting `jepa` names the package; old checkpoints' pickled JEPA classes resolve through `train/model/jepa_learner.py` (or fail naming the package); the restore guard treats an old `jepa` checkpoint as having had the extension on; the old pretrainer command says where it went |
| `test_encoder_plugins.py` (18) | An encoder a package lists under `gym_cda.encoders`, and the pretrained-weights format |

---

## 7. Continuous integration

[`.github/workflows/tests.yml`](../.github/workflows/tests.yml), replacing the old `.travis.yml`
(which pinned Python 3.7.7 and ran two scripts that no longer exist):

| Trigger | `push` to `master` / `update_lib`, any `pull_request`, `workflow_dispatch` |
|---|---|
| Python | 3.12 on `ubuntu-latest` — the only version `python_requires` claims, after numpy stopped shipping 3.10/3.11 wheels |
| Install | CPU torch wheel explicitly first (so the CUDA wheel is not pulled transitively), then `requirements.txt`, then `pip install -e ".[dev]"` |
| Permissions | `contents: read` at the top level; neither job writes to the repository (#363) |
| Action pins | every `uses:` is a full commit SHA with the tag in a trailing comment; `.github/dependabot.yml` updates them weekly (#363) |
| Lockfile audit | after the install, `pip-audit -r requirements-lock.txt --no-deps --disable-pip` fails the job on a known vulnerability (#365). Dependabot only opens a PR; this is the step that fails a build |

After the lockfile audit, the `test` job runs three staged steps, so an env-level break and an
RLlib-level break are distinguishable from the step name alone:

1. **Env + order book unit tests** — `pytest gym_continuousDoubleAuction/test -q`
2. **Random-agent env smoke run** — `python gym_continuousDoubleAuction/CDA_rand.py`
3. **RLlib integration** — `pytest gym_continuousDoubleAuction/test/integration -q`

Step 1 also lints: `test_lint.py` runs `ruff check` over the package, `tools/` and the skill
scripts and fails on any message, which is how S4-6's linter reached CI without a workflow edit
(the push credential has no `workflow` scope - [17](17_changelog.md) §37.6). The rule set is
`[tool.ruff.lint]` in `pyproject.toml` (#360). `ruff` and `hypothesis` are in the `dev` extra the
install step already pulls.

Coverage is not a CI step but is one command locally, and the number it produced on 2026-09-18 is
in §8:

```bash
python -m pytest gym_continuousDoubleAuction/test -q --ignore=gym_continuousDoubleAuction/test/integration --cov
```

Two more jobs run beside it on every pull request:

- **`lint`** runs `ruff format --check .` and `ruff check` over the whole repository in under a
  minute. cda_cbp, cda_disco_rl and cda_rsi select no ruff rules, so they are held to pyflakes'
  (`--select F`), the standard of their own workflows.
- **`selfplay`** runs `packages/cda_selfplay/tests` on CPU JAX. The package has no
  `pyproject.toml` yet, so it has no workflow of its own, and nothing ran its tests before.
  `tools/local_ci.py` does not run this job.

No job calls an AI service: a review by Claude Code or Codex is a comment, never a check.

The **`packaging`** job covers what none of the others can see: what a *user* gets from
`pip install`. The `test` job installs the full `requirements.txt` from a checkout, so it would not
notice a dependency missing from `install_requires` or a config file missing from the wheel
([29](29_fixed_issues.md#s3-6--install_requires-does-not-match-the-imports-verified-fixed) S3-6, S3-18). The job builds the wheel, asserts it
carries `config/*.json`, installs it into a clean venv, and — from a directory with no checkout in
it, so the import cannot resolve to the source tree — constructs an env and steps it.

### The packages' workflows

Each package under `packages/` has its own workflow: `cda_jepa.yml`, `cda_cbp.yml`,
`cda_discorl.yml` and `cda_rsi.yml`. Each runs when its package or gym-CDA's own code
(`gym_continuousDoubleAuction/`, `config/`, `setup.py`, `pyproject.toml`, `MANIFEST.in`)
changes, and tests against the gym-CDA of the commit under test (`GYM_CDA_REF` `tree`,
`pip install ../..`). A gym-CDA change that breaks a package therefore fails its own pull request.
cda_cbp also keeps a job on a pinned gym-CDA (2.7.0), and cda_disco_rl one on `v2.3.0`, so a
green run stays reproducible; every job gates. cda_rsi's workflow installs cda_jepa, cda_cbp
and cda_disco_rl from the same commit, as it offers them as an encoder and as methods.
`test_ci_configuration.py` checks that every package has a workflow wired this way.

### Local CI before a push

`tools/local_ci.py`, run by `.githooks/pre-push` once a clone has `git config core.hooksPath
.githooks`, runs the CI of what a push changes before it leaves the machine. gym-CDA's `test` and
`packaging` jobs above run on every push, as `tests.yml` does. Each package under `packages/` runs the steps of its
own workflow when its folder, its workflow, `.gitmodules` or gym-CDA's own code changes, as their
`paths` filters do. cda_cbp also runs when cda_jepa changes, since its tests install it, and
cda_rsi when one of the three packages it installs changes.

It tests the pushed commit, with its submodules, in a clone under `~/.cache/gym-cda-local-ci`, so
uncommitted edits are not part of the run. Each area gets its own environment there, with CPU
torch as on CI. Packages are tested against the gym-CDA of the same commit; `--ci-pins` installs
the gym-CDA ref each workflow pins instead. On Windows the run is handed to WSL (Ubuntu by
default, `LOCAL_CI_WSL_DISTRO`), which is Linux like the CI runners, so tests that only fail on
Windows (POSIX paths, Linux sandboxing) do not block a push; `--native` runs it in place.
`--list` shows the areas a run would cover; `--only` and `--all` choose them. `git push
--no-verify` or `SKIP_LOCAL_CI=1` skips it for one push.

---

## 8. Gaps

Honest accounting of what the suite does **not** cover. Gaps that have been closed are in
[29](29_fixed_issues.md#10-8--closed-test-gaps).

| Gap | Risk |
|---|---|
| **The critic is guarded, its loss and the returns are not** | `vf_explained_var >= 1e-3` in `integration/test_progress_and_vf.py` is a live assertion (§6.2.2). Unchecked: `vf_loss` saturation, and "returns improve" across iterations. |
| **Reproducibility of a whole training run** | `test_seeding.py` covers the env's three randomness sources; reproducibility of a multi-worker *training run* is a different claim and is untested. |
| **The coverage floor is not a CI step** | `fail_under = 84` applies where `pytest --cov` is run (86.4% line-and-branch on the unit suite when measured, 86.9% with `visualize/`; 89.5% on the unit suite after Continual Backprop moved out, [17](17_changelog.md) §102); CI does not run it. Least covered: `probe/__main__` (0%, run by hand), `cbp_learner` (77%, the shim kept for old checkpoints), `CDA_rand` (18%, the CI smoke run), `evaluate` (64% from the unit half; the integration test covers the rest). |
| **No encoder is tested for whether it *learns*** ([#206](https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction/issues/206)) | **Still the largest gap, now with the tool to close it and one dry run of it.** §6.4 proves only mechanics, and `train/probe/` routes around the reward entirely ([23](23_probe_harness.md)). The protocol in [18](18_configuration.md) §5.5 is one command, `python -m gym_continuousDoubleAuction.train.compare`, run once at smoke scale to prove the path and once more, before and after the S3-24 layout change, at three seeds × 8 iterations of the scaled-down protocol ([16](16_verification_log.md) §16.18, §16.20). Both runs are at a scale where the policies are still near random, so they prove plumbing. **The comparison has not been run** (#370). On 2026-12-18 it was re-scoped: once an RL-trained L0 arm passes cda_rsi's sanity gate, that arm is trained once per encoder and each is scored by cda_rsi's frozen evaluator, because training return at 16 iterations, on policies that do not yet beat passive and random, would rank noise. The write-up (#371) waits on it. Until it is, no claim that one encoder trades better than another, or that agents learn to use the new order-management heads, is supported by anything in this repository. |
