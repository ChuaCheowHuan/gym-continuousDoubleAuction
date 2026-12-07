"""Mode 2's fast rule: a market maker that trades on the LLM's latest stance.

It is the panel's `MarketMaker` with a lean and an inventory band, so its behaviour between two
LLM calls is simple and bounded:

- the band is centred on a target position, `+max_inventory / 2` for a long bias,
  `-max_inventory / 2` for a short one, 0 when flat, and is `max_inventory / 2` wide each way;
- inside the band it quotes one side per step, alternating, `half_spread` ticks from the
  reference; with a bias the side toward the target quotes one tick closer and the other one
  tick further away;
- outside the band it quotes only the side that moves back toward the target, at the touch;
- every `refresh_every` steps it cancels its orders on one side, alternating, so stale quotes do
  not pile up.
"""

from __future__ import annotations

from typing import Any, Dict, Mapping

DEFAULT_STANCE: Dict[str, Any] = {"bias": "flat", "half_spread": 2, "max_inventory": 40}


class StanceRule:
    def __init__(self, refresh_every: int = 8):
        self.refresh_every = int(refresh_every)

    def intent(self, stance: Mapping[str, Any], position: int, t: int) -> Dict[str, Any]:
        """The intent at the seat's step `t` (1 on its first step)."""
        if self.refresh_every and t % self.refresh_every == 0:
            return {"action": "cancel_buys" if (t // self.refresh_every) % 2 else "cancel_sells"}
        half = int(stance["max_inventory"]) // 2
        target = {"long": half, "short": -half, "flat": 0}[stance["bias"]]
        if position > target + half:
            return {"action": "sell", "order": "limit", "ticks": 0, "offset": "join"}
        if position < target - half:
            return {"action": "buy", "order": "limit", "ticks": 0, "offset": "join"}
        side = "buy" if t % 2 else "sell"
        hs = int(stance["half_spread"])
        if stance["bias"] != "flat":
            toward = "buy" if target > position else "sell"
            hs = max(0, hs - 1) if side == toward else hs + 1
        return {"action": side, "order": "limit", "ticks": hs, "offset": "join"}
