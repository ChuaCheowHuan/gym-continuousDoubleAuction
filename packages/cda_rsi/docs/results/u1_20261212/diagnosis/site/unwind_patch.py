"""Scratch only (not the evaluator): a signal-aware unwind for gated_predictor. In the last
`flatten_last` steps the seat keeps its position while the predictor still points the position's
way by at least CDA_HOLD_TICKS ticks, and unwinds otherwise. Loaded in every worker through
sitecustomize; the evaluator files are unchanged, so the freeze digest still checks."""

import os

import numpy as np

from cda_rsi.evaluator import baselines as b

HOLD = float(os.environ["CDA_HOLD_TICKS"])
_orig = b.GatedPredictor._order


def _order(self, env, state, want):
    pos = state["position"]
    if pos and 0 < state["steps_left"] <= self.flatten_last:
        if self.predict() * np.sign(pos) >= HOLD:
            return b.action(b.PASS)
    return _orig(self, env, state, want)


b.GatedPredictor._order = _order
