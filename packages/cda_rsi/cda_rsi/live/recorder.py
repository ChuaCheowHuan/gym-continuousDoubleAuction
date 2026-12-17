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
for a BTC pair at 100 ms depth (an estimate; check with --summary after a day). It stops, with
exit code 2, when the disk holding `--out` has less than `--min-free-gb` free, so a long
recording cannot fill a disk that training runs also write to. Every minute it rewrites
`<out>/_status.json` (messages, last message and reconnects per feed), which is how to check a
recording that runs unattended. A second recorder on the same `--out` is refused (exit 3).

    python -m cda_rsi.live.recorder --summary data/raw --check     # also rebuild the books
"""

from __future__ import annotations

import argparse
import asyncio
import gzip
import json
import logging
import os
import shutil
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
        self.events: Dict[str, Dict[str, int]] = defaultdict(lambda: defaultdict(int))
        self.last_ns: Dict[str, int] = {}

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
        self.events[msg.feed][msg.kind] += 1
        self.last_ns[msg.feed] = msg.t_recv_ns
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


class DiskLow(RuntimeError):
    """The recording disk is below `min_free_gb`; the recorder stops rather than fill it."""


def free_gb(path: str) -> float:
    """Free space on the disk holding `path` (created if missing), in GB."""
    os.makedirs(path, exist_ok=True)
    return shutil.disk_usage(path).free / 1e9


class Locked(RuntimeError):
    """Another recorder already writes to this directory."""


def hold_lock(root: str):
    """Lock `<root>/_recorder.lock` for this process; returns the open file (keep it open).

    Two recorders appending to the same hourly gzip files would interleave their bytes, so a
    second one (a scheduled task started twice, a manual start beside it) is refused.
    """
    os.makedirs(root, exist_ok=True)
    fh = open(os.path.join(root, "_recorder.lock"), "a+")
    try:
        if os.name == "nt":
            import msvcrt

            fh.seek(0)
            msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl

            fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        fh.close()
        raise Locked(f"{root}: another recorder is running (_recorder.lock is held)")
    return fh


def write_status(root: str, writer: "HourlyWriter", started_ns: int, free: float) -> None:
    """`<root>/_status.json`: per feed, messages by kind and the last message's age."""
    now = time.time_ns()
    feeds = {}
    for feed, n in sorted(writer.counts.items()):
        last = writer.last_ns.get(feed)
        feeds[feed] = {
            "messages": n,
            "by_kind": dict(writer.events[feed]),
            "last_utc": _utc(last),
            "seconds_since_last": None if last is None else round((now - last) / 1e9, 1),
        }
    doc = {
        "written_utc": _utc(now),
        "started_utc": _utc(started_ns),
        "pid": os.getpid(),
        "free_gb": round(free, 1),
        "feeds": feeds,
    }
    tmp = os.path.join(root, "_status.json.tmp")
    with open(tmp, "w") as fh:
        json.dump(doc, fh, indent=1)
    os.replace(tmp, os.path.join(root, "_status.json"))


def _utc(ns: Optional[int]) -> Optional[str]:
    if ns is None:
        return None
    return datetime.fromtimestamp(ns / 1e9, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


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
    min_free_gb: float = 0.0,
) -> Dict[str, int]:
    """Record every source until stopped (SIGINT/SIGTERM, Ctrl-C), `duration_s`, the limits,
    or the disk falling below `min_free_gb` (raises `DiskLow` after closing the files)."""
    free = free_gb(root)
    if free < min_free_gb:
        raise DiskLow(f"{root}: {free:.1f} GB free, below --min-free-gb {min_free_gb:g}")
    writer = HourlyWriter(root, flush_s)
    started = time.time_ns()
    low: List[str] = []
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
            free = free_gb(root)
            logger.info("messages so far: %s; %.1f GB free", dict(writer.counts), free)
            write_status(root, writer, started, free)
            if free < min_free_gb:
                low.append(f"{root}: {free:.1f} GB free, below --min-free-gb {min_free_gb:g}")
                logger.error("stopping: %s", low[-1])
                stop.set()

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
        try:
            write_status(root, writer, started, free_gb(root))
        except OSError as exc:  # a full disk: the files are closed, which is what matters
            logger.warning("status not written: %s", exc)
    if low:
        raise DiskLow(low[-1])
    return dict(writer.counts)


