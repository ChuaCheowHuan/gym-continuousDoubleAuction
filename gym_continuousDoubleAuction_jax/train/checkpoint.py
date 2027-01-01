"""Checkpoints: save, retention, the league sidecar and the restore checks: the counterpart of
gym-CDA's `train/checkpoint.py` (issue #254).

Each save goes into its own `iter_<n>` directory under the checkpoint directory and the newest
`keep` of them stay, so a run has more than one recoverable state. A save is staged in
`<dir>.tmp` and renamed into place, so an interrupted one leaves a `.tmp` directory the scanner
skips and not a half-written checkpoint that looks complete; an existing save of the same
iteration is replaced only after the new one is complete. Retention is by the directory's
modification time, not by iteration number: a fresh run reaching `iter_00002` in a directory that
still holds `iter_00012` from an earlier run must keep its own save.

A checkpoint holds the training state as arrays (`state.npz`, with `state.json` naming each leaf's
path, dtype and shape, so a restore into a different structure fails by name) and the sidecar
`league_state.json`: the league's bookkeeping, which champion sits in which slot, the layout stamp,
and the structural settings the weights were trained under. The environments' states are not
saved (RLlib's checkpoints do not save them either): a restored run starts new episodes.

What gym-CDA's checks do that this one does not: the Python-version stamp (a pickle is tied to the
interpreter that wrote it; `.npz` is not), the pickled-classes check, and the optimiser-betas fix
(RLlib and torch specifics).
"""

import json
import logging
import os
import shutil
from typing import Any, Dict, List, Optional, Set, Tuple

import jax
import jax.numpy as jnp
import numpy as np

from ..envs import layout_version

logger = logging.getLogger(__name__)

CHECKPOINT_PREFIX = "iter_"
CHECKPOINT_TMP_SUFFIX = ".tmp"
#: Champion bookkeeping, written beside each checkpoint.
LEAGUE_STATE_FILE = "league_state.json"
#: What makes a directory a checkpoint (gym-CDA's is RLlib's `rllib_checkpoint.json`).
MARKER_FILE = "jax_checkpoint.json"
STATE_FILE = "state.npz"
STATE_INDEX_FILE = "state.json"
FORMAT_VERSION = 1
FORMAT_KEY = "format_version"
CONFIG_KEY = "config"
SLOTS_KEY = "champion_slots"
#: Present in the sidecar of a save whose champion arrays include the store's spare slot (issue #616).
SPARE_KEY = "spare_champion_slot"
#: Checkpoint roots already reported as holding an old-layout checkpoint (once per run).
_NOTED_OLD_LAYOUT: Set[str] = set()


def _is_checkpoint(path: str) -> bool:
    return os.path.isfile(os.path.join(path, MARKER_FILE))


def list_checkpoints(root: str) -> List[Tuple[int, str]]:
    """Every readable checkpoint under `root`, oldest first, as (iteration, path). A checkpoint in
    `root` itself (the old single-directory layout) is reported with iteration -1 so it sorts
    oldest: usable on a box that has one, never preferred over a save whose iteration is known."""
    found: List[Tuple[int, str]] = []
    if not os.path.isdir(root):
        return found
    if _is_checkpoint(root):
        found.append((-1, root))
    for name in sorted(os.listdir(root)):
        if not name.startswith(CHECKPOINT_PREFIX) or name.endswith(CHECKPOINT_TMP_SUFFIX):
            continue
        path = os.path.join(root, name)
        try:
            iteration = int(name[len(CHECKPOINT_PREFIX) :])
        except ValueError:
            continue
        if _is_checkpoint(path):
            found.append((iteration, path))
    return sorted(found)


# --- the arrays --------------------------------------------------------------------------------


def _leaves(tree):
    paths_and_leaves, _ = jax.tree_util.tree_flatten_with_path(tree)
    return [(jax.tree_util.keystr(p), leaf) for p, leaf in paths_and_leaves]


