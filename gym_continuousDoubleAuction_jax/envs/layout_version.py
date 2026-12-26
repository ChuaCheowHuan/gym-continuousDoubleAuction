"""Which observation and action layout a checkpoint's weights belong to: the counterpart of gym-CDA's
`envs/layout_version.py`.

The stamp is the same JSON-able data (the two layout versions, the book mode, the private field
names, the action keys and head sizes, and a non-zero `trade_history`), so a stamp written by one
implementation reads as the other's for the same config. Checking a checkpoint against it belongs
to Phase 5, with the checkpoints.
"""

from typing import Optional

from .. import config_loader
from .exchg import action_helper as ah
from .exchg import state_helper as sh
from .research import action as research_action
from .research import episode, need, signals

#: The key the stamp is stored under in `league_state.json`.
LAYOUT_KEY = "layout"
OBSERVATION_LAYOUT_VERSION = 6
ACTION_LAYOUT_VERSION = 4
ACTION_KEYS = ("category", "order_slot", "price", "price_offset", "size")

BASE_PRIVATE_FIELDS = (
    "position", "position_val", "cash", "cash_on_hold", "nav", "drawdown", "vwap_vs_mid",
    "realised_pnl", "time_left",
)  # fmt: skip
MASK_FIELDS = (
    "can_pass", "can_bid_market", "can_bid_limit", "can_bid_modify", "can_bid_cancel",
    "can_ask_market", "can_ask_limit", "can_ask_modify", "can_ask_cancel",
)  # fmt: skip


def private_fields(k_rows: int) -> tuple:
    own = tuple(f"own_bid_size_{k}" for k in range(k_rows)) + tuple(
        f"own_ask_size_{k}" for k in range(k_rows)
    )
    return (
        BASE_PRIVATE_FIELDS
        + own
        + ("own_bid_count", "own_ask_count")
        + ("unmatched_last_step",)
        + MASK_FIELDS
    )


def action_head_sizes(cfg: Optional[ah.ActionConfig] = None) -> dict:
    """How wide each head of the action is, from the config the space is built from."""
    cfg = ah.from_config() if cfg is None else cfg
    return {
        "category": int(cfg.category_n),
        "order_slot": int(cfg.max_own_orders) + 1,
        "price": int(cfg.k_rows),
        "price_offset": int(cfg.price_offset_n),
        "size": 1,
    }


#: What each research overlay adds to the observation, by name (the fields, in order).
OVERLAY_FIELDS = {
    "signals": signals.CHANNELS,
    "need": need.CHANNELS,
    "episode": episode.CHANNELS,
    "action": research_action.HEADS,
}


def layout_stamp(book_mode=None, trade_history=0, overlays=(), research=None) -> dict:
    """The current layout, as plain JSON-able data (gym-CDA's `layout_stamp`). `overlays` names the research overlays that
    change the layout; with none the stamp is gym-CDA's exactly. `research` (an `overlay.ResearchConfig`) gives the overlays
    and, for the `action` overlay, the head sizes, so it is needed for that one: the three-head action replaces the action
    keys and sizes."""
    if research is not None:
        overlays = research.overlays
    mode = config_loader.env_default("book_mode") if book_mode is None else book_mode
    sh.from_config(book_mode=mode)  # refuses a mode that is not a book mode
    k_rows = int(config_loader.constant("observation_layout", "k_rows"))
    stamp = {
        "observation_version": OBSERVATION_LAYOUT_VERSION,
        "action_version": ACTION_LAYOUT_VERSION,
        "book_mode": mode,
        "private_fields": list(private_fields(k_rows)),
        "action_keys": list(ACTION_KEYS),
        "action_sizes": action_head_sizes(),
    }
    if trade_history:
        stamp["trade_history"] = int(trade_history)
    if overlays:
        stamp["overlays"] = {name: list(OVERLAY_FIELDS[name]) for name in overlays}
    if "action" in overlays:
        if research is None or research.action is None:
            raise ValueError("the action overlay's stamp needs its config: pass research=")
        stamp["action_keys"] = list(research_action.HEADS)
        stamp["action_sizes"] = research_action.head_sizes(research.action)
    return stamp


