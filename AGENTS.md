# AGENTS.md

Multi-agent continuous double auction with league self-play PPO, written in JAX
(`gym_continuousDoubleAuction_jax/`: pure functions over array state, `jit` and `vmap`). The RLlib
implementation (Gymnasium / RLlib `MultiAgentEnv`, Ray 2.57) is deprecated and kept in
`deprecated/` as the reference the JAX tests compare against (`deprecated/MOVED.md`). Documentation is in `docs/` (start at `docs/map.md`; research starts at `docs/research/README.md`); the findings
register is `docs/15_findings_and_recommendations.md` (open items only); every fixed problem is in
`docs/29_fixed_issues.md`, under its original ID. A fix moves its finding from 15 to 29; the other
docs describe the current code and link to 29 for a defect's history.

Every coding agent works from this file. `CLAUDE.md` only imports it, so a rule is written here and
nowhere else; text that cites "CLAUDE.md rule N" means rule N below. Each package under `packages/`
may have its own `CLAUDE.md` and `.claude/skills/`: read them before changing that package,
whichever app you are.

## Roles

- Either Claude Code or Codex may build a task; the other reviews it. Huan picks per task. If only
  one app is available, a separate session of it reviews, started from the PR and not from the
  build chat.
- **Builder:** work only on your own branch, `claude/<topic>` or `codex/<topic>`, started from
  `origin/master`. Never push to `master`. Start the PR description with `Builder: Claude Code` or
  `Builder: Codex`, then what changed, how it was tested, and what still needs a GPU run.
- **Reviewer:** only comment. Report findings in the chat or on the PR; never commit or push to the
  builder's branch. Rule 8 says what becomes an issue.
- **Handing over:** to pass unfinished work to the other app, either way, use the skill `handoff`. It
  puts a note in `.handoff/<topic>.md` on the branch; the receiver then owns that branch, whatever
  its prefix, and the giver stops committing to it. The note is deleted before the merge.
- **Huan merges.** No agent merges or turns on auto-merge. An AI review is optional and is never a
  required check.

## Skills, plugins and MCP servers

