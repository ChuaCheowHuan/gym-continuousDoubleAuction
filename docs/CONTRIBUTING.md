# Contributing

You may download, fork and use this repository. If it helps your work, please [cite it](../README.md).

Pull requests are welcome. **Open an issue first**, so that we agree on the scope before you spend time.

```mermaid
flowchart LR
    I["Open an issue"] --> S["Set up"]
    S --> T["Write a failing test"]
    T --> F["Fix it"]
    F --> D["Update the docs"]
    D --> C["Run the checks"]
    C --> P["Pull request"]
```

## 1. Set up

You need Python 3.12.

```bash
python3.12 tools/dev_env.py          # Windows: py -3.12 tools/dev_env.py
source .venv/bin/activate            # Windows: .venv\Scripts\Activate.ps1
```

This makes `.venv` with the exact versions that CI uses, and checks it. Run it again to update, with `--recreate` to start afresh or `--check-only` to change nothing. For a GPU, install the CUDA build of the same `jax` afterwards.

Without the script, make a virtual environment and run `pip install -e ".[dev,plot]"`.

## 2. Rules

| Rule | In practice |
| --- | --- |
| **Values live in the config** | no default values in Python; a new market key goes in both `env_defaults.json` and `train_config.json` ([18](18_configuration.md) §7) |
| **Test first** | a fix comes with a test that fails without it |
| **Reproduce first** | confirm a reported problem on the current code before you fix it |
| **One fix per commit** | code, then tests, then docs |
| **Record differences** | if the market now behaves differently from the RLlib version, add an entry to the [register](33_divergence_register.md) |
| **Do not rewrite history** | [16](16_verification_log.md) and [17](17_changelog.md) only get new sections |
| **Keep counts right** | a new test changes [10](10_testing.md) and the code size in [14](14_perspective_ai_engineer.md) |

`gym_continuousDoubleAuction_jax/config/` is a build copy. Never edit it.

## 3. Check before you push

```bash
ruff format .
ruff check .
python -m pytest tests -q
python tools/check_links.py
```

Then run the tests of the files you changed. All of `gym_continuousDoubleAuction_jax/test` takes about an hour on one CPU, and CI runs it for you in three parts. `python -m pytest gym_continuousDoubleAuction_jax/test --cov` also checks the coverage floor.

If you touched `setup.py`, `MANIFEST.in` or `config/`, build the package too: `python -m build --wheel`.

A new test file runs in the `core` part of CI unless [`jax_test_shards.py`](../tools/jax_test_shards.py) puts it elsewhere.

**Automatic checks.** Run this once per clone to run CI's quick steps (lint, repository checks, package build, but not the JAX suite) before every push:

```bash
git config core.hooksPath .githooks
```

It tests the commit being pushed, in WSL on Windows. `python tools/local_ci.py --list` shows what it would run, and `git push --no-verify` skips it once.

### Pins

Each pinned version is set in one place. Where a copy is needed, `tests/test_pins.py` checks that it matches.

| Version | Set in | Copy |
| --- | --- | --- |
| ruff | `setup.py` | `.github/workflows/tests.yml` |
| mypy | `setup.py` | none |
| jax, optax | `setup.py` | `requirements-lock.txt` |

## 4. Documentation

All of it is in `docs/`, and the [map](map.md) says which page owns which topic. `README.md` is an overview only.

- When behavior changes, update the page that describes it, **diagrams included**.
- Describe the code as it is now. What it used to do belongs in [17](17_changelog.md).
- Write short sentences and plain words.
- A fixed finding moves from [15](15_findings_and_recommendations.md) to [29](29_fixed_issues.md) and keeps its ID.

## 5. Reviews and issues

A review reports problems as GitHub issues and does not fix them. Each issue gets:

- a severity, `S1-blocking` to `S4-minor`;
- a kind: `bug`, `enhancement`, `documentation`, `test-gap` or `refactor`;
- an issue type: Bug, Task or Feature;
- `agent` if an AI agent can finish it, or `req_human` if it needs a person.

AI agents also follow [`AGENTS.md`](../AGENTS.md).
