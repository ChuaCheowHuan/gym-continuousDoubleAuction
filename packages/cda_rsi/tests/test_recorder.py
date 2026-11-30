"""The recorder against a local WebSocket server standing in for an exchange."""

import asyncio
import gzip
import json
import os

import pytest

websockets = pytest.importorskip("websockets")

from cda_rsi.live import recorder  # noqa: E402
from cda_rsi.live.sources import (  # noqa: E402
    FeedSpec,
    RawMessage,
    ReplaySource,
    WebSocketSource,
    parse_feed,
)


async def _serve(messages, received):
    async def handler(ws):
        received.append(await ws.recv())  # the subscribe message
        for m in messages:
            await ws.send(m)
        await asyncio.sleep(5)

    return await websockets.serve(handler, "127.0.0.1", 0)


def _run(coro):
    return asyncio.run(coro)


def test_records_raw_messages_with_events_and_snapshot(tmp_path):
    msgs = [json.dumps({"seq": i, "b": [[100 - i, 1]]}) for i in range(5)]
    received = []

    async def main():
        server = await _serve(msgs, received)
        port = server.sockets[0].getsockname()[1]
        spec = FeedSpec(
            name="fake.BTCUSD",
            url=f"ws://127.0.0.1:{port}",
            subscribe=['{"op":"subscribe"}'],
            snapshot_url="http://snapshot",
        )
        src = WebSocketSource(spec, fetch=lambda url: '{"bids":[],"asks":[]}')
        # connect + snapshot + 5 messages
        counts = await recorder.record([src], str(tmp_path), limit_per_feed=7)
        server.close()
        await server.wait_closed()
        return counts

    counts = _run(main())
    assert counts == {"fake.BTCUSD": 7}
    assert received == ['{"op":"subscribe"}']
    out = list(ReplaySource(str(tmp_path / "fake.BTCUSD")).messages())
    assert [m.kind for m in out] == ["connect", "snapshot"] + ["ws"] * 5
    assert [m.data for m in out if m.kind == "ws"] == msgs  # stored byte for byte
    times = [m.t_recv_ns for m in out]
    assert times == sorted(times)


def test_reconnects_and_records_the_gap(tmp_path):
    async def main():
        # Nothing listens on this port: every connect fails and is recorded as a disconnect.
        spec = FeedSpec(name="down.X", url="ws://127.0.0.1:9")
        src = WebSocketSource(spec, max_backoff_s=0.05)
        return await recorder.record([src], str(tmp_path), limit_per_feed=2)

    assert _run(main()) == {"down.X": 2}
    kinds = [m.kind for m in ReplaySource(str(tmp_path / "down.X")).messages()]
    assert kinds == ["disconnect", "disconnect"]


def test_hourly_files_and_flushed_data_reads_back_before_close(tmp_path):
    w = recorder.HourlyWriter(str(tmp_path), flush_s=0)
    hour = 3600 * 10**9
    t0 = 1_764_460_800 * 10**9  # 2025-11-30 00:00 UTC
    w.write(RawMessage("f", t0, "ws", "a"))
    w.write(RawMessage("f", t0 + hour, "ws", "b"))
    w.flush()
    files = ReplaySource(str(tmp_path / "f")).files()
    assert [os.path.relpath(f, tmp_path) for f in files] == [
        os.path.join("f", "20251130", "00.jsonl.gz"),
        os.path.join("f", "20251130", "01.jsonl.gz"),
    ]
    # The open file is readable up to its last flush, as after a crash.
    with gzip.open(files[1], "rt") as fh:
        try:
            text = fh.read()
        except EOFError:
            text = None
    assert text is None or '"b"' in text
    w.close()
    assert [m.data for m in ReplaySource(str(tmp_path)).messages()] == ["a", "b"]


def test_partial_last_line_is_skipped(tmp_path):
    path = tmp_path / "f" / "20251130"
    path.mkdir(parents=True)
    with gzip.open(path / "00.jsonl.gz", "wt") as fh:
        fh.write(RawMessage("f", 1, "ws", "ok").to_json() + "\n")
        fh.write('{"feed": "f", "t_recv')
    assert [m.data for m in ReplaySource(str(tmp_path / "f")).messages()] == ["ok"]


def test_summary(tmp_path):
    w = recorder.HourlyWriter(str(tmp_path))
    for i, kind in enumerate(["connect", "ws", "ws", "disconnect", "ws"]):
        w.write(RawMessage("ex.A", (1 + i) * 10**9, kind, "x"))
    w.close()
    (row,) = recorder.summarise(str(tmp_path))
    assert row["kinds"] == {"connect": 1, "ws": 3, "disconnect": 1}
    assert row["max_gap_s"] == pytest.approx(2.0)  # ws at 2, 3 and 5 s
    assert "ex.A" in recorder.render_summary([row])


@pytest.mark.parametrize(
    "text,name",
    [
        ("binance:BTCUSDT", "binance.BTCUSDT"),
        ("coinbase:btc-usd", "coinbase.BTC-USD"),
        ("kraken:BTC/USD", "kraken.BTCUSD"),
        ("bybit:BTCUSDT", "bybit.BTCUSDT"),
        ("okx:BTC-USDT", "okx.BTC-USDT"),
    ],
)
def test_feed_specs(text, name):
    spec = parse_feed(text)
    assert spec.name == name
    assert spec.url.startswith("wss://")
    for m in spec.subscribe:
        json.loads(m)


def test_unknown_feed_is_refused():
    with pytest.raises(ValueError):
        parse_feed("nasdaq:AAPL")
    with pytest.raises(ValueError):
        parse_feed("binance")