def save_state(path: str, tree) -> None:
    """Write a pytree of arrays to `path`: `state.npz` and the index naming every leaf."""
    leaves = _leaves(tree)
    arrays: Dict[str, Any] = {f"leaf_{i}": np.asarray(leaf) for i, (_, leaf) in enumerate(leaves)}
    np.savez(os.path.join(path, STATE_FILE), **arrays)
    index = [
        {
            "path": name,
            "dtype": str(arrays[f"leaf_{i}"].dtype),
            "shape": list(arrays[f"leaf_{i}"].shape),
        }
        for i, (name, _) in enumerate(leaves)
    ]
    with open(os.path.join(path, STATE_INDEX_FILE), "w") as fh:
        json.dump(index, fh, indent=1)


def load_state(path: str, template):
    """The arrays saved at `path`, in the structure of `template`. Refuses, naming what differs,
    a checkpoint whose leaves are not the template's (their paths, dtypes and shapes)."""
    with open(os.path.join(path, STATE_INDEX_FILE)) as fh:
        index = json.load(fh)
    want = _leaves(template)
    problems = []
    if len(index) != len(want):
        problems.append(f"{len(index)} arrays in the checkpoint, {len(want)} expected")
    for saved, (name, leaf) in zip(index, want):
        leaf = np.asarray(leaf)
        if saved["path"] != name:
            problems.append(f"{saved['path']} in the checkpoint where {name} is expected")
        elif tuple(saved["shape"]) != leaf.shape:
            problems.append(f"{name}: shape {tuple(saved['shape'])} (checkpoint) != {leaf.shape}")
        elif saved["dtype"] != str(leaf.dtype):
            problems.append(f"{name}: dtype {saved['dtype']} (checkpoint) != {leaf.dtype}")
        if len(problems) >= 5:
            break
    if problems:
        raise ValueError(
            f"Cannot restore {path}: its arrays do not fit this run's state.\n  "
            + "\n  ".join(problems)
        )
    with np.load(os.path.join(path, STATE_FILE)) as data:
        arrays = [jnp.asarray(data[f"leaf_{i}"]) for i in range(len(want))]
    treedef = jax.tree_util.tree_structure(template)
    return jax.tree_util.tree_unflatten(treedef, arrays)


def load_run_state(path: str, template):
    """`load_state` for a run's whole state (`train.checkpoint_state`). A save from before the champion
    store had a spare slot holds one champion array fewer than `template`; its spare comes back zero.
    The sidecar says which kind a save is: by the arrays alone, an old one looks like a new one of a
    league with one champion fewer."""
    sidecar = read_league_state(path)
    if sidecar is None or sidecar.get(SPARE_KEY):
        return load_state(path, template)
    *held, spare = template["champions"]
    state = load_state(path, {**template, "champions": held})
    state["champions"].append(jax.tree_util.tree_map(jnp.zeros_like, spare))
    return state


# --- the sidecar -------------------------------------------------------------------------------


def config_fingerprint(num_of_agents, num_trained, n_hist, book_mode, trade_history, model_config):
    """The structural settings the weights were trained under, as plain data."""
    return {
        "env_config.num_of_agents": int(num_of_agents),
        "num_trained_agents": int(num_trained),
        "env_config.n_hist": int(n_hist),
        "env_config.book_mode": str(book_mode),
        "env_config.trade_history": int(trade_history),
        "fcnet_hiddens": [int(h) for h in model_config.fcnet_hiddens],
        "fcnet_activation": str(model_config.fcnet_activation),
        "vf_share_layers": bool(model_config.vf_share_layers),
    }


def check_config(saved: dict, current: dict) -> None:
    """Refuse a restore under a configuration that changes the shape of the problem the
    checkpoint was trained on. Raises ValueError naming each key and both values."""
    # a checkpoint from before the size head was recorded played RLlib's Gaussian (issue #518)
    saved = {"size_distribution": "gaussian", **saved} if "size_distribution" in current else saved
    diverged = {
        k: (saved[k], current[k]) for k in set(saved) & set(current) if saved[k] != current[k]
    }
    if diverged:
        detail = "\n".join(
            f"  {key}: checkpoint has {before!r}, config asks for {after!r}"
            for key, (before, after) in sorted(diverged.items())
        )
        raise ValueError(
            "Cannot restore: the configuration changes the shape of the problem the checkpoint "
            f"was trained on.\n{detail}\nThe restored weights do not fit. Either revert these "
            "keys, or start a fresh run (is_restore false, or a new log_base_dir)."
        )


