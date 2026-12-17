"""Read the panel, turn policy specs into policies, and play the evaluator's episodes.

A *policy spec* is a plain dict, so it can cross a process boundary:

- `{"name": ..., "kind": "<scripted kind>", "params": {...}}` for a scripted opponent;
- `{"name": ..., "kind": "oracle" | "large_print" | "predictor", "params": {...}}` for a
  baseline seat (`baselines.py`; a predictor's `params.model` is the fitted model itself);
- `{"name": ..., "kind": "module", "checkpoint": <iter_n dir>, "module_id": "policy_0"}` for a
  trained module (a candidate, or a frozen league snapshot from the panel's `snapshots`).

A *task* is one episode: a spec per seat, a regime and a seed. `run_tasks` plays a list of
them, in parallel processes when asked, and returns the episode records in task order.
"""

from __future__ import annotations

import copy
import hashlib
import json
import os
import subprocess
import zlib
from typing import Any, Dict, Iterable, List, Optional

from cda_rsi.evaluator import opponents
from cda_rsi.evaluator.play import play_episode

HERE = os.path.dirname(os.path.abspath(__file__))
PANEL_FILE = os.path.join(HERE, "panel.json")
SPLITS = ("validation", "test")


def load_panel(path: str = PANEL_FILE) -> Dict[str, Any]:
    with open(path) as fh:
        panel = json.load(fh)
    for group in ("opponents", "regimes", "snapshots"):
        for entry in panel.get(group, []):
            if entry.get("split") not in SPLITS:
                raise ValueError(
                    f"{group} entry {entry.get('name')!r}: split must be one of "
                    f"{SPLITS}, got {entry.get('split')!r}"
                )
    return panel


def opponent_specs(panel: Dict[str, Any], split: str) -> List[Dict[str, Any]]:
    """The panel's opponents in `split`: scripted ones, then frozen league snapshots."""
    specs = [dict(o) for o in panel["opponents"] if o["split"] == split]
    for snap in panel.get("snapshots", []):
        if snap["split"] == split:
            specs.append(dict(snap, kind="module"))
    return specs


def regimes(panel: Dict[str, Any], split: str) -> List[Dict[str, Any]]:
    return [r for r in panel["regimes"] if r["split"] == split]


def cell_seed(base_seed: int, *names: str, episode: int) -> int:
    """A seed that depends on the cell's names, not on its position in a list."""
    import numpy as np

    key = zlib.crc32("/".join(names).encode())
    state = np.random.SeedSequence([int(base_seed), key, int(episode)]).generate_state(1)[0]
    return int(state) & 0x7FFFFFFF


def module_hash(checkpoint: str, module_id: str) -> str:
    """SHA-256 over a module directory's files, so a snapshot cannot change under its name."""
    from gym_continuousDoubleAuction.train.probe.features import _module_path

    root = _module_path(checkpoint, module_id)
    h = hashlib.sha256()
    for dirpath, _dirs, files in sorted(os.walk(root)):
        for name in sorted(files):
            path = os.path.join(dirpath, name)
            h.update(os.path.relpath(path, root).encode())
            with open(path, "rb") as fh:
                h.update(fh.read())
    return h.hexdigest()


_MODULE_CACHE: Dict[tuple, Any] = {}


#: SHA-256 of `cda_rsi/execution/overlay.py`: the only overlay a candidate's spec may name
#: (plan section 7.1.5). Its code is part of what the evaluator trusts, so a changed file is
#: refused until a person re-pins it here and re-freezes; phi, the overlay's settings, is the
#: candidate's and travels in its spec.
OVERLAY_SHA256 = "ad29f4ca2a96194180e13434b2ff32680be45fc085afb6022ef49c6dc6d30ffd"


def _overlaid(policy: opponents.Policy, phi: Dict[str, Any]) -> opponents.Policy:
    from cda_rsi.execution import overlay as overlay_mod

    with open(overlay_mod.__file__, "rb") as fh:
        got = hashlib.sha256(fh.read()).hexdigest()
    if got != OVERLAY_SHA256:
        raise ValueError(
            f"{overlay_mod.__file__} does not match the overlay hash the evaluator pinned"
        )
    return overlay_mod.Overlaid(policy, phi)


