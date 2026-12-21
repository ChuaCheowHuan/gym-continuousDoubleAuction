"""Which observation and action layout a checkpoint's weights belong to: the counterpart of gym-CDA's
`envs/layout_version.py`.

The stamp is the same JSON-able data (the two layout versions, the book mode, the private field
names, the action keys and head sizes, and a non-zero `trade_history`), so a stamp written by one
implementation reads as the other's for the same config. Checking a checkpoint against it belongs
to Phase 5, with the checkpoints.
"""

from .. import config_loader
from .exchg import action_helper as ah
from .exchg import state_helper as sh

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


def action_head_sizes(cfg: ah.ActionConfig = None) -> dict:
    """How wide each head of the action is, from the config the space is built from."""
    cfg = ah.from_config() if cfg is None else cfg
    return {
        "category": int(cfg.category_n),
        "order_slot": int(cfg.max_own_orders) + 1,
        "price": int(cfg.k_rows),
        "price_offset": int(cfg.price_offset_n),
        "size": 1,
    }


def layout_stamp(book_mode=None, trade_history=0) -> dict:
    """The current layout, as plain JSON-able data (gym-CDA's `layout_stamp`)."""
    mode = config_loader.env_default("book_mode") if book_mode is None else book_mode
    sh.from_config(book_mode=mode)  # refuses a mode that is not ported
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
    return stamp
