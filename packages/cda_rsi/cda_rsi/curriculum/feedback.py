"""Live feedback into the curriculum (plan §7.1.4, Phase 6b, RQ11).

Phase 6 measures each candidate's sim-to-live gap in a shadow window; this module turns the
market states where live falls short of simulation into regimes for Phase 2's generator.

1. **Only closed windows.** `closed` refuses a window that is not registered, not of an allowed
   stage (V1 by default), not yet scored (`live/registry.py`'s score-once rule), not yet over,
   or whose shadow report is missing. Live P&L never ranks or accepts a candidate here: it only
   chooses which markets the next generation trains in.
2. **Locate the gap.** The shadow report splits the window into market states
   (`live/states.py`). For each candidate with a simulated score, its live return per decision
   in a state (under the conservative fill model) is set against its simulated return per step
   (`sim_score / sim_steps`, the evaluator's episode length). A state is *short* when live falls
   below simulation for at least `min_short_share` of the candidates, the mean gap is above
   `min_gap`, and the state covered at least `min_decisions` decisions.
3. **States into regimes.** For each short state, the window's recording is cut to that state's
   intervals (every other span is excluded, as are unscored registered windows), its statistics
   computed per UTC day (`calibrate/stats.py`), and the simulator fitted to them
   (`calibrate/fit.py`, CMA-ES). The fitted market becomes a regime named `fb_<hash>`, tagged
   `source: live_feedback` with its window, state and gap.
4. **Capped.** Phase 2 (`phase2`'s `feedback` arm) gives the feedback regimes, together, at most
   `cap` of the episodes (25% by default), shared by gap; the regret filter still applies, so a
   feedback regime stays only while it is learnable.
5. **Fresh windows only.** The feedback file lists the windows it used, and a Phase 2 run's
   state records them (`feedback_windows`). `fed_windows` finds them from a checkpoint path, and
   `live/registry.register` refuses to register a candidate in a window it was fed, or in one
   that overlaps it on the same feed.

The feedback file (`feedback.json`) accumulates windows; adding a window twice is refused.
"""

from __future__ import annotations

import json
import os
import tempfile
import time
from datetime import datetime, timezone
from typing import Any, Callable, Dict, List, Mapping, Optional, Sequence, Tuple

import numpy as np

from cda_rsi.curriculum import regimes as regimes_mod
from cda_rsi.live import states as states_mod

SOURCE = "live_feedback"
VERSION = 1
STATE_FILE = "curriculum_state.json"

#: Every knob, with its default. The CLI's `--set KEY=VALUE` overrides one.
DEFAULTS: Dict[str, Any] = {
    "stages": ["V1"],  # V0 replays recordings already in the validation set: nothing to learn
    "model": "conservative",  # the fill model gaps are measured under
    "sim_steps": 512,  # steps per evaluator episode: sim_score / sim_steps is per step
    "min_decisions": 600,  # a state needs this many decisions to count (10 min at 1 s)
    "min_short_share": 0.5,  # share of candidates that must fall short in the state
    "min_gap": 0.0,  # mean gap (per step, fraction of capital) above which a state is short
    "cap": 0.25,  # the feedback regimes' total share of Phase 2's episodes
    "interval_s": 1.0,  # seconds per sample of the recording (one simulator step)
    "levels": 10,
    "fit": {},  # overrides of `calibrate.fit.DEFAULTS` (evals, steps, episodes, ...)
}


class FeedbackError(RuntimeError):
    pass


def settings(overrides: Optional[Mapping[str, Any]] = None) -> Dict[str, Any]:
    out = json.loads(json.dumps(DEFAULTS))
    for key, value in (overrides or {}).items():
        if key not in DEFAULTS:
            raise KeyError(f"unknown feedback setting {key!r}; known: {sorted(DEFAULTS)}")
        out[key] = value
    if not 0.0 < float(out["cap"]) < 1.0:
        raise ValueError("cap must be in (0, 1): feedback never takes over the curriculum")
    return out


# --------------------------------------------------------------------------- windows


