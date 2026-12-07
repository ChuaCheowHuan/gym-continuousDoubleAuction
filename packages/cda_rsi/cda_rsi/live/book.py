"""Rebuild L2 order books and trade prints from recorded or live exchange messages.

Every source yields `RawMessage`s (`sources.py`). A `Parser` turns them into `MarketEvent`s:

- `book`: the book changed (the event carries the `L2Book`, updated in place);
- `trade`: a print, with its price, size and aggressor side (`buy`: a buyer lifted the ask);
- `gap`: the book is unknown (a disconnect or a sequence gap) until the next snapshot.

Parsers here: Binance spot (REST snapshot plus `depthUpdate` diffs, with Binance's documented
sequence check), Coinbase Exchange (`snapshot` / `l2update` / `match`) and Kraken v2 (`book`
snapshot and updates, `trade`). The recorder's default feeds are these three.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Dict, Iterable, Iterator, List, Optional, Tuple

from cda_rsi.live.sources import RawMessage


class L2Book:
    """Price -> size per side. Sizes of 0 remove a level."""

    def __init__(self):
        self.bids: Dict[float, float] = {}
        self.asks: Dict[float, float] = {}
        self.t_ns: int = 0

    def clear(self) -> None:
        self.bids.clear()
        self.asks.clear()

    def set(self, side: str, price: float, size: float) -> None:
        book = self.bids if side == "bid" else self.asks
        if size <= 0:
            book.pop(price, None)
        else:
            book[price] = size

    def best_bid(self) -> Optional[float]:
        return max(self.bids) if self.bids else None

    def best_ask(self) -> Optional[float]:
        return min(self.asks) if self.asks else None

    def mid(self) -> Optional[float]:
        b, a = self.best_bid(), self.best_ask()
        return None if b is None or a is None else (b + a) / 2.0

    def levels(self, side: str, n: int) -> List[Tuple[float, float]]:
        if side == "bid":
            return sorted(self.bids.items(), reverse=True)[:n]
        return sorted(self.asks.items())[:n]

    def size_at(self, side: str, price: float) -> float:
        return (self.bids if side == "bid" else self.asks).get(price, 0.0)

    def crossed(self) -> bool:
        b, a = self.best_bid(), self.best_ask()
        return b is not None and a is not None and b >= a


@dataclass
class MarketEvent:
    t_ns: int
    kind: str  # 'book' | 'trade' | 'gap'
    book: Optional[L2Book] = None
    price: float = 0.0
    size: float = 0.0
    aggressor: str = ""  # 'buy' | 'sell' for trades
    extra: Dict = field(default_factory=dict)


class Parser:
    """One feed's messages -> events. Holds the feed's book."""

    def __init__(self):
        self.book = L2Book()
        self.known = False

    def _gap(self, t: int) -> MarketEvent:
        self.known = False
        self.book.clear()
        return MarketEvent(t, "gap")

    def _book(self, t: int) -> MarketEvent:
        self.book.t_ns = t
        return MarketEvent(t, "book", self.book)

    def parse(self, msg: RawMessage) -> List[MarketEvent]:  # pragma: no cover - interface
        raise NotImplementedError

    def events(self, messages: Iterable[RawMessage]) -> Iterator[MarketEvent]:
        for m in messages:
            yield from self.parse(m)


class BinanceParser(Parser):
    def __init__(self):
        super().__init__()
        self.last_id: Optional[int] = None

    def parse(self, msg):
        t = msg.t_recv_ns
        if msg.kind == "disconnect":
            self.last_id = None
            return [self._gap(t)]
        if msg.kind == "snapshot":
            d = json.loads(msg.data)
            self.book.clear()
            for p, q in d.get("bids", []):
                self.book.set("bid", float(p), float(q))
            for p, q in d.get("asks", []):
                self.book.set("ask", float(p), float(q))
            self.last_id = int(d["lastUpdateId"])
            self.known = True
            return [self._book(t)]
        if msg.kind != "ws":
            return []
        payload = json.loads(msg.data)
        ev = payload.get("data", payload)
        if ev.get("e") == "trade":
            # `m`: the buyer is the maker, so the aggressor sold.
            return [
                MarketEvent(
                    t,
                    "trade",
                    price=float(ev["p"]),
                    size=float(ev["q"]),
                    aggressor="sell" if ev.get("m") else "buy",
                )
            ]
        if ev.get("e") != "depthUpdate" or not self.known:
            return []
        U, u = int(ev["U"]), int(ev["u"])
        if u <= self.last_id:
            return []  # already in the snapshot
        if U > self.last_id + 1:
            return [self._gap(t)]
        for p, q in ev.get("b", []):
            self.book.set("bid", float(p), float(q))
        for p, q in ev.get("a", []):
            self.book.set("ask", float(p), float(q))
        self.last_id = u
        return [self._book(t)]


class CoinbaseParser(Parser):
    def parse(self, msg):
        t = msg.t_recv_ns
        if msg.kind == "disconnect":
            return [self._gap(t)]
        if msg.kind != "ws":
            return []
        d = json.loads(msg.data)
        typ = d.get("type")
        if typ == "snapshot":
            self.book.clear()
            for p, q in d.get("bids", []):
                self.book.set("bid", float(p), float(q))
            for p, q in d.get("asks", []):
                self.book.set("ask", float(p), float(q))
            self.known = True
            return [self._book(t)]
        if typ == "l2update" and self.known:
            for side, p, q in d.get("changes", []):
                self.book.set("bid" if side == "buy" else "ask", float(p), float(q))
            return [self._book(t)]
        if typ in ("match", "last_match"):
            # `side` is the maker's side: a 'sell' maker means a buyer took it.
            return [
                MarketEvent(
                    t,
                    "trade",
                    price=float(d["price"]),
                    size=float(d["size"]),
                    aggressor="buy" if d.get("side") == "sell" else "sell",
                )
            ]
        return []


def _digits(text: str) -> str:
    """Kraken's checksum form of a number as sent: no decimal point, no leading zeros."""
    return text.replace(".", "").lstrip("0")


