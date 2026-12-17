# cda_disco_rl#1: Add cda_discorl, DiscoRL's scale-free mechanisms for gym-CDA's PPO learner

- Kind: pull request
- State: merged
- Author: ChuaCheowHuan
- Opened: 2026-10-20T01:32:51Z
- Closed: 2026-10-21T08:10:10Z
- Merged: 2026-10-21T08:10:10Z by ChuaCheowHuan
- Branches: `claude/discorl-fresh` into `main`
- Merge commit: [9c3b87f86e6c](https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction/commit/9c3b87f86e6c7cfbac5230e419c02f16a802cb0c) (was b73e6a807b76)
- Changes: +2693 -1 in 25 files
- Original: https://github.com/ChuaCheowHuan/cda_disco_rl/pull/1

## Description

<!-- claude-projects-attribution: {"github_login":"ChuaCheowHuan"} -->
_Requested by **Huan** · [project thread](https://claude.ai/code/project/chan_013gywwPWQrR2NqqGdn8WnPY?thread=cmsg_013gywwPWQrR2NqqGdn8WnPYTo9fdqoTvhojYbbC5ZPnm9)_

Before: gym-continuousDoubleAuction (gym-CDA) trains with plain PPO, and nothing from DiscoRL can reach it.

After: `pip install git+https://github.com/ChuaCheowHuan/cda_disco_rl` registers a `discorl` extension with gym-CDA. A run that lists it in `extensions_enabled` can switch on five components per trainable module:
- target policy
- advantage EMA
- value normalisation
- env variety
- policy prediction (experimental)

Uninstalling the package, or leaving it out of the run config, leaves gym-CDA unchanged.

This moves the package from ChuaCheowHuan/disco_rl#2 into its own repo, so disco_rl needs no changes. It imports nothing from DeepMind's `disco_rl`. Its components are PyTorch reimplementations, and the docstrings cite the upstream file each one comes from. `NOTICE` credits DiscoRL. The categorical critic and the frozen Disco103 rule are left out, because in a 3-seed comparison against PPO neither learned in this market. `docs/findings.md` has the comparison, including a 100-iteration, 5-seed run of target policy against PPO.

How: the package plugs into gym-CDA's extension point (ChuaCheowHuan/gym-continuousDoubleAuction#314) with one Learner mixin and one module mixin. The commit history from the disco_rl branch is kept. Docs are in `docs/`. CI (`.github/workflows/cda_discorl.yml`) runs the 91 tests, including real training iterations, against gym-CDA's `claude/discorl-fresh` branch. Switch `GYM_CDA_REF` to `master` once #314 merges.

Review fix: with `adv_ema` and `value_norm` both on, the value-norm moments used to update before `EmaAdvantages` recomputed V(s), so its baseline used different stats from the ones GAE bootstrapped with. The moments now update after `EmaAdvantages`, and `TestWithAdvEma` pins this. No comparison run had both on, so `docs/findings.md` is unaffected.

🤖 Generated with [Claude Code](https://claude.com/claude-code)

https://claude.ai/code/session_01VoTcWQYheGbUGXemvzzgL2

## Commits

- [0a3b8f84accf](https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction/commit/0a3b8f84accfbe507c670a12889577fbf6a261ab) Add cda_discorl, DiscoRL's scale-free mechanisms as a gym-CDA extension (Claude, 2026-10-20T00:55:31Z)
- [f3ae45005271](https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction/commit/f3ae450052718858654b455d7751e91d1f0f686f) Test cda_discorl's components, alone and in real training runs (Claude, 2026-10-20T00:55:31Z)
- [896816f2ae6a](https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction/commit/896816f2ae6a6374573e7933f034f58cee2e6da2) Document cda_discorl and add its CI workflow (Claude, 2026-10-20T00:55:31Z)
- [aee24a67e767](https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction/commit/aee24a67e767579f9241f9f027e46b46e9d3ddcf) Make cda_discorl a standalone repository (Claude, 2026-10-20T01:31:16Z)
- [09362c52e71d](https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction/commit/09362c52e71de599401c68e3c1a6791967fb65c5) Add docs: architecture, configuration, findings and development (Claude, 2026-10-20T01:39:41Z)
- [9961e8f35c7b](https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction/commit/9961e8f35c7b12c509df13356d7b14dc4c9492bc) Record the 100-iteration, 5-seed target-policy run against PPO (Claude, 2026-10-20T02:18:35Z)
- [503ac26f70ad](https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction/commit/503ac26f70adc59f319357badd39092a36eeb933) Record value normalisation against PPO (Claude, 2026-10-20T02:26:18Z)
- [067618d9b1ee](https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction/commit/067618d9b1eec2987a25280378da192f1a1083a9) Rename ci/cda_discorl.yml to .github/workflows/cda_discorl.yml (Chua Cheow Huan, 2026-10-20T03:31:47Z)
- [aebe72a61fb6](https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction/commit/aebe72a61fb66c1ab3d8f615ecec5d0e61b14045) Point the docs at the workflow's new place (Claude, 2026-10-20T03:33:02Z)
- [42bb2922805d](https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction/commit/42bb2922805d236f6ebb572d518ece426e6552b8) Restore value-norm moments at full precision (Claude, 2026-10-20T03:37:11Z)
- [03078c757bd5](https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction/commit/03078c757bd502e37b20557139b0255d062735a6) Test that a checkpoint restores the value-norm moments exactly (Claude, 2026-10-20T03:37:11Z)
- [47e539e80b68](https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction/commit/47e539e80b686c381d63aad1c5ef5ed563719582) Note the full-precision restore in the architecture doc (Claude, 2026-10-20T03:37:33Z)
- [de53b82d2475](https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction/commit/de53b82d24758df6e501cd53c48be5e0c76cd81d) Update value-norm moments after the advantage EMA (Claude, 2026-10-21T06:24:32Z)
- [77667a55ca9d](https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction/commit/77667a55ca9d18ecc1ad2e2f44ccde57da363595) Test value_norm and adv_ema together in a real run (Claude, 2026-10-21T06:24:33Z)
- [2d45d6fa1f1f](https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction/commit/2d45d6fa1f1f0c6393cb39b7d7b11770cd622138) Document the value-norm connector's order with adv_ema (Claude, 2026-10-21T06:24:33Z)
- [020cc02d32df](https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction/commit/020cc02d32dfa09bd0d091cc130af22d6607d58e) Change default GYM_CDA_REF to 'master' (Chua Cheow Huan, 2026-10-21T07:43:29Z)
- [65f8910a8372](https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction/commit/65f8910a8372bc11590bfdc2915c23ab9773e1db) Docs: CI and setup use gym-CDA master now that the extension point merged (Claude, 2026-10-21T08:03:33Z)

## Discussion

### Comment by ChuaCheowHuan, 2026-10-21T07:45:27Z

CI is red on 020cc02 because `GYM_CDA_REF` now defaults to gym-CDA `master`, and master does not have the extension point yet. Every test module fails to import `gym_continuousDoubleAuction.train.extensions`. That module arrives with ChuaCheowHuan/gym-continuousDoubleAuction#314, which is still open. The package code is unchanged, and the previous head (2d45d6f, tested against `claude/discorl-fresh`) was green.

This turns green on its own once #314 merges and CI re-runs. To get green before then, set the default back to `claude/discorl-fresh`, or start a manual run with `gym_cda_ref: claude/discorl-fresh`. I have not pushed anything, because the change to `master` was deliberate.

---
_Generated by [Claude Code](https://claude.ai/code)_
