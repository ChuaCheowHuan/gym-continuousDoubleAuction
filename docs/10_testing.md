# 10. Testing

How gym-CDA is shown to work: the three suites, what each file checks, what CI runs and what is not
covered. gym-CDA is the JAX implementation in `gym_continuousDoubleAuction_jax/`. The RLlib
implementation it replaced is kept in `deprecated/` as the reference the JAX tests compare against
([MOVED.md](../deprecated/MOVED.md)); its own suite, file by file, is in
[deprecated/docs/10_testing.md](../deprecated/docs/10_testing.md).

Related: [02_architecture.md](02_architecture.md), [03_matching_engine.md](03_matching_engine.md),
[04_accounting.md](04_accounting.md), [08_self_play_league.md](08_self_play_league.md),
[parity_divergences.md](../gym_continuousDoubleAuction_jax/docs/parity_divergences.md).

---

## 0. Running the suites

| Suite | Command | Tests | Time on one CPU |
| --- | --- | ---: | --- |
| gym-CDA (JAX) | `python -m pytest gym_continuousDoubleAuction_jax/test -q` | 974 | about an hour (1 h 05 min measured during the deprecation) |
| Repository checks and the reference package's unit tests | `python -m pytest tests deprecated/gym_continuousDoubleAuction/test -q` | 2,238 | a few minutes |
| The reference package's integration tests | `python -m pytest deprecated/gym_continuousDoubleAuction/test/integration -q` | 140 | about four minutes |

```bash
# one JAX file, or one CI shard of the JAX suite
python -m pytest gym_continuousDoubleAuction_jax/test/test_money.py -q
python -m pytest $(python tools/jax_test_shards.py research) -q
```

`pytest` with no path runs the second row (`pyproject.toml` `testpaths`); `addopts` leaves
`test/integration/` out until it is named, so the 2,378 tests of the two reference rows are never
run together by accident. Run the JAX suite and `packages/cda_selfplay/tests` in separate `pytest`
calls: their test files share basenames. Every suite is plain pytest (no `unittest.TestCase`), so
`python test_x.py` defines the tests and runs none ([AGENTS.md](../AGENTS.md) rule 3). There is no
xfail. No test needs a GPU.

## 1. How the JAX implementation is checked

The JAX code is a port, so most of its tests compare it with the code it was ported from. The
method is the port's plan ([parity_plan.md](../packages/cda_selfplay/docs/parity_plan.md) section 4),
and each phase's document (`gym_continuousDoubleAuction_jax/docs/phase*.md`) says what it checked.

1. **Differential tests.** The same seeded inputs, and the same explicit random draws, go to the
   reference code and the JAX code, and the outputs must be equal: the order book on thousands of
   seeded operations, the ledger over random action streams, a whole episode step by step, the PPO
   loss and every gradient against RLlib's own learner, the league against the reference `League`,
   the checkpoint and recorder functions on identical trees, the probe's targets, scores and report.
   Money is integer, so "equal" means equal.