def build_policy(spec: Dict[str, Any], deterministic: bool) -> opponents.Policy:
    """The seat a spec names; with `overlay` (phi), wrapped in the pinned overlay."""
    if spec["kind"] != "module":
        policy = opponents.scripted(spec["kind"], spec.get("params"))
    else:
        key = (os.path.abspath(spec["checkpoint"]), spec["module_id"])
        if key not in _MODULE_CACHE:
            if spec.get("sha256") and module_hash(*key) != spec["sha256"]:
                raise ValueError(
                    f"snapshot {spec.get('name')!r}: module files at {key} do not "
                    "match the hash the panel recorded"
                )
            from gym_continuousDoubleAuction.train.probe.features import load_module

            _MODULE_CACHE[key] = load_module(*key)
        policy = opponents.Module(_MODULE_CACHE[key], deterministic=deterministic)
        policy.kind = spec.get("name", spec["module_id"])
    if spec.get("overlay") is not None:
        policy = _overlaid(policy, spec["overlay"])
    return policy


def _run_task(task: Dict[str, Any]) -> Dict[str, Any]:
    seats = [build_policy(s, task["deterministic"]) for s in task["seats"]]
    record = play_episode(task["env"], seats, task["seed"], task.get("haircut", 0.5))
    record["invariants"] = record["invariants"].to_dict()
    record["labels"] = task["labels"]
    return record


def _init_worker() -> None:
    import torch

    torch.set_num_threads(1)
    from gym_continuousDoubleAuction.logging_setup import configure

    configure("WARNING", force=True)


def run_tasks(tasks: List[Dict[str, Any]], workers: int = 1) -> List[Dict[str, Any]]:
    if workers <= 1:
        import torch

        # One thread: a single-row forward pass gains nothing from more, and they contend.
        torch.set_num_threads(1)
        return [_run_task(t) for t in tasks]
    import multiprocessing as mp

    with mp.get_context("spawn").Pool(workers, initializer=_init_worker) as pool:
        return pool.map(_run_task, tasks, chunksize=1)


def noise_seats(panel: Dict[str, Any]) -> List[Dict[str, Any]]:
    """The protocol's unscored noise traders, appended after the scored seats.

    gym-CDA has no exogenous order flow yet (that is Phase 1). Without it, scripted rules that
    react to price moves never trade with each other, so every market gets this many uniformly
    random traders as a stand-in for noise-trader flow. They are never scored.
    """
    count = int(panel["protocol"].get("noise_seats", 0))
    return [{"name": "noise", "kind": "random"} for _ in range(count)]


def env_for(panel: Dict[str, Any], regime: Dict[str, Any]) -> Dict[str, Any]:
    """The env config of a regime: the protocol's, with the regime's keys over it.

    A replay regime names its recorded book relative to this directory (`replay/...`), and
    `replay_sha256` pins the file's bytes: the panel's hash covers that pin, so the book
    cannot change under a frozen panel.
    """
    env = copy.deepcopy(dict(panel["protocol"]["env"], **regime.get("env", {})))
    replay = env.get("exogenous", {}).get("replay", {})
    if replay.get("path"):
        path = replay["path"]
        if not os.path.isabs(path):
            path = os.path.join(HERE, path)
        replay["path"] = path
        want = regime.get("replay_sha256")
        if want:
            with open(path, "rb") as fh:
                got = hashlib.sha256(fh.read()).hexdigest()
            if got != want:
                raise ValueError(
                    f"regime {regime.get('name')!r}: the replay file {path} does not match "
                    "the replay_sha256 the panel recorded"
                )
    return env


def gym_cda_identity() -> Dict[str, Optional[str]]:
    """The simulator a score was produced under: package version and git commit, if any."""
    from importlib import metadata

    import gym_continuousDoubleAuction

    try:
        version: Optional[str] = metadata.version("gym_continuousDoubleAuction")
    except metadata.PackageNotFoundError:
        version = None
    commit = None
    root = os.path.dirname(os.path.dirname(os.path.abspath(gym_continuousDoubleAuction.__file__)))
    try:
        commit = (
            subprocess.run(
                ["git", "-C", root, "rev-parse", "HEAD"],
                capture_output=True,
                text=True,
                check=True,
                timeout=10,
            ).stdout.strip()
            or None
        )
        dirty = subprocess.run(
            [
                "git",
                "-C",
                root,
                "status",
                "--porcelain",
                "--",
                "gym_continuousDoubleAuction/envs",
                "config",
            ],
            capture_output=True,
            text=True,
            timeout=10,
        ).stdout.strip()
        if dirty:
            commit += "+dirty"
    except (OSError, subprocess.SubprocessError):
        pass
    return {"version": version, "commit": commit}


def iter_cells(panel, split) -> Iterable[tuple]:
    for opp in opponent_specs(panel, split):
        for reg in regimes(panel, split):
            yield opp, reg
