# Contributing

You are free to download, clone, fork and use this repository. If you find it useful, please
**reference it** in your work (see [How to cite](../README.md)).

Pull requests are welcome. **Open an issue first** to agree on the scope, so nobody's time is
wasted on work that will not be merged.

---

## 1. Set up

Python 3.12 is the only version CI tests. One venv holds gym-CDA and every package under
`packages/`, all editable:

```bash
python3.12 tools/dev_env.py                 # .venv, CPU torch as on CI
python3.12 tools/dev_env.py --torch cu132   # or the CUDA build (Windows: py -3.12 ...)
source .venv/bin/activate                     # Windows: .venv\Scripts\Activate.ps1
```

`tools/dev_env.py` checks out the four fork submodules, installs torch, `requirements-lock.txt`,
gym-CDA with its `dev` and `plot` extras and each package with its own, then checks that every
package imports from the checkout, `pip check` and cda_rsi's evaluator freeze. Run it again to
update the venv; `--recreate` starts from an empty one and `--check-only` only checks. On
Windows, run `git config core.autocrlf false` before checking out: the evaluator's freeze check
hashes file bytes, so a CRLF checkout refuses to score.

For gym-CDA alone (the JAX package, with the deprecated RLlib package it still reads its config
loader from and its tests compare against):

```bash
python3.12 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
pip install -e ".[dev,plot]"               # pytest, pyflakes, hypothesis, pytest-cov, mypy, ruff
pip install "jax==0.12.1" "optax==0.2.9"   # CPU JAX
```

On a CPU-only machine, install the CPU torch wheel first ([00_getting_started.md](00_getting_started.md) §0.3).

## 2. The rules a change has to follow

| Rule | What it means in practice | Details |
|---|---|---|
| **Config is the only source of values** | Values live in `config/*.json` and are read through `config_loader`. No literal defaults in Python. A new key goes in both `env_defaults.json` and `train_config.json`. Never edit `deprecated/gym_continuousDoubleAuction/config/`: it is a gitignored build copy | [18_configuration.md](18_configuration.md) |
| **Test first, and show it failing** | A fix lands with a regression test that fails on the previous source: `git stash push -- gym_continuousDoubleAuction_jax/envs`, run the test, `git stash pop` | [10_testing.md](10_testing.md) |
| **A JAX change keeps the register honest** | A change that makes the JAX implementation behave differently from the RLlib reference adds or updates an entry, with its reason, in the [divergence register](../gym_continuousDoubleAuction_jax/docs/parity_divergences.md) | |
| **Atomic commits** | One fix per commit, in the order code, then tests, then docs | |
| **Reproduce before you fix** | A claim from a review, a linter or a bot is reproduced on the current source before anything is built on it | [`cda-verify-finding`](../.agents/skills/cda-verify-finding/SKILL.md) |
| **History is append-only** | [16_verification_log.md](16_verification_log.md) and [17_changelog.md](17_changelog.md) record what was true when they were written. New facts get a new section; old ones are not edited to match the code | |
| **Counts move together** | A new test file changes the unit total, the suite total, the code size in [14](14_perspective_ai_engineer.md) and the inventory in [10](10_testing.md) | [`cda-doc-sync`](../.agents/skills/cda-doc-sync/SKILL.md) |

## 3. Check before you push

```bash
ruff format .                                                      # the suite fails on unformatted code
python -m pytest gym_continuousDoubleAuction_jax/test -q           # gym-CDA's suite, ~1 hour on one CPU: run the files you touched
python gym_continuousDoubleAuction_jax/CDA_rand.py --envs 64       # the JAX smoke run
python -m pytest tests deprecated/gym_continuousDoubleAuction/test -q               # repository checks + the reference package, ~3 minutes
python deprecated/gym_continuousDoubleAuction/CDA_rand.py                      # CI's random-agent smoke run
python -m pytest deprecated/gym_continuousDoubleAuction/test/integration -q   # real RLlib builds, ~3.5 minutes
python tools/check_links.py                            # must report 0 broken links
```

The suite also runs:

- `pyflakes` over the package, `tools/` and the skill scripts, so an unused import fails;
- `mypy` over `envs/`, which must have zero errors;
- `ruff format --check .`;
- the link checker, over `README.md` and `docs/`, `AGENTS.md`, `CLAUDE.md` and the skills.

`pytest --cov` fails below the floor set in `pyproject.toml`.

