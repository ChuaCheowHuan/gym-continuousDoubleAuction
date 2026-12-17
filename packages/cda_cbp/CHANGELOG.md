# Changelog

## Unreleased

- **`tests/test_docs.py` reads the docs as UTF-8.** It used the platform's encoding, so on
  Windows (cp1252) the settings-table and link tests failed with `UnicodeDecodeError` on five
  files. This workflow's read-only token and SHA pins are checked by gym-CDA's
  `test_ci_configuration.py` (gym-CDA's changelog, §147).
- **CI tests against the gym-CDA beside it as well as the pin.** `.github/workflows/cda_cbp.yml` now also runs when gym-CDA's own code changes, and tests against the gym-CDA of the commit under test (`tree`, `pip install ../..`), beside the pinned 2.7.0; both gate.
- **`lop`'s `AdamGnT` is used as it is; `CBPAdamGnT` is gone.** It subclassed `AdamGnT` with a
  copy of its `step`, changed only to cache the two beta scalars per param group (#16, #24). `lop`
  code is called from here, never copied in, so the Learner registers `lop.utils.AdamGnT` itself
  and `cda_cbp/optim.py` and `tests/test_adam_gnt_optim.py` are removed. The maths and the
  optimiser state are unchanged, so checkpoints load as before; #24's saving (two scalar
  allocations per parameter per step, visible only on a GPU learner) goes. `tests/test_lop.py`
  checks that no class here extends a `lop` class.
- **This package lives in gym-CDA's repository, under `packages/cda_cbp`** (gym-CDA PR 420),
  with its history. The install commands name `git+https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction#subdirectory=packages/cda_cbp`;
  CI is gym-CDA's `.github/workflows/cda_cbp.yml`.
- **cda-jepa comes from the same checkout, not a pinned commit.** The `test` extra no longer
  lists `cda-jepa @ git+https://github.com/ChuaCheowHuan/cda_jepa@dab4583c` (that repository is
  being retired); CI and docs/development.md install `packages/cda_jepa`, so every commit is
  tested against the cda-jepa beside it. The weekly drift step for cda-jepa is gone: every run
  now uses the current one. CI's gym-CDA pin moves from `3ae05e0` (2.3.0) to `1e35ea0` (2.7.0,
  what the `gymcda` extra installs), because cda-jepa needs gym-CDA 2.7 or later.
- **README: compatibility with Ray 2.57.2 and how cda_rsi used this package** (docs only). The
  suite passed on gym-CDA's Ray 2.57.2; cda_rsi's L2 searches ran `ppo_cbp` (S1's best member,
  no candidate).
- **`count_rule: "nature"` caps its counter at one pending unit (#26, #18).** It spends at most
  one unit per layer per step, so whenever `|eligible| · ρ > 1` the counter grew without bound.
  Nothing changes at the shipped `1e-4`. `arxiv` and `lop` keep their surplus and spend it as
  units mature, as both papers' counters do (the owner's choice, 2026-12-06).