def utc_ns(text: str) -> int:
    t = datetime.strptime(text, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    return int(t.timestamp() * 1e9)


def span(doc: Mapping[str, Any]) -> Tuple[int, int]:
    t0 = utc_ns(doc["start_utc"])
    return t0, t0 + int(float(doc["hours"]) * 3600e9)


def overlaps(a: Mapping[str, Any], b: Mapping[str, Any]) -> bool:
    """Two registered windows on one feed whose spans intersect."""
    if a.get("feed") != b.get("feed"):
        return False
    (a0, a1), (b0, b1) = span(a), span(b)
    return a0 < b1 and b0 < a1


def closed(
    window: str,
    registry_dir: str,
    reports: str,
    cfg: Optional[Mapping[str, Any]] = None,
    now_ns: Optional[int] = None,
) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """(registration, shadow report) of a window that may feed back; refuses any other."""
    from cda_rsi.live import registry as registry_mod

    cfg = settings(cfg)
    try:
        doc = registry_mod.load(window, registry_dir)
    except registry_mod.RegistryError as e:
        raise FeedbackError(str(e)) from e
    if doc["stage"] not in cfg["stages"]:
        raise FeedbackError(f"window {window!r} is {doc['stage']}; feedback takes {cfg['stages']}")
    if not doc.get("scoring"):
        raise FeedbackError(f"window {window!r} is not scored yet: it is still a test set")
    now = time.time_ns() if now_ns is None else now_ns
    if span(doc)[1] > now:
        raise FeedbackError(f"window {window!r} is still open")
    path = os.path.join(reports, window, "report.json")
    if not os.path.exists(path):
        raise FeedbackError(f"no shadow report for {window!r} at {path}")
    with open(path) as fh:
        rep = json.load(fh)
    if not (rep.get("states") or {}).get("lanes"):
        raise FeedbackError(f"{path} has no market states (written before Phase 6b?)")
    return doc, rep


# --------------------------------------------------------------------------- gaps


def state_gaps(
    report: Mapping[str, Any], doc: Mapping[str, Any], cfg: Optional[Mapping[str, Any]] = None
) -> Dict[str, Dict[str, Any]]:
    """{state: per-candidate live and sim rates, gaps, the share short, and `short`}."""
    cfg = settings(cfg)
    st = report["states"]
    sim_steps = float(cfg["sim_steps"])
    out: Dict[str, Dict[str, Any]] = {}
    for state in st["share"]:
        rows: Dict[str, Dict[str, float]] = {}
        decisions = 0
        for c in doc["candidates"]:
            sim = c.get("sim_score")
            lane = st["lanes"].get(f"{c['name']}|{cfg['model']}", {}).get(state)
            if sim is None or not lane or lane["decisions"] <= 0:
                continue
            live_rate = lane["return"] / lane["decisions"]
            sim_rate = float(sim) / sim_steps
            rows[c["name"]] = {
                "live_rate": live_rate,
                "sim_rate": sim_rate,
                "gap": sim_rate - live_rate,
            }
            decisions = max(decisions, int(lane["decisions"]))
        gaps = [r["gap"] for r in rows.values()]
        share_short = float(np.mean([g > 0 for g in gaps])) if gaps else 0.0
        mean_gap = float(np.mean(gaps)) if gaps else None
        out[state] = {
            "candidates": rows,
            "decisions": decisions,
            "share": st["share"][state],
            "share_short": share_short,
            "mean_gap": mean_gap,
            "short": bool(
                gaps
                and decisions >= int(cfg["min_decisions"])
                and share_short >= float(cfg["min_short_share"])
                and mean_gap is not None
                and mean_gap > float(cfg["min_gap"])
            ),
        }
    return out


# --------------------------------------------------------------------------- regimes


def state_series(
    recording: str,
    doc: Mapping[str, Any],
    report: Mapping[str, Any],
    state: str,
    cfg: Mapping[str, Any],
    registry_dir: Optional[str] = None,
):
    """The recording cut to `state`'s intervals in this window: {UTC day: Series}."""
    from cda_rsi.calibrate import fit as fit_mod
    from cda_rsi.calibrate import series as series_mod
    from cda_rsi.live.adapter import InstrumentMap
    from cda_rsi.live.sources import parse_feed

    keep = [tuple(x) for x in report["states"]["intervals"].get(state, [])]
    t0, t1 = span(doc)
    keep = [(max(a, t0), min(b, t1)) for a, b in keep if min(b, t1) > max(a, t0)]
    if not keep:
        return {}
    exclude = states_mod.complement(keep) + fit_mod.registry_exclusions(registry_dir)
    m = doc["instrument"]["map"]
    inst = InstrumentMap(
        float(m["real_tick"]),
        float(m["size_per_contract"]),
        int(m.get("ticks_per_sim_tick", 1)),
        levels=int(cfg["levels"]),
    )
    feed = parse_feed(doc["feed"]).name
    return series_mod.from_recording(recording, feed, inst, float(cfg["interval_s"]), exclude)


def default_fitter(target, fit_cfg: Mapping[str, Any], workers: int) -> Dict[str, Any]:
    from cda_rsi.calibrate import fit as fit_mod

    return fit_mod.fit(target, dict(fit_cfg), workers=workers)


def regimes_for(
    gaps: Mapping[str, Mapping[str, Any]],
    report: Mapping[str, Any],
    doc: Mapping[str, Any],
    recording: str,
    cfg: Optional[Mapping[str, Any]] = None,
    fitter: Optional[Callable[..., Dict[str, Any]]] = None,
    registry_dir: Optional[str] = None,
    workers: int = 1,
) -> Tuple[List[Dict[str, Any]], Dict[str, str]]:
    """(a regime per short state, {state: why it has none})."""
    from cda_rsi.calibrate import stats as stats_mod
    from cda_rsi.calibrate.distance import Target

    cfg = settings(cfg)
    fitter = fitter or default_fitter
    made: List[Dict[str, Any]] = []
    skipped: Dict[str, str] = {}
    for state, g in sorted(gaps.items()):
        if not g["short"]:
            continue
        days = {
            day: stats_mod.compute(s)
            for day, s in state_series(recording, doc, report, state, cfg, registry_dir).items()
            if len(s) >= 2
        }
        if not days:
            skipped[state] = "no recorded book in the state's intervals"
            continue
        result = fitter(Target(days), cfg["fit"], workers)
        made.append(tag(result, doc, state, g))
    return made, skipped


def tag(
    result: Mapping[str, Any], doc: Mapping[str, Any], state: str, g: Mapping[str, Any]
) -> Dict[str, Any]:
    reg = regimes_mod.make(result["regime"]["params"])
    reg["name"] = "fb_" + reg["name"].lstrip("r")
    reg.update(
        source=SOURCE,
        window=doc["window"],
        feed=doc["feed"],
        state=state,
        gap=float(g["mean_gap"]),
        share_short=float(g["share_short"]),
        fit_distance=result.get("distance"),
    )
    return reg


# --------------------------------------------------------------------------- the feedback file


def empty() -> Dict[str, Any]:
    return {"version": VERSION, "windows": [], "regimes": []}


def load(path: str) -> Dict[str, Any]:
    if not path or not os.path.exists(path):
        return empty()
    with open(path) as fh:
        doc = json.load(fh)
    if doc.get("version") != VERSION:
        raise FeedbackError(f"{path}: version {doc.get('version')!r}, expected {VERSION}")
    return doc


def write(doc: Mapping[str, Any], path: str) -> None:
    folder = os.path.dirname(os.path.abspath(path))
    os.makedirs(folder, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=folder, prefix=".feedback-", suffix=".json")
    with os.fdopen(fd, "w") as fh:
        json.dump(doc, fh, indent=2, default=float)
    os.replace(tmp, path)


def add_window(
    fb: Dict[str, Any],
    doc: Mapping[str, Any],
    gaps: Mapping[str, Any],
    made: Sequence[Mapping[str, Any]],
    skipped: Mapping[str, str],
) -> Dict[str, Any]:
    if any(w["window"] == doc["window"] for w in fb["windows"]):
        raise FeedbackError(f"window {doc['window']!r} already fed back")
    fb["windows"].append(
        {
            "window": doc["window"],
            "stage": doc["stage"],
            "feed": doc["feed"],
            "start_utc": doc["start_utc"],
            "hours": doc["hours"],
            "states": {
                s: {k: g[k] for k in ("share", "share_short", "mean_gap", "decisions", "short")}
                for s, g in gaps.items()
            },
            "regimes": [r["name"] for r in made],
            "skipped": dict(skipped),
            "added_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        }
    )
    known = {r["name"] for r in fb["regimes"]}
    fb["regimes"].extend(dict(r) for r in made if r["name"] not in known)
    return fb


def windows(fb: Mapping[str, Any]) -> List[str]:
    return [w["window"] for w in fb.get("windows", [])]


# --------------------------------------------------------------------------- Phase 2's side


def is_feedback(regime: Mapping[str, Any]) -> bool:
    return regime.get("source") == SOURCE


def capped(
    entries: Sequence[Mapping[str, Any]], fed: Sequence[Mapping[str, Any]], cap: float
) -> List[Dict[str, Any]]:
    """`entries` (weighted, summing to 1) scaled to `1 - cap`, plus `fed` sharing `cap` by gap.

    With nothing fed the entries are returned unchanged; a feedback regime with no positive gap
    gets an equal share of the cap.
    """
    out = [dict(e) for e in entries]
    if not fed:
        return out
    for e in out:
        e["weight"] = float(e["weight"]) * (1.0 - cap)
    g = np.array([max(float(r.get("gap", 0.0)), 0.0) for r in fed])
    w = g / g.sum() if g.sum() > 0 else np.full(len(fed), 1.0 / len(fed))
    for r, x in zip(fed, w):
        out.append(dict({k: v for k, v in r.items() if k != "weight"}, weight=float(x * cap)))
    return out


def fed_windows(checkpoint: str) -> List[str]:
    """The feedback windows a Phase 2 run trained with, found from one of its checkpoints.

    Walks up from `checkpoint` to the first directory with a curriculum state file; a checkpoint
    outside a Phase 2 run has none.
    """
    d = os.path.abspath(checkpoint)
    while True:
        path = os.path.join(d, STATE_FILE)
        if os.path.exists(path):
            with open(path) as fh:
                return list(json.load(fh).get("feedback_windows", []))
        parent = os.path.dirname(d)
        if parent == d:
            return []
        d = parent


__all__ = [
    "DEFAULTS",
    "SOURCE",
    "FeedbackError",
    "add_window",
    "capped",
    "closed",
    "empty",
    "fed_windows",
    "is_feedback",
    "load",
    "overlaps",
    "regimes_for",
    "settings",
    "state_gaps",
    "state_series",
    "tag",
    "windows",
    "write",
]
