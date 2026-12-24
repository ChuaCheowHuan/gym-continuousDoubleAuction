"""JAX port of gym-CDA's `train/model/encoders/obs_layout.py` (which imports RLlib): the `grid` book mode only,
built from the exchange's `StateConfig` (`from_state_config`) or a bare width (`from_width`). The text below
is gym-CDA's description of the layout.

The structure hidden inside this env's flat observation vector.

The env hands RLlib a 1-D `Box` of `n_hist * snapshot_dim` floats. That vector
is not unstructured - it is a chronological stack of `n_hist` order-book
snapshots, each of which is itself a `book_rows x k_rows` grid plus `extra_dim`
market-level scalars:

    obs  = [ snapshot(t-n_hist+1), ..., snapshot(t) | private ]   <- oldest first

    snapshot = [ bid_price(0..k-1),      <- book_rows=4 fields, k_rows=10 levels,
                 bid_size (0..k-1),         laid out FIELD-major
                 ask_price(0..k-1),
                 ask_size (0..k-1),
                 bid_occupied(0..k-1), ask_occupied(0..k-1)  - 0/1 (S3-14),
                 log_mid, log1p_spread_ticks,
                 mid_return, signed_volume,
                 log1p_trade_count, trade_direction ]   <- extra_dim=6 scalars

    private  = private_dim per-agent floats, appended ONCE after the whole
               stack rather than per frame - position, cash, NAV, drawdown and
               so on, then the OWN-BOOK block: this agent's resting size at
               each of the k_rows public levels, bids then asks, then its
               order counts and the dead-action flag. See
               State_Helper.private_fields. The book prefix is shared between
               agents; only this tail differs.

The MLP encoder throws all of that away and sees `n_hist * snapshot_dim`
unrelated numbers. Every other encoder recovers it through this class, which is
the single place the layout is written down on the model side.

`from_obs_space` derives `n_hist` from the observation space rather than reading
it from config: `book_rows`, `k_rows`, `extra_dim` and `private_dim` come from
`tunable_constants.json` (the same group `State_Helper` reads), and `n_hist` is
whatever makes the arithmetic match the space the env actually declared. A space
whose book part is not a whole number of snapshots is a layout bug and raises,
rather than silently reshaping into garbage.

Why the private block is a separate tail rather than extra channels
-------------------------------------------------------------------
`tokenize` builds tokens `max(book_rows + own_channels, extra_dim)` channels
wide. Folding the whole `private_dim` into that width would pay attention over
padding on every level of every snapshot to carry numbers that belong to no
level. So the split happens before tokenisation and an encoder that wants the
tail projects it separately and appends it as a single token; `split_private`
is that seam. The one exception is the own-book block, which IS per level: its
two sizes ride on the newest snapshot's level tokens as channels 4 and 5, where
the level tokens were zero-padded to the scalars' width anyway. Older
snapshots' level tokens carry zeros there - the env records own orders only
for now.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional


#: Field order within a snapshot's book block, matching the `np.concatenate` in
#: `State_Helper.set_agg_LOB`. Named here so a token's channels can be
#: identified in a test or a debugger without counting offsets by hand.
BOOK_FIELDS = ("bid_price", "bid_size", "ask_price", "ask_size", "bid_occupied", "ask_occupied")

#: The two rows of the `grid` book mode (State_Helper.GRID_ROWS).
GRID_FIELDS = ("bid_size", "ask_size")

#: Scalar order within a snapshot's trailing block, same source
#: (`State_Helper.EXTRA_FIELDS`).
EXTRA_FIELDS = (
    "log_mid",
    "log1p_spread_ticks",
    "mid_return",
    "signed_volume",
    "log1p_trade_count",
    "trade_direction",
)


class AmbiguousObsLayout(ValueError):
    """A flat observation width that fits more than one book mode, with no mode given."""


@dataclass(frozen=True)
class ObsLayout:
    """How to read the flat observation vector as a (time, level, field) grid."""

    n_hist: int
    #: Rows in the emitted book block: 6 in `levels` mode, 2 in `grid` mode.
    book_rows: int
    #: Cells per row - the token count per snapshot: `k_rows` levels in
    #: `levels` mode, the `2 * k_rows + 1` tick offsets in `grid` mode.
    k_rows: int
    extra_dim: int
    private_dim: int
    #: "levels" or "grid" (State_Helper.BOOK_MODES; docs/29 S3-15).
    book_mode: str = "levels"
    #: The config's `k_rows`: the own-book block is `2 * levels` wide in both
    #: modes, and in `grid` mode `levels` is also the window's half-width, so
    #: the reference cell is `levels`. None means "same as k_rows".
    levels: Optional[int] = None
    #: Index in the private tail where this agent's own-book block starts:
    #: `k_rows` own bid sizes, then `k_rows` own ask sizes, level-aligned with
    #: the public book (State_Helper.private_fields). None when the tail does
    #: not carry one - a layout built by hand in a test, or a pre-S3-24 env -
    #: in which case `tokenize` adds no own-size channels.
    own_book_offset: Optional[int] = None
    #: Floats of the recent-trade block (`trade_history` prints of
    #: State_Helper.TRADE_HISTORY_FIELDS) between the stack and the private
    #: tail; 0 when the run has none. Not derivable from the width, so a caller
    #: that built its env with the block passes it to `from_obs_space`.
    tape_dim: int = 0

    @property
    def own_channels(self) -> int:
        """Extra channels a level token carries for own bid/ask size: 2 or 0."""
        return 2 if self.own_book_offset is not None else 0

    @property
    def own_levels(self) -> int:
        """Entries per side of the own-book block."""
        return self.k_rows if self.levels is None else self.levels

    @property
    def book_fields(self):
        """Row names of the emitted book block, in order."""
        return GRID_FIELDS if self.book_mode == "grid" else BOOK_FIELDS

    def row_slice(self, name: str) -> slice:
        """Where row `name` sits inside one snapshot."""
        i = self.book_fields.index(name)
        return slice(i * self.k_rows, (i + 1) * self.k_rows)

    @property
    def book_dim(self) -> int:
        """Floats in one snapshot's book block."""
        return self.book_rows * self.k_rows

    @property
    def snapshot_dim(self) -> int:
        """Floats in one snapshot."""
        return self.book_dim + self.extra_dim

    @property
    def book_flat_dim(self) -> int:
        """Floats in the stacked book part, i.e. everything but the private tail."""
        return self.n_hist * self.snapshot_dim

    @property
    def flat_dim(self) -> int:
        """Floats in the whole observation, trade block and private block included."""
        return self.book_flat_dim + self.tape_dim + self.private_dim

    @property
    def num_tokens_time(self) -> int:
        """Tokens under `time` tokenisation: one per snapshot."""
        return self.n_hist

    @property
    def num_tokens_level(self) -> int:
        """Tokens under `level` tokenisation: one per book level."""
        return self.k_rows

    @property
    def num_tokens_both(self) -> int:
        """Tokens under `both` tokenisation: one per (snapshot, level) cell."""
        return self.n_hist * self.k_rows

    @classmethod
    def from_state_config(cls, state, tape_dim: int = 0) -> "ObsLayout":
        """The layout of a JAX exchange's observation: `state` is its `StateConfig`
        (`exchg_helper.ExchgConfig.state`), `tape_dim` the width of the run's recent-trade block.
        The config says the book mode, so there is no mode to guess."""
        from ...config_loader import constants
        from ...envs import layout_version

        private_dim = int(constants("observation_layout")["private_dim"])
        offset = None
        if private_dim == len(layout_version.private_fields(state.k_rows)):
            offset = len(layout_version.BASE_PRIVATE_FIELDS)
        return cls(
            n_hist=int(state.n_hist),
            book_rows=len(state.book_rows),
            k_rows=int(state.cells),
            extra_dim=int(state.extra_dim),
            private_dim=private_dim,
            own_book_offset=offset,
            book_mode="levels" if state.levels else "grid",
            levels=int(state.k_rows),
            tape_dim=int(tape_dim),
        )

    @classmethod
    def from_width(cls, flat_dim: int, book_mode=None, tape_dim: int = 0) -> "ObsLayout":
        """The layout for a bare observation width (a Parquet file records no space), read against the
        current config: `n_hist` is whatever whole number of snapshots the width leaves. Raises
        `ValueError` for a width that is not (a file written under another `k_rows`), and
        `AmbiguousObsLayout` for one that fits both book modes when `book_mode` is not given."""
        from ...config_loader import constants, env_default
        from ...envs.exchg import action_helper as ah
        from ...envs.exchg import state_helper as sh

        private_dim = int(constants("observation_layout")["private_dim"])
        remainder_dim = int(flat_dim) - private_dim - int(tape_dim)
        if book_mode is not None:
            candidates = [ah.check_book_mode(book_mode)]
        else:
            default = env_default("book_mode")
            candidates = [default] + [m for m in ah.BOOK_MODES if m != default]
        fits, tried = [], []
        for mode in candidates:
            base = sh.from_config(book_mode=mode)
            n_hist, remainder = divmod(remainder_dim, base.snapshot_dim)
            tried.append(f"{mode}: {base.snapshot_dim} floats a snapshot")
            if not remainder and n_hist >= 1:
                fits.append((mode, n_hist, base))
        if len(fits) > 1:
            # never guessed: the two readings differ in n_hist and rows (gym-CDA's R-17, #187)
            readings = "; ".join(f"{m} with n_hist {n}" for m, n, _ in fits)
            raise AmbiguousObsLayout(
                f"An observation of {flat_dim} floats fits more than one book mode ({readings}). "
                "Pass book_mode - the run's `book_mode` - to say which."
            )
        if not fits:
            raise ValueError(
                f"Observation of {flat_dim} floats, less a {private_dim}-float private block, leaves "
                f"{remainder_dim} - not a whole number of snapshots in any book mode tried "
                f"({'; '.join(tried)}). Either the observation changed without observation_layout in "
                "tunable_constants.json following it, or this width did not come from this env."
            )
        _mode, n_hist, base = fits[0]
        return cls.from_state_config(base._replace(n_hist=n_hist), tape_dim)


def split_private(obs, layout: "ObsLayout"):
    """Split a flat observation batch into its book part and its private tail.

    Args:
        obs: `(B, layout.flat_dim)`.
        layout: the layout to split against.

    Returns:
        `(book, private)` of widths `layout.book_flat_dim` and
        `layout.private_dim`. `tokenize` takes the first; an encoder that wants
        the second projects it itself - see this module's docstring for why it
        is not folded into the token width. A recent-trade block between the
        two (`layout.tape_dim`) is in neither.
    """
    return obs[..., : layout.book_flat_dim], obs[..., layout.book_flat_dim + layout.tape_dim :]