- **Never install one without asking Huan first**, in either app and at any level (user, project or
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
- `python -m pytest tests deprecated/gym_continuousDoubleAuction/test -q` (the repository checks and the
  reference package), and the tests of each package you changed: `gym_continuousDoubleAuction_jax/test`
  for gym-CDA itself (about an hour on one CPU; run the files you touched, and CI runs it all in four shards).
- CI is CPU only, and no test needs a GPU. GPU training and benchmarks run on Huan's PC in WSL2:
  say in the PR if one is needed.

## Rules

1. **Config is the only source of values.** Values live in `config/*.json` and are read through
   `config_loader`; no literal defaults in Python (`docs/18_configuration.md`). A new key goes in
   both `env_defaults.json` and `train_config.json`. `deprecated/gym_continuousDoubleAuction/config/` is a
   gitignored build copy: never edit it.
2. **History files are not edited to match the code.** `docs/16_verification_log.md` and
   `docs/17_changelog.md` record what was true when written. New facts get a new section.
3. **Run `pytest`, never `python test_x.py`.** `python -m pytest tests deprecated/gym_continuousDoubleAuction/test -q`
   runs the repository checks and the deprecated reference package's unit tests;
   `python -m pytest gym_continuousDoubleAuction_jax/test -q` runs gym-CDA's own. The reference package's `test/integration/` is ignored by default (`pyproject.toml` addopts) and
   runs only when named: `python -m pytest deprecated/gym_continuousDoubleAuction/test/integration -q`
   (about four minutes for both). CI's smoke run is
   `python deprecated/gym_continuousDoubleAuction/CDA_rand.py` (no arguments); `CDA_rand --steps 200 --agents 4`
   is the manual runbook check, and `python gym_continuousDoubleAuction_jax/CDA_rand.py --envs 64` is gym-CDA's. `test_lint` runs pyflakes over the package, `tools/` and the skill scripts, so unused imports fail the suite; `test_types` runs `mypy` over `envs/` (zero errors) and `ruff format --check .`, so run `ruff format .` before committing (dev extra: `pip install -e '.[dev]'`). `pytest --cov` fails below the floor in `pyproject.toml`.
4. **Test first, and show it failing.** A fix lands with a regression test that fails on the previous
   source (`git stash push -- gym_continuousDoubleAuction_jax/envs`, or the reference package's
   `deprecated/gym_continuousDoubleAuction/envs`, run, `git stash pop`).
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

The deprecated RLlib reference package:

- The env is `Exchg_Helper -> State_Helper -> Action_Helper` (two mixins; `SharedState` declares what they share)
  plus four composed components on `Exchg_Helper`: `reward_model`, `episode_status`, `info_builder`,
  `liquidation_engine`. Accounts: `cash`, `cash_on_hold`, `position_val`, `cost_basis`.
- Observation: 233 floats in `grid` mode (4 x 48 + 41), 305 in `levels` mode; the private block is
  41. `trade_history` N (default 0) adds 3N floats of recent prints before the private block.
  Five action heads, six reward terms, four encoders (`jepa` is the cda-jepa package). Skill `cda-doc-sync` recomputes these.
- NAV conservation, RLlib: `sum(NAV) + env.fees_collected == starting cash`.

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

## Local research workspace

On Huan's PC the primary checkout is `C:\Users\User\Documents\Code\GitHub\gym_CDA\gym-continuousDoubleAuction`
(`/mnt/c/Users/User/Documents/Code/GitHub/gym_CDA/gym-continuousDoubleAuction` from WSL).
The consolidated directory roles are:

- `docs/`: project and research documentation. `docs/research/` holds the current plan,
  readable protocols, reports, reproduction instructions and archived planning documents.
- `runs/`: local run output. Everything that existed before 2026-12-21 (run evidence, outputs,
  checkpoints, result archives) is under `runs/archive/`; new runs write to the other folders in `runs/`.
  `runs/archive/research/` holds the registered adapters, frozen protocol inputs, checksums,
  machine-readable tables and evidence verifier. The Stage 1c and Stage 2 run folders keep their names.
- `gym_continuousDoubleAuction_jax/`: gym-CDA, in JAX, built to the plan in
  `packages/cda_selfplay/docs/parity_plan.md`, with its tests and a register of every difference from
  the RLlib implementation (`docs/parity_divergences.md`). It reads the root `config/`, with no copy.
- `deprecated/`: the RLlib implementation (`gym_continuousDoubleAuction/`, still importable under that
  name), its documents (`docs/`) and its Docker image (`docker/ml/`). `MOVED.md` records every move.
- `packages/`: `cda_selfplay`, the JAX simulator, with its tests and documentation. The RLlib
  extension packages (`cda_jepa`, `cda_cbp`, `cda_disco_rl`) and the RSI judge and runner (`cda_rsi`)
  were removed on 2026-12-21; they stay in the git history.
- `.worktree/`: the workspace folder for the independent local linked worktree `wt-option-b`
  and the link `.worktree/runs` to `runs/archive` that keeps the frozen runners' relative
  run paths working. Stage 1c reproduction uses `.worktree/wt-option-b` at
  `73f7cfeb2f067088ddbcea0656f3a860ddcc414f`.
- `.ruff_cache/`: generated lint cache; the checkout also retains its `.venv`.

Run outputs, nested worktrees and caches are excluded by `.gitignore`. Registered research
scripts, protocol inputs, checksum manifests and historical launchers are tracked. Cloud
sessions and CI cannot rely on local run data or linked worktrees. Read the files when a task needs them. Never
delete, move or overwrite research evidence, run outputs or linked worktrees without Huan's
authorization. Package-owned docs and tracked fixtures remain with their component because the
package interfaces, tests and registered evaluators refer to them.
For Stage 1c WSL reproduction use `.worktree/wt-option-b/packages/cda_selfplay` under the primary checkout;
`../../../runs/research` and `../../../runs` resolve, through the `.worktree/runs` link, to the registered
inputs and raw run folders in `runs/archive/`. The frozen runners hold those relative paths, so the link
must exist (the workspace guide gives the commands) and the paths must not be edited.
The workspace guide is `docs/research/Research workspace.md`; its read-only verifier is
`runs/archive/research/verify_reproduction.py`. Keep frozen registration and runner bytes intact so their
run digests continue to address the original arrays. The current roadmap is
`docs/research/Self-play RSI design and implementation plan.md`. Superseded plans are under
`docs/research/archive/`; completed evidence bundles and legacy outputs are under `runs/archive/` too.
Stage 2 and training are currently paused.

## Code review rules

- Flag a change to reward, fill, fee or liquidation logic that comes without a test.
- Flag new randomness that takes no seed.
- Flag a literal default in Python that belongs in `config/` (rule 1).