def check_books(root: str, feed: str) -> dict:
    """Rebuild a feed's books with its replay parser and count what replay will meet: gaps
    (a disconnect or a sequence gap), the seconds the book was unknown, crossed books, trades,
    and Kraken's checksum results."""
    from cda_rsi.live.book import parser_for

    out = {"gaps": 0, "unknown_s": 0.0, "books": 0, "crossed": 0, "trades": 0}
    try:
        parser = parser_for(feed)
    except ValueError:
        return {"parser": None}
    unknown_since: Optional[int] = None
    first_t: Optional[int] = None
    t = 0
    for ev in parser.events(ReplaySource(os.path.join(root, feed), feed).messages()):
        t = ev.t_ns
        if first_t is None:
            first_t = t
        if ev.kind == "gap":
            out["gaps"] += 1
            if unknown_since is None:
                unknown_since = t
        elif ev.kind == "book":
            out["books"] += 1
            if unknown_since is not None:
                out["unknown_s"] += (t - unknown_since) / 1e9
                unknown_since = None
            if ev.book.crossed():
                out["crossed"] += 1
        elif ev.kind == "trade":
            out["trades"] += 1
    if unknown_since is not None:
        out["unknown_s"] += (t - unknown_since) / 1e9
    out["unknown_s"] = round(out["unknown_s"], 1)
    if hasattr(parser, "checksum_bad"):
        out["checksum_ok"] = parser.checksum_ok
        out["checksum_bad"] = parser.checksum_bad
    return out


def summarise(root: str, check: bool = False) -> List[dict]:
    """Per feed: messages by kind, first and last receive time, hours, disconnects, gaps;
    with `check`, also `check_books`."""
    by_feed: Dict[str, dict] = {}
    for feed in sorted(os.listdir(root)):
        path = os.path.join(root, feed)
        if not os.path.isdir(path) or feed.startswith("_"):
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
        if check:
            row["check"] = check_books(root, feed)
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
    checked = [r for r in rows if "check" in r]
    if checked:
        lines += [
            "",
            "| feed | resyncs | book gaps | book unknown (s) | books | crossed | trades | "
            "Kraken checksum ok / bad |",
            "|---|---|---|---|---|---|---|---|",
        ]
        for r in checked:
            c = r["check"]
            if c.get("parser", True) is None:
                lines.append(f"| {r['feed']} | no replay parser for this venue |||||||")
                continue
            cs = f"{c['checksum_ok']} / {c['checksum_bad']}" if "checksum_ok" in c else "-"
            lines.append(
                f"| {r['feed']} | {r['kinds'].get('resync', 0)} | {c['gaps']} | "
                f"{c['unknown_s']:.1f} | {c['books']} | {c['crossed']} | {c['trades']} | {cs} |"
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
    p.add_argument(
        "--check",
        action="store_true",
        help="With --summary: rebuild every book and count gaps, crossed books, checksums.",
    )
    p.add_argument(
        "--min-free-gb",
        type=float,
        default=20.0,
        help="Stop (exit 2) when the recording disk has less than this free. Default 20.",
    )
    p.add_argument("--log-level", default="INFO")
    args = p.parse_args(argv)
    logging.basicConfig(
        level=args.log_level.upper(), format="%(asctime)s %(levelname)s %(name)s: %(message)s"
    )
    if args.summary:
        print(render_summary(summarise(args.summary, check=args.check)))
        return 0
    specs = [parse_feed(f) for f in (args.feed or DEFAULT_FEEDS)]
    try:
        lock = hold_lock(args.out)
    except Locked as exc:
        logger.error("%s", exc)
        return 3
    logger.info("recording %s to %s", ", ".join(s.name for s in specs), args.out)
    try:
        counts = asyncio.run(
            record(
                [WebSocketSource(s) for s in specs],
                args.out,
                args.flush_s,
                args.duration,
                min_free_gb=args.min_free_gb,
            )
        )
    except DiskLow as exc:
        logger.error("stopped: %s", exc)
        return 2
    except KeyboardInterrupt:  # Ctrl-C on Windows, where asyncio has no signal handler
        logger.info("stopped by Ctrl-C")
        return 0
    finally:
        lock.close()
    logger.info("stopped; messages: %s", json.dumps(counts))
    return 0


if __name__ == "__main__":
    sys.exit(main())
