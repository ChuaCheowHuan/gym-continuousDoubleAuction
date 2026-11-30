"""Record free public crypto order-book feeds to disk, from Phase 0 on (plan §7, §11.3).

    python -m cda_rsi.live.recorder --out data/raw                 # the default feeds
    python -m cda_rsi.live.recorder --out data/raw --feed kraken:BTC/USD --feed okx:BTC-USDT
    python -m cda_rsi.live.recorder --summary data/raw             # what a recording holds

Every message is stored exactly as the exchange sent it, with the local receive time in
nanoseconds, one JSON line each, in `<out>/<feed>/<YYYYMMDD>/<HH>.jsonl.gz` (UTC hours).
Connects and disconnects are stored too, so a gap in the data is a recorded fact, not a guess.
Nothing is parsed or reconstructed at record time: the raw bytes are the record, and the
replay adapter (Phase 6, V0) rebuilds books from them.

Files are flushed every `--flush-s` seconds, so a crash loses at most that much; a gzip file
cut mid-write still reads back up to its last complete line. No API key is needed, and the
recorder places no orders.

Run it on an always-on machine (plan §10.2). Roughly 1 to 3 GB per feed per month compressed
for a BTC pair at 100 ms depth (an estimate; check with --summary after a day).
"""

from __future__ import annotations

import argparse
import asyncio
import gzip
import json
import logging
import os
import signal
import sys
import time
from collections import defaultdict
from datetime import datetime, timezone
from typing import Dict, List, Optional, Sequence

from cda_rsi.live.sources import (
    MarketDataSource,
    RawMessage,
    ReplaySource,
    WebSocketSource,
    parse_feed,
)

logger = logging.getLogger("cda_rsi.live.recorder")

#: Recorded when no --feed is given: BTC and ETH on three venues with free public depth.
DEFAULT_FEEDS = (
    "binance:BTCUSDT",
    "binance:ETHUSDT",
    "coinbase:BTC-USD",
    "coinbase:ETH-USD",
    "kraken:BTC/USD",
    "kraken:ETH/USD",
)


class HourlyWriter:
    """Appends messages to one gzip file per (feed, UTC hour)."""

    def __init__(self, root: str, flush_s: float = 5.0):
        self.root = root
        self.flush_s = flush_s
        self._files: Dict[str, tuple] = {}  # feed -> (hour key, file)
        self._last_flush = time.monotonic()
        self.counts: Dict[str, int] = defaultdict(int)

    def path_for(self, feed: str, t_ns: int) -> tuple:
        t = datetime.fromtimestamp(t_ns / 1e9, tz=timezone.utc)
        key = t.strftime("%Y%m%d%H")
        return key, os.path.join(self.root, feed, t.strftime("%Y%m%d"), f"{t:%H}.jsonl.gz")

    def write(self, msg: RawMessage) -> None:
        key, path = self.path_for(msg.feed, msg.t_recv_ns)
        current = self._files.get(msg.feed)
        if current is None or current[0] != key:
            if current is not None:
                current[1].close()
            os.makedirs(os.path.dirname(path), exist_ok=True)
            # Append mode: a restart within the hour adds a gzip member, which reads back as
            # one stream.
            current = (key, gzip.open(path, "at", compresslevel=6))
            self._files[msg.feed] = current
        current[1].write(msg.to_json() + "\n")
        self.counts[msg.feed] += 1
        if time.monotonic() - self._last_flush >= self.flush_s:
            self.flush()

    def flush(self) -> None:
        for _key, fh in self._files.values():
            fh.flush()
            # GzipFile.flush is a zlib sync flush, so what is written so far decompresses
            # without the trailer, and it flushes the file underneath.
            fh.buffer.flush()
        self._last_flush = time.monotonic()

    def close(self) -> None:
        for _key, fh in self._files.values():
            fh.close()
        self._files.clear()


async def _pump(
    source: MarketDataSource, writer: HourlyWriter, stop: asyncio.Event, limit: Optional[int]
) -> None:
    n = 0
    async for msg in source.stream():
        writer.write(msg)
        if msg.kind in ("connect", "disconnect"):
            logger.info("%s: %s %s", msg.feed, msg.kind, msg.data[:200])
        n += 1
        if stop.is_set() or (limit is not None and n >= limit):
            break


