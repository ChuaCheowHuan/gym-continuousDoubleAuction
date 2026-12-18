# Development

## Layout

```
cda_jepa/__init__.py         EXTENSION: what gym-CDA discovers through gym_cda.extensions
cda_jepa/encoder.py          the encoder; listed under gym_cda.encoders, registers `jepa` on import
cda_jepa/learner.py          JEPARLModule and CDAJEPALearner: the loss terms and metrics
cda_jepa/pretrain/           offline pretraining (python -m cda_jepa.pretrain)
cda_jepa/config.py           the pretrainer's CLI defaults
tests/                       pytest; `python -m pytest -q`
CLAUDE.md, .claude/skills/   rules and skills for coding agents working here
third_party/ijepa            I-JEPA, a git submodule, installed unchanged as `src`
third_party/lejepa           LeJEPA, a git submodule; installed only by the `lejepa` extra
../../.github/workflows/cda_jepa.yml  CI, at the repository root (it runs when packages/cda_jepa changes)
```

## Install for development

gym-CDA is not on PyPI and is not a requirement by name (gym-CDA #400). This package lives in
gym-CDA's repository, under `packages/cda_jepa`, so install gym-CDA from that same clone first (CPU
torch is enough), then this package without the `gymcda` extra, which would replace that checkout
with the pinned commit:

```bash
pip install torch==2.13.0 --index-url https://download.pytorch.org/whl/cpu
git clone --recurse-submodules https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction
cd gym-continuousDoubleAuction
pip install -e .
cd packages/cda_jepa
pip install -e ".[test]"
python -m pytest -q
ruff check . && ruff format --check .
```

LeJEPA is not installed by default: nothing imports it yet (#19). Add the `lejepa` extra
(`pip install -e ".[test,lejepa]"`) when you want `tests/test_packaging.py` to check the LeJEPA
files; otherwise that one case skips. The extra installs the pinned fork from GitHub, so it needs
network access.

If `download.pytorch.org` is unreachable, `pip install torch` from PyPI also works; it pulls in the
CUDA libraries and is several GB. The `jepa-dev-setup` skill (`.claude/skills/`) has the details.

A clone made without `--recurse-submodules` needs `git submodule update --init` first, or the
build stops at the missing `third_party/*` directories.

To move a fork to a newer commit: `git -C third_party/ijepa fetch && git -C third_party/ijepa
checkout <sha>`, commit the submodule, and let CI run.

## gym-CDA versions

The oldest supported gym-CDA is 2.7 (`_gym_cda.MINIMUM`), the version the `gymcda` extra
installs (#23). No supported gym-CDA ships a `jepa` of its own, so `tests/conftest.py` checks that
the `jepa` gym-CDA resolves is this package's; `JEPA` there is `"jepa"`.

## What this package uses from gym-CDA

| From gym-CDA | For |
|---|---|
| `train.model.encoders`: `register`, `encoder_settings`, `ENCODER_REGISTRY`, `ensure_registered` | registering the encoder and reading its settings |
| `train.model.encoders.pretrained` | the pretrained-weights format |
| `train.model.encoders`: `obs_layout`, `tokenize`, `blocks`, `transformer` | the book grid, its tokens, and the trunk shared with gym-CDA's `transformer` |
| `train.model.moe_learner`: `CDAPPOTorchRLModule`, `CDAPPOTorchLearner` | the classes the module and Learner subclass |
| `train.extensions.Extension` | `EXTENSION` |
| `train.probe` corpus and split | the pretrainer's data |

## Tests

A test belongs here when it fails if this package's code is wrong. Behaviour that is gym-CDA's own
(its registry, catalog, probe split, checkpoint format) is tested in gym-CDA.

| File | Covers |
|---|---|
| `test_encoder.py` | The encoder contract every gym-CDA encoder meets; masks, EMA, the collapse metrics and the variance hinge; the world model; inference-only modules |
| `test_jepa_value_pass.py` | The value pass runs no objective and takes no EMA step; masks have their own generator |
| `test_world_model_actions.py` | The world model embeds every action head |
| `test_pretrain.py` | The pretrainer: the loop, collapse, JEPA-specific checkpoint round-trip and spec mismatch, the CLI, and the function's defaults equal the CLI's (#35). The shared checkpoint format and fingerprint are gym-CDA's, tested there in `test_pretrained_format.py` (#28) |
| `test_wiring.py` | A real gym-CDA `Algorithm`: the loss terms reach the optimiser, the NEXT_OBS connector is conditional, this package registers its own module and Learner classes |
| `test_moved_checks.py` | Checks from other gym-CDA test files: one-row batches give finite losses (gym-CDA #242), pretraining builds in the corpus's book mode (#187), the Learner calls gym-CDA's loss seam |
| `test_packaging.py` | The default wheel ships no I-JEPA code (#24); an installed `lejepa` equals its submodule; the `lejepa` extra installs the submodule's pinned commit (#36); the entry points; the encoder imports with a shadowing `src/`; gym-CDA is never required by name, and the import check refuses a missing or out-of-range gym-CDA (#41); the floor is 2.7 (#23) |
| `test_docs.py` | The settings table matches `JEPA_DEFAULTS`, and every relative link resolves (docs, `CLAUDE.md`, skills) |
| `test_ci.py` | ruff is pinned in the `test` extra (#18). The workflow's read-only token and commit-pinned actions are checked, for every workflow, by gym-CDA's `test_ci_configuration.py` |

## CI

`.github/workflows/cda_jepa.yml`, at the repository root, runs when `packages/cda_jepa` or gym-CDA's own code changes. It
fetches this package's two submodules, installs gym-CDA at `GYM_CDA_REF` (default `tree`: the
gym-CDA of the commit under test, `pip install ../..`; a manual run can name another ref) and runs
the tests. The job token is read-only, and each action is pinned to a
commit SHA that Dependabot updates. The ruff steps wait on a workflow edit by the owner
([#18](../../../docs/history/cda_jepa/ISSUE-18.md)); `ruff` is pinned in the `test`
extra so they can run.
