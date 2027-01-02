# 10. Testing

How the code is shown to work, what each test file covers, what CI runs, and what no test covers.

## 0. Running the tests

| Suite | Command | Tests | Time on one CPU |
| --- | --- | ---: | --- |
| The JAX tests | `python -m pytest gym_continuousDoubleAuction_jax/test -q` | 911 | under an hour |
| The repository checks | `python -m pytest tests -q` | 120 | under a minute |

```bash
# one file, or one of the three parts that CI runs side by side
python -m pytest gym_continuousDoubleAuction_jax/test/test_money.py -q
python -m pytest $(python tools/jax_test_shards.py train) -q
```

`pytest` without a path runs the repository checks. Running a test file with `python` runs nothing. No test needs a GPU.

## 1. How the JAX code is checked

```mermaid
flowchart LR
    subgraph past["Done once, before the RLlib version was deleted"]
        I["Seeded inputs<br/>and draws"] --> R["RLlib version"] --> G["Stored answers<br/>test/golden/"]
    end
    I2["The same inputs"] --> J["JAX code"]
    J --> C{"Equal?"}
    G --> C
    C -->|yes| P["Test passes"]
    C -->|no| F["A bug, or a new entry<br/>in the register"]
```

1. **Stored answers.** Most tests replay seeded inputs and compare with what the RLlib version answered: the order book, the ledger, whole episodes, the PPO loss and gradients, the league. Money is integer, so equal means equal. The generators are gone with that version (tag `rllib-final`), so the stored files cannot be made again.
2. **Planted bugs.** When a part was built, small errors were put in on purpose and the tests had to fail ([34](34_port_build_record.md)).
3. **Rules that always hold.** After every episode the NAVs plus the fees must equal the starting cash, exactly ([04](04_accounting.md) §1).

Where the JAX code differs on purpose, a test holds the difference and the [register](33_divergence_register.md) explains it.

**How answers are stored.** `test/frozen.py` reads them. Short answers are stored whole. Long runs are stored as a short digest of each answer, so 200 steps take a few kilobytes. Arrays are packed, and very large ones are stored as their size and a few projections. To add a fixture for new behavior, use the writing functions in the same file.

## 2. The JAX suite (911 tests)

Files are in `gym_continuousDoubleAuction_jax/test/`. `worldkit.py` is a shared helper: a small world of traders and a book that replays stored runs. When you add a file, change this table, its total and the list in `tools/jax_test_shards.py` together. Count a file with `--collect-only`.

