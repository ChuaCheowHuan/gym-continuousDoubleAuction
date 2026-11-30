"""Market-data sources: one interface for every order-book feed (plan §11.3).

A source yields `RawMessage`s: the exchange's message text exactly as received, with the local
receive time. The recorder, and later the adapter and shadow broker, read only this
interface, so adding a feed (another exchange, or IBKR depth once a subscription exists) is a
new source and nothing else.

Sources here:

- `WebSocketSource`: a public exchange WebSocket feed, described by a `FeedSpec` (URL,
  subscribe messages, optional application-level ping and REST snapshot). Reconnects with
  backoff; each connect and disconnect is yielded as an event, so a recording shows its gaps.
- `ReplaySource`: a recording written by `cda_rsi.live.recorder`, read back in order.

`FEEDS` builds the specs for the public feeds the recorder knows: Binance spot, Coinbase
Exchange, Kraken (v2), Bybit spot and OKX. None needs an API key.
"""

from __future__ import annotations

import asyncio
import gzip
import json
import logging
import os
import random
import time
import urllib.request
from dataclasses import dataclass, field
from typing import AsyncIterator, Callable, Dict, Iterator, List, Optional

logger = logging.getLogger("cda_rsi.live")


@dataclass
class RawMessage:
    """One message from a feed, or a connection event (`kind` 'connect' / 'disconnect')."""

    feed: str
    t_recv_ns: int
    kind: str  # 'ws' | 'snapshot' | 'connect' | 'disconnect'
    data: str

    def to_json(self) -> str:
        return json.dumps(
            {"feed": self.feed, "t_recv_ns": self.t_recv_ns, "kind": self.kind, "data": self.data},
            separators=(",", ":"),
        )

    @classmethod
    def from_json(cls, line: str) -> "RawMessage":
        d = json.loads(line)
        return cls(d["feed"], int(d["t_recv_ns"]), d["kind"], d["data"])


@dataclass
class FeedSpec:
    """How to record one exchange feed."""

    name: str  # e.g. 'binance.BTCUSDT'; also the recording's directory name
    url: str
    subscribe: List[str] = field(default_factory=list)  # messages sent after connecting
    ping: Optional[str] = None  # application-level ping text, for feeds that require one
    ping_every_s: float = 20.0
    snapshot_url: Optional[str] = None  # REST book snapshot, fetched on connect and periodically
    snapshot_every_s: float = 600.0


class MarketDataSource:
    """Anything that yields `RawMessage`s."""

    name: str

    def stream(self) -> AsyncIterator[RawMessage]:  # pragma: no cover - interface
        raise NotImplementedError


def _now_ns() -> int:
    return time.time_ns()


def _fetch(url: str, timeout: float = 10.0) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": "cda-rsi-recorder"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310 - fixed https URLs
        return resp.read().decode()


class WebSocketSource(MarketDataSource):
    """A public WebSocket feed, reconnected forever with capped exponential backoff."""

    def __init__(
        self, spec: FeedSpec, max_backoff_s: float = 60.0, fetch: Callable[[str], str] = _fetch
    ):
        self.spec = spec
        self.name = spec.name
        self.max_backoff_s = max_backoff_s
        self._fetch = fetch
        self._stop = asyncio.Event()

    def stop(self) -> None:
        self._stop.set()

    async def _snapshot(self) -> Optional[RawMessage]:
        if not self.spec.snapshot_url:
            return None
        try:
            text = await asyncio.to_thread(self._fetch, self.spec.snapshot_url)
        except Exception as exc:  # noqa: BLE001 - a failed snapshot is logged, not fatal
            logger.warning("%s: snapshot failed: %s", self.name, exc)
            return None
        return RawMessage(self.name, _now_ns(), "snapshot", text)

    async def stream(self) -> AsyncIterator[RawMessage]:
        import websockets

        backoff = 1.0
        while not self._stop.is_set():
            try:
                async with websockets.connect(
                    self.spec.url, max_size=2**24, ping_interval=20, ping_timeout=20
                ) as ws:
                    for msg in self.spec.subscribe:
                        await ws.send(msg)
                    yield RawMessage(self.name, _now_ns(), "connect", self.spec.url)
                    backoff = 1.0
                    snap = await self._snapshot()
                    if snap:
                        yield snap
                    last_ping = last_snap = time.monotonic()
                    while not self._stop.is_set():
                        try:
                            text = await asyncio.wait_for(ws.recv(), timeout=1.0)
                        except asyncio.TimeoutError:
                            text = None
                        if text is not None:
                            if isinstance(text, bytes):
                                text = text.decode(errors="replace")
                            yield RawMessage(self.name, _now_ns(), "ws", text)
                        now = time.monotonic()
                        if self.spec.ping and now - last_ping >= self.spec.ping_every_s:
                            await ws.send(self.spec.ping)
                            last_ping = now
                        if self.spec.snapshot_url and now - last_snap >= self.spec.snapshot_every_s:
                            last_snap = now
                            snap = await self._snapshot()
                            if snap:
                                yield snap
            except asyncio.CancelledError:
                raise
            except Exception as exc:  # noqa: BLE001 - any failure means reconnect
                logger.warning("%s: disconnected: %s", self.name, exc)
                yield RawMessage(self.name, _now_ns(), "disconnect", repr(exc))
                if self._stop.is_set():
                    break
                await asyncio.sleep(backoff * (0.5 + random.random()))
                backoff = min(self.max_backoff_s, backoff * 2)


