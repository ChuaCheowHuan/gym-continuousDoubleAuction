# Development

## Layout

```
cda_cbp/__init__.py   EXTENSION: what gym-CDA discovers through the entry point
cda_cbp/config.py     DEFAULTS and validate (the `cbp` settings block)
cda_cbp/cbp.py        the algorithm; imports no RLlib, so the formulas test without an Algorithm
cda_cbp/learner.py    CBPLearnerMixin: hooks, apply_gradients, metrics, get/set_state
tests/                pytest; `python -m pytest -q`
third_party/loss-of-plasticity  the authors' code, a git submodule, installed unchanged as `lop`
../../.github/workflows/cda_cbp.yml  CI, at the repository root (it runs when packages/cda_cbp changes)
.claude/skills/                 agent skills (below)
CLAUDE.md                       rules for agents working here
```

## Install for development

gym-CDA is not on PyPI and is not a requirement by name (gym-CDA #400). This package lives in
gym-CDA's repository, under `packages/cda_cbp`, so install gym-CDA from that same clone first (CPU
torch is enough), then this package without the `gymcda` extra, which would replace that checkout
with the pinned commit:

```bash
pip install torch==2.13.0 --extra-index-url https://download.pytorch.org/whl/cpu
git clone --recurse-submodules https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction
cd gym-continuousDoubleAuction
pip install -e .
cd packages/cda_cbp
pip install -e ".[test,dev]"
pip install -e ../cda_jepa # the `jepa` encoder the jepa tests use
python -m pytest -q        # about a minute on CPU
ruff format --check . && python -m pyflakes cda_cbp tests && mypy cda_cbp/cbp.py
```

A clone made without `--recurse-submodules` needs `git submodule update --init` before the
install, or the build stops at the missing `third_party/loss-of-plasticity/lop` directory.

## The loss-of-plasticity code (`lop`)

