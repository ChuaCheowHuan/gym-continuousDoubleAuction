# cda_disco_rl#23: Apply the Disco103 discount decision in code or docs

- Kind: issue
- State: closed (completed)
- Author: ChuaCheowHuan
- Opened: 2026-11-08T10:59:24Z
- Closed: 2026-11-09T05:35:15Z
- Labels: documentation, S3-moderate, agent
- Original: https://github.com/ChuaCheowHuan/cda_disco_rl/issues/23

## Description

Part of [cda_disco_rl#11](ISSUE-11.md). Blocked on the decision sub-issue.

- Option 1 (keep 0.997): add the horizon mismatch to `docs/components.md` §5 and `docs/findings.md` §4.
- Option 2 (run's gamma): build the rule in `cda_discorl/disco103/bridge.py` with `value_discount` taken from the Learner config, and add a test that the rule's discount equals `gamma`.
- Option 3 (setting): add the key to `config.DEFAULTS` and `validate` (range (0, 1)), pass it to `Bridge`, and document it in `docs/configuration.md`.
