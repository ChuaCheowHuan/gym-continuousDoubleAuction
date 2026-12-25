# What moved into `deprecated/`, and why

The RLlib implementation of gym-CDA is deprecated. The JAX port,
[`gym_continuousDoubleAuction_jax/`](../gym_continuousDoubleAuction_jax/README.md), is gym-CDA
now. This file records every move made by the deprecation, so an old path can be found.

The deprecation lands in three pull requests:

| Step | What it moves or changes | Status |
|---|---|---|
| 1 | The RLlib package, and the repository-wide tests that lived in its test folder | done (#540) |
| 2 | The documents and diagrams that describe only the RLlib implementation, into `deprecated/docs/`, with the RLlib Docker image | done (#541) |
| 3a | RLlib copies of every document to be rewritten; the README, 00, 01, the map, AGENTS.md and CONTRIBUTING rewritten for JAX | done (#542) |
| 3b | 02 to 08 and 31 (the architecture, the market, the learning problem, the league), with their diagrams | done (#543) |
| 3c | 10 to 14, 18, 23, 26 and 28 (testing, logging, perspectives, configuration, probe, runbook, glossary); the JAX package's own 10, 11 and 18 merged into them | this change |

## Why the package is kept, and still importable

The JAX port's tests check it against the RLlib env, step by step. That makes the RLlib package
the reference implementation for about twenty JAX test files, plus `packages/cda_selfplay`'s
accounting tests. The package therefore keeps its import name, `gym_continuousDoubleAuction`:

- `setup.py` maps it from `deprecated/` (`package_dir={"": "deprecated", ...}`), so `pip install -e .`
  and the wheel still provide `import gym_continuousDoubleAuction`, beside
  `gym_continuousDoubleAuction_jax`, which the wheel has carried since 2026-12-24.
- The root `conftest.py` puts this checkout's `deprecated/` first on `sys.path`, so a test always
  imports the copy beside it, not one an editable install of another checkout points at.
- `config_loader.config_dir()` looks for `config/` two levels up as well (the repository root,
  now that the package sits in `deprecated/`), then beside the package, then inside it.
- `visualize/paths.py` resolves the configured `../runs/...` paths against `deprecated/`, so
  they still reach the repository's `runs/`.

The JAX package imports nothing of it at run time (2026-12-24, [17 §222](../docs/17_changelog.md)).
It used to import two things: the config loader, which `gym_continuousDoubleAuction_jax/config_loader.py`
re-exported, and seven of the charts, which `visualize/_shared.py` re-exported. Both are now copies
in the JAX package, with their imports pointed at it; `_shared.py` is gone.
`test_runtime_independence.py` imports every JAX module in a fresh interpreter and fails if a
module of this package is loaded. Only the JAX tests import it, as their reference, and
`bench/env.py --gym` when asked to time the RLlib env.

The package's unit suite still runs on every push, because it guards the reference the parity
tests compare against.

## Step 1: code

| From | To |
|---|---|
| `gym_continuousDoubleAuction/` (the whole package: `envs/`, `train/`, `visualize/`, `test/`, `CDA_rand.py`, `CDA_train.ipynb`, `config_loader.py`, `logging_setup.py`) | `deprecated/gym_continuousDoubleAuction/` |
| `gym_continuousDoubleAuction/test/test_ci_configuration.py` | `tests/test_ci_configuration.py` |
| `gym_continuousDoubleAuction/test/test_dev_env.py` | `tests/test_dev_env.py` |
| `gym_continuousDoubleAuction/test/test_doc_sync_claims.py` | `tests/test_doc_sync_claims.py` |
| `gym_continuousDoubleAuction/test/test_docs_coverage.py` | `tests/test_docs_coverage.py` |
| `gym_continuousDoubleAuction/test/test_docs_pointers.py` | `tests/test_docs_pointers.py` |
| `gym_continuousDoubleAuction/test/test_jax_shards.py` | `tests/test_jax_shards.py` |
| `gym_continuousDoubleAuction/test/test_links.py` | `tests/test_links.py` |
| `gym_continuousDoubleAuction/test/test_lint.py` | `tests/test_lint.py` |
| `gym_continuousDoubleAuction/test/test_local_ci.py` | `tests/test_local_ci.py` |
| `gym_continuousDoubleAuction/test/test_pins.py` | `tests/test_pins.py` |
| `gym_continuousDoubleAuction/test/test_sync_skills.py` | `tests/test_sync_skills.py` |
| `gym_continuousDoubleAuction/test/test_types.py` | `tests/test_types.py` |

The twelve files in `tests/` check the repository rather than the RLlib env: links, lint,
formatting, the skills copy, the CI shards, the pins, the local CI script and the docs. They
moved out so they stay when the RLlib package is gone.

The commands that changed:

| Before | After |
|---|---|
| `python -m pytest gym_continuousDoubleAuction/test -q` | `python -m pytest -q` (`tests` and `deprecated/gym_continuousDoubleAuction/test`, from `pyproject.toml`) |
| `python gym_continuousDoubleAuction/CDA_rand.py` | `python deprecated/gym_continuousDoubleAuction/CDA_rand.py` |
| `python -m pytest gym_continuousDoubleAuction/test/integration -q` | `python -m pytest deprecated/gym_continuousDoubleAuction/test/integration -q` |
| `python -m gym_continuousDoubleAuction.<module>` | unchanged, once the checkout is installed (`pip install -e .`) |

After pulling this change, run `pip install -e .` again in an existing virtualenv. The old
editable install points at `gym_continuousDoubleAuction/`, which no longer exists.

The paths were updated wherever the current text names them: the config files' `_source` notes,
`AGENTS.md`, `README.md`, the skills, `tools/`, `setup.py`, `MANIFEST.in`, `.gitignore`,
`pyproject.toml` and the current documents. Under AGENTS.md rule 2, the history files
(`docs/16_verification_log.md`, `docs/17_changelog.md`, `docs/history/`, `docs/research/`)
keep the old paths. `tools/check_links.py` does not count a link from them into the old
`gym_continuousDoubleAuction/` as broken.

## Step 2: documents, diagrams and the Docker image

A document moved if it describes something the JAX implementation does not have. The JAX
package's [documentation map](../gym_continuousDoubleAuction_jax/docs/map.md) marks each of these
"not applicable" or "not ported". The diagrams are Mermaid blocks inside the documents and moved
with them. Each moved document has a deprecation note under its title, and its links were
recomputed for the new folder. Otherwise it is unchanged. [docs/README.md](docs/README.md) indexes them.

| From | To |
|---|---|
| `docs/09_distributed_training.md` (1 diagram) | `deprecated/docs/09_distributed_training.md` |
| `docs/19_docker.md` (1 diagram) | `deprecated/docs/19_docker.md` |
| `docs/20_colab.md` (1 diagram) | `deprecated/docs/20_colab.md` |
| `docs/30_extensions.md` (1 diagram) | `deprecated/docs/30_extensions.md` |
| `docs/32_algorithms.md` | `deprecated/docs/32_algorithms.md` |
| `docker/ml/` (`dockerfile_ray_torch`, `test_rrlib_torch.ipynb`) | `deprecated/docker/ml/` |

The build command is now `docker build -f deprecated/docker/ml/dockerfile_ray_torch -t cda-ray-torch .`,
still run from the repository root. `docker/gemini/`, the Gemini CLI image, is not RLlib's and
stays where it is.

Every link into the moved files was recomputed, in the current documents, the README, both
documentation maps and the skills. `tools/check_links.py` now also checks `deprecated/*.md` and
`deprecated/docs/*.md`. It does not report a link from a history file to a moved document.
`test_docs_coverage.py` reads `deprecated/docs/` too, because the RLlib package's config keys and
flags are still read and are documented there.

## Step 3a: RLlib copies, and the entry documents rewritten for JAX

Before a shared document is rewritten for the JAX implementation, its RLlib version is copied into
`deprecated/docs/` under the same name, with its diagrams. A note under the title says what it is,
and the links were recomputed, so a link from one RLlib copy leads to another RLlib copy, to the
deprecated code, or to the shared registers in `docs/`. The step 2 documents' links to these
documents now lead to the RLlib copies too.

| Copied from | To |
|---|---|
| `README.md` | `deprecated/README.md` |
| `docs/map.md` | `deprecated/docs/map.md` |
| `docs/00_getting_started.md` to `docs/08_self_play_league.md` | `deprecated/docs/`, same names |
| `docs/10_testing.md` to `docs/14_perspective_ai_engineer.md` | `deprecated/docs/`, same names |
| `docs/18_configuration.md`, `23_probe_harness.md`, `26_runbook.md`, `28_glossary.md`, `31_exogenous_market.md` | `deprecated/docs/`, same names |

That is 21 copies, made at once, so they all show the RLlib implementation at the same commit.
The registers and history (15, 16, 17, 27, 29, CONTRIBUTING) are not copied: they belong to the
repository.

Rewritten for the JAX implementation in this step: `README.md`, `docs/00_getting_started.md`,
`docs/01_overview.md` (with its two diagrams redrawn: the README's layer diagram and the episode
flow), `docs/map.md` (its mind map now has the JAX package and the deprecated documents),
`AGENTS.md` (the description, the commands and the facts) and `docs/CONTRIBUTING.md`. The JAX
package's own `00_getting_started.md` and `map.md` point to the root documents now.

## Step 3b: the architecture, the market, the learning problem and the league

Nothing moved in this step: the RLlib versions were copied in step 3a. The documents rewritten for
the JAX implementation, and what happened to their diagrams:

| Document | What changed | Diagrams |
|---|---|---|
| `docs/02_architecture.md` | Rewritten: state as arrays, the package tree, `EnvState`, the six phases of `step_core`, episode end, batching with `vmap`, the training iteration, config, tech stack | 5 new: the system, the state class diagram, the step, the batch, the iteration sequence. The RLlib mixin chain and RLlib diagrams (7) are in the RLlib copy |
| `docs/03_matching_engine.md` | Rewritten: the book as arrays, priority from price and time stamp, the capacity, fills, modification, the invariants, batch clearing in half-ticks | 2 redrawn: how an order reaches the book, modification |
| `docs/04_accounting.md` | Implementation parts rewritten: `Accounts` as arrays, integer money, `nav_residual`, the JAX function names, fees as one integer product; stale claims (no per-agent termination, no self-match prevention) removed | 3 kept, labels changed to the JAX functions |
| `docs/05_observation_space.md` | Implementation parts rewritten: `ObsState`, the raw book, the layout; the `levels` mode marked as the reference's only | 1 kept, nodes changed to the JAX state |
| `docs/06_action_space.md` | Implementation parts rewritten: decoding, key-driven randomness, the mask in the JAX policy; `levels` marked as the reference's | 1 kept, labels changed |
| `docs/07_reward_function.md` | `RewardConfig`, `set_reward`, the terms in the info | 1 kept |
| `docs/08_self_play_league.md` | Rewritten: seats and the parameter stack, the promotion path with the head-to-head gate, matchmaking inside the rollout, the payoff matrix and Elo, the checkpoint and its sidecar, monitoring | 1 new: one iteration of the league |
| `docs/31_exogenous_market.md` | The code links, and the draws from the key | 1 kept |

Each now names its RLlib copy at the top and links the
[divergence register](../gym_continuousDoubleAuction_jax/docs/parity_divergences.md) where the two
implementations differ.

## Step 3c: testing, logging, configuration, the perspectives, the probe, the runbook and the glossary

Nothing of the RLlib documents moved in this step: their versions were copied in step 3a. Two things
did move:

- **The reference package's test inventory.** `docs/10_testing.md` now lists the JAX suite and the
  twelve repository checks; the reference package's per-file inventory, with its totals, is kept in
  `deprecated/docs/10_testing.md`, which is kept current while CI runs that suite. `cda-doc-sync`
  checks both.
- **The JAX package's own 10, 11 and 18** (`gym_continuousDoubleAuction_jax/docs/`) are merged into
  `docs/10`, `docs/11` and `docs/18`; the package's files are now pointers to them.

| Document | What changed | Diagrams |
|---|---|---|
| `docs/10_testing.md` | Rewritten: the three suites, how the JAX code is checked (differential tests, golden fixtures, mutation checks, the invariant), the JAX inventory, the repository checks, the reference suite by pointer, CI's five jobs, the gaps | the RLlib coverage mindmap (1) is in the RLlib copy |
| `docs/11_logging_and_observability.md` | Rewritten: the `Info`, `progress.jsonl`, the console, the NAV audit, the capacity guard, checkpoints, the episode record and the charts, and what the reference package reduced that a JAX run does not | 1 new: what a run records; the RLlib channel diagram is in the RLlib copy |
| `docs/12_perspective_rl_researcher.md` | Implementation parts: the JAX PPO, random seats, the critic's metric, the batch and its throughput, lockstep episodes, key-driven reproducibility | none |
| `docs/13_perspective_financial_trader.md` | Integer money, `initial_margin` below 1.0, what gym-CDA records and which desk metrics only the reference package reduced | none |
| `docs/14_perspective_ai_engineer.md` | Rewritten: functions over arrays, one process and many markets, the run-time dependency on the deprecated package, checkpoints that load no code, a new agenda | none |
| `docs/18_configuration.md` | A new front half (sections 1 and 2): which implementation reads which file, the loader, precedence, the layout keys a run cannot change, the JAX command line; the start of section 5 rewritten for `RunConfig`; RLlib-only subsections marked *reference package only*. Section numbers kept, since other documents cite them | the file mindmap replaced by a flowchart of who reads what (new), the precedence diagram redrawn for a JAX run, the runtime-profile diagram kept (reference package only) |
| `docs/23_probe_harness.md` | The JAX probe: one encoder, its flags, its tests; RLlib-only parts marked | 1 kept |
| `docs/26_runbook.md` | Rewritten for `train.cli`, the run directory, resume, the charts, the probe, `bench/`, and a JAX troubleshooting table | 1 redrawn (the loop); the goal picker became a table; the RLlib checkpoint diagram is in the RLlib copy |
| `docs/28_glossary.md` | JAX terms added (`EnvState`, money units, `nav_residual`, the book's capacity, seats, the batch, the gate, payoff and Elo, the reference package, the register); RLlib-only terms marked | none |

Two tools changed with it. `claims.py` (skill `cda-doc-sync`) reads the reference package's
inventory in `deprecated/docs/10_testing.md` and counts a key documented only in `deprecated/docs/`.
`tools/check_links.py` accepts an anchor from a history file (16, 17) into a section that a rewrite
left only in the RLlib copy of its document, since history files are not edited.

The deprecation is complete with this step. What still tied gym-CDA to the deprecated package at
run time (its config loader and some charts) was the agenda's first item in
[docs/14](../docs/14_perspective_ai_engineer.md) §5.11; the next section records its removal.

## Step 4: gym-CDA runs without the deprecated package

| What | Before | After |
|---|---|---|
| `gym_continuousDoubleAuction_jax/config_loader.py` | re-exported `gym_continuousDoubleAuction.config_loader` | its own loader, same rules and API; looks in the repository root, then the wheel's packaged copy |
| `gym_continuousDoubleAuction_jax/visualize/` `episode_data`, `visualize_nav`, `visualize_orderbook`, `visualize_rewards`, `visualize_execution`, `inspect_latest_episode`, `inspect_latest_episode_json` | re-exported through `_shared.reexport` | copies, imports pointed at the JAX package; `visualize_orderbook` reads the layout from the JAX `state_helper` |
| `gym_continuousDoubleAuction_jax/bench/env.py`, `bench/profile.py` | stubbed gymnasium for the reference's `__init__` | no stub |
| `setup.py` | packaged only `deprecated/gym_continuousDoubleAuction` | packages `gym_continuousDoubleAuction_jax` too, with its own staged `config/` and the `jax` extra (`jax==0.12.1`, `optax==0.2.9`) |

Removing this package now waits on the parity tests that use it as their reference, and on the
`levels` observation mode (#535).

## Step 5: the deletion (issue #553)

The RLlib implementation was deleted once nothing needed it: gym-CDA ran without it (step 4), every
feature had a JAX counterpart (#546), the wheel installed without its stack (#555), and the JAX
tests and `cda_selfplay`'s compared against its outputs frozen as fixtures (#554, #556, #558, #559).
Its last state is the tag `rllib-final`, on `4d34236`; every `deprecated/...` path in the documents
is there.

| What | What happened |
|---|---|
| `deprecated/gym_continuousDoubleAuction/` (the package and its tests), `deprecated/docs/`, `deprecated/docker/ml/`, `deprecated/README.md` | deleted |
| `deprecated/MOVED.md` | moved here, `docs/history/rllib/MOVED.md` |
| `config/runtime_profiles.json`, and the `train_config.json` groups `rollouts`, `learner`, `algorithm`, `extensions`, `encoder`, the `tunable_constants.json` groups `runtime_env_vars`, `logging`, the `cli_defaults.json` groups `cda_compare`, `cda_export`, `cda_evaluate`, and the keys only RLlib read | deleted |
| `setup.py`'s `deprecated` mapping and `rllib` extra, `conftest.py`, the `pyproject.toml` testpaths and mypy files | gym-CDA only |
| `docs/18_configuration.md`'s RLlib-only sections | one-line stubs, keeping the section numbers |
| `test/golden/generate*.py` that ran the reference | kept, as the record of each fixture; they run only from a checkout of the tag |

## Not moved

| Path | Why it stays |
|---|---|
| `config/` | Both implementations read it. |
| `requirements.txt`, `requirements-lock.txt` | Ray and torch are still installed for the reference package and its tests. |
| `runs/` | Research evidence and run output, which must not be moved (AGENTS.md). |
| `packages/cda_selfplay/` | The JAX simulator. Its tests use the RLlib package as a reference, through the import name. |