This package imports from the loss-of-plasticity authors' code
([ChuaCheowHuan/loss-of-plasticity](https://github.com/ChuaCheowHuan/loss-of-plasticity), a fork
of shibhansh/loss-of-plasticity) rather than keeping copies of it. That repository's `setup.py`
packages nothing (it has no `lop/__init__.py`, so `find_packages()` finds no package), so a pip
dependency on it would install no code. It is therefore a git submodule pinned to one commit, and
`pyproject.toml` maps the top-level package `lop` onto it: `lop`, `lop.utils` and `lop.algos` are
installed byte for byte, and `lop.envs` and the experiment scripts (gym 0.23, mujoco) are not.
`pip install git+https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction#subdirectory=packages/cda_cbp` fetches the submodule itself.

To move to a newer commit of it: `git -C third_party/loss-of-plasticity fetch && git -C
third_party/loss-of-plasticity checkout <sha>`, commit the submodule, and let CI run.
`tests/test_lop.py` checks that the installed files are the pinned commit's, unchanged.

## Tests

| File | Covers |
|---|---|
| `test_cbp.py` | The algorithm with no Ray and no `Algorithm`: discovery (matching the layers recorded on gym-CDA at f7c1353), utility, replacement, accumulator, determinism, state (including the RNG and update counter), settings types and ranges, metrics (including per-call rank samples, loss masking, and NaN rank below two rows where gym-CDA's probe gives 0), device placement, DDP unwrapping, mean compensation, statistics synchronisation for several learners, and two gloo ranks staying in step when a layer is missing on one, replacing or `metrics_only` (#38) |
| `test_cbp_recurrent.py` | CBP on an LSTM core under `scope: "recurrent"` |
| `test_wiring.py` | A real gym-CDA `Algorithm`: composition over the encoder's Learner and outermost, real updates, metrics-only, checkpoint state (including the RNG and update counter), a real save and restore, and the resume guards |
| `test_lop_reference.py` | Step by step against the authors' `lop.algos.gnt.GnT` on the same network, data and `AdamGnT`: the same units replaced, ages, utility ranking, network and Adam state (timestep included) |
| `test_extension.py` | The package as gym-CDA sees it: discovery, defaults (and the two legacy ones), validation through `TrainConfig`, legacy settings; gym-CDA is never required by name, and the import check refuses a missing or out-of-range gym-CDA (#44) |
| `test_algorithms.py` | gym-CDA's `algorithm` menu (2.4 and later): CBP declares every entry except those in `NOT_DECLARED` (SAC), which gym-CDA refuses, and one real APPO and one real IMPALA iteration compose its Learner, attach only the trainable modules' four layers (not APPO's target copies) and replace units |
| `test_lop.py` | The `lop` modules used import, are the pinned submodule's files unchanged, `lop.envs` is not installed, and no class here extends a `lop` class (its code is called, never copied in) |
| `test_count_rule.py` | The `arxiv` counter grows by `n_l · ρ` and `lop`'s by the eligible count, both replace every whole unit it holds, a missing `count_rule` means `nature` (whose one-per-step cap is in `test_cbp.py`), `nature`'s counter holds at most one pending unit (#26), and the init bound is `lop`'s `get_layer_bound` |
| `test_extra_heads.py` | Heads another extension declares in `extra_trunk_heads` are consumers of the trunk's last layer, on MLP and LSTM trunks, and a replacement zeroes the unit in each |
| `test_adam_gnt.py` | `AdamGnT`'s per-weight timestep is reset with the moments for exactly the replaced slices, torch Adam is left alone, a missing `optimizer` means `torch_adam`, and a real `Algorithm` builds the optimiser asked for |
| `test_optimizer_ownership.py` | The base registers exactly one default torch Adam; CBP replaces it with the authors' `AdamGnT` itself, and a base that registers a second optimizer is refused (#22) |
| `test_docs.py` | The settings table matches `DEFAULTS`, and every relative link resolves |

The tests that build an `Algorithm` share one Ray session (`ray_session` in `tests/conftest.py`),
and the classes that only read a replacing run share one (`firing_run` in `test_wiring.py`). A new
one should do the same rather than start its own Ray or build an identical `Algorithm`.

The `jepa` cases need a `jepa` encoder: gym-CDA's own (2.2 and earlier) or cda-jepa's, which
is `packages/cda_jepa` in the same checkout (`pip install -e ../cda_jepa`; CI installs it the same
way). Without one they skip (`requires_jepa` in `tests/conftest.py`).

## The gym-CDA contract

This package relies on gym-CDA for:

- `train/extensions.py`: `Extension` (with `learner_order`), `settings_for`, the fingerprinting
  of `ext.cbp.<key>` on a resume, and refusing a restore whose extension is missing.
- `train/model/layout.py`: `trunk_outputs(module)`, where each trunk ends and which heads read it,
  `extra_heads` (gym-CDA 2.1) included.
  gym-CDA's `test_model_layout.py` pins it, so a rename there fails gym-CDA's CI rather than this
  package silently.
- `train/model/cbp_learner.py` (after CBP left gym-CDA): a shim that resolves
  `CBPLearnerMixin` to this package's, so checkpoints written while CBP was part of gym-CDA
  still load.
- `Learner.configure_optimizers_for_module`, `register_optimizer` and
  `get_optimizers_for_module`, plus the optimizer registry (`_module_optimizers`,
  `_named_optimizers`, `_optimizer_parameters`, `_optimizer_lr_schedules`). A replacing run with
  `optimizer: "adam_gnt"` lets the base register first, requires exactly one default
  `torch.optim.Adam` with one param group, removes it and registers `lop`'s `AdamGnT` over the same
  parameters (#15, #21 option 3, #22). A second optimizer or param group raises instead of being
  silently bypassed.

The test job in the repository root's `.github/workflows/cda_cbp.yml` runs twice, as a matrix over
`GYM_CDA_REF`: `tree`, the gym-CDA of the commit under test (`pip install ../..`), and a commit
pinned (`1e35ea0`, gym-CDA 2.7.0, the commit the `gymcda` extra installs) so a green run is
reproducible. Both gate, and the workflow also runs when gym-CDA's own code changes, so a gym-CDA
change that breaks this package fails its own pull request. cda-jepa needs no pin:
CI installs `packages/cda_jepa` from the commit under test. A weekly scheduled run overrides the
pinned job to `master`, so upstream drift is still caught without turning PRs red. To move the
pin: run the test suite against the new commit, then replace the SHA in the workflow and note the
new one here. The lint/type gate is a separate CI job
(`ruff format --check .`, `python -m pyflakes cda_cbp tests`) plus `mypy cda_cbp/cbp.py` in the
test job; `.[dev]` installs all three locally. The linters are pinned (`ruff==0.17.4`,
`pyflakes==4.1.0`, `mypy==2.4.1`) in both the `dev` extra and the workflow, so a new release cannot
turn `main` red with no commit here; move one the same way, in both places at once (#40).

## Agent skills

`.claude/skills/` holds two, for Claude Code or any agent that reads them:

| Skill | Use it to |
|---|---|
| `cbp-verify-finding` | Reproduce a claimed bug before filing or fixing it; `scripts/hook_rows.py` prints the rows each layer's statistics average over next to `loss_mask` |
| `cbp-doc-sync` | After a change, list stale gym-CDA-era references and test-inventory drift (`scripts/check_docs.py`) and fix them |

Issues carry a severity, a kind, and `agent` or `req_human` (see `CLAUDE.md`).
