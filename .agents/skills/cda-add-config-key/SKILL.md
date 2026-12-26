---
name: cda-add-config-key
description: Add a new configurable value (an env or training knob), or turn a literal in Python into one. Use for "make X configurable", "add a knob", or whenever a change introduces a tunable number. A checklist of every place a key must reach.
---

# Add a config key

Values live only in `config/*.json` (AGENTS.md rule 1). Decide first which kind of key it is.

## Checklist, in order

1. **JSON.** Add the key, with a `_note_<key>` saying what it does and why the default is that
   value. Edit the root `config/`, never `gym_continuousDoubleAuction_jax/config/` (a gitignored
   build copy).
   - Env key: `env_defaults.json` **and** the `environment` group of `train_config.json`, with the
     same value.
   - Training key: the `train_config.json` group that owns it (`run`, `ppo`, `optimizer`,
     `league_self_play`).
   - Implementation constant: a `jax_*` group of `tunable_constants.json`.
2. **Env key:** add a field to `ExchgConfig` (`envs/exchg/exchg_helper.py`) or to the helper's own
   `*Config` tuple, and read it in that module's `from_config`. An override that nothing pops is
   refused there with `NotImplementedError`.
3. **Training key:** add a field to `RunConfig` (`train/train.py`) with `FROM_CONFIG` and an entry
   in its `sources`, or read it in `ppo.from_config` or `League.from_config`. A run flag goes in
   `train/cli.py`.
4. **Validation** that raises `ValueError` naming the key, in the `from_config` that reads it.
   Cover the range and, for a string, the allowed values.
5. **Consumer:** read it where it is used, with no literal default in a signature.
6. **Layout:** if it changes the observation or the action layout, bump the version in
   `envs/layout_version.py`, and add an env key the exchange reads only from `env_defaults.json` to
   `_LAYOUT_KEYS` in `train/train.py`. If a restore must not change it, add it to
   `config_fingerprint` in `train/checkpoint.py`.
7. **Tests:** one that a configured value reaches its consumer (`test/test_env.py`,
   `test/test_run_driver.py`), and one per validation error.
8. **Docs:** a row in `docs/18_configuration.md`. `test_docs_coverage.py` fails if a key or CLI
   flag is mentioned in no document. A new CLI flag goes in `docs/26_runbook.md`.
9. **Changelog:** a new section in `docs/17_changelog.md` (never edit an old one).

## Guardrails

- Default to the value that preserves today's behaviour, and say so in the note.
- Run the tests of the files you touched, then `python tools/check_links.py` (it must print `TOTAL 0`).
