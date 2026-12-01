# Moving from gym-CDA's built-in `jepa`

The JEPA encoder was part of gym-CDA (`train/model/encoders/jepa.py`,
`train/model/jepa_learner.py`, `train/pretrain/`, the `encoder_specs.jepa` block and
`cli_defaults.cda_pretrain`) until it moved into this package. This page is what changes.

## A config

| Before (gym-CDA) | Now |
|---|---|
| `"encoder_type": "jepa"` | the same, plus `"extensions_enabled": ["jepa"]` |
| `"encoder_specs": {"jepa": {...}}` | unchanged: same keys, same defaults ([settings.md](settings.md)) |
| `"pretrained_encoder_path": "..."` | unchanged |

gym-CDA refuses `"encoder_type": "jepa"` without `"jepa"` in `extensions_enabled`, and names this
package when it is not installed. Installing it changes no run.

## A checkpoint

A checkpoint stores its module and Learner classes by module path. A gym-CDA without the built-in
encoder keeps `train/model/jepa_learner.py` as a forwarding module, so a checkpoint written with
the built-in `jepa` resumes with this package installed: the classes resolve to this package's,
the weights and optimiser state load as they were, and the encoder fingerprint still says `jepa`.
Without the package the resume is refused with a message naming it.

## A pretrained encoder

The directory format (`encoder.pt`, `encoder_fingerprint.json`, `rl_module/`) is unchanged, and it
stayed in gym-CDA (`train/model/encoders/pretrained.py`). Weights pretrained before the move load.

| Before | Now |
|---|---|
| `python -m gym_continuousDoubleAuction.train.pretrain ...` | `python -m cda_jepa.pretrain ...`, same flags |
| defaults in gym-CDA's `cli_defaults.json` → `cda_pretrain` | `PRETRAIN_DEFAULTS` in `cda_jepa/config.py`, same values |
| `from gym_continuousDoubleAuction.train.pretrain import pretrain` | `from cda_jepa.pretrain import pretrain` |

The probe stays in gym-CDA: `python -m gym_continuousDoubleAuction.train.probe --encoders jepa
--pretrained <dir>` works with this package installed.

## World-model weights from before `order_slot`

gym-CDA's R-16 (#186) added `order_slot` to the world model's action embedding, so world-model
weights saved before that change have no `order_slot` table and do not load into a model built
after it. Weights without the world model are unaffected.

## Metrics

The `jepa_*` names are unchanged ([metrics.md](metrics.md)).

## Training is the same

Moving kept the encoder's tensors the same: 0.1.0 gathered tokens with I-JEPA's `apply_masks`, which
is a `torch.gather`, and an equivalence test showed this package and gym-CDA's built-in `jepa`
produced identical weights, EMA target, optimiser state and `jepa_*` metrics, with the world model
off and on and the trunk shared or not. That test was removed after 0.1.0: it could run only against
gym-CDA 2.2, and later gym-CDA versions have no `jepa` of their own to compare with. The gather is
now written inline again (#5), so the tensors are still identical and the encoder no longer imports
the fork's top-level `src` package.

Training is **not** the same as 0.1.0 after the fixes that followed it, so compare runs only
within one version:

- `jepa_latent_std` is taken across the batch at each masked position (#4). The old statistic stayed
  near 0.9 even when every observation mapped to one latent; the new one falls to near 0 then.
- The variance hinge's target is 0.2, not 1.0 (#22), so the objective itself changed.
- The mask stream is seeded from the encoder's settings and saved in its `state_dict` as
  `_mask_state` (#13), so the same seed draws different masks than before. A checkpoint written
  before that change still loads; its stream starts fresh.
