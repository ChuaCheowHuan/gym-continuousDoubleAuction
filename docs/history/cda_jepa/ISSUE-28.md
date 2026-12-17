# cda_jepa#28: Tests of gym-CDA's checkpoint format and fingerprint live only here; move them upstream

- Kind: issue
- State: closed (completed)
- Author: ChuaCheowHuan
- Opened: 2026-11-08T11:27:59Z
- Closed: 2026-11-09T06:00:13Z
- Labels: test-gap, S4-minor, refactor, agent
- Original: https://github.com/ChuaCheowHuan/cda_jepa/issues/28

## Description

## Observation

Several classes in `tests/test_pretrain.py` test gym-CDA code, not this package's:

- `TestTheFingerprintIdentifiesTheArchitecture`: `encoder_fingerprint` and `fingerprints_match` merging specs against registered defaults (gym-CDA's S3-22).
- `TestTheCheckpoint`: `encoders.pretrained.save` and `features.load_module` with relative paths (gym-CDA #316), `verify_fingerprint`'s errors.

gym-CDA's own suite has no equivalent (its `test_encoder_plugins.py` covers only a missing checkpoint), so a gym-CDA change that broke them would fail here, in another repository's CI, and only once cda_jepa's CI next runs.

## Suggested fix

Add equivalent tests to gym-CDA against an encoder it ships (for example `transformer`), then keep here only what needs this encoder: that its pretrained weights round-trip and that a mismatched `jepa` spec is refused. The episode-split tests were already removed here, since gym-CDA's `test_probe.py` covers `split_masks`.

## Discussion

### Comment by ChuaCheowHuan, 2026-11-09T05:51:31Z

The cda_jepa side is done in f0e43c8: the gym-CDA fingerprint/checkpoint-format tests were removed, leaving only the JEPA-specific round-trip and spec-mismatch checks. The equivalent upstream coverage is on gym-continuousDoubleAuction branch `test/pretrained-format-upstream` at 8449c89 (15 tests). Keeping this open until that branch is merged into master, since the tests are not yet in gym-CDA's main suite.

### Comment by ChuaCheowHuan, 2026-11-09T06:00:12Z

Fixed. cda_jepa moved the gym-CDA-format tests out in f0e43c8, and the equivalent upstream coverage is merged into gym-CDA via PR #376 (merge commit 0b3a1a6). gym-CDA's master now carries `test_pretrained_format.py` with the 15 fingerprint/checkpoint tests.
