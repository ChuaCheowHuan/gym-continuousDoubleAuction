"""Scratch (refit_mixed copy: applies only where informed max_size <= 10): when CDA_SIZETELL=random, the informed trader draws its order size uniformly from
1..max_size (as noise traders do), then clips to room and touch volume. Size draws use a side
generator, so the fundamental path and noise flow keep the main generator's stream."""

import os
import numpy as np

MODE = os.environ.get("CDA_SIZETELL", "")

if MODE == "random":
    from gym_continuousDoubleAuction.envs.exchg import exogenous as X

    _orig = X.ExogenousMarket._informed

    def _informed(self, env, trader):
        cfg = self.cfg["informed_traders"]
        if cfg["max_size"] > 10:  # refit_mixed: only the capped (no-tell) markets draw random sizes
            return _orig(self, env, trader)
        key = (id(self.path), len(self.path) >= 2)
        if getattr(self, "_st_key", None) != key:
            v = float(self.path[1]) if len(self.path) >= 2 else float(self.path[0])
            self._st_rng = np.random.default_rng(int(abs(v) * 1e9) % (2**32) + 977)
            self._st_key = key
        tick = float(env.min_tick)
        seen = self.path[max(0, len(self.path) - 1 - cfg["lag_steps"])]
        seen += cfg["signal_noise_ticks"] * tick * float(self.rng.standard_normal())
        signal = self.expected_settlement(env, seen)
        position = int(trader.acc.net_position)
        bid, ask = env.LOB.get_best_bid(), env.LOB.get_best_ask()
        edge = cfg["threshold_ticks"] * tick
        want = int(self._st_rng.integers(1, cfg["max_size"] + 1))
        if ask is not None and signal - float(ask) >= edge:
            size = min(
                want, cfg["max_position"] - position, int(env.LOB.asks.get_price_list(ask).volume)
            )
            if size >= 1:
                return [X._market(trader, "bid", size)]
        if bid is not None and float(bid) - signal >= edge:
            size = min(
                want, cfg["max_position"] + position, int(env.LOB.bids.get_price_list(bid).volume)
            )
            if size >= 1:
                return [X._market(trader, "ask", size)]
        return []

    X.ExogenousMarket._informed = _informed
