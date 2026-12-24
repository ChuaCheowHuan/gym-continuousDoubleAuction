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
| 3b | 02 to 08 and 31 (the architecture, the market, the learning problem, the league), with their diagrams | this change |
| 3c | 10 to 14, 18, 23, 26 and 28 (testing, logging, perspectives, configuration, probe, runbook, glossary) | to follow |

## Why the package is kept, and still importable

The JAX port's tests check it against the RLlib env, step by step. That makes the RLlib package
the reference implementation for about twenty JAX test files, plus `packages/cda_selfplay`'s
accounting tests. The package therefore keeps its import name, `gym_continuousDoubleAuction`:

- `setup.py` maps it from `deprecated/` (`package_dir={"": "deprecated"}`), so `pip install -e .`
  and the wheel still provide `import gym_continuousDoubleAuction`.
- The root `conftest.py` puts this checkout's `deprecated/` first on `sys.path`, so a test always
  imports the copy beside it, not one an editable install of another checkout points at.
- `config_loader.config_dir()` looks for `config/` two levels up as well (the repository root,
  now that the package sits in `deprecated/`), then beside the package, then inside it.
- `visualize/paths.py` resolves the configured `../runs/...` paths against `deprecated/`, so
  they still reach the repository's `runs/`.

The JAX package still imports two things from it at run time: the config loader
(`gym_continuousDoubleAuction_jax/config_loader.py`) and the shared visualizers
(`gym_continuousDoubleAuction_jax/visualize/_shared.py`). Giving the JAX package its own copies
is separate work.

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

## Not moved

| Path | Why it stays |
|---|---|
| `config/` | Both implementations read it. |
| `requirements.txt`, `requirements-lock.txt` | Ray and torch are still installed for the reference package and its tests. |
| `runs/` | Research evidence and run output, which must not be moved (AGENTS.md). |
| `packages/cda_selfplay/` | The JAX simulator. Its tests use the RLlib package as a reference, through the import name. |