def kraken_checksum(asks: List[Tuple[str, str]], bids: List[Tuple[str, str]]) -> int:
    """Kraken v2's book checksum: CRC32 of the top 10 asks (low to high), then the top 10
    bids (high to low), each level as price then quantity in `_digits` form, from the numbers'
    text exactly as sent (so `0.00100000` keeps its trailing zeros)."""
    import zlib

    text = "".join(_digits(p) + _digits(q) for p, q in asks[:10])
    text += "".join(_digits(p) + _digits(q) for p, q in bids[:10])
    return zlib.crc32(text.encode()) & 0xFFFFFFFF


class KrakenParser(Parser):
    """Kraken v2 `book` and `trade`.

    Kraken sends no delete for a level pushed below the subscribed depth, so the book is cut
    to `depth` levels a side after every update (Kraken's documented rule); without the cut,
    levels Kraken stopped updating would come back into view as the price moves.

    Every book message carries a CRC32 of the top 10 levels. `checksum="count"` (the default)
    counts mismatches in `checksum_bad` and keeps the book; `"strict"` treats a mismatch as a
    gap until the next snapshot. Count first: the check depends on the numbers' text as sent,
    and has not yet been run against Kraken itself.
    """

    def __init__(self, depth: int = 100, checksum: str = "count"):
        super().__init__()
        if checksum not in ("count", "strict", "off"):
            raise ValueError(f"checksum must be count, strict or off, not {checksum!r}")
        self.depth = depth
        self.checksum = checksum
        self.checksum_ok = 0
        self.checksum_bad = 0
        self._text: Dict[str, Dict[float, Tuple[str, str]]] = {"bid": {}, "ask": {}}

    def _set(self, side: str, price: str, qty: str) -> None:
        p, q = float(price), float(qty)
        self.book.set(side, p, q)
        if q <= 0:
            self._text[side].pop(p, None)
        else:
            self._text[side][p] = (price, qty)

    def _truncate(self) -> None:
        for side in ("bid", "ask"):
            book = self.book.bids if side == "bid" else self.book.asks
            if len(book) > self.depth:
                keep = sorted(book, reverse=(side == "bid"))[: self.depth]
                drop = set(book) - set(keep)
                for p in drop:
                    del book[p]
                    self._text[side].pop(p, None)

    def _verify(self, expected) -> bool:
        asks = [self._text["ask"][p] for p in sorted(self.book.asks)[:10]]
        bids = [self._text["bid"][p] for p in sorted(self.book.bids, reverse=True)[:10]]
        ok = kraken_checksum(asks, bids) == int(expected)
        if ok:
            self.checksum_ok += 1
        else:
            self.checksum_bad += 1
        return ok

    def _gap(self, t: int) -> MarketEvent:
        for side in self._text.values():
            side.clear()
        return super()._gap(t)

    def parse(self, msg):
        t = msg.t_recv_ns
        if msg.kind == "disconnect":
            return [self._gap(t)]
        if msg.kind != "ws":
            return []
        # Numbers as their text, for the checksum.
        d = json.loads(msg.data, parse_float=str, parse_int=str)
        if not isinstance(d, dict):
            return []
        ch, typ = d.get("channel"), d.get("type")
        if ch == "book":
            out = []
            for entry in d.get("data", []):
                if typ == "snapshot":
                    self.book.clear()
                    for side in self._text.values():
                        side.clear()
                    self.known = True
                elif not self.known:
                    continue
                for lv in entry.get("bids", []):
                    self._set("bid", lv["price"], lv["qty"])
                for lv in entry.get("asks", []):
                    self._set("ask", lv["price"], lv["qty"])
                self._truncate()
                if self.checksum != "off" and entry.get("checksum") is not None:
                    if not self._verify(entry["checksum"]) and self.checksum == "strict":
                        out.append(self._gap(t))
                        continue
                out.append(self._book(t))
            return out
        if ch == "trade":
            return [
                MarketEvent(
                    t,
                    "trade",
                    price=float(x["price"]),
                    size=float(x["qty"]),
                    aggressor="buy" if x.get("side") == "buy" else "sell",
                )
                for x in d.get("data", [])
            ]
        return []


PARSERS = {"binance": BinanceParser, "coinbase": CoinbaseParser, "kraken": KrakenParser}


def parser_for(feed: str, **kwargs) -> Parser:
    """`'binance.BTCUSDT'` -> a BinanceParser. `kwargs` go to the parser (Kraken's
    `depth` and `checksum`); a venue whose parser takes none ignores them."""
    venue = feed.split(".", 1)[0]
    if venue not in PARSERS:
        raise ValueError(f"no parser for feed {feed!r}; known venues {sorted(PARSERS)}")
    return PARSERS[venue](**kwargs) if venue == "kraken" else PARSERS[venue]()
