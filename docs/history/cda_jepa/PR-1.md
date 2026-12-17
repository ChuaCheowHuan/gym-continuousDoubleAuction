# cda_jepa#1: cda_jepa 0.1.0: the JEPA encoder as a gym-CDA extension, on the unchanged I-JEPA and LeJEPA code

- Kind: pull request
- State: merged
- Author: ChuaCheowHuan
- Opened: 2026-10-23T03:15:49Z
- Closed: 2026-10-23T05:18:19Z
- Merged: 2026-10-23T05:18:19Z by ChuaCheowHuan
- Branches: `claude/project-thread-m50qgx` into `main`
- Merge commit: [5eb105af3b68](https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction/commit/5eb105af3b68484b1278fef9a6295848c5717b6f) (was c8edd0112751)
- Changes: +5175 -218 in 34 files
- Original: https://github.com/ChuaCheowHuan/cda_jepa/pull/1

## Description

## What

The second step of moving JEPA out of gym-CDA (gym-CDA #343 is step one). This repository becomes the package `cda-jepa`:

- **The JEPA code, with its history.** The encoder, its RLModule and Learner, the offline pretrainer and their tests come from gym-CDA at 67d436a via `git filter-repo`. The first move commit only relocates the files; the changes after it are separate commits.
- **Found by gym-CDA through entry points.** `gym_cda.encoders: jepa = cda_jepa.encoder` (registers `jepa` on first lookup) and `gym_cda.extensions: jepa = cda_jepa:EXTENSION` (a config selects `jepa` only with `"jepa"` in `extensions_enabled`). gym-CDA imports nothing from this package by name. Needs gym-CDA 2.2 (#343).
- **The forks are submodules, installed unchanged.** `third_party/ijepa` → top-level `src`, `third_party/lejepa` → `lejepa`, via `package-dir`. Nothing of theirs is copied or edited; `tests/test_packaging.py` compares every installed file with the submodule byte for byte.
- **I-JEPA's `apply_masks` gathers the tokens**, replacing an inline `torch.gather` with identical output. The LeJEPA objective (SIGReg) and I-JEPA's block masks and schedules are left for later opt-in settings, as planned, because each would change training (`docs/provenance.md`).
- **Pretrainer:** `python -m cda_jepa.pretrain`, with the same flags; defaults in `cda_jepa/config.py`. It accepts this package's encoder under any registered name.
- **The equivalence gate** (`tests/test_equivalence.py`) is the precondition for removing JEPA from gym-CDA. gym-CDA's `jepa` and this package's encoder start from the same state and update on the same episodes for three rounds, and must end with identical weights, EMA target, optimiser state and `jepa_*` metrics. It covers five cases (defaults, shared trunk, world model, both, time masks). A control with a different `mask_ratio` must differ.

## Beside gym-CDA 2.2

gym-CDA 2.2 still ships its own `jepa`, so this package does not register that name there. `tests/conftest.py` registers the package's encoder as `_jepa_ext` instead, which means every test runs the package's code whichever gym-CDA is installed.

## Tests

`python -m pytest -q`: **152 passed, 1 skipped**. The skip is the "jepa belongs to the extension" check, which only applies once gym-CDA no longer ships `jepa`. Run against gym-CDA #343's branch, CPU torch 2.14.

| File | Covers |
|---|---|
| test_encoder.py, test_jepa_value_pass.py, test_world_model_actions.py, test_pretrain.py | moved from gym-CDA, run against the package |
| test_wiring.py | moved from gym-CDA's integration `test_encoder_wiring.py`: the loss terms reach the optimiser in a real `Algorithm`, the NEXT_OBS connector is conditional, other encoders are unaffected |
| test_equivalence.py | bit-identical training against gym-CDA's built-in `jepa` (6 tests, about 2 minutes) |
| test_packaging.py | the installed forks equal the submodules; the entry points resolve |
| test_docs.py | the settings table matches `JEPA_DEFAULTS`; relative links resolve |

## Licence

This package is MIT. The forks are CC BY-NC 4.0, so `NOTICE` says so, and the wheel ships all four licence files.

## Hand steps

- **CI workflow:** the token cannot push `.github/workflows`. Add `.github/workflows/cda_jepa.yml` from the file attached in the project thread (it is cda_cbp's workflow with `submodules: true` and `GYM_CDA_REF` defaulting to `master`).
- **Merge after gym-CDA #343** (version 2.2.0), because `>=2.2` needs it on gym-CDA master.

🤖 Generated with [Claude Code](https://claude.com/claude-code)

https://claude.ai/code/session_017UXWYoj3h9LjhvCZr4pXoF

## Commits

- [785e38e8ba02](https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction/commit/785e38e8ba02f9f02fc556a78337cc200c4c0ba3) Merge pull request #85 from ChuaCheowHuan/claude/codebase-review-improvements-l2b8ep (Chua Cheow Huan, 2026-09-18T10:54:02Z)
- [759540725626](https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction/commit/7595407256260954422ae787b33c1725aacfbafe) Take a trained policy out of a checkpoint (train.export) (Claude, 2026-09-18T14:24:45Z)
- [68ed4dddab32](https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction/commit/68ed4dddab32e9ab618b5abdb9c58fb018008fea) Merge pull request #86 from ChuaCheowHuan/claude/project-thread-3nm58t (Chua Cheow Huan, 2026-09-18T14:46:59Z)
- [31169ee3013a](https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction/commit/31169ee3013a9e431e1cdd4a2744c4301ebf1d44) Gradual liquidation as a third mode (liquidation: "gradual_adl") (ChuaCheowHuan, 2026-09-19T07:47:49Z)
- [895ff6c88cbe](https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction/commit/895ff6c88cbedb3590b1f369a1ed41012a292499) Merge pull request #87 from ChuaCheowHuan/claude/liquidation-and-nav-fixes (Chua Cheow Huan, 2026-09-19T09:01:31Z)
- [8dc542ceb127](https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction/commit/8dc542ceb127b3e4ce192cb1190a80e83f7abf54) Make the CBP no-layers warning test independent of test order (Claude, 2026-10-07T03:27:03Z)
- [54c5801dc159](https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction/commit/54c5801dc159ed35eff97cb158f9699da170fff5) Merge pull request #90 from ChuaCheowHuan/claude/codebase-overview-config-vtvgng (Chua Cheow Huan, 2026-10-07T03:49:22Z)
- [7ef81d2379f8](https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction/commit/7ef81d2379f89a71f21ff9812d646b88b4685c5d) Price a market order's sweep level by level in the cash check (Claude, 2026-10-08T13:02:36Z)
- [677146489703](https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction/commit/677146489703c0c3860c0e2699d40bd684431d4e) Merge pull request #227 from ChuaCheowHuan/claude/codebase-overview-config-vtvgng (Chua Cheow Huan, 2026-10-08T13:58:50Z)
- [4c34b44879e3](https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction/commit/4c34b44879e322801947eb8b221ca44fa9eec49d) Declare size_mean on Box(0, 1) and bump the action layout to 3 (S3-1) (Claude, 2026-10-14T10:11:04Z)
- [980c6f3d69f5](https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction/commit/980c6f3d69f5b21f66bd7da32a0cebb1c6609462) Merge pull request #271 from ChuaCheowHuan/claude/codebase-overview-config-vtvgng (Chua Cheow Huan, 2026-10-14T13:29:50Z)
- [dadbc6a9981b](https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction/commit/dadbc6a9981b99b5b879b7d458a23399b97f3cc4) Replace size_mean and size_sigma with one size head (S3-2, S3-3) (Claude, 2026-10-14T13:43:23Z)
- [a7435dd359ba](https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction/commit/a7435dd359ba6006481bba1496054b95c15cd0f8) Merge pull request #274 from ChuaCheowHuan/claude/codebase-overview-config-vtvgng (Chua Cheow Huan, 2026-10-14T15:02:25Z)
- [213327325844](https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction/commit/213327325844b812f4b531d46bce00d6e63cac5a) Do not save a collapsed or diverged pretraining run (Claude, 2026-10-15T21:38:48Z)
- [97b8c5d7a11f](https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction/commit/97b8c5d7a11fb3627ec004f4936541f53c51b70b) Pin that an unusable pretraining run is neither passed nor saved (Claude, 2026-10-15T21:38:48Z)
- [ae467190dc91](https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction/commit/ae467190dc9120ca0eb2f734af4266d050b23fc1) Merge pull request #280 from ChuaCheowHuan/claude/codebase-overview-config-vtvgng (Chua Cheow Huan, 2026-10-16T00:45:03Z)
- [542f9fed6ff6](https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction/commit/542f9fed6ff61b76d61533e4fa953e46a3c9a24d) Say when a layout stamp differs only in order (Claude, 2026-10-16T04:35:43Z)
- [2d33cf65fc30](https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction/commit/2d33cf65fc30cb6305f305f438ba808de4a6738d) Skip the JEPA variance term when the masked batch has a single row (Claude, 2026-10-16T04:40:54Z)
- [edde621fca28](https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction/commit/edde621fca285742e7d116cab7abae0c20060975) Merge pull request #284 from ChuaCheowHuan/claude/codebase-overview-config-vtvgng (Chua Cheow Huan, 2026-10-16T05:42:08Z)
- [6c119f784839](https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction/commit/6c119f78483969334385d4365dfcd43b77a9bd6f) Tidy the hardening and duplication items from the 2026-10-08 review (Claude, 2026-10-16T07:10:24Z)
- [3b2748659ec8](https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction/commit/3b2748659ec8cb5bae28302d0a30a2500b63dbd8) Merge pull request #288 from ChuaCheowHuan/claude/codebase-overview-config-vtvgng (Chua Cheow Huan, 2026-10-16T07:37:21Z)
- [dde5d6d3ed0c](https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction/commit/dde5d6d3ed0ca113309e8fe34f474c2802e7a76a) Format the tree with ruff format (#148) (Claude, 2026-10-16T09:42:13Z)
- [274b21d915f6](https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction/commit/274b21d915f6294bd6831ebce87ead9fa1f4221c) Merge pull request #290 from ChuaCheowHuan/claude/codebase-overview-config-vtvgng (Chua Cheow Huan, 2026-10-16T10:10:53Z)
- [24ec6e4047cd](https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction/commit/24ec6e4047cd18e095b265352ebd6b93af306cf9) The JEPA world model embeds order_slot (#186) (Claude, 2026-10-17T10:01:47Z)
- [a8f58933c98c](https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction/commit/a8f58933c98ce963e8278cff2f862dded9845166) Test that the world model embeds every action head (#186); 4 of 4 fail on the previous source (Claude, 2026-10-17T10:01:47Z)
- [ee55f252d470](https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction/commit/ee55f252d47075fd4e483f595079dd027ad9ad68) JEPA's value pass runs no objective and takes no EMA step; mask sampling has its own generator (#185) (Claude, 2026-10-17T10:10:56Z)
- [27a72365da3d](https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction/commit/27a72365da3d0c1edf6a49cc5ad785eedb42cc31) Test the JEPA value pass and the mask generator (#185); 5 of 9 fail on the previous source (Claude, 2026-10-17T10:10:57Z)
- [8695cf6a6f39](https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction/commit/8695cf6a6f39fea59c7f1d7800407eff2dfbeeaf) Build the probe's and pretraining's encoders in the corpus's book mode (#187) (Claude, 2026-10-17T10:34:11Z)
- [ccffb82cd96f](https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction/commit/ccffb82cd96fbdc05fadb2566155acdd6439798a) Merge pull request #295 from ChuaCheowHuan/claude/codebase-overview-config-vtvgng (Chua Cheow Huan, 2026-10-17T10:54:24Z)
- [f0af242ead64](https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction/commit/f0af242ead64f4d9ea0aab79c5b17bb9fe253d4e) Rename doc/ to docs/ and update every reference to it (Claude, 2026-10-18T05:06:47Z)
- [d469d689a115](https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction/commit/d469d689a115a4c0b0b37fe9b847baa0512c34de) Merge pull request #300 from ChuaCheowHuan/claude/dreamy-cerf-rle41r (Chua Cheow Huan, 2026-10-18T08:50:28Z)
- [124b9f55b377](https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction/commit/124b9f55b377ed01852af5993e12bfdde227153e) Point code comments at docs/29 for fixed findings (Claude, 2026-10-19T05:38:17Z)
- [cc7cc93f9103](https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction/commit/cc7cc93f91031afb4340df91372a0515db11514c) Docs 00-02, 11, 18, 21-28: move fixed-problem history to docs/29 (Claude, 2026-10-19T05:54:22Z)
- [490b3cd46ac8](https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction/commit/490b3cd46ac8d0711a3efea4fa2c8648f749fbc9) Merge pull request #308 from ChuaCheowHuan/claude/dreamy-cerf-rle41r (Chua Cheow Huan, 2026-10-19T07:09:33Z)
- [43131d092661](https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction/commit/43131d092661bedd25d0fe354560c6dead3a59ad) Docs: 22 §2.4 and 25 §2.5 point at 30 for how a Learner is composed (Claude, 2026-10-20T05:37:53Z)
- [d5a202a8048b](https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction/commit/d5a202a8048b6c6eecb4c3472ed5edf5594cbe54) Docs: fold 24 (pretraining) into 23 as Part 2, fix 23's duplicate §8 (Claude, 2026-10-20T07:03:26Z)
- [201de0b5519f](https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction/commit/201de0b5519f005dc4897a99b9f07674ca1d6acd) Make checkpoint paths absolute before handing them to Ray (#316) (Claude, 2026-10-20T08:03:13Z)
- [72a2c80a1881](https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction/commit/72a2c80a188120443dcd990c60a20dc4a070f696) Test relative checkpoint paths in evaluate, load_module and pretrain.save (#316) (Claude, 2026-10-20T08:03:14Z)
- [08802fbdf648](https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction/commit/08802fbdf6487356d424e6331baefb7105608618) Docs: Continual Backprop moved to cda-cbp; counts, changelog §102 (Claude, 2026-10-21T11:13:11Z)
- [ccf315a0dfbe](https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction/commit/ccf315a0dfbe057714bd1898c5c89d27f49441e3) Merge pull request #332 from ChuaCheowHuan/claude/project-thread-x9tqxp (Chua Cheow Huan, 2026-10-21T12:49:38Z)
- [01cd27142769](https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction/commit/01cd271427698929796aabfa932df3aeee0c257b) Bring JEPA's history from gym-continuousDoubleAuction (git filter-repo of 67d436a) (Claude, 2026-10-23T03:00:39Z)
- [85faded1ea1e](https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction/commit/85faded1ea1e8692dd48fdb31c8e4862b32937f1) Move the JEPA files into the package layout, unchanged (Claude, 2026-10-23T03:00:46Z)
- [af68a6331b84](https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction/commit/af68a6331b846d795e10d91af28d0120169532fb) Package the encoder: entry points, the forks by package-dir, I-JEPA's apply_masks (Claude, 2026-10-23T03:11:17Z)
- [f5d5dabe1daa](https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction/commit/f5d5dabe1daa1759904f7d64d04b5b23d3421262) Run the moved tests against the package; add wiring and packaging tests (Claude, 2026-10-23T03:11:17Z)
- [397eabe8965a](https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction/commit/397eabe8965acd3abb8b71d6cd82ce2b5934bff6) Ship the licences: MIT for this package, CC BY-NC 4.0 for the forks (Claude, 2026-10-23T03:15:22Z)
- [82722019e1c2](https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction/commit/82722019e1c2f980fefe46eb403965e841345fe4) Document the package: README, settings, metrics, pretraining, provenance, migration (Claude, 2026-10-23T03:15:22Z)
- [583b7064a053](https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction/commit/583b7064a053fb5520d092421eed7ab0b4355b79) Gate the removal: the package trains exactly like gym-CDA's jepa (Claude, 2026-10-23T03:19:25Z)
- [07ef5aa80ff6](https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction/commit/07ef5aa80ff69fd60f52763dd84acb6e9799cd8e) Document the equivalence gate (Claude, 2026-10-23T03:19:26Z)
- [65181ea968ef](https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction/commit/65181ea968eff8386390270473b4051003b0772e) Move the JEPA checks that lived in other gym-CDA test files (Claude, 2026-10-23T03:24:47Z)
- [3b6cc6f0eb2c](https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction/commit/3b6cc6f0eb2cc4c112ae04b065e9aa79b4805d44) Document the moved checks; either book mode works (Claude, 2026-10-23T03:24:47Z)
- [dd77e4e7deaf](https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction/commit/dd77e4e7deaf47fa076d6c921b832ddb5125b291) Move the loss-seam check for CDAJEPALearner from gym-CDA (Claude, 2026-10-23T03:52:57Z)
