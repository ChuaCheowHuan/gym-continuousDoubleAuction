# cda_disco_rl#2: Import from disco_rl what it provides, and add Disco103

- Kind: pull request
- State: merged
- Author: ChuaCheowHuan
- Opened: 2026-10-22T02:09:23Z
- Closed: 2026-10-22T08:38:26Z
- Merged: 2026-10-22T08:38:26Z by ChuaCheowHuan
- Branches: `claude/project-thread-ok29p8` into `main`
- Merge commit: [016d5579fe64](https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction/commit/016d5579fe64297e9fa2089a0ab48e17db365a7d) (was 02668aca7c00)
- Changes: +1275 -148 in 28 files
- Original: https://github.com/ChuaCheowHuan/cda_disco_rl/pull/2

## Description

<!-- claude-projects-attribution: {"github_login":"ChuaCheowHuan"} -->
_Requested by **Huan** · [project thread](https://claude.ai/code/project/chan_013gywwPWQrR2NqqGdn8WnPY?thread=cmsg_013gywwPWQrR2NqqGdn8WnPYWDukqvysL4WEHCsqddqgoQ)_

Before: cda_disco_rl imported nothing from `disco_rl`. Its moving average and its defaults were written out locally, and Disco103 had been dropped.

After: `disco_rl` is a dependency, and anything it provides is imported rather than reimplemented. The ChuaCheowHuan/disco_rl fork is the git submodule `third_party/disco_rl`, pinned at 9059a29 and never edited. No `disco_rl` code or weights are copied into this repo.

**How `disco_rl` is installed**
- `pyproject.toml` maps the submodule to the top-level package `disco_rl` (`package-dir`), lists its six subpackages, and adds `update_rules/weights/disco_103.npz` as package data. The fork's own packaging leaves out the weights, and this mapping makes up for that without editing the fork.
- The fork's runtime dependencies are listed here: jax, distrax, optax, jmp, rlax, dm-haiku, immutabledict and ml_collections. matplotlib, seaborn, pandas and tqdm are left out because only its colabs use them.
- A pip install from git fetches the submodule. From a clone, use `git clone --recurse-submodules`.
- ruff excludes `third_party`, so the fork's code is never reformatted.
- `tests/test_packaging.py` checks three things: the weights are installed, every subpackage of the fork is shipped, and the installed files are byte-identical to the submodule.

**Imported from `disco_rl`**
- `adv_ema` and `value_norm`: `utils.MovingAverage` (update and normalise), through `upstream.EmaMoments`.
- Defaults: `target_coeff` ← `target_params_coeff`; `policy_prediction_cost` ← `aux_policy_cost`; `adv_ema_decay` and `value_norm_decay` ← `DiscoUpdateRule`'s `moving_average_decay`. The values are the same as before.
- `disco103` (new, experimental): the meta-network (`DiscoUpdateRule`), `get_settings_disco` (head sizes, bins, costs, init scale), the `disco_103.npz` weights and `value_utils` for the two-hot value target. All of it goes through `disco103/bridge.py`, which is imported only when the switch is on.

**Kept local, and why** (the full table is in `docs/architecture.md` §5)
- The KL and cross-entropy loss terms, the extra heads, and the in-place target-network update: these are torch, because gradients flow through them inside RLlib's Learner. Two duplicate copies inside the package (a KL and an EMA update) were merged.
- Dict-action slicing, time-major packing and the RLlib connectors, which are specific to gym-CDA and RLlib.
- `env_variety`, which is moving to gym-CDA as `market_variety` (ChuaCheowHuan/gym-continuousDoubleAuction#334). A separate PR here removes it after that merges.

**Behaviour differences**
- `MovingAverage` computes in float32, while the old local code used float64. Over 200 batches of realistic data, the normalised values differ by at most 4e-6. With value targets whose mean is about 125× their std, float32 cancellation puts the std off by 0.7%. This market's targets have a mean of about 1e-3 and a std of about 4e-3.
- Disco103's heads now use Haiku's truncated-normal init (the earlier version used a plain normal). Its value target is computed once per update batch by `disco_rl`'s own functions, and a test checks that the torch cross-entropy equals `value_loss_from_td`.
- `disco103` can't be combined with `target_policy`, `policy_prediction` or `value_norm`. It needs a stateless encoder and `num_learners <= 1`.

**Checkpoints**: the state format is unchanged (the same three floats per stream and the same buffer names), and a 0.1.0 state loads into the new moments. The version is now 0.2.0.

**CI needs one hand edit**: the workflow's `actions/checkout@v4` needs `with: submodules: true`. Without it, the build finds no `disco_rl`. This session can't push workflow files, so the patch is in the comment below.

**Tested locally**: `ruff format --check`, `pyflakes`, and **115 passed** (`python -m pytest -q`, about 2.5 minutes). That is 112 tests with the built wheel installed, plus `test_packaging.py` with both the wheel and an editable install.

🤖 Generated with [Claude Code](https://claude.com/claude-code)

https://claude.ai/code/session_01P172k668tvtxTXUDLw2Lf3

## Commits

- [77099bdb007f](https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction/commit/77099bdb007f04c30db17a438c650f6ec8c64589) Import from disco_rl what it provides, and add Disco103 (Claude, 2026-10-22T02:09:02Z)
- [e1d035892c70](https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction/commit/e1d035892c70f8a22031d0dbde8090b0ddffa2a7) Test Disco103 and the imports from disco_rl (Claude, 2026-10-22T02:09:02Z)
- [be0af8ffa989](https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction/commit/be0af8ffa989fdf778b347a7951f0c9179a44eac) Document Disco103 and the dependency on disco_rl; version 0.2.0 (Claude, 2026-10-22T02:09:02Z)
- [95ba4a939e98](https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction/commit/95ba4a939e98fc0ce08cb7dfb53d1cce5d366510) Ship disco_rl from a pinned submodule of the unchanged fork (Claude, 2026-10-22T07:47:52Z)
- [34c22b08d528](https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction/commit/34c22b08d5285998351e55a153c323fb5669d9fa) Test that disco_rl ships unchanged, whole, and with its weights (Claude, 2026-10-22T07:47:53Z)
- [c4d31d6d6a96](https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction/commit/c4d31d6d6a9671ff78daf4a07171e7a2f45800e9) Document the disco_rl submodule (Claude, 2026-10-22T07:47:53Z)
- [4a4790ad46d4](https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction/commit/4a4790ad46d4a3300c39d7e3a7f298660ff7160c) Enable submodules in checkout step (Chua Cheow Huan, 2026-10-22T08:34:53Z)

## Discussion

### Comment by ChuaCheowHuan, 2026-10-22T02:12:33Z

CI `test` is red as expected: 104 passed, and only the 8 `tests/test_disco103.py` tests fail, all with `FileNotFoundError: .../site-packages/disco_rl/update_rules/weights/disco_103.npz`.

This PR doesn't cause it, and it can't be fixed from here. CI installs `disco_rl` from the fork's `main`, and that wheel doesn't ship the weights yet. ChuaCheowHuan/disco_rl#3 is the fix (package data for `weights/*.npz`). With the fork installed from that branch, the full suite passes locally (112 passed). Once [cda_disco_rl#3](PR-3.md) merges, re-run this check and it should go green with no change here.

---
_Generated by [Claude Code](https://claude.ai/code)_

### Comment by ChuaCheowHuan, 2026-10-22T07:48:22Z

`disco_rl` is now the pinned submodule `third_party/disco_rl`, and the weights are mapped in at build time, so ChuaCheowHuan/disco_rl#3 is no longer needed and is being closed unmerged.

CI is still red, but now for a different reason: the checkout doesn't fetch the submodule. This session can't push workflow files, so please apply this edit to `.github/workflows/cda_discorl.yml`:

```diff
       - uses: actions/checkout@v4
+        with:
+          # DeepMind's disco_rl (the ChuaCheowHuan/disco_rl fork), pinned and
+          # shipped unchanged as the top-level package `disco_rl`.
+          submodules: true
```

---
_Generated by [Claude Code](https://claude.ai/code)_