def _write_sidecar(
    path,
    league,
    store,
    iteration,
    config,
    book_mode=None,
    trade_history=0,
):
    state = league.state()
    state["training_iteration"] = iteration
    state[layout_version.LAYOUT_KEY] = layout_version.layout_stamp(book_mode, trade_history)
    state[FORMAT_KEY] = FORMAT_VERSION
    state[SLOTS_KEY] = list(store.inner.slots) if hasattr(store, "inner") else list(store.slots)
    state[SPARE_KEY] = True
    if config is not None:
        state[CONFIG_KEY] = config
    with open(os.path.join(path, LEAGUE_STATE_FILE), "w") as fh:
        json.dump(state, fh, indent=2)


class UnreadableSidecar(RuntimeError):
    """A `league_state.json` that is there and cannot be read. Not a ValueError, which means a readable
    checkpoint that does not fit the run, so `train.restore` tries the save before it (issue #579)."""


def read_league_state(path: str) -> Optional[dict]:
    """The checkpoint's sidecar, or None if it has none. Raises `UnreadableSidecar` for a damaged one."""
    state_file = os.path.join(path, LEAGUE_STATE_FILE)
    if not os.path.isfile(state_file):
        return None
    try:
        with open(state_file) as fh:
            state = json.load(fh)
    except (OSError, ValueError) as exc:
        raise UnreadableSidecar(f"could not read {state_file}: {exc}") from exc
    if not isinstance(state, dict):
        raise UnreadableSidecar(f"could not read {state_file}: it does not hold an object")
    return state


# --- save, retention ---------------------------------------------------------------------------


def save_checkpoint(root, keep, iteration, state, league, store, config=None, **stamp) -> str:
    """Save `state` (a pytree of arrays) as `iter_<iteration>` under `root`, with the league's
    sidecar, then prune to the newest `keep`. Returns the path."""
    os.makedirs(root, exist_ok=True)
    final = os.path.join(root, f"{CHECKPOINT_PREFIX}{iteration:05d}")
    staging = final + CHECKPOINT_TMP_SUFFIX
    if os.path.exists(staging):  # a previous save was interrupted
        shutil.rmtree(staging, ignore_errors=True)
    os.makedirs(staging)
    save_state(staging, state)
    _write_sidecar(staging, league, store, iteration, config, **stamp)
    with open(os.path.join(staging, MARKER_FILE), "w") as fh:
        json.dump({FORMAT_KEY: FORMAT_VERSION, "iteration": iteration}, fh)
    # `final` exists when a restored run reaches an iteration it already saved. It goes only now,
    # once the new save is complete: removing it first lost the good checkpoint whenever the save
    # failed (gym-CDA #390). A rename cannot replace a non-empty directory.
    if os.path.exists(final):
        shutil.rmtree(final, ignore_errors=True)
    os.rename(staging, final)
    _prune_checkpoints(root, keep)
    return final


def _prune_checkpoints(root: str, keep: int) -> None:
    """Delete all but the `keep` most recently written saves (`keep <= 0` keeps everything).
    Recency is the directory's mtime, not its iteration number (see the module docstring); the
    iteration breaks ties. Only `iter_*` directories are pruned; a checkpoint in `root` itself is
    reported once and left alone."""
    if not keep or keep <= 0:
        return
    checkpoints = list_checkpoints(root)
    if any(iteration < 0 for iteration, _ in checkpoints) and root not in _NOTED_OLD_LAYOUT:
        _NOTED_OLD_LAYOUT.add(root)
        logger.info(
            "note: %s also holds a checkpoint in the old single-directory layout. It is kept as "
            "a last-resort restore candidate and is never pruned.",
            root,
        )
    prunable = [path for iteration, path in checkpoints if iteration >= 0]
    prunable.sort(key=lambda path: (_mtime(path), _iteration_of(path)))
    for path in prunable[: max(0, len(prunable) - keep)]:
        shutil.rmtree(path, ignore_errors=True)
        logger.info("pruned old checkpoint: %s", path)