def check_layout_stamp(
    sidecar, path: str, book_mode=None, trade_history=None, overlays=None, research=None
) -> None:
    """Raise if a checkpoint's recorded layout is not the current one (gym-CDA's
    `check_layout_stamp`).

    `sidecar` is the parsed `league_state.json`, or None when the checkpoint has none (no sidecar
    means no claim, and the restore proceeds). A sidecar with no stamp at all was written before
    layout versioning existed, which is layout 1 by definition. `book_mode` and `trade_history`
    are the run's, to compare with the checkpoint's; None skips that comparison. `overlays` (the names of the run's
    research overlays) is compared with the checkpoint's the same way: a checkpoint trained under an overlay does
    not fit a run without it, and the other way round.

    Raises:
        ValueError: naming both versions and the fields or keys that differ.
    """
    if sidecar is None:
        return
    stamp = sidecar.get(LAYOUT_KEY)
    if research is not None:
        overlays = research.overlays
    current = layout_stamp(research=research)
    if stamp is None:
        stamp = {
            "observation_version": 1,
            "action_version": 1,
            "private_fields": None,
            "action_keys": None,
        }
    problems = []
    recorded_sizes = stamp.get("action_sizes")
    if recorded_sizes is not None and recorded_sizes != current["action_sizes"]:
        differing = sorted(
            head
            for head in set(recorded_sizes) | set(current["action_sizes"])
            if recorded_sizes.get(head) != current["action_sizes"].get(head)
        )
        problems.append(
            "action_sizes differ: "
            + ", ".join(
                f"{head} is {recorded_sizes.get(head)} in the checkpoint and "
                f"{current['action_sizes'].get(head)} in this code"
                for head in differing
            )
        )
    for axis in ("observation", "action"):
        theirs = stamp.get(f"{axis}_version")
        ours = current[f"{axis}_version"]
        if theirs != ours:
            problems.append(f"{axis} layout v{theirs} (checkpoint) != v{ours} (this code)")
    theirs = stamp.get("book_mode")
    if book_mode is not None and theirs is not None and theirs != book_mode:
        problems.append(f"book_mode {theirs!r} (checkpoint) != {book_mode!r} (this run)")
    theirs = int(stamp.get("trade_history", 0) or 0)
    if trade_history is not None and theirs != int(trade_history):
        problems.append(f"trade_history {theirs} (checkpoint) != {int(trade_history)} (this run)")
    for listing in ("private_fields", "action_keys"):
        theirs, ours = stamp.get(listing), current[listing]
        if theirs is not None and list(theirs) != list(ours):
            missing = sorted(set(ours) - set(theirs))
            extra = sorted(set(theirs) - set(ours))
            if missing or extra:
                problems.append(
                    f"{listing} differ: checkpoint lacks {missing or 'nothing'}, "
                    f"has extra {extra or 'nothing'}"
                )
            else:
                at = next(i for i, (a, b) in enumerate(zip(theirs, ours)) if a != b)
                problems.append(
                    f"{listing} differ in order, not membership: position {at} is "
                    f"{list(theirs)[at]!r} in the checkpoint and {list(ours)[at]!r} "
                    f"in this code"
                )
    if overlays is not None:
        theirs = stamp.get("overlays") or {}
        ours = {name: list(OVERLAY_FIELDS[name]) for name in overlays}
        if theirs != ours:
            problems.append(
                f"research overlays {sorted(theirs) or 'none'} (checkpoint) != {sorted(ours) or 'none'} (this run)"
            )
    if problems:
        raise ValueError(
            f"Cannot restore {path}: it was trained against a different "
            f"observation/action layout.\n  "
            + "\n  ".join(problems)
            + "\nWeights trained on one layout do not fit another - the input "
            "and output widths changed, and even where they did not the "
            "floats mean something else. Start a fresh run (is_restore false, "
            "or a new log_base_dir). See docs/29 S4-19 and docs/05 section 10."
        )
