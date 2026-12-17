# cda_cbp#17: Stale gym-CDA-era names in a user-facing warning and in docstrings

- Kind: issue
- State: closed (completed)
- Author: ChuaCheowHuan
- Opened: 2026-11-07T08:48:01Z
- Closed: 2026-11-08T11:54:03Z
- Labels: documentation, S4-minor, agent
- Original: https://github.com/ChuaCheowHuan/cda_cbp/issues/17

## Description

## Problem

- `cda_cbp/learner.py` (around line 219): the "no layer it can replace" warning tells users to set `cbp_scope "recurrent"`. Under the extension the key is `scope` (`extension_settings.cbp.scope`). A user who follows the message would set an old gym-CDA key.
- Docstrings in `cda_cbp/cbp.py` point at gym-CDA-era paths that do not exist in this repo: `docs/25_continual_backprop.md`, `cbp_learner.py`, `config/train_config.json` and `_note_cadence`, "the `continual_backprop` group of `config/train_config.json`" (on `CBPConfig`), and bare `docs/16` and `docs/29` references. `learner.py` refers to `docs/11` for the metrics table.
- `docs/settings.md` describes `maturity_threshold` and `replacement_rate` as optimizer steps. Under `fire_on: "iteration"` they count iterations, because `age` goes up once per `_cbp_run`.
- `ReplaceableLayer.incoming_abs_sum` documents `sum_j |w_in[j, i]|`, but it sums row `i` (`dim=1`), which is `w_in[i, j]` in the class's own convention.

## Suggested fix

- Change the warning to `extension_settings["cbp"]["scope"] = "recurrent"`.
- Repoint the docstrings at this repo's `docs/continual_backprop.md`, `docs/settings.md` and `docs/metrics.md`, or at full gym-CDA URLs.
- Add a note on the `fire_on: "iteration"` unit to `docs/settings.md`.