class ReplaySource(MarketDataSource):
    """Read a recording back: every `.jsonl.gz` file under `root`, in time order."""

    def __init__(self, root: str, feed: Optional[str] = None):
        self.root = root
        self.name = feed or os.path.basename(os.path.normpath(root))
        self.feed = feed

    def files(self) -> List[str]:
        out = []
        for dirpath, _dirs, names in os.walk(self.root):
            for n in names:
                if n.endswith(".jsonl.gz"):
                    out.append(os.path.join(dirpath, n))
        return sorted(out)

    def messages(self) -> Iterator[RawMessage]:
        for path in self.files():
            with gzip.open(path, "rt") as fh:
                for line in fh:
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        msg = RawMessage.from_json(line)
                    except (ValueError, KeyError):
                        # The last line of a file cut by a crash or power loss is partial.
                        continue
                    if self.feed is None or msg.feed == self.feed:
                        yield msg

    async def stream(self) -> AsyncIterator[RawMessage]:
        for msg in self.messages():
            yield msg


# --- the public feeds --------------------------------------------------------------------


def binance(symbol: str, depth_ms: int = 100) -> FeedSpec:
    """Binance spot: diff-depth and trades on one combined stream, plus a REST snapshot.

    The diff stream is only a book once applied to a snapshot (Binance's documented
    procedure), so a snapshot is stored on every connect and every 10 minutes.
    """
    s = symbol.lower()
    return FeedSpec(
        name=f"binance.{symbol.upper()}",
        url=f"wss://stream.binance.com:9443/stream?streams={s}@depth@{depth_ms}ms/{s}@trade",
        snapshot_url=f"https://api.binance.com/api/v3/depth?symbol={symbol.upper()}&limit=1000",
    )


def coinbase(product: str) -> FeedSpec:
    """Coinbase Exchange: `level2_batch` (public L2, batched every 50 ms) and `matches`."""
    return FeedSpec(
        name=f"coinbase.{product.upper()}",
        url="wss://ws-feed.exchange.coinbase.com",
        subscribe=[
            json.dumps(
                {
                    "type": "subscribe",
                    "product_ids": [product.upper()],
                    "channels": ["level2_batch", "matches", "heartbeat"],
                }
            )
        ],
    )


def kraken(symbol: str, depth: int = 100) -> FeedSpec:
    """Kraken WebSocket v2: `book` (snapshot then updates, with a CRC32 checksum) and `trade`."""
    return FeedSpec(
        name=f"kraken.{symbol.upper().replace('/', '')}",
        url="wss://ws.kraken.com/v2",
        subscribe=[
            json.dumps(
                {
                    "method": "subscribe",
                    "params": {"channel": "book", "symbol": [symbol.upper()], "depth": depth},
                }
            ),
            json.dumps(
                {"method": "subscribe", "params": {"channel": "trade", "symbol": [symbol.upper()]}}
            ),
        ],
        ping=json.dumps({"method": "ping"}),
        ping_every_s=30.0,
    )


def bybit(symbol: str, depth: int = 50) -> FeedSpec:
    """Bybit v5 spot: `orderbook.<depth>` (snapshot then deltas) and `publicTrade`."""
    return FeedSpec(
        name=f"bybit.{symbol.upper()}",
        url="wss://stream.bybit.com/v5/public/spot",
        subscribe=[
            json.dumps(
                {
                    "op": "subscribe",
                    "args": [
                        f"orderbook.{depth}.{symbol.upper()}",
                        f"publicTrade.{symbol.upper()}",
                    ],
                }
            )
        ],
        ping=json.dumps({"op": "ping"}),
        ping_every_s=20.0,
    )


def okx(inst: str) -> FeedSpec:
    """OKX v5 public: `books` (400 levels, snapshot then updates, checksummed) and `trades`."""
    return FeedSpec(
        name=f"okx.{inst.upper()}",
        url="wss://ws.okx.com:8443/ws/v5/public",
        subscribe=[
            json.dumps(
                {
                    "op": "subscribe",
                    "args": [
                        {"channel": "books", "instId": inst.upper()},
                        {"channel": "trades", "instId": inst.upper()},
                    ],
                }
            )
        ],
        ping="ping",
        ping_every_s=25.0,
    )


FEEDS: Dict[str, Callable[..., FeedSpec]] = {
    "binance": binance,
    "coinbase": coinbase,
    "kraken": kraken,
    "bybit": bybit,
    "okx": okx,
}


def parse_feed(text: str) -> FeedSpec:
    """`'exchange:SYMBOL'` -> its FeedSpec, e.g. `binance:BTCUSDT`, `kraken:BTC/USD`."""
    exchange, _, symbol = text.partition(":")
    if exchange not in FEEDS or not symbol:
        raise ValueError(
            f"feed {text!r}: expected exchange:SYMBOL with exchange one of {sorted(FEEDS)}"
        )
    return FEEDS[exchange](symbol)