To see the pyflakes messages directly, run `python -m pyflakes deprecated/gym_continuousDoubleAuction`
(pyflakes is in the `dev` extra). The Hypothesis-driven `test_orderbook_properties.py` runs in the
unit step; if it fails, the shrunk failing example it prints is the bug report.

The `packaging` CI job also builds the wheel and imports it from a directory with no checkout.
Reproduce it with `python -m build --wheel` and a clean venv if you touched `setup.py`,
`MANIFEST.in` or the config tree.

The push credential used by the hosted review sessions has no `workflow` scope, so a change to
`.github/workflows/` from one of those is rejected on push ([17](17_changelog.md) §37). Make
workflow edits from a local checkout.

To run all of this before every push, enable the repository's pre-push hook once per clone:

```bash
git config core.hooksPath .githooks
```

It runs `tools/local_ci.py`: gym-CDA's CI steps on every push, and a package's when the push
changes it or gym-CDA's own code, on the pushed commit, in WSL on Windows ([10_testing.md](10_testing.md) §7).
`python tools/local_ci.py --list` shows what a run would cover; `git push --no-verify` skips it
once.

What CI runs, job by job, is in [10_testing.md](10_testing.md). The JAX suite runs in four shards
(`tools/jax_test_shards.py`). A new JAX test file goes to `core` unless the tool names it in another shard.

### Pins

Each pinned version has one value. Where a file can read it from one place, it does; where it
cannot (a package's extras, a workflow step), the copy is kept and `test_pins.py` fails when the
copies disagree. To move a pin, change it where it is set, run `pytest
tests/test_pins.py`, and change each copy it names.

| Pin | Set in | Also, kept equal by `test_pins.py` |
|---|---|---|
| torch (CPU, CI and the lock) | `requirements-lock.txt` | read by every workflow, `tools/local_ci.py` and `tools/dev_env.py --torch cpu`; copied in `deprecated/docker/ml/dockerfile_ray_torch` |
| torch (CUDA, the GPU PC) | `tools/dev_env.py` (`TORCH["cu132"]`) | none |
| ruff | `setup.py` (`dev`) | the packages' extras, the workflows' lint steps, `tools/local_ci.py` |
| pyflakes | `packages/cda_cbp/pyproject.toml` (`dev`) | `cda_rsi`'s `dev` extra, the workflows' lint steps, `tools/local_ci.py` |
| mypy | `setup.py` (`dev`) | `cda_cbp`'s `dev` extra |
| gym-CDA ref a package's CI pins | its workflow's `gym_cda_ref` matrix | `tools/local_ci.py` (`--ci-pins`); cda_cbp's `gymcda` extra |

The packages' `gymcda` extras pin gym-CDA by commit: 2.7.0 (`1e35ea0`) for cda_jepa, cda_cbp and
cda_disco_rl, and `cf807c3` for cda_rsi, which needs `informed_traders.size_mode` (gym-CDA PR 417).

## 4. Documentation

Everything except `README.md` lives in `docs/`; its [index](map.md) says which document owns
which topic. `README.md` is an overview only: put detail in the document that owns the topic, and
link to it.

When you change behaviour, update the document that describes the current state of that area,
including its diagrams. For a change worth recording, add a new section to
[17_changelog.md](17_changelog.md).

A change to behaviour is recorded in three places by convention: the finding or its status in
[15](15_findings_and_recommendations.md) (open) or [29](29_fixed_issues.md) (fixed), the
measurement in [16](16_verification_log.md), and the narrative in [17](17_changelog.md). A change
to the test inventory updates the file inventory and its totals in [10](10_testing.md), the one
place they are stated, and the code size in [14](14_perspective_ai_engineer.md).

An extension package documents itself in its own `docs/` under `packages/<name>/`; gym-CDA's
`docs/` documents only the contract and the steps on this side, in [30](../deprecated/docs/30_extensions.md).

## 5. Reviews and issues

A review files each confirmed finding as a GitHub issue rather than fixing it in place. Each
issue gets:

- a severity label, `S1-blocking` to `S4-minor`;
- one of `bug`, `enhancement`, `documentation`, `test-gap` or `refactor`;
- an issue type: Bug, Task or Feature.

The findings register is [15_findings_and_recommendations.md](15_findings_and_recommendations.md) for
what is open; a finding moves, under the same ID, to [29_fixed_issues.md](29_fixed_issues.md) when it
is fixed.