async def record(
    sources: Sequence[MarketDataSource],
    root: str,
    flush_s: float = 5.0,
    duration_s: Optional[float] = None,
    limit_per_feed: Optional[int] = None,
    stats_every_s: float = 60.0,
) -> Dict[str, int]:
    """Record every source until stopped (SIGINT/SIGTERM), `duration_s`, or the limits."""
    writer = HourlyWriter(root, flush_s)
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, stop.set)
        except (NotImplementedError, RuntimeError):  # Windows, or not the main thread
            pass

    async def _stats():
        while not stop.is_set():
            await asyncio.sleep(stats_every_s)
            logger.info("messages so far: %s", dict(writer.counts))

    async def _timer():
        if duration_s is not None:
            await asyncio.sleep(duration_s)
            stop.set()

    pumps = [asyncio.create_task(_pump(s, writer, stop, limit_per_feed)) for s in sources]
    helpers = [asyncio.create_task(_stats()), asyncio.create_task(_timer())]
    waiter = asyncio.create_task(stop.wait())
    try:
        if limit_per_feed is not None:
            # Each feed stops at its own limit (tests, short captures): wait for all of them.
            await asyncio.wait(pumps)
        else:
            # A feed reconnects forever, so its pump ends only on stop or an error.
            await asyncio.wait(pumps + [waiter], return_when=asyncio.FIRST_COMPLETED)
    finally:
        stop.set()
        for s in sources:
            if hasattr(s, "stop"):
                s.stop()
        for t in pumps + helpers + [waiter]:
            t.cancel()
        await asyncio.gather(*pumps, *helpers, waiter, return_exceptions=True)
        writer.close()
    return dict(writer.counts)


def summarise(root: str) -> List[dict]:
    """Per feed: messages by kind, first and last receive time, hours, disconnects, gaps."""
    by_feed: Dict[str, dict] = {}
    for feed in sorted(os.listdir(root)):
        path = os.path.join(root, feed)
        if not os.path.isdir(path):
            continue
        src = ReplaySource(path)
        row = {
            "feed": feed,
            "files": len(src.files()),
            "bytes": 0,
            "kinds": defaultdict(int),
            "first": None,
            "last": None,
            "max_gap_s": 0.0,
            "bad_lines": 0,
        }
        for f in src.files():
            row["bytes"] += os.path.getsize(f)
        prev = None
        for msg in src.messages():
            row["kinds"][msg.kind] += 1
            row["first"] = row["first"] or msg.t_recv_ns
            row["last"] = msg.t_recv_ns
            if prev is not None and msg.kind == "ws":
                row["max_gap_s"] = max(row["max_gap_s"], (msg.t_recv_ns - prev) / 1e9)
            if msg.kind == "ws":
                prev = msg.t_recv_ns
        row["kinds"] = dict(row["kinds"])
        by_feed[feed] = row
    return list(by_feed.values())


def render_summary(rows: List[dict]) -> str:
    def ts(ns):
        return (
            "-"
            if ns is None
            else datetime.fromtimestamp(ns / 1e9, tz=timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
        )

    lines = [
        "| feed | files | MB | messages | snapshots | disconnects | first | last | "
        "longest gap (s) |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for r in rows:
        k = r["kinds"]
        lines.append(
            f"| {r['feed']} | {r['files']} | {r['bytes'] / 1e6:.1f} | "
            f"{k.get('ws', 0)} | {k.get('snapshot', 0)} | {k.get('disconnect', 0)} | "
            f"{ts(r['first'])} | {ts(r['last'])} | {r['max_gap_s']:.1f} |"
        )
    return "\n".join(lines)


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description="Record public crypto order-book feeds.")
    p.add_argument("--out", default="data/raw", help="Recording root directory.")
    p.add_argument(
        "--feed",
        action="append",
        default=None,
        metavar="EXCHANGE:SYMBOL",
        help=f"Repeat for each feed. Default: {' '.join(DEFAULT_FEEDS)}.",
    )
    p.add_argument("--duration", type=float, default=None, help="Stop after this many seconds.")
    p.add_argument("--flush-s", type=float, default=5.0)
    p.add_argument("--summary", metavar="DIR", help="Summarise a recording and exit.")
    p.add_argument("--log-level", default="INFO")
    args = p.parse_args(argv)
    logging.basicConfig(
        level=args.log_level.upper(), format="%(asctime)s %(levelname)s %(name)s: %(message)s"
    )
    if args.summary:
        print(render_summary(summarise(args.summary)))
        return 0
    specs = [parse_feed(f) for f in (args.feed or DEFAULT_FEEDS)]
    logger.info("recording %s to %s", ", ".join(s.name for s in specs), args.out)
    counts = asyncio.run(
        record([WebSocketSource(s) for s in specs], args.out, args.flush_s, args.duration)
    )
    logger.info("stopped; messages: %s", json.dumps(counts))
    return 0


if __name__ == "__main__":
    sys.exit(main())
