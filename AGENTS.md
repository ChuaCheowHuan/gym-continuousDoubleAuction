# AGENTS.md

Multi-agent continuous double auction with league self-play PPO, written in JAX
(`gym_continuousDoubleAuction_jax/`: pure functions over array state, `jit` and `vmap`). The RLlib
implementation it replaced (Gymnasium / RLlib `MultiAgentEnv`, Ray 2.57) was deprecated and then
deleted (issue #553); it is in git history at the tag `rllib-final`, and the JAX tests compare against
its outputs, frozen as fixtures ([MOVED.md](https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction/blob/c12f7a0df6e09b19ff9fd0f2f069b1512174b3cb/docs/history/rllib/MOVED.md), at the last commit that had it). Documentation is in `docs/` (start at `docs/map.md`); the findings
register is `docs/15_findings_and_recommendations.md` (open items only); every fixed problem is in
`docs/29_fixed_issues.md`, under its original ID. A fix moves its finding from 15 to 29; the other
docs describe the current code and link to 29 for a defect's history.

Every coding agent works from this file. `CLAUDE.md` only imports it, so a rule is written here and
nowhere else; text that cites "CLAUDE.md rule N" means rule N below. Each package under `packages/`
may have its own `CLAUDE.md` and `.claude/skills/`: read them before changing that package,
whichever app you are.

## Roles

- Work has two seats, **Lead** (plans, reviews, analyses runs) and **Maker** (builds, tests, runs).
  Any agent harness may sit in either, and two sessions of one app may fill both. Huan picks per
  task. The loop, the experiment protocol and the session prompts are in skill `cda-seats`; an app
  that does not load skills reads `.agents/skills/cda-seats/SKILL.md`.
- **Maker:** work only on your own branch, `<app>/<topic>` (`claude/`, `codex/`, `antigravity/`,
  `deepseek/`, or your harness's short name), started from `origin/master`. Never push to `master`.
  Start the PR description with `Builder: <app>`, then what changed, how it was tested, and what
  still needs a GPU run.
- **Lead:** when reviewing, only comment. Report findings in the chat or on the PR; never commit or
  push to the Maker's branch. Rule 8 says what becomes an issue.
- **Handing over:** to pass unfinished work to another session or app, use the skill `handoff`. It
  puts a note in `.handoff/<topic>.md` on the branch; the receiver then owns that branch, whatever
  its prefix, and the giver stops committing to it. The note is deleted before the merge.
- **Huan merges.** No agent merges or turns on auto-merge. An AI review is optional and is never a
  required check.

## Skills, plugins and MCP servers

- **Never install one without asking Huan first**, in any app and at any level (user, project or
  repository). That includes enabling, updating or importing one, and adding a marketplace. Say what
  it is, who publishes it and why the task needs it, then wait for a yes.
- Writing or changing a project skill in `.agents/skills/` is ordinary work, reviewed in the PR.

## Avoiding clashes

- Before starting, run `gh pr list` and `gh pr diff <number> --name-only` for each open PR. Do not
  edit a file an open PR changes; if the task needs one, stop and say so.
- One task per PR, kept small (aim under about 400 changed lines).
- Two agents never share a working tree: use a worktree when another session has the checkout.

## Before you push

- `ruff format --check .`, then the two `ruff check` commands of the `lint` job in
  `.github/workflows/tests.yml`.
- `python -m pytest tests -q` (the repository checks), and the tests of each package you changed:
  `gym_continuousDoubleAuction_jax/test`
  for gym-CDA itself (about an hour on one CPU; run the files you touched, and CI runs it all in three shards).
- CI is CPU only, and no test needs a GPU. GPU training and benchmarks run on Huan's PC in WSL2:
  say in the PR if one is needed.

## Rules

1. **Config is the only source of values.** Values live in `config/*.json` and are read through
   `config_loader`; no literal defaults in Python (`docs/18_configuration.md`). A new key goes in
   both `env_defaults.json` and `train_config.json`. `gym_continuousDoubleAuction_jax/config/` is a
   gitignored build copy: never edit it.
2. **History files are not edited to match the code.** `docs/16_verification_log.md` and
   `docs/17_changelog.md` record what was true when written. New facts get a new section.
3. **Run `pytest`, never `python test_x.py`.** `python -m pytest tests -q` runs the repository checks;
   `python -m pytest gym_continuousDoubleAuction_jax/test -q` runs gym-CDA's own (about an hour). CI's
   smoke run is `python gym_continuousDoubleAuction_jax/CDA_rand.py` (no arguments);
   `CDA_rand.py --steps 200 --agents 4 --envs 64` is the manual runbook check. `test_lint` runs pyflakes over the package, `tools/` and the skill scripts, so unused imports fail the suite; `test_types` runs `mypy` over the files `[tool.mypy]` lists (zero errors) and `ruff format --check .`, so run `ruff format .` before committing (dev extra: `pip install -e '.[dev]'`). `python -m pytest gym_continuousDoubleAuction_jax/test --cov` fails below the floor in `pyproject.toml` (92%).
4. **Test first, and show it failing.** A fix lands with a regression test that fails on the previous
   source (`git stash push -m <tag> -- gym_continuousDoubleAuction_jax/envs`, run, then `git stash
   apply` that entry and drop it: the stash stack is shared between worktrees).
5. **Atomic commits**, one fix per commit: code, then tests, then docs. After a PR merges, restart
   the working branch from `origin/master`.
6. **Do not rest a claim on a review.** Reproduce it first (skill `cda-verify-finding`).
7. **Counts move together.** A new test file changes the unit total, the suite total, the code size
   in `docs/14_perspective_ai_engineer.md` and the inventory in `docs/10_testing.md`
   (skill `cda-doc-sync`; `tools/check_links.py` must report 0 broken links; `test_links` runs it over README, `docs/` (`docs/CONTRIBUTING.md` included), `AGENTS.md`, `CLAUDE.md` and the skills).
8. **Reviews file, they do not fix.** When asked for a review, file each confirmed finding as a
   GitHub issue with a severity label (`S1-blocking` to `S4-minor`) plus `bug`, `enhancement`,
   `documentation`, `test-gap` or `refactor`, an issue type (Bug, Task or Feature), and `agent`
   (an AI agent can finish it) or `req_human` (it needs a decision, a merge, compute or access). An
   issue that needs both is split into sub-issues (skill `cda-issue-triage`). Do not open a PR
   unless asked.

## Facts worth not re-deriving

- gym-CDA (JAX): the env's state is an `EnvState` of arrays, and `reset` and `step` are pure functions
  (`envs/continuousDoubleAuction_env.py`, the work in `envs/exchg/`). Accounts are one `Accounts` of
  arrays, one entry per trader (`cash`, `cash_on_hold`, `position_val`, `cost_basis`, ...), in integer
  money units of 10^-8 (`envs/account/money.py`). Prices are integer ticks; the book is a fixed number
  of slots a side (`jax_exchange.book_capacity`).
- Observation: 233 floats in `grid` mode (4 x 48 + 41), 305 in `levels` mode (4 x 66 + 41). Five action heads,
  six reward terms, the `mlp` encoder only. Every difference from the RLlib implementation is an
  entry in `gym_continuousDoubleAuction_jax/docs/parity_divergences.md`.
- NAV conservation, JAX: `nav_residual` (sum of NAV + fees - starting cash, integer units) is exactly 0.

## GitHub in this environment

- Links with a `#fragment` were wrapped in backticks by the proxy in some issue bodies. Link to
  files, not anchors, in issue text.
- `gh api repos/<owner>/<repo>/issues -X POST -f type=Bug ...` sets the issue type (2026-12-18);
  `gh issue create` does not. Commands are in skill `cda-issue-triage`.
- A label that does not exist makes the issue tool's create call fail; create it first.
- Issue footer: name the app that wrote it, for example
  `_Generated by [Claude Code](https://claude.ai/code)_` or `_Generated by Codex_`.

## Skills

Project skills are in `.agents/skills/`, which Codex reads; `.claude/skills/` is a copy for Claude
Code. Both apps create and edit a repository skill only in `.agents/skills/`, then run
`python tools/sync_skills.py` and commit both folders. Never create or edit one in `.claude/skills/`,
even where a tool puts it there by default. The script stops without copying if that folder holds
work `.agents/skills/` does not, and `test_sync_skills` fails when the two differ. The full proposal, with the ones not yet built,
is `docs/27_agent_skills.md`.

## Local workspace

On Huan's PC the primary checkout is `C:\Users\User\Documents\Code\GitHub\gym_CDA\gym-continuousDoubleAuction`
(`/mnt/c/Users/User/Documents/Code/GitHub/gym_CDA/gym-continuousDoubleAuction` from WSL). The directory roles are:

- `docs/`: the project's documentation.
- `gym_continuousDoubleAuction_jax/`: gym-CDA, in JAX, built to the plan in its `docs/parity_plan.md`, with
  its tests and a register of every difference from the RLlib implementation (`docs/parity_divergences.md`).
  It reads the root `config/`, with no copy.
- `runs/`: local run output, gitignored (`log_base_dir` and `episode_data_dir` in `config/train_config.json`).
- `packages/`: none at present. A package added there may have its own `CLAUDE.md` and `.claude/skills/`, and
  the dev venv, the pins and CI pick it up (`tools/dev_env.py`, `test_pins.py`, `test_ci_configuration.py`).
- `docker/gpu/Dockerfile`: the GPU image (`docs/26_runbook.md` section 26.1.1).
- `.ruff_cache/`: generated lint cache; the checkout also retains its `.venv`. In WSL the CUDA venv is
  `~/venvs/gymcda`.

Removed, and in the git history: the RLlib implementation, its documents and its Docker image (`deprecated/`,
issue #553, at the tag `rllib-final`; [MOVED.md](https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction/blob/c12f7a0df6e09b19ff9fd0f2f069b1512174b3cb/docs/history/rllib/MOVED.md) records every move); the RLlib extension
packages and the RSI judge and runner (2026-12-21); the self-play research (2026-12-26: the research layer,
`docs/research/`, `packages/cda_selfplay`, `runs/archive/` and the Stage 1c and Stage 2 worktree, changelog §234
to §237; the last Stage 2 branch is at the tag `stage2-option-h-final`); and `docs/history/` (2026-12-26, changelog §242). Research starts again from scratch on the
JAX version. Never delete, move or overwrite run outputs without Huan's authorization.

## Code review rules

- Flag a change to reward, fill, fee or liquidation logic that comes without a test.
- Flag new randomness that takes no seed.
- Flag a literal default in Python that belongs in `config/` (rule 1).
