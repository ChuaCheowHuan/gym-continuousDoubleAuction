"""Seeded episodes for the baselines: the evaluator's player, seats built from specs.

A task is a plain dict (env config, seat specs, seed), so it pickles into a worker process;
seats are built there with `rules.build`. Seat 0 is the seat under study unless a task says
otherwise; the rest are opponents and the protocol's noise seats, as in the panel.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Sequence

import numpy as np

from cda_rsi.baseline import rules
from cda_rsi.baseline.public import PublicView, mid_of
from cda_rsi.evaluator.opponents import Policy


class Recorder(Policy):
    """Wraps a seat; before each action records the public features and the target.

    The target is the mispricing the plan asks for: the expected settlement value given the
    current fundamental, minus the mid, in ticks. Reading the fundamental is the recorder's job,
    not the wrapped seat's: the seat acts on what it sees.
    """

    kind = "recorder"

    def __init__(self, inner: Policy):
        self.inner = inner
        self.view = PublicView()
        self.X: List[np.ndarray] = []
        self.y: List[float] = []

    def reset(self, seed):
        self.view.reset()
        self.X, self.y = [], []
        self.inner.reset(seed)

    def act(self, env, index, obs):
        state = self.view.observe(env, index)
        exo = getattr(env, "exogenous", None)
        if exo is not None:
            value = exo.expected_settlement(env, exo.value)
            self.X.append(self.view.vector())
            self.y.append((value - mid_of(env)) / state["tick"])
        return self.inner.act(env, index, obs)


def run(task: Dict[str, Any]) -> Dict[str, Any]:
    """One episode; seat `task["record"]` (if given) is wrapped in a `Recorder`."""
    from cda_rsi.evaluator.play import play_episode

    seats: List[Policy] = [rules.build(s) for s in task["seats"]]
    rec_seat: Optional[int] = task.get("record")
    recorder = None
    if rec_seat is not None:
        recorder = Recorder(seats[rec_seat])
        seats[rec_seat] = recorder
    out = play_episode(task["env"], seats, int(task["seed"]), float(task.get("haircut", 0.5)))
    out["invariants"] = out["invariants"].to_dict()
    out["labels"] = task.get("labels", {})
    if recorder is not None:
        out["X"] = np.array(recorder.X).reshape(-1, len(PublicView.FEATURES))
        out["y"] = np.array(recorder.y)
    return out


def _init_worker() -> None:
    from gym_continuousDoubleAuction.logging_setup import configure

    configure("WARNING", force=True)


def run_all(tasks: Sequence[Dict[str, Any]], workers: int = 1) -> List[Dict[str, Any]]:
    if workers <= 1:
        return [run(t) for t in tasks]
    import multiprocessing as mp

    with mp.get_context("spawn").Pool(workers, initializer=_init_worker) as pool:
        return pool.map(run, list(tasks), chunksize=1)


def default_regime(panel: Optional[Dict[str, Any]] = None) -> str:
    """The market the baselines record, tune and clone in: the panel's first validation `edge`
    regime (`dial_settlement` since panel version 5, `exo_settlement` before)."""
    from cda_rsi.evaluator import panel as panel_mod

    panel = panel if panel is not None else panel_mod.load_panel()
    return next(
        r["name"] for r in panel_mod.regimes(panel, "validation") if r.get("role", "edge") == "edge"
    )


def exo_env(steps: Optional[int] = None, regime: Optional[str] = None) -> Dict[str, Any]:
    """The env of one of the panel's regimes (read, never changed), optionally shortened; by
    default `default_regime`."""
    from cda_rsi.evaluator import panel as panel_mod

    panel = panel_mod.load_panel()
    regime = regime or default_regime(panel)
    reg = next(r for r in panel["regimes"] if r["name"] == regime)
    env = panel_mod.env_for(panel, reg)
    if steps is not None:
        env["max_step"] = int(steps)
    return env


def panel_seats(candidate: Dict[str, Any], opponent: Dict[str, Any], seat: int = 0) -> List[dict]:
    """The panel's seat layout: the candidate in `seat`, the opponent elsewhere, then noise."""
    from cda_rsi.evaluator import panel as panel_mod

    panel = panel_mod.load_panel()
    n = int(panel["protocol"]["num_agents"])
    seats = [opponent] * n
    seats[seat] = candidate
    return seats + panel_mod.noise_seats(panel)


def validation_opponents() -> List[Dict[str, Any]]:
    from cda_rsi.evaluator import panel as panel_mod

    return panel_mod.opponent_specs(panel_mod.load_panel(), "validation")