2. **Frozen reference outputs** (`test/golden/`). The RLlib reference is being removed (issue #547),
   so a differential test reads the reference's answers from a stored fixture instead of running it
   (issue #548). A generator, `test/golden/generate*.py`, runs the reference on the test's seeded
   inputs and writes the fixture; the test runs only the JAX side and compares. Where the reference
   only answers and the inputs are known (fees, the batch auctions, a trader's queries on a stored
   book and accounts), the fixture holds the inputs and the answers. Where the run itself depends
   on the reference's answers (an order stream that cancels one of the book's own orders, a world
   of traders), the run is written once as a script over a small interface that both sides
   implement (`worldkit.World` in JAX, `generate_world.GymWorld` for the reference), and the fixture
   holds, per call, a digest of the reference's answer: 12 hex digits of the SHA-256 of its
   canonical JSON (`test/frozen.py`), which keeps a 200-step run to a few kilobytes; the JAX answer,
   printed when it differs, says what moved. Quantities the reference keeps as a 28-digit quotient
   (`entry_vwap`, `realised_pnl`) are stored whole every few calls and held to a bound. A state the
   reference reached (a book and every account, at a step of a real env) and an array of floats
   (an observation, a frame) are stored packed (`frozen.pack`: the array's bytes, deflated, in
   base64), floats whole, so the test loads the state into JAX and holds the floats to the
   tolerance the comparison always had. A gradient or weight tree too large to store whole (the PPO
   test's) is stored as a sketch (`frozen.sketch`): each large array's norm and its projections on 16
   fixed random unit directions, which must agree to the elementwise tolerance scaled to the array
   (`frozen.sketch_tolerance`, a bound, so a sketch never fails an array that passes elementwise).
   Inputs that came from this package itself (the probe's corpus) are taken from gym-CDA instead
   and stored, so the generator gives the same bytes on any platform. Each
   generator's `FIXTURES` lists its files; `test_golden_fixtures.py` regenerates every one and
   requires it to match while the reference is importable, and skips that check once it is not.
   It matches byte for byte on the platform that wrote it. Elsewhere the floats from libm, BLAS
   and torch can differ in their last bits, so the check falls back to comparing number by number:
   integers, strings, digests, dtypes and shapes exactly, float64 to round-off, float32 and the
   sketches to the PPO test's tolerance. Regenerating a fixture is a deliberate step, with the reason in the commit message:
   `python gym_continuousDoubleAuction_jax/test/golden/generate_ledger.py` (and the same for
   `generate.py`, `generate_book.py`, `generate_world.py`, `generate_env.py`, `generate_train.py`). A test asserts that no other file under
   `test/` imports the reference, so the JAX suite runs without it. A comparison that could not
   usefully be frozen became a JAX-only invariant, or was dropped where a stored fixture already
   covers it or where both sides only read this package's own output; the changelog
   ([17](17_changelog.md) sections 226 to 228) lists which.
3. **Mutation checks.** After the tests pass, bugs are planted one at a time (a dropped term, an
   off-by-one, a swapped sign) and the tests must fail. A survivor is either an equivalent change,
   documented in the phase's text, or a missing test, which is then added.
4. **Invariants.** `nav_residual`, the traders' NAVs plus the fees they paid less the cash they
   started with, is exactly 0 after every episode of every rollout, and a run stops when it is not
   ([04](04_accounting.md), [11](11_logging_and_observability.md)).

Where the JAX code deliberately behaves differently, the test pins the JAX behaviour and the
difference is an entry in the
[divergence register](../gym_continuousDoubleAuction_jax/docs/parity_divergences.md). No JAX test imports the
reference; the JAX CI job still installs the whole repository so that the regeneration checks run,
until stage 6 of #547 deletes `deprecated/`. Tests that need pyarrow or matplotlib use `importorskip`, or the job
installs the `plot` extra.

## 2. The JAX suite (974 tests)

Files are in `gym_continuousDoubleAuction_jax/test/`. `worldkit.py` is the shared harness: a JAX
world of traders and a book that replays a stored tape of the reference's answers
(`golden/world_tapes.json`), and the loaders of a stored book and accounts. `frozen.py` reads the
fixtures and computes their digests. Count a file with `--collect-only`; when a file
is added, this table, its total and the shard list in `tools/jax_test_shards.py` move together
([AGENTS.md](../AGENTS.md) rule 7).

| File | Tests | What it covers |
| --- | ---: | --- |
| `test/test_golden_fixtures.py` | 472 | stored gym-CDA outputs: order book streams, batch scenarios, fees; every fixture regenerated from the reference while it is importable; no test file but a generator imports the reference |
| `test/test_money.py` | 33 | the integer money scale, fee rates, limits; the fee schedules gym-CDA refuses (`golden/ledger_cases.json`) |
| `test/test_runtime_independence.py` | 6 | no run-time module imports the deprecated package; the config loader offers every function the reference's did (`golden/train_cases.json`) and reads every file; its search order (repository root, then the wheel's packaged copy, the marker file, `$CDA_CONFIG_DIR`) |
| `test/test_account.py` | 31 | the ledger against gym-CDA's `Account` on stored fill streams (`golden/account_runs.json`); on initial margin, exact and field for field the old ledger at 1.0 |
| `test/test_place_order.py` | 24 | placing and settling orders, against stored tapes (`golden/world_tapes.json`) |
| `test/test_orderbook.py`, `test/test_orderbook_batch.py` | 17, 2 | the book against stored streams and cases (`golden/book_cases.json`); batch clearing with no affordability rule equal to one that never refuses |
| `test/test_trader.py` | 14 | trader decisions on stored books and accounts (`golden/trader_checks.json`); the cash check on margin |
| `test/test_action_helper.py` | 8 | action decoding and the mask, against `golden/action_cases.json` |
| `test/test_state_helper.py` | 13 | the observation: public, private, tape, bounds, against recorded `prep_next_state` inputs and outputs (`golden/state_cases.json`) |
| `test/test_levels_mode.py` | 9 | the `levels` book mode against gym-CDA's: whole stored episodes (sequential, batch, pro rata with the trade tape), the space and bounds, the layout stamp, a width read as either mode and an ambiguous one refused, and the ghost price by hand (#535) |
| `test/test_reward_and_done.py`, `test/test_terminal_value.py` | 9, 18 | reward, bankruptcy, terminal valuation, on stored states (`golden/reward_cases.json`, `golden/terminal_cases.json`) |
| `test/test_liquidation_helper.py` | 17 | margin, book close-out, ADL, gradual mode, on stored states (`golden/liquidation_cases.json`); liquidations on initial margin with money conserved exactly |
| `test/test_info_helper.py`, `test/test_exogenous.py` | 4, 12 | the info record (a full book side's visible rejection), the background market on recorded draws (`golden/info_cases.json`, `golden/exo_cases.json`) |
| `test/test_exchg_helper.py`, `test/test_batch_flow.py` | 7, 14 | the step, whole episodes against stored gym-CDA episodes (`golden/exchg_episodes.json`, `golden/world_tapes.json`) |
| `test/test_market_variety.py` | 23 | `market_variety`: gym-CDA's refusals, `step_clearing` refused, the uniform and independent draw on every account, a seeded reset repeating its market, and an episode under a drawn market equal to one configured with it |
| `test/test_env.py` | 11 | `reset`, `step_auto`, batching, `CDA_rand`, the layout stamp; gym-CDA's spaces and stamps from `golden/interface_cases.json` |
| `test/test_policy.py` | 12 | the network, the action distribution and mask against an RLlib module given this network's weights (`golden/policy_cases.json`); the Beta size head against scipy, the log mapping, the size-distribution guard |
| `test/test_ppo.py` | 8 | GAE, the loss, the gradients and Adam steps against RLlib's learner, stored (`golden/ppo_cases.json`; large arrays as sketches) |
| `test/test_rollout.py` | 16 | collection, per-episode GAE, the minibatch stream, the horizon as a true end |
| `test/test_league.py` | 19 | promotion, eviction, the sidecar, the opponent pool; the head-to-head gate, fixed-seat evaluation, the payoff matrix and Elo; the league against gym-CDA's, a digest per iteration (`golden/league_cases.json`) |
| `test/test_checkpoint.py` | 7 | saves, retention, restore checks, the layout stamp, against gym-CDA's answers on the same trees (`golden/train_cases.json`) |
| `test/test_episode_record.py` | 7 | the recorder against gym-CDA's Parquet output, stored as digests (`golden/record_cases.json`) |
| `test/test_run_driver.py` | 30 | statistics, the NAV audit and the capacity guard, the run loop, restore, evaluation, the CLI, the market presets, the staggered start, the league's gate and measures, the batch under a random horizon; `_json_safe`, the iteration line and the evaluation summary against `golden/run_cases.json` |
| `test/test_visualize.py` | 6 | every chart from a JAX run's own files; the charts import neither Ray, torch nor the deprecated package; the order book chart reads gym-CDA's layout |
| `test/test_probe.py` | 8 | the probe against gym-CDA's, on a stored corpus of gym-CDA observations (`golden/probe_cases.json`) |
| `test/test_instruments.py` | 9 | the research instruments that read arrays (7g-i): stylized facts and their bands, ridge probes, lean-move and position gap, plasticity monitors and alarms, the census pass and attribution alarms, against `cda_selfplay.instruments` on recorded inputs (`golden/instruments.json`), and by hand |
| `test/test_research_record.py`, `test/test_known_truth.py` | 6, 6 | the exchange's record of an episode and the census, accounting and attribution over it, and the told-value market of K1, against recorded `cda_selfplay` episodes (`golden/research_record.json`), the alarms by hand, a batch snapshot and the refusals |
| `test/test_k1.py` | 6 | the K1 runner (7h-i): the research PPO settings on the trainer, the told overlay at every reset, the verdict by hand and a two-iteration run end to end |
| `test/test_stage2.py` | 26 | the Stage 2 runner (7h-ii): the plan and curriculum against `cda_selfplay`'s, the judge against its fixture (`golden/stage2_judge.json`), the market each phase builds, the shared network's batch, the schedule and the checkpoints (training stubbed), and a small seed through the real trainer |
| `test/test_research_value.py`, `test/test_research_signals.py`, `test/test_research_need.py`, `test/test_research_reward.py`, `test/test_research_action.py`, `test/test_research_ranges.py`, `test/test_research_fees.py`, `test/test_research_seats.py` | 7, 8, 7, 10, 8, 10, 7, 7 | the research layer's hidden value, signals, need traits, settlement, three-head action, per-episode ranges, fees, matching, random seats and sitting out against `cda_selfplay` (golden fixture, regenerated and compared), and the overlay's wiring |


## 3. The repository checks (86 tests)

The twelve files in `tests/` check the repository rather than either implementation: the CI
configuration, the documents and links, lint and formatting, the pins, the skills and the local CI.
They run with the reference package's unit suite (the second row of section 0).

| File | Tests | What it checks |
| --- | ---: | --- |
| `test_ci_configuration.py` | 13 | The CI smoke command, the integration suite collected once, and the 2026-11-08 hardening: read-only token, SHA pins and a `timeout-minutes` on every job, in every workflow under `.github/workflows/` (one case each; the packages' suites no longer repeat them, #433), Dependabot, the lockfile audit, loopback Jupyter, the Docker-socket warning and the checkpoint code warning (#266, #363-#365, #357/#362); `python_requires` admitting only the minor CI tests (#398); the Docker images running unprivileged from digest-pinned bases with versioned tools (#378); a package under `packages/` with a `pyproject.toml` has a workflow of its own (none does now, §5) |
| `test_dev_env.py` | 6 | `tools/dev_env.py`, the one-venv setup (CONTRIBUTING §1): every package under `packages/` is installed, all editable in one pip call with the lock file, the lock file's torch line left out, the CPU and CUDA torch builds, and pip's cache off with git checking out LF |
| `test_doc_sync_claims.py` | 16 | `cda-doc-sync`'s `claims.py` checking the inventory table, the code size and that every config key and CLI flag is mentioned in some doc, each in both directions (#264); the reference package's rows in `deprecated/docs/10_testing.md` and keys documented only in `deprecated/docs/` count |
| `test_docs_coverage.py` | 3 | Every config key and CLI flag is mentioned in some document (#249, #250) |
| `test_docs_pointers.py` | 4 | The layout-version pointer and doc 27's built skills (#273, #267) |
| `test_jax_shards.py` | 3 | The `jax-port` CI job runs the JAX suite in shards (`tools/jax_test_shards.py`): every test file is in exactly one shard, and the workflow's matrix is the shards; four shards balanced by measured time, the runners in their own (#526) |
| `test_links.py` | 12 | `tools/check_links.py` reports no broken link in the docs, `AGENTS.md`, `CLAUDE.md`, the skills and the repo files they name (#250); a history file's anchor into a section a rewrite left only in the `deprecated/docs/` copy is accepted, from history files only |
| `test_tools_without_reference.py` | 3 | No skill script (in `.agents/skills/` or its `.claude/skills/` copy) and nothing in `gym_continuousDoubleAuction_jax/bench/` imports the deprecated RLlib package, by an import or by code in a string; a path naming its folder does not count (#552) |
| `test_lint.py` | 4 | The package, `tools/` and the skill scripts are ruff-clean under the `pyproject.toml` rule set (`F`, `E9`, `B`, `PLE`, `SIM115`, `RUF012`, `RUF013`), and the lint reaches the directories it claims to; any message fails the suite (S4-6, #249, #360); no test puts a working-directory-relative path on `sys.path` (#341) |
| `test_local_ci.py` | 7 | `tools/local_ci.py`, the pre-push local CI (§5): gym-CDA's checks run on every push (the only area), a push that only deletes refs runs nothing, on Windows the run is handed to WSL, a branch deleted from the checkout is pruned from the test clone, and untracked leftovers (a removed package's submodule checkouts included) are cleaned from it; a worktree is cloned and fetched from its own git dir, through `/mnt/<drive>` in WSL (#437) |
| `test_pins.py` | 6 | Each pin has one value (CONTRIBUTING §3): torch read from `requirements-lock.txt` by the workflows and `tools/` (and the same in the Docker image), ruff pinned to one version, and the local CI's `--ci-pins` refs equal to the workflows' pinned jobs (none now) |
| `test_sync_skills.py` | 6 | `CLAUDE.md` only imports `AGENTS.md`; `.claude/skills` is in step with `.agents/skills` (`tools/sync_skills.py --check`); an edited skill is reported, then copied; a skill, a file or a newer edit only in `.claude/skills` stops the sync before anything is copied |
| `test_types.py` | 3 | `mypy` finds nothing in `envs/`, `ruff format --check` finds nothing to change, and the coverage floor stays configured (#148) |
| **repository checks total** | **86** | |

## 4. The reference package's suite

`deprecated/gym_continuousDoubleAuction/test/` holds the RLlib implementation's tests: 2,152 in its unit
half and 140 in `integration/`. They stay in CI because the JAX tests use that package as their reference: a
change that broke it would break the comparison. Its inventory and its per-area descriptions are in
[deprecated/docs/10_testing.md](../deprecated/docs/10_testing.md), which `cda-doc-sync` checks like
the tables above. The second row of section 0 is the 86 repository checks plus that unit half:
2,238 unit tests.

## 5. Continuous integration

[`.github/workflows/tests.yml`](../.github/workflows/tests.yml) runs five jobs on every push to
`master` and every pull request, all on Python 3.12, `ubuntu-latest` and CPU only:

| Job | What it runs |
| --- | --- |
| `jax-port` | the JAX suite with `JAX_PLATFORMS=cpu`, in four shards of at most 60 minutes each, split by measured time (issue #526): `core` (every file not listed in another shard, so a new file cannot be left out), `train` (`TRAIN` in `tools/jax_test_shards.py`), `research` (the `test_research_*.py` files not in `RUNNERS`) and `runners` (the K1 and Stage 2 runners, the told-value market, the instruments and three of the slower research files). `test_jax_shards.py` checks that the shards partition the files and that the matrix is the shards |
| `test` | after a lockfile audit (`pip-audit` on `requirements-lock.txt`), three steps: the repository checks and the reference unit tests, the reference package's random-agent smoke run (`python deprecated/gym_continuousDoubleAuction/CDA_rand.py`), and the reference integration suite |
| `lint` | `ruff format --check .` and the two `ruff check` commands, in under a minute |
| `packaging` | builds the wheel, checks that it carries `config/*.json`, installs it into a clean venv and, from a directory with no checkout, builds an env and steps it |
| `selfplay` | `packages/cda_selfplay/tests` on CPU JAX |

Every job has a read-only token, `uses:` pinned to a commit SHA and a `timeout-minutes`
(`test_ci_configuration.py`). No job calls an AI service: a review by Claude Code or Codex is a
comment, never a check. `python gym_continuousDoubleAuction_jax/CDA_rand.py --envs 64` is the JAX
smoke run; CI covers the same path through `test_env.py`.

Coverage is not a CI step. `pytest --cov` measures the reference package (`[tool.coverage.run]` in
`pyproject.toml`) and fails under its floor; the JAX suite is not under coverage, and its
completeness argument is the mutation checks of section 1.

### Local CI before a push

`tools/local_ci.py`, run by `.githooks/pre-push` once a clone has `git config core.hooksPath
.githooks`, runs the `test` and `packaging` jobs on the pushed commit in a clone under
`~/.cache/gym-cda-local-ci`, so uncommitted edits are not part of the run. On Windows the run is
handed to WSL (Ubuntu by default, `LOCAL_CI_WSL_DISTRO`); `--native` runs it in place. `--list`
shows what a run would cover; `git push --no-verify` or `SKIP_LOCAL_CI=1` skips it for one push. It
does not run the `jax-port` or `selfplay` jobs: run the JAX files you touched before pushing.

## 6. Gaps

| Gap | Risk |
| --- | --- |
| **No encoder or policy is shown to learn** ([#206](https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction/issues/206)) | The suites prove that the market, the ledger and the training step are right, and that PPO's loss and gradients equal RLlib's. They do not show that a policy improves: that takes training runs at scale, on a GPU, which are Huan's and are paused (the research plan is in [docs/research/](research/README.md)) |
| **GPU behaviour is not in CI** | CI is CPU only. GPU speed is measured by `gym_continuousDoubleAuction_jax/bench/` on Huan's PC and reported in [phase4.md](../gym_continuousDoubleAuction_jax/docs/phase4.md); a difference that appears only on a GPU would not be caught |
| **Only the `mlp` encoder exists in JAX** | The reference package's other encoders and their tests have no JAX counterpart; the probe skips them ([23](23_probe_harness.md)) |
| **The JAX suite has no coverage figure** | Mutation checks stand in for it, per phase; a new module added outside a phase has no such check until one is written |