def _mtime(path: str) -> float:
    try:
        return os.path.getmtime(path)
    except OSError:
        return 0.0


def _iteration_of(path: str) -> int:
    """The iteration in an `iter_<n>` basename, or -1 if it has none."""
    name = os.path.basename(path)
    try:
        return int(name[len(CHECKPOINT_PREFIX) :])
    except ValueError:
        return -1


def warn_about_foreign_checkpoints(checkpoint_dir: str, is_restore: bool) -> List[str]:
    """Report checkpoints a fresh run is about to write alongside (newest first). Nothing is
    deleted: the directory belongs to the operator."""
    if is_restore:
        return []
    stale = [path for _iteration, path in reversed(list_checkpoints(checkpoint_dir))]
    if stale:
        logger.warning(
            "%s already holds %s checkpoint(s) from an earlier run, newest first: %s. This run "
            "is not restoring, so they are left alone - but until it passes their iteration "
            "numbers, a --restore would pick one of them over anything written here.",
            checkpoint_dir, len(stale), ", ".join(os.path.basename(p) for p in stale),
        )  # fmt: skip
    return stale


def restore_candidates(checkpoint_dir, restore_path, is_restore) -> List[Tuple[int, str]]:
    """The checkpoints a restore may use, oldest first. Without `restore_path` every checkpoint
    under `checkpoint_dir`, so an unreadable newest one can fall back to the one before it; with it,
    exactly the one named, because falling back from a pinned checkpoint would train from
    something other than what was asked for."""
    if restore_path and not is_restore:
        raise ValueError(
            f"restore_path is set to {restore_path!r} but is_restore is false, so the run would "
            f"start from scratch and ignore it. Set is_restore true to resume from that "
            f"checkpoint, or restore_path to null to start fresh."
        )
    if not is_restore:
        return []
    if not restore_path:
        return list_checkpoints(checkpoint_dir)
    path = os.path.abspath(restore_path)
    if not _is_checkpoint(path):
        available = [p for _i, p in reversed(list_checkpoints(checkpoint_dir))]
        listing = (
            "\n".join(f"  {p}" for p in available)
            if available
            else f"  (none under {checkpoint_dir})"
        )
        raise ValueError(
            f"restore_path {path} is not a checkpoint directory - it has no {MARKER_FILE}. Name "
            f"one save, not the directory holding them. Available, newest first:\n{listing}"
        )
    return [(_checkpoint_iteration(path), path)]


def _checkpoint_iteration(path: str) -> int:
    """The iteration a checkpoint directory's name encodes, or -1 if it does not."""
    name = os.path.basename(os.path.normpath(path))
    if name.startswith(CHECKPOINT_PREFIX):
        try:
            return int(name[len(CHECKPOINT_PREFIX) :])
        except ValueError:
            pass
    return -1


# --- restore -----------------------------------------------------------------------------------


def restore_checkpoint(
    path,
    template,
    league,
    store,
    current_config=None,
    book_mode=None,
    trade_history=0,
):
    """Load the checkpoint at `path` into the structure of `template`, after the checks: the layout
    stamp, the structural configuration, and the arrays' fit. Then the league's bookkeeping is
    reconciled with the sidecar and with the champions actually held, and the store is refilled.
    Returns (state, repairs), `repairs` being the league's human-readable corrections."""
    sidecar = read_league_state(path)
    layout_version.check_layout_stamp(sidecar, path, book_mode, trade_history)
    if sidecar is not None and current_config is not None and CONFIG_KEY in sidecar:
        check_config(sidecar[CONFIG_KEY], current_config)
    state = load_run_state(path, template)
    repairs = []
    if sidecar is not None:
        slots = sidecar.get(SLOTS_KEY, [])
        inner = store.inner if hasattr(store, "inner") else store
        for slot, (champion, params) in enumerate(zip(slots, state["champions"])):
            inner.slots[slot] = champion
            inner.params[slot] = params
        present = [c for c in inner.slots if c]
        league.load(sidecar)  # so that a repair is a real disagreement (issue #580)
        repairs = league.restore(sidecar, present)
    return state, repairs