| File | Tests | What it covers |
| --- | ---: | --- |
| `test/test_golden_fixtures.py` | 447 | stored outputs of the RLlib version: order book streams, batch scenarios, fees, replayed by the JAX book and ledger |
| `test/test_money.py` | 33 | the integer money scale, fee rates, limits; fee schedules that are refused (`golden/ledger_cases.json`) |
| `test/test_config_loader.py` | 3 | where the config loader looks: repository root, then the wheel's packaged copy, the marker file, `$CDA_CONFIG_DIR`; a missing key raises |
| `test/test_account.py` | 31 | the ledger on stored fill streams (`golden/account_runs.json`); initial margin, exact, and equal to the fully funded ledger at 1.0 |
| `test/test_place_order.py` | 24 | placing and settling orders, against stored tapes (`golden/world_tapes.json`) |
| `test/test_orderbook.py`, `test/test_orderbook_batch.py` | 17, 2 | the book against stored streams and cases (`golden/book_cases.json`); batch clearing with no affordability rule equal to one that never refuses |
| `test/test_trader.py` | 25 | trader decisions on stored books and accounts (`golden/trader_checks.json`); the cash check on margin; the position and order limits |
| `test/test_action_helper.py` | 8 | action decoding and the mask, against `golden/action_cases.json` |
| `test/test_state_helper.py` | 13 | the observation: public, private, tape, bounds, against recorded `prep_next_state` inputs and outputs (`golden/state_cases.json`) |
| `test/test_levels_mode.py` | 9 | the `levels` book mode: whole stored episodes (sequential, batch, pro rata with the trade tape), the space and bounds, the layout stamp, a width read as either mode and an ambiguous one refused, and the ghost price by hand (#535) |
| `test/test_reward_and_done.py`, `test/test_terminal_value.py` | 9, 18 | reward, bankruptcy, terminal valuation, on stored states (`golden/reward_cases.json`, `golden/terminal_cases.json`) |
| `test/test_liquidation_helper.py` | 17 | margin, book close-out, ADL, gradual mode, on stored states (`golden/liquidation_cases.json`); liquidations on initial margin with money conserved exactly |
| `test/test_info_helper.py`, `test/test_exogenous.py` | 4, 12 | the info record (a full book side's visible rejection), the background market on recorded draws (`golden/info_cases.json`, `golden/exo_cases.json`) |
| `test/test_exchg_helper.py`, `test/test_batch_flow.py` | 41, 14 | the step, whole stored episodes (`golden/exchg_episodes.json`, `golden/world_tapes.json`); every setting refused outside its values or range; the position and order limits under random play |
| `test/test_market_variety.py` | 22 | `market_variety`: bad values refused, `step_clearing` refused, the uniform and independent draw on every account, a seeded reset repeating its market, and an episode under a drawn market equal to one configured with it |
| `test/test_env.py` | 13 | `reset`, `step_auto`, batching, `CDA_rand`, the layout stamp and what it refuses; the spaces and stamps in `golden/interface_cases.json` |
| `test/test_policy.py` | 12 | the network, the action distribution and mask against an RLlib module given this network's weights (`golden/policy_cases.json`); the Beta size head against scipy, the log mapping, the size-distribution guard |
| `test/test_ppo.py` | 9 | GAE, the loss, the gradients and Adam steps against RLlib's learner, stored (`golden/ppo_cases.json`; large arrays as sketches); the gradient clip |
| `test/test_rollout.py` | 23 | collection, per-episode GAE, the minibatch stream, its shuffles made once an epoch, the horizon as a true end |
| `test/test_league.py` | 24 | promotion, eviction, the sidecar, the opponent pool; the head-to-head gate, fixed-seat evaluation, the payoff matrix and Elo; the league's decisions, a digest per iteration (`golden/league_cases.json`) |
| `test/test_checkpoint.py` | 14 | saves, retention, restore checks, the layout stamp, against stored answers (`golden/train_cases.json`) |
| `test/test_closed_staged.py` | 14 | the runner of `experiments/20261231-closed-staged/`: its settings, scores, verdicts, restarts and stops, and a tiny run end to end |
| `test/test_episode_record.py` | 7 | the recorder's Parquet output (`golden/record_cases.json`) |
| `test/test_run_driver.py` | 32 | statistics, the NAV audit and the capacity guard, the run loop, restore, evaluation, the CLI, the market presets, the staggered start, the league's gate and measures, the batch under a random horizon; `_json_safe`, the iteration line and the evaluation summary against `golden/run_cases.json` |
| `test/test_visualize.py` | 6 | every chart from a JAX run's own files; the charts import neither Ray nor torch; the order book chart reads the observation layout |
| `test/test_probe.py` | 8 | the probe on a stored set of observations (`golden/probe_cases.json`) |

## 3. The repository checks (120 tests)

These check the repository and not the market: CI settings, documents and links, types, pinned versions, skills and the local CI. Lint and format are a CI job (§5), not tests.

| File | Tests | What it checks |
| --- | ---: | --- |
| `test_ci_configuration.py` | 10 | The 2026-11-08 hardening: read-only token, SHA pins and a `timeout-minutes` on every job, in every workflow under `.github/workflows/`, the lockfile audit and its ignored IDs mirrored by the local CI, the GPU image, the only one, running unprivileged from a digest-pinned base (#363-#365, #357/#362, #378, #433); nothing in gym-CDA loads a pickle (#553); `python_requires` admitting only the minor CI tests (#398); a scheduled workflow checks the coverage floor (#587) |
| `test_closed_staged_fixtures.py` | 6 | Synthetic baseline artefact lifecycle, historical verdict, activity stop versus warning, price collapse, champion identity and promotion exclusion reasons (#620, #667, #668) |
| `test_dev_env.py` | 2 | `tools/dev_env.py`, the one-venv setup (CONTRIBUTING §1): everything editable in one pip call with the lock file, and pip's cache off with git checking out LF |
| `test_doc_sync_claims.py` | 12 | `cda-doc-sync`'s `claims.py` checking the inventory table, the code size and that every config key and CLI flag is mentioned in some doc, each in both directions (#264) |
| `test_docs_coverage.py` | 3 | Every config key and CLI flag is mentioned in some document (#249, #250) |
| `test_docs_pointers.py` | 1 | The layout mismatch message points at docs/05's compatibility section (#273) |
| `test_economic_evaluator.py` | 12 | Synthetic returns, executable exits, fees, missing data, price diagnostics and independent summaries (#621) |
| `test_jax_shards.py` | 2 | The `jax-port` CI job runs the JAX suite in shards (`tools/jax_test_shards.py`): every test file is in exactly one shard, and the workflow's matrix is the shards |
| `test_links.py` | 15 | `tools/check_links.py` reports no broken link in the docs, `AGENTS.md`, `CLAUDE.md`, the skills and the repo files they name (#250); from a history file, a link into the deleted `deprecated/` or `docs/history/` or an anchor into a document rewritten for JAX is accepted, and from anywhere else it is not (#553) |
| `test_lint.py` | 1 | No test puts a working-directory-relative path on `sys.path` (#341) |
| `test_local_ci.py` | 7 | `tools/local_ci.py`, the pre-push local CI (§5): gym-CDA's checks run on every push (the only area), a push that only deletes refs runs nothing, on Windows the run is handed to WSL, a branch deleted from the checkout is pruned from the test clone, and untracked leftovers (a removed package's submodule checkouts included) are cleaned from it; a worktree is cloned and fetched from its own git dir, through `/mnt/<drive>` in WSL (#437) |
| `test_market_controls.py` | 12 | Synthetic controls, protected reference interface, matched paths, collapse and independent evidence (#621) |
| `test_pins.py` | 4 | Each pin has one value (CONTRIBUTING §3): the GPU image reads its jax version from the lock and pins its base by digest, ruff pinned to one version, `setup.py` the one list of direct requirements (no `requirements.txt`; CI, the local CI and the session hook install `.[dev,plot]`), and each of those installs constrained by `requirements-lock.txt` (#581) |
| `test_research_registry.py` | 13 | Read-only baseline import, missing and corrupt artefacts, transactional publication, concurrency and index rebuild (#621) |
| `test_research_schema.py` | 12 | Versioned research records, fixture round trips, integrity rules, rollback and legacy import (#632) |
| `test_sync_skills.py` | 6 | `CLAUDE.md` only imports `AGENTS.md`; `.claude/skills` is in step with `.agents/skills` (`tools/sync_skills.py --check`); an edited skill is reported, then copied; a skill, a file or a newer edit only in `.claude/skills` stops the sync before anything is copied |
| `test_types.py` | 2 | `mypy` finds nothing in the files `[tool.mypy]` lists, and they stay all of gym-CDA's `envs/` and `train/` (#148) |
| **repository checks total** | **120** | |

## 4. Coverage

`python -m pytest gym_continuousDoubleAuction_jax/test --cov` measures the package and fails below 92% of lines and branches. It took 38 minutes on GitHub's runner (2026-12-27), so [`coverage.yml`](../.github/workflows/coverage.yml) runs it every Monday and on request, not on pull requests. `pytest --cov` without a path runs only the repository checks, so it is below that figure by design.

## 5. Continuous integration

[`tests.yml`](../.github/workflows/tests.yml) runs four jobs on every push to `master` and on every pull request, on Python 3.12 and the CPU.

```mermaid
flowchart LR
    P["Push or<br/>pull request"] --> L["lint<br/>5 min limit"]
    P --> T["test<br/>30 min limit"]
    P --> W["packaging<br/>15 min limit"]
    P --> J1["jax-port: core<br/>60 min limit"]
    P --> J2["jax-port: train"]
    P --> J3["jax-port: runs"]
```

| Job | What it does |
| --- | --- |
| `lint` | `ruff format --check .` and `ruff check .` |
| `jax-port` | the JAX tests in three parts. A new file joins `core` unless it is listed elsewhere, so none can be forgotten. Compiled programs are kept between runs |
| `test` | checks the pinned packages for known vulnerabilities (`pip-audit`), then runs the repository checks |
| `packaging` | builds the wheel, installs it alone in a clean environment, and runs `CDA_rand` and imports the trainer from there |

Every job has a read-only token, actions pinned to a commit, and a time limit. No job calls an AI service.

### Before a push

`tools/local_ci.py` runs the `test` and `packaging` jobs on the commits being pushed, in a separate clone. Turn it on once per clone with `git config core.hooksPath .githooks`. On Windows it runs in WSL (`LOCAL_CI_WSL_DISTRO` picks the distribution; `--native` stays on Windows). `--list` shows what would run. `git push --no-verify` or `SKIP_LOCAL_CI=1` skips it once.

It does not run the JAX tests: run the files you touched yourself.

## 6. What is not covered

| Gap | What it means |
| --- | --- |
| **No test shows that agents learn** | The market, the ledger and the training step are right, and PPO's loss and gradients equal RLlib's. Whether a policy improves takes long GPU runs |
| **No GPU in CI** | A fault that appears only on a GPU would be missed. Speed is measured by hand with `bench/` |
| **No second implementation** | New behavior is checked only against its own tests |