- **gym-CDA is no longer required by name (#44, gym-CDA #400).** Nobody holds
  `gym_continuousDoubleAuction` on PyPI, so `pip install cda-cbp` without gym-CDA would have
  fetched whatever someone uploaded under it. `dependencies` is empty; the new `gymcda` extra
  points at gym-CDA's repository (2.7.0, pinned by commit), and `cda_cbp/_gym_cda.py` checks
  on import that gym-CDA `>=2.1,<3` is installed, naming the install command when it is not.
- **pyflakes pinned to 4.1.0 in the `dev` extra (#40)**, like ruff and mypy. The workflow's lint
  step needs the same pin, applied by hand (it needs the `workflow` scope).
- **Fixed: `metrics_only` with several learners keeps the ranks in step (#38).** `_cbp_run` fell
  back to zero statistics for a layer this learner did not see only when the run replaced units,
  but `synchronise_stats` all-reduces under `metrics_only` too, so one learner entered the
  collective and the other skipped it. The fallback now follows the world size
  (`_cbp_synchronises`). A two-process gloo test covers both modes.
- **Tests of gym-CDA's code removed.** Two effective-rank tests in `test_cbp.py`, and
  `test_they_agree` and `test_a_tensor_that_requires_grad` in `test_moved_checks.py`, tested
  gym-CDA's `probe.rank.effective_rank`, which `cbp.effective_rank` only calls. The two
  `test_off_resolves_to_*` tests in `test_wiring.py` ran with CBP off. One device test was
  already covered by `test_the_learner_derives_the_device_from_the_weights`. The one check of
  this package's own rank argument (NaN below two rows) is now in `TestMetrics`, and
  `test_moved_checks.py` is gone.
- **Docs.** The README names the algorithms CBP runs under (PPO, APPO, IMPALA; not SAC). The suite
  takes about a minute, not 20 s. The human label is `req_human`.

- **SAC is listed as not declared.** gym-CDA 2.5 adds a hybrid-action SAC to its `algorithm`
  menu. Its actor and twin critics have separate networks and four optimisers, not the trunk and
  single optimiser CBP replaces units in, so CBP does not declare it and gym-CDA refuses the
  pair. `cda_cbp.NOT_DECLARED` records each such entry with its reason; `tests/test_algorithms.py`
  checks every menu entry is declared or listed, and that gym-CDA refuses a listed one.
- **Runs under gym-CDA's APPO and IMPALA.** gym-CDA 2.4 adds an `algorithm` key and an
  `Extension.algorithms` field, PPO only by default (gym-CDA docs/32). CBP acts on the optimiser
  step and the trunk's layers, not on a loss, so `EXTENSION` declares `ppo`, `appo` and
  `impala`; on an older gym-CDA the field is left out and it runs as before.
  `tests/test_algorithms.py` runs one real iteration under each.
- **A test that could not fail removed.** `tests/test_lop.py` no longer has `test_it_is_importable`, a `hasattr` check that the byte-for-byte test beside it (which imports each module) and every other test already cover.
- **Optimiser ownership and allocation (#22, #24).** `AdamGnT` is subclassed as `CBPAdamGnT`,
  which keeps the authors' update but builds its beta scalars once per param group instead of
  once per parameter per step. `select_and_replace` also caches the previous eligible count
  for `arxiv`, so the common step advances its counter without reading the count back from
  the device; the read happens only when a replacement becomes possible. A replacing run lets
  the base Learner register first, requires exactly one default `torch.optim.Adam`, replaces
  it with `CBPAdamGnT`, and raises if a base mixin registered a second optimizer or param
  group.
- **Agent fixes (2026-11-09).** #10 (LSTM padding), #11 (GAE pass), #12 (settings types),
  #14 (checkpoint RNG and counter), #19/#20 (CI pins and lint), #25 (version metadata),
  #27 (rank sample), #28 (saturation), #29 (dead check), #30 (CI hardening) and #31
  (several learners). The human-decision and GPU-measurement issues are untouched.
- **LSTM padding is excluded from CBP statistics (#10).** The hook applies RLlib's
  `loss_mask`, for the statistics and the rank sample, so a stateful encoder's zero-padded
  timesteps are not counted as activations.
- **The GAE value pass no longer enters the statistics (#11).** Collection is bracketed by
  `_uncompiled_update`, so the connector's `compute_values` forward is ignored rather than
  merged into the critic's first utility update.
- **Settings are type- and range-checked (#12).** `"metrics_only": "false"` and
  `"replacement_rate": "1e-4"` are refused instead of silently running the wrong
  experiment; `metrics_every_n_updates >= 1` and `dead_unit_threshold >= 0`.
  `compensate_mean` with `scope: "recurrent"` warns.
- **A resume keeps the replacement RNG and the update counter (#14).** Both ride in the
  checkpoint's CBP block, so the units drawn after a resume match an uninterrupted run and
  the metrics cadence does not restart.
- **CI pins both upstream repos and checks lint/types (#19, #20).** `GYM_CDA_REF` and
  cda-jepa are pinned by commit, a weekly scheduled run tracks `master`/`main`, and a lint
  job runs `ruff format --check .` and pyflakes while the test job runs mypy. A `dev` extra
  installs the tools.
- **The version comes from the installed metadata (#25).** `pyproject.toml`'s version is
  the one source; the test fails on a stale editable install.
- **The rank sample merges every call in a step (#27).** A layer that runs more than once
  (MoE experts, the JEPA trunk) no longer has the effective-rank metric measured on its
  last call alone.
- **Saturation is measured only for bounded activations (#28).** Tanh and sigmoid keep the
  metric; GELU/ReLU layers omit it, so a healthy strongly active GELU unit is not counted
  as saturated.
- **The dead "CBP twice" check is gone (#29).** No supported gym-CDA has `cbp_enabled` or
  `cbp_metrics_only`, and the branch could not run.
- **CI is hardened (#30).** The workflow has `contents: read`, actions are pinned by SHA,
  and Dependabot keeps the pins current.
- **Several learners can replace (#31).** Each layer's statistics are all-reduced across
  the learner group before the utility update, so every learner ranks and replaces the same
  units; the config no longer refuses `num_learners > 1`.
- **Review and tidy-up (2026-11-08).** Five new findings filed (#27-#31); the open review issues
  labelled `agent` or `human`, with #13, #15, #16 and #18 split into sub-issues (#19-#26).
- **Stale names fixed (#17).** The no-replaceable-layer warning names
  `extension_settings["cbp"]["scope"]` instead of gym-CDA's old `cbp_scope`; docstrings and
  `docs/continual_backprop.md` point at this repository's docs or name gym-CDA's;
  `docs/settings.md` says `replacement_rate` and `maturity_threshold` count iterations under
  `fire_on: "iteration"`.
- **Tests: 203 to 172, about twice as fast.** Duplicates, constant and source-text checks, and a
  test that skipped on every supported gym-CDA were removed; the tests that build an `Algorithm`
  share one Ray session, and the checkpoint tests read the same firing run as the update tests
  instead of training an identical one. docs/development.md lists the files.
- **Agent skills and CLAUDE.md.** `cbp-verify-finding` (with `hook_rows.py`, which prints what the
  hooks counted beside `loss_mask`) and `cbp-doc-sync` (with `check_docs.py`).

- **Docs brought up to date.** `docs/continual_backprop.md` names the settings as they are now
  (`metrics_only`, `scope`, ... rather than `cbp_*`), describes how gym-CDA composes the mixin
  through its extension point, and lists this repository's files; its banner is one paragraph.
  `docs/settings.md` drops the rule about gym-CDA's own CBP (no supported gym-CDA has it) and the
  notes that repeated the rules, and names the settings in the rest. `docs/metrics.md` links the
  cadence caveat here rather than to a gym-CDA section that no longer exists. The README draws how
  `lop`, this package and gym-CDA fit.

- **The `jepa` tests use whichever package provides `jepa`.** gym-CDA's own `jepa` (2.2 and
  earlier) or cda-jepa's, which the test extra now installs. The JEPA Learner is looked up
  through gym-CDA's registry instead of imported from `gym_continuousDoubleAuction.train.model.jepa_learner`,
  a config selecting cda-jepa's `jepa` enables its extension, and without either the tests skip
  (`tests/conftest.py`, `requires_jepa`). The research note links point at cda-jepa's `docs/jepa.md`.

## 0.2.0

- **Version 0.2.0.** gym-CDA records this beside every checkpoint that enables `cbp`. Checkpoints
  written on `main` between #5 and this bump say 0.1.0, though they ran these defaults; their
  recorded settings (`optimizer`, `count_rule`) tell them apart from 0.1.0 proper.
- **The loss-of-plasticity code is a submodule.** `third_party/loss-of-plasticity` pins the
  authors' repository; the wheel installs its `lop`, `lop.utils` and `lop.algos` unchanged, and
  ships its licence. Clone with `--recurse-submodules` (docs/development.md).
- **`optimizer` setting, `adam_gnt` by default.** When units are replaced, CBP builds the authors'
  `AdamGnT` (imported from `lop`) with gym-CDA's Adam settings, and a replacement resets the
  replaced weights' timestep as well as both moments, as arXiv Algorithm 2 specifies.
  `torch_adam` keeps the old behaviour. A settings block without the key (a checkpoint written
  before it) means `torch_adam`, so a resumed run trains as it did.
- **Tuned Adam keeps AdamGnT.** A run that sets gym-CDA's `adam_betas` or `adam_weight_decay`
  still trains with `AdamGnT`, with those values; it needs the gym-CDA that composes tuned Adam
  inside the extensions (gym-CDA #335). `test_adam_gnt.py` checks the optimiser's type both ways.
- **`count_rule` setting, `arxiv` by default.** `arxiv` follows arXiv Algorithms 1 and 2: the
  counter grows by `n_l · ρ` (the layer's width) while any unit is eligible, and a step replaces
  every whole unit it holds. `lop` is the authors' GnT with `accumulate=True`, which grows it by
  `|eligible| · ρ` and so replaces more slowly while units mature; `arxiv` meant this until #2.
  `nature` keeps the old cap of one per layer per step, and is what a settings block without the
  key means.
- **Heads other extensions add are reset too.** A replacement zeroes the new unit's outgoing
  weights in every head gym-CDA reports for the trunk, `TrunkOutput.extra_heads` included, so
  cda-discorl's `aux_pi` and `disco_heads` no longer read a replaced unit with the old unit's
  weights (#3). `tests/test_extra_heads.py`.
- **Needs gym-CDA 2.1** (`>=2.1,<3`), for `extra_trunk_heads` and lazy extension loading (#4).
- **Reference test against the authors' code.** `tests/test_lop_reference.py` runs this package's
  generate-and-test beside `lop.algos.gnt.GnT` for 60 steps and finds the same replacements, ages,
  utility ranking, network and Adam state. It also pins that lop's apparent bias compensation adds
  nothing (the unit's running mean is zeroed first).
- **Equivalence test removed.** `tests/test_equivalence.py` compared against gym-CDA's built-in
  CBP, which no longer exists, so it only ever skipped.
- **`effective_rank` is gym-CDA's.** The `cbp_batch_effective_rank` metric calls
  `train.probe.rank.effective_rank` (NaN for fewer than two rows) instead of a torch copy. Needs a
  gym-CDA with that function's `too_few_rows` argument and `optim_learner.adam_settings`.
- **Init bound from `lop`.** A replaced feed-forward unit's incoming weights use the authors'
  `get_layer_bound` rather than a copy of it.

## 0.1.0

- **Extracted from gym-continuousDoubleAuction.** Continual Backprop (`train/model/cbp.py`,
  `cbp_learner.py`, their tests and `docs/25_continual_backprop.md`) moved here with its git
  history, as the `cbp` extension under gym-CDA's `gym_cda.extensions` entry point.
- **Settings** are gym-CDA's `cbp_*` keys without the prefix, with the same defaults, under
  `extension_settings["cbp"]`; listing `"cbp"` in `extensions_enabled` replaces `cbp_enabled`.
- **Old checkpoints**: the mixin reads the legacy `continual_backprop` group, so a run written
  with gym-CDA's CBP resumes with CBP on.
- **Equivalence**: `tests/test_equivalence.py` shows identical weights, optimiser state, CBP state
  and metrics against gym-CDA's built-in CBP from the same state on the same episodes.
- Tuned Adam (`adam_betas`, `adam_weight_decay`) stayed in gym-CDA.
