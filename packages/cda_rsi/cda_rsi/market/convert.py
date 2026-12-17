"""Turn recorded or downloaded order books into gym-CDA's replay format (gym-CDA docs/31 §4).

gym-CDA's `exogenous.replay.path` reads a CSV with one row per env step and, per side and level
k (best first), `bid_px_k`, `bid_sz_k`, `ask_px_k`, `ask_sz_k`. It knows nothing about any
exchange: the converters here do that work, one per source.

- `from_imbalance_csv`: the Imbalance Labs / Hyperliquid L2 depth samples on Hugging Face
  (CC-BY-4.0, `AdamAtractor/Crypto-L2-Orderbook-Depth-24-Instruments`): 5-minute bars of ten
  levels a side, as cumulative volume and distance from the mid in basis points. A slice of the
  BTC file ships as `samples/hyperliquid_BTC_2026-02-15_5m.csv`, so replay works with no
  network.
- `from_binance_recording`: a recording made by `cda_rsi.live.recorder` of the `binance.*`
  feed (a REST snapshot, then diff-depth updates), rebuilt into a full book and sampled every
  `interval_s` seconds of receive time.
- `from_recording`: any recorded feed with a replay parser (`binance.*`, `coinbase.*`,
  `kraken.*`, `cda_rsi.live.book`), rebuilt by that parser and sampled the same way.

- `from_orderflow_session`: a session folder saved by orderflow_rec (IBKR depth, a separate
  repository, the `orderflow` extra), replayed by orderflow_rec's own reader and sampled every
  `interval_s` seconds.

Another source is one more function that yields `Snapshot`s; `write_replay` is shared.

    python -m cda_rsi.market.convert imbalance IN.csv OUT.csv --levels 10 --tick 1
    python -m cda_rsi.market.convert binance RECORDING_DIR OUT.csv --feed binance.BTCUSDT \
        --interval 1 --levels 10
    python -m cda_rsi.market.convert recording RECORDING_DIR OUT.csv --feed kraken.BTCUSD
    python -m cda_rsi.market.convert orderflow SESSION_DIR OUT.csv --interval 1 --levels 10
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import os
from dataclasses import dataclass
from typing import Dict, Iterable, Iterator, List, Optional, Sequence, Tuple

#: The shipped free sample (a slice of the BTC file, 64 five-minute bars).
SAMPLE = os.path.join(os.path.dirname(__file__), "samples", "hyperliquid_BTC_2026-02-15_5m.csv")

Level = Tuple[float, float]  # (price, size)


@dataclass
class Snapshot:
    """One book: levels best first. `t` is a label (a timestamp), kept in the output."""

    t: str
    bids: List[Level]
    asks: List[Level]


def write_replay(snapshots: Iterable[Snapshot], path: str, levels: int) -> int:
    """Write `snapshots` in the replay format; returns the number of rows written.

    A level the snapshot lacks is left empty. A snapshot with no level on either side is
    skipped, since gym-CDA refuses a row with an empty book.
    """
    header = ["timestamp"]
    for side in ("bid", "ask"):
        header += [f"{side}_px_{k}" for k in range(1, levels + 1)]
        header += [f"{side}_sz_{k}" for k in range(1, levels + 1)]
    rows = 0
    with open(path, "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(header)
        for snap in snapshots:
            if not snap.bids and not snap.asks:
                continue
            row: List[object] = [snap.t]
            for book in (snap.bids, snap.asks):
                top = book[:levels]
                pad = [""] * (levels - len(top))
                row += [_num(p) for p, _ in top] + pad
                row += [_num(q) for _, q in top] + pad
            w.writerow(row)
            rows += 1
    return rows


def _num(x: float) -> str:
    return repr(float(x))


# --------------------------------------------------------------------------- Imbalance Labs


def from_imbalance_csv(
    path: str, levels: int = 10, price_tick: Optional[float] = None
) -> Iterator[Snapshot]:
    """Snapshots from an Imbalance Labs depth CSV (cumulative volume, distance in bps).

    The k-th bid is at `mid x (1 - d_k / 10,000)` with size `V_k - V_(k-1)` (the file's volumes
    are cumulative); asks the same with `+`. `close_price` is the bar's mid. A level whose
    incremental size is not positive (a rounding artefact of the cumulation) is dropped.
    `price_tick`, when given, rounds each price to the venue's tick, which the rounded bps
    distances miss by a few millionths (BTC on Hyperliquid: 1.0).
    """
    with open(path, newline="") as fh:
        for rec in csv.DictReader(fh):
            mid = float(rec["close_price"])
            out: Dict[str, List[Level]] = {}
            for side, sign in (("bid", -1), ("ask", 1)):
                book: List[Level] = []
                prev = 0.0
                for k in range(1, levels + 1):
                    vol, dist = (
                        rec.get(f"{side}_volume_level_{k}"),
                        rec.get(f"{side}_distance_level_{k}"),
                    )
                    if vol in (None, "") or dist in (None, ""):
                        break
                    cum = float(vol)
                    size = cum - prev
                    prev = max(prev, cum)
                    if size > 0:
                        price = mid * (1 + sign * float(dist) / 1e4)
                        if price_tick:
                            price = round(round(price / price_tick) * price_tick, 10)
                        book.append((price, size))
                out[side] = book
            yield Snapshot(rec["timestamp_utc"], out["bid"], out["ask"])


# --------------------------------------------------------------------------- Binance


class _Book:
    def __init__(self) -> None:
        self.bids: Dict[float, float] = {}
        self.asks: Dict[float, float] = {}
        self.last_id = -1

    def load(self, snap: dict) -> None:
        self.bids = {float(p): float(q) for p, q in snap["bids"] if float(q) > 0}
        self.asks = {float(p): float(q) for p, q in snap["asks"] if float(q) > 0}
        self.last_id = int(snap["lastUpdateId"])

    def apply(self, ev: dict) -> bool:
        """Apply a diff-depth event; False when it is stale or leaves a gap."""
        first, final = int(ev["U"]), int(ev["u"])
        if final <= self.last_id:
            return True  # already in the snapshot
        if first > self.last_id + 1:
            return False  # a gap: the book is unknown until the next snapshot
        for side, book in (("b", self.bids), ("a", self.asks)):
            for p, q in ev[side]:
                price, qty = float(p), float(q)
                if qty == 0:
                    book.pop(price, None)
                else:
                    book[price] = qty
        self.last_id = final
        return True

    def top(self, t: str, levels: int) -> Snapshot:
        bids = sorted(self.bids.items(), reverse=True)[:levels]
        asks = sorted(self.asks.items())[:levels]
        return Snapshot(t, bids, asks)


def from_binance_recording(
    root: str, feed: str, interval_s: float = 1.0, levels: int = 10
) -> Iterator[Snapshot]:
    """Rebuild a Binance spot book from a recording and sample it every `interval_s`.

    Binance's diff-depth protocol: start from a REST snapshot (`lastUpdateId`), drop events
    already in it, and apply the rest in order. An event that leaves a gap, or a disconnect,
    makes the book unknown until the next snapshot; nothing is sampled meanwhile, so a
    recording's gaps are gaps in the output, not a stale book.
    """
    from cda_rsi.live.sources import ReplaySource

    book: Optional[_Book] = None
    next_t: Optional[int] = None
    step = int(interval_s * 1e9)
    for msg in ReplaySource(root, feed).messages():
        if msg.kind == "disconnect":
            book, next_t = None, None
            continue
        if msg.kind == "snapshot":
            book = _Book()
            book.load(json.loads(msg.data))
            continue
        if msg.kind != "ws" or book is None:
            continue
        payload = json.loads(msg.data)
        ev = payload.get("data", payload)
        if ev.get("e") != "depthUpdate":
            continue
        if not book.apply(ev):
            book, next_t = None, None  # sampling restarts with the next good book
            continue
        if next_t is None:
            next_t = msg.t_recv_ns
        while msg.t_recv_ns >= next_t:
            yield book.top(str(next_t), levels)
            next_t += step


# --------------------------------------------------------------------------- any venue


def from_recording(
    root: str, feed: str, interval_s: float = 1.0, levels: int = 10, **parser_kwargs
) -> Iterator[Snapshot]:
    """Rebuild any recorded feed with its replay parser and sample it every `interval_s`.

    As `from_binance_recording`: nothing is sampled while the book is unknown (from a
    disconnect or sequence gap to the next snapshot), so gaps stay gaps. A crossed book (a
    venue's batched update caught mid-way) is not sampled either; the next sample time waits
    for an uncrossed one. `parser_kwargs` reach the parser (Kraken: `checksum="strict"`).
    """
    from cda_rsi.live.book import parser_for
    from cda_rsi.live.sources import ReplaySource

    parser = parser_for(feed, **parser_kwargs)
    next_t: Optional[int] = None
    step = int(interval_s * 1e9)
    for ev in parser.events(ReplaySource(root, feed).messages()):
        if ev.kind == "gap":
            next_t = None
            continue
        if ev.kind != "book" or ev.book is None or ev.book.crossed():
            continue
        if next_t is None:
            next_t = ev.t_ns
        while ev.t_ns >= next_t:
            yield Snapshot(
                str(next_t), ev.book.levels("bid", levels), ev.book.levels("ask", levels)
            )
            next_t += step


# --------------------------------------------------------------------------- orderflow_rec


def sample_book_states(
    states: Iterable[Tuple[float, Sequence[Level], Sequence[Level]]],
    bucket_s: float,
    levels: int = 10,
) -> Iterator[Snapshot]:
    """Sample `orderflow_rec.reader.iter_book_states` output on a grid of `bucket_s` seconds.

    `iter_book_states(data, bucket_s)` yields `(t, bids, asks)` once per bucket that carried a
    depth update, with `t` the bucket's start and the book as it stood at the bucket's end; and
    `(t, (), ())` at the time a reset (a reconnect, another run that day, or dropped edits)
    made the book unknown. This turns that into one row per grid point, the grid being the
    multiples of `bucket_s`:

    - A book is labelled at its bucket's end, so a row never holds an edit made after its own
      time.
    - Buckets with no update keep the last book: no edit arrived, so the book had not changed.
    - From a reset to the next non-empty bucket nothing is sampled, so a gap stays a gap. A
      reset inside a bucket also drops that bucket's row: at its end the book was unknown.
    - A crossed book is not sampled, as in `from_recording`.
    - The last book is sampled once, at its bucket's end: when the recording stopped after
      that is not known.

    Labels are integer nanoseconds, as in the other converters. `bucket_s` must be the value
    given to `iter_book_states`.
    """
    step_ns = int(round(bucket_s * 1e9))
    if step_ns <= 0:
        raise ValueError("bucket_s must be positive")

    cur: Optional[Snapshot] = None  # the book in force, None while unknown
    cur_k = 0  # the first grid index it applies to
    started = False

    def emit(upto: int) -> Iterator[Snapshot]:
        if cur is None:
            return
        for k in range(cur_k, upto):
            yield Snapshot(str(k * step_ns), cur.bids, cur.asks)

    for t, bids, asks in states:
        if not bids and not asks:
            # A reset: unknown from `t` on, so the first grid point at or after it is lost.
            k = int(math.ceil(t / bucket_s - 1e-9))
            book: Optional[Snapshot] = None
        else:
            # A bucket's book, in force from the bucket's end.
            k = int(round(t / bucket_s)) + 1
            b, a = list(bids)[:levels], list(asks)[:levels]
            crossed = bool(b and a and b[0][0] >= a[0][0])
            book = (
                None
                if crossed
                else Snapshot(
                    "", [(float(p), float(q)) for p, q in b], [(float(p), float(q)) for p, q in a]
                )
            )
        if started:
            k = max(k, cur_k)  # a reset inside the open bucket comes after that bucket's book
            yield from emit(k)
        cur, cur_k, started = book, k, True
    if started:
        yield from emit(cur_k + 1)


def from_orderflow_session(
    session_dir: str, interval_s: float = 1.0, levels: int = 10, allow_incomplete: bool = False
) -> Iterator[Snapshot]:
    """Sample a session folder saved by orderflow_rec (IBKR depth) every `interval_s` seconds.

    orderflow_rec (github.com/ChuaCheowHuan/orderflow_rec) is a separate repository, installed
    with the `orderflow` extra. Its reader replays the saved depth edits, clearing the book
    where capture cleared it and holding it unknown after dropped edits; this only samples what
    it yields (`sample_book_states`). `session_dir` is one symbol's folder for one day, as
    `orderflow_rec record` writes it (`<root>/<date>/<symbol>`).

    A session still recording, or with crash journals not yet recovered, is missing rows: it
    is refused unless `allow_incomplete`, with the reader's own note on what to do.
    """
    try:
        from orderflow_rec.reader import iter_book_states, load_session
    except ImportError as exc:  # pragma: no cover - depends on the environment
        raise ImportError(
            "converting an orderflow_rec session needs orderflow_rec: pip install -e '.[orderflow]'"
        ) from exc
    from pathlib import Path

    data = load_session(Path(session_dir))
    note = data.completeness_note()
    if note and not allow_incomplete:
        raise ValueError(f"{note} (or pass allow_incomplete to convert what is readable)")
    times = list(data.reset_times)
    if len(times) != len(data.resets) or any(x != x for x in times):
        # The reader then clears the book at a reset without saying when: carrying the last
        # book forward would fill the outage with it.
        raise ValueError(f"{session_dir}: reconnect times are missing; cannot mark the gaps")
    return sample_book_states(iter_book_states(data, interval_s), interval_s, levels)


# --------------------------------------------------------------------------- command line


def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m cda_rsi.market.convert", description=__doc__)
    sub = ap.add_subparsers(dest="source", required=True)
    a = sub.add_parser("imbalance", help="an Imbalance Labs / Hyperliquid depth CSV")
    a.add_argument("src")
    a.add_argument("out")
    a.add_argument("--levels", type=int, default=10)
    a.add_argument("--tick", type=float, default=None, help="round prices to this tick")
    b = sub.add_parser("binance", help="a cda_rsi recording of a binance.* feed")
    b.add_argument("src", help="the recorder's output directory")
    b.add_argument("out")
    b.add_argument("--feed", required=True, help="e.g. binance.BTCUSDT")
    b.add_argument("--interval", type=float, default=1.0, help="seconds between rows")
    b.add_argument("--levels", type=int, default=10)
    r = sub.add_parser("recording", help="a cda_rsi recording of any feed with a replay parser")
    r.add_argument("src", help="the recorder's output directory")
    r.add_argument("out")
    r.add_argument("--feed", required=True, help="e.g. kraken.BTCUSD, coinbase.BTC-USD")
    r.add_argument("--interval", type=float, default=1.0, help="seconds between rows")
    r.add_argument("--levels", type=int, default=10)
    r.add_argument(
        "--kraken-checksum",
        choices=("count", "strict", "off"),
        default="count",
        help="strict: a Kraken checksum mismatch is a gap until the next snapshot",
    )
    o = sub.add_parser("orderflow", help="a session folder saved by orderflow_rec (IBKR)")
    o.add_argument("src", help="one symbol's folder for one day: <root>/<date>/<symbol>")
    o.add_argument("out")
    o.add_argument("--interval", type=float, default=1.0, help="seconds between rows")
    o.add_argument("--levels", type=int, default=10)
    o.add_argument(
        "--allow-incomplete",
        action="store_true",
        help="convert a session still recording or with unrecovered journals",
    )
    args = ap.parse_args(argv)
    if args.source == "imbalance":
        snaps = from_imbalance_csv(args.src, args.levels, args.tick)
    elif args.source == "binance":
        snaps = from_binance_recording(args.src, args.feed, args.interval, args.levels)
    elif args.source == "orderflow":
        snaps = from_orderflow_session(
            args.src, args.interval, args.levels, allow_incomplete=args.allow_incomplete
        )
    else:
        kw = {"checksum": args.kraken_checksum} if args.feed.startswith("kraken.") else {}
        snaps = from_recording(args.src, args.feed, args.interval, args.levels, **kw)
    n = write_replay(snaps, args.out, args.levels)
    print(f"wrote {n} rows to {args.out}")
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
