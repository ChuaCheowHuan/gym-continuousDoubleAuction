# cda_jepa

A JEPA encoder for [gym-continuousDoubleAuction](https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction),
as an installable extension, built on the I-JEPA and LeJEPA authors' code.

A Joint-Embedding Predictive Architecture predicts the latents of masked parts of its input from
the visible parts, scored against an EMA copy of itself, and reconstructs nothing. Here the input
is gym-CDA's order-book observation, and the objective is an auxiliary loss on PPO's encoder, with
an optional action-conditioned world model and an offline pretrainer. It was part of gym-CDA until
it moved here; [docs/migration.md](docs/migration.md) covers what changed.

- Assran et al., *Self-Supervised Learning from Images with a Joint-Embedding Predictive
  Architecture* (I-JEPA), CVPR 2023. Code: [ChuaCheowHuan/ijepa](https://github.com/ChuaCheowHuan/ijepa).
- Balestriero & LeCun, *LeJEPA: Provable and Scalable Self-Supervised Learning Without the
  Heuristics*, 2025. Code: [ChuaCheowHuan/lejepa](https://github.com/ChuaCheowHuan/lejepa).

## How it fits

```mermaid
flowchart LR
    IJ["ijepa fork<br/>git submodule, not installed"] -.->|"gather written here;<br/>no runtime import"| CJ["cda_jepa<br/>encoder, module, Learner, pretrainer"]
    LJ["lejepa fork<br/>git submodule, optional extra"] -.->|"cda-jepa[lejepa];<br/>SIGReg planned opt-in"| CJ
    CJ -->|"entry points gym_cda.encoders<br/>and gym_cda.extensions"| GYM["gym-CDA<br/>builds jepa when a run selects it"]
    GYM -->|"encoder registry, tokenizer, transformer blocks,<br/>PPO Learner, pretrained-weights format, probe corpus"| CJ
```

gym-CDA's
[docs/30_extensions.md](https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction/blob/master/docs/30_extensions.md)
draws all three extension packages and their forks.

## Install

gym-CDA is not on PyPI, so this package does not require it by name (pip would fetch whatever
someone uploads under that name). The `gymcda` extra installs gym-CDA 2.7.0 from its repository:

```bash
pip install "cda-jepa[gymcda] @ git+https://github.com/ChuaCheowHuan/cda_jepa"
```

With gym-CDA already installed (an editable checkout, say), leave out `[gymcda]` so pip keeps it.

The default wheel holds only this package's code: I-JEPA's fork stays a git submodule of the
repository and is not installed (#24). Installing changes no run. LeJEPA is not in
the default wheel: nothing imports it yet, so `scipy` and the LeJEPA fork are installed only by
the optional `cda-jepa[lejepa]` extra.

## Enable

In the train config:

```json
"extensions_enabled": ["jepa"],
"encoder_type": "jepa",
"encoder_specs": {"jepa": {"mask_axis": "level"}}
```

The encoder's settings stay where gym-CDA's encoder settings live, under `encoder_specs.jepa`.
Every one has a default, so `{}` is enough; [docs/settings.md](docs/settings.md) lists them.
Selecting `jepa` without `"jepa"` in `extensions_enabled` is refused.

| | |
|---|---|
| Tokenisation | either gym-CDA book mode (`grid`, `levels`); `tokenization` `both`, `time` or `level` |
| Learners | any number; the Learner unwraps RLlib's DDP wrapper before reading the encoder config (#6). The loss is computed on the actor's encoder only |
| Composition | `CDAJEPALearner` subclasses gym-CDA's PPO Learner and keeps the MoE term; other extensions' mixins (CBP) wrap it |
| World model | `"world_model": true` adds `Columns.NEXT_OBS` to the train batch; nothing else does |
| Pretraining | `python -m cda_jepa.pretrain`, then `pretrained_encoder_path` ([docs/pretraining.md](docs/pretraining.md)) |
| Resumes | checkpoints written with gym-CDA's built-in `jepa` resume with this package installed ([docs/migration.md](docs/migration.md)) |

## Read the collapse metric before believing it works

A collapsed JEPA maps every observation to one latent, which makes its prediction loss zero and
reads as success. `jepa_latent_std` and `jepa_offdiag_cov` are the metrics meant to show it
([docs/metrics.md](docs/metrics.md)). `jepa_latent_std` is the per-dimension standard deviation
across the batch at each masked position, so it falls to near zero when the encoder ignores its
input; positional spread alone no longer keeps it high (#4). A healthy *trained* reading is above
0.1; a fresh encoder starts near zero. The pretrainer refuses to save a run below that.

## What comes from the forks

Both forks are git submodules pinned to one commit and never edited. I-JEPA's code is not
installed (#24), and LeJEPA's `lejepa` package installs, byte for byte, only with
`cda-jepa[lejepa]`. The encoder imports neither: the one I-JEPA function it used, `apply_masks`,
is a `torch.gather` now written here (#5). The LeJEPA objective and I-JEPA's
block masks are planned as opt-in settings. [docs/provenance.md](docs/provenance.md) says what is
used, what is not, and why.

## Documentation

[docs/README.md](docs/README.md) indexes the rest.

## Compatibility

Needs gym-CDA 2.7 or later, below 3 (`cda_jepa/_gym_cda.py` checks this on import and says what
to install; 2.7 is what the `gymcda` extra installs, #23). gym-CDA finds the encoder through the
`gym_cda.encoders` entry point. [docs/development.md](docs/development.md) lists what this
package uses from gym-CDA.

## Use in cda_rsi

[cda_rsi](https://github.com/ChuaCheowHuan/cda_rsi) lists `jepa` among the encoders its Phase 3b
architecture search can draw (only when this package is installed, `--pretrained DIR` to start
from a pretrained encoder), but its one run at size (2026-12-02) searched the MLP, transformer,
MoE transformer and its own `lob_cnn`, and no architecture beat the MLP. For learning from the
simulator cda_rsi uses an auxiliary head with the mispricing as its label instead, and keeps JEPA
for recorded books, where no label exists; it has not run JEPA in a measured run yet
([cda_rsi plan](https://github.com/ChuaCheowHuan/cda_rsi/blob/main/docs/RSI_RESEARCH_PLAN.md)).

## License

This package's own code is MIT, the same as gym-CDA, from which it came. The I-JEPA and LeJEPA
code is CC BY-NC 4.0 (non-commercial); see [NOTICE](NOTICE). The default wheel holds neither:
I-JEPA is not installed (#24) and LeJEPA is fetched only by `cda-jepa[lejepa]`.
