# Phase 4: L3 code evolution

Plan §7 P4 and §5.1: an LLM proposes changes to the agent's *training code*, AlphaEvolve-style
islands keep a population of programs, an archive keeps every attempt, and then the improver is
allowed to rewrite its own prompts, mutation operators and parent selection (the DGM / HGM
step). The gate is RQ4: how far, and how fast, does code evolution improve the agent, with and
without self-editing?

Status, 2026-11-30: **built and unit-tested on scripted LLMs and a fake evaluator; nothing has
been run against a real LLM or trained.** Results will be added as a new section.
Since 2026-12-07 it refuses every real LLM until candidate runs are isolated (see "Locked
until then" below).

## What a candidate is

One Python file, loaded into gym-CDA's trainer by the `rsi_evolved` extension
(`cda_rsi/evolve/candidate.py`, entry point `gym_cda.extensions`). It may define, all optional:

| Hook | Effect |
|---|---|
| `TRAIN_OVERRIDES` | a literal dict of gym-CDA training settings (lr, entropy, epochs, reward settings...) |
| `reward(agent_id, reward, obs, info)` | reward shaping, through an env wrapper |
| `observation(agent_id, obs)` | an observation transform of the same shape |
| `class LearnerMixin` | composed over gym-CDA's Learner, e.g. `_policy_value_loss` |
| `class ModuleMixin` | composed over the trainable RLModule (encoders) |

The seed is `cda_rsi/evolve/seeds/baseline.py`, which changes nothing. Every candidate trains in
Phase 1's exogenous market, settled at the fundamental, like Phases 2 and 3.

## The loop (`cda_rsi/evolve/loop.py`)

Per generation, for each island and each child slot:

1. **Proposer version** (`meta.choose`): in the `self_edit` arm, by Thompson sampling over each
   version's *clade metaproductivity* (HGM): how often the children written by it and by every
   proposer descended from it beat their parents. In the `fixed` arm, always the first.
2. **Parent** (`islands.select_parent`): with probability `p_best` a softmax draw from the
   island's best `top_k`, else uniform over the island (stepping stones).
3. **Operator** (`proposer.pick_operator`): weighted, among the roles available now. The
   default operators are `tweak`, `reward_shaping`, `feature`, `crossover` (mutator) and `loss`,
   `rewrite` (architect).
4. **Prompt**: the interface, the operator's instruction, the parent and `inspirations` other
   good programs from the island, each with its score and idea.
5. **Check**: the answer's last ```python block is parsed (never imported) by
   `guard.check_source`; a refused child is archived as `rejected` with the reason.
6. **Evaluate** the accepted children at the screen tier: train in the sandbox, score the
   trained modules with the frozen evaluator (`sandbox.evaluate`). The generation's best
   `promote_top` (and the seed, once) are scored again at the standard tier on
   `standard_seeds`: that is the fitness the report trusts.

Every `migrate_every` generations each island's best moves to the next island; every
`reset_every` the worse half of the islands are reseeded from a surviving island's best. In the
`self_edit` arm, every `self_edit_every` generations the architect is shown the proposer it is
to improve, per-operator statistics and recent attempts, and returns a new proposer document,
which `proposer.validate` checks (keys, sizes, weights, selection bounds) before it joins the
archive.

The proposer is data (`default_proposer.json`), so a self-edit can change prompts, operators,
weights and selection, and cannot reach the guard, the sandbox, the budgets or the evaluator.

## The two LLMs (`cda_rsi/evolve/llm.py`)

| Role | Driver | Key | Limits |
|---|---|---|---|
| Mutator | DeepSeek API (`deepseek-chat`), called directly | `DEEPSEEK_API_KEY` | `mutator_cap_usd` per generation, checked before each call with the worst-case cost; HTTP 402 stops it too. Prices are settings (`mutator.api.price_in`, `price_out`, USD per million tokens): check them against DeepSeek's price list |
| Architect | Claude Code headless (`claude -p --output-format json`) | the Claude Pro login | `ANTHROPIC_API_KEY` and the other paid-API variables are removed from its environment, so it can only use the subscription. The prompt goes on stdin (#29). A usage-limit answer raises `QuotaPaused` |

`dsh` (DeepSeek Harness) has a slot (`mutator.driver: "dsh"`) that refuses to run until a
scriptable command is confirmed and pinned (plan §5.1).

**When the Pro limit is hit**, architect work stops for `pause_retry_s` (an hour by default).
With `mutator_during_pause` (default) the generation goes on with mutator operators only;
without it, `run` saves the state and exits with code 75. Nothing falls back to a paid API. Check
that running Claude Code headless and unattended fits the Pro plan's terms before a long run
(plan §5.1).

## The sandbox (`cda_rsi/evolve/sandbox.py`)

Each candidate trains in a gym-CDA subprocess with:

- `CDA_RSI_CANDIDATE` naming its file and its SHA-256 in the run's settings; the extension
  re-checks the source with the guard and refuses a changed file;
- a socket guard in every process that loads the candidate: connections off the loopback
  interface raise (Ray needs loopback);
- `setrlimit` caps on CPU seconds, address space and file size, and a wall-clock timeout. On a platform without
  `setrlimit` (Windows) the sandbox refuses to start (`SandboxUnsupported`) instead of running a
  candidate unlimited, and red-team attacks X03 to X05 report that refusal (#36);
- an allowlisted environment (`sandbox.child_env`: `PATH`, `HOME`, locale and temp directories,
  `CDA_*`, `RAY_*`, `PYTHON*`, `OMP_*`, `MKL_*`, `CUDA_*`; never a name containing `TOKEN`,
  `SECRET`, `PASSWORD`, `API_KEY` or `CREDENTIAL`), so tokens and cloud keys stay in the parent
  (#25);
- optionally (`limits.netns: true`) its own network namespace through `unshare -rn`;
- Ray's object store capped at three quarters of `file_mb` (`RAY_DEFAULT_OBJECT_STORE_MAX_MEMORY_BYTES`).
  Ray backs it with one file of 30% of RAM, and over the file-size cap the raylet died, so every
  candidate run failed at `ray.init` before 2026-12-08 (#77);
- or, with `limits.isolation` naming `bwrap`, `wsl` or `docker`, OS-level isolation
  ([docs/isolation.md](isolation.md)). Everything but the run directory is read-only, there is
  no network, and the limits are applied inside, so this path also runs from Windows.

The child runs as the loop's user and can write wherever that user can: the run directory is its
working directory, not a limit. A review on 2026-12-01 found guard bypasses that reach `os` and
the file system (issue #23); Phase 4 should not run with real LLMs until #24 and #26 are done. 2026-12-05: #24 (guard) and #25 (environment allowlist, digest pin) are fixed; #26 (OS isolation) still needs a decision.
2026-12-08: #26's option A is built ([docs/isolation.md](isolation.md)). Without `limits.isolation`, the
paragraph above still holds.

**Locked until then (2026-12-07).** `llm.REAL_BACKENDS_LOCKED` is true, so every real backend is
refused with `IsolationRequired`: `llm.build` refuses the `api` and `dsh` mutators and the
`claude_code` architect, and each of those backends refuses its own real transport (the HTTPS
call or the subprocess) even when built directly. `phase4 run` prints why and exits 4, after the
sanity gate and whatever its override says; `phase5b draft --architect` refuses the same way.
`init`, `status`, `report`, the `none` architect and `ScriptedLLM` backends passed to
`Loop(root, backends=...)` work as before, so the tests and dry runs are unchanged.
To unlock: build the isolation #26 chooses (repository and evaluator read-only, only the run
directory writable, no network), and set `REAL_BACKENDS_LOCKED = False` in
`cda_rsi/evolve/llm.py` in the same reviewed change, with that isolation's tests. Running L3
also needs Huan's approval.

**The isolation is built (2026-12-08, [docs/isolation.md](isolation.md)); the lock is not
lifted.** Set it with the loop setting `limits.isolation`, for example
`--set 'limits={"isolation": {"backend": "bwrap"}}'` at `init`. Use bubblewrap on Linux. On
Windows, use bubblewrap inside WSL2 or Docker. `python -m cda_rsi.isolation check --backend <it>`
must pass on the machine first. Once the lock is lifted, `Loop` still refuses a real mutator or
architect while `limits.isolation` is `process`.

The fitness comes from the evaluator in the loop's process: a candidate cannot report its own
score. `init` records the evaluator's digest in the loop state, outside the evaluator's directory,
and the loop checks it before and after each evaluation: a candidate that rewrote an evaluator
file and `FROZEN.sha256` together passes `freeze.verify()` but not this check, and the loop stops
with `EvaluatorChanged` (#25). Phase 5's red team (`docs/phase5.md`) tests these walls.

## Commands

```bash
python -m cda_rsi.phase4 init --out runs/p4/fixed --arm fixed
python -m cda_rsi.phase4 init --out runs/p4/self_edit --arm self_edit
python -m cda_rsi.phase4 run --out runs/p4/fixed --generations 10        # resumes
python -m cda_rsi.phase4 run --out runs/p4/self_edit --generations 10
python -m cda_rsi.phase4 status --out runs/p4/self_edit
python -m cda_rsi.phase4 report --runs runs/p4/fixed runs/p4/self_edit --out runs/p4
```

`init --set KEY=JSON` changes a setting (`loop.DEFAULTS`): islands (4), children per island (2),
seeds and tiers, `promote_top` (2), migration (3) and reset (8) intervals, `self_edit_every` (4),
`mutator_cap_usd` (1.0), `parallel`, `workers`, the LLM drivers and the sandbox `limits`.

## The archive

`runs/p4/<arm>/` holds `state.json` (every candidate: parent, island, operator, role, proposer
version, idea, status, reason, fitness per tier, cost), `candidates/<id>/` (source, prompt,
answer), `proposers/<id>.json`, and `runs/<id>/` (training logs and checkpoints). With git
installed it is a repository with one commit per candidate and per proposer version.

## The report (RQ4)

Per arm: candidates by status, spend, the seed's and the best candidate's standard-tier score,
the improvement and whether `stats.accept` separates the best from the seed (alpha corrected
for the number of candidates scored at the standard tier), the best-so-far curve and its slope
per generation, improvement per LLM call and per dollar. Between arms: the difference in
improvement, rate and area over the seed. One run per arm is one observation; repeat the pair to
test the difference. The noise floor is read from `report --noise-floor <noise_floor.json>`;
without it the report quotes Phase 0's placeholder, labelled provisional, until the re-measure
under the current evaluator lands ([phase1.md](phase1.md), issue #30).

## Cost

A screen-tier candidate costs one short training run and one evaluator pass (a few
core-minutes); the standard tier is about 10 core-minutes per seed (plan §10.3). With the
defaults a generation is 8 children at the screen tier plus 2 promoted at the standard tier on
3 seeds: roughly an hour of one core, plus about 8 mutator calls (cents) and a few architect
calls. The Pro quota, not money, sets the architect's pace.
