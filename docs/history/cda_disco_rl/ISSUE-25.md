# cda_disco_rl#25: Build Disco103's EMA states without the rule's private _adv_ema and _td_ema

- Kind: issue
- State: closed (completed)
- Author: ChuaCheowHuan
- Opened: 2026-11-08T10:59:32Z
- Closed: 2026-11-09T05:35:12Z
- Labels: S4-minor, refactor, agent
- Original: https://github.com/ChuaCheowHuan/cda_disco_rl/issues/25

## Description

Part of [cda_disco_rl#15](ISSUE-15.md).

`Bridge.new_state` (`cda_discorl/disco103/bridge.py`) calls `self.rule._adv_ema.init_state()` and `self.rule._td_ema.init_state()`. Those are private attributes of `DiscoUpdateRule`.

Fix: build the states with `disco_rl.utils.MovingAverage(jnp.zeros(()), decay=..., eps=...).init_state()`, taking the decay and eps from the rule's published settings (`upstream.MOVING_AVERAGE_DECAY` already reads the decay), or use a public initialiser on the rule if `disco_rl` has one. The fork stays unedited. A test should check the new state equals the rule's own `init_state()`, so a change upstream shows up.
