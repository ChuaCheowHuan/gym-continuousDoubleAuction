"""The recorder against a local WebSocket server standing in for an exchange."""

import asyncio
import gzip
import json
import os

import pytest

websockets = pytest.importorskip("websockets")

from cda_rsi.live import recorder  # noqa: E402
from cda_rsi.live.sources import (  # noqa: E402
    BinanceResync,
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
        # Hold the connection until the recorder closes it (at most 5 s).
        await asyncio.wait_for(ws.wait_closed(), 5)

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
        ("binance_vision:BTCUSDT", "binance.BTCUSDT"),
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


def test_binance_feeds_check_sequences_and_vision_uses_the_market_data_hosts():
    main, vision = parse_feed("binance:BTCUSDT"), parse_feed("binance_vision:BTCUSDT")
    assert main.resync is BinanceResync and vision.resync is BinanceResync
    assert "data-stream.binance.vision" in vision.url
    assert vision.snapshot_url.startswith("https://data-api.binance.vision/api/v3/depth")
    assert parse_feed("kraken:BTC/USD").resync is None


def _diff(U, u):
    return json.dumps({"stream": "x@depth", "data": {"e": "depthUpdate", "U": U, "u": u}})


def test_binance_resync_follows_binances_rule():
    r = BinanceResync()
    assert r.on_message(_diff(1, 2)) == "no snapshot"
    r.on_snapshot(json.dumps({"lastUpdateId": 10}))
    assert r.on_message(_diff(5, 10)) is None  # already in the snapshot
    assert r.on_message(_diff(9, 12)) is None  # straddles it: the first applied
    assert r.on_message(_diff(13, 13)) is None
    assert r.on_message(json.dumps({"data": {"e": "trade"}})) is None
    assert "U=15 after u=13" in r.on_message(_diff(15, 16))  # 14 is missing
    assert r.on_message(_diff(17, 17)) == "no snapshot"  # until a new one arrives
    r.on_snapshot(json.dumps({"lastUpdateId": 30}))
    assert "older" in r.on_message(_diff(35, 36))  # the snapshot misses 31 to 34
    r.on_snapshot("not json")
    assert r.on_message(_diff(1, 1)) == "no snapshot"


def test_a_binance_gap_fetches_a_snapshot_at_once(tmp_path):
    # The stand-in sends 11-12, then 15-16 (13 and 14 lost). The recorder must record a resync
    # and a fresh snapshot right after the gap, not wait 10 minutes for the periodic one.
    msgs = [_diff(11, 12), _diff(15, 16), _diff(17, 17), _diff(18, 18)]
    snaps = iter([10, 16])
    received = []

    async def main():
        server = await _serve(msgs, received)
        port = server.sockets[0].getsockname()[1]
        spec = FeedSpec(
            name="binance.TEST",
            url=f"ws://127.0.0.1:{port}",
            subscribe=["{}"],
            snapshot_url="http://snapshot",
            resync=BinanceResync,
            min_resync_s=0,
        )
        fetch = lambda url: json.dumps({"lastUpdateId": next(snaps), "bids": [], "asks": []})  # noqa: E731
        src = WebSocketSource(spec, fetch=fetch)
        # connect, snapshot, 2 diffs, resync, snapshot, 2 diffs
        await recorder.record([src], str(tmp_path), limit_per_feed=8)
        server.close()
        await server.wait_closed()

    _run(main())
    out = list(ReplaySource(str(tmp_path / "binance.TEST")).messages())
    assert [m.kind for m in out] == [
        "connect", "snapshot", "ws", "ws", "resync", "snapshot", "ws", "ws",
    ]  # fmt: skip
    assert "U=15 after u=12" in out[4].data
    # Replay rebuilds the book from the new snapshot: the last two diffs apply.
    from cda_rsi.live.book import parser_for

    kinds = [e.kind for e in parser_for("binance.TEST").events(out)]
    assert kinds == ["book", "book", "gap", "book", "book", "book"]


def test_a_silent_feed_is_reconnected(tmp_path):
    async def main():
        server = await _serve([], [])  # accepts and subscribes, then says nothing
        port = server.sockets[0].getsockname()[1]
        spec = FeedSpec(name="quiet.X", url=f"ws://127.0.0.1:{port}", subscribe=["{}"])
        spec.stale_s = 1.0
        src = WebSocketSource(spec, max_backoff_s=0.05)
        await recorder.record([src], str(tmp_path), limit_per_feed=3)
        server.close()
        await server.wait_closed()

    _run(main())
    out = list(ReplaySource(str(tmp_path / "quiet.X")).messages())
    assert [m.kind for m in out] == ["connect", "disconnect", "connect"]
    assert "no message for 1 s" in out[1].data


def test_stops_before_and_during_a_run_when_the_disk_is_low(tmp_path, monkeypatch):
    msgs = [json.dumps({"i": i}) for i in range(3)]
    free = iter([100.0, 100.0, 1.0, 1.0, 1.0])
    monkeypatch.setattr(recorder, "free_gb", lambda root: next(free, 1.0))

    async def main():
        server = await _serve(msgs, [])
        port = server.sockets[0].getsockname()[1]
        spec = FeedSpec(name="fake.X", url=f"ws://127.0.0.1:{port}", subscribe=["{}"])
        try:
            await recorder.record(
                [WebSocketSource(spec)], str(tmp_path), stats_every_s=0.2, min_free_gb=5
            )
        finally:
            server.close()
            await server.wait_closed()

    with pytest.raises(recorder.DiskLow, match="1.0 GB free"):
        _run(main())
    # Files closed, so everything recorded reads back, and the status file was written.
    kinds = [m.kind for m in ReplaySource(str(tmp_path / "fake.X")).messages()]
    assert kinds == ["connect", "ws", "ws", "ws"]
    status = json.loads((tmp_path / "_status.json").read_text())
    assert status["feeds"]["fake.X"]["messages"] == 4
    assert status["feeds"]["fake.X"]["by_kind"] == {"connect": 1, "ws": 3}

    monkeypatch.setattr(recorder, "free_gb", lambda root: 1.0)
    with pytest.raises(recorder.DiskLow):
        _run(recorder.record([], str(tmp_path), min_free_gb=5))
    assert recorder.main(["--out", str(tmp_path), "--feed", "kraken:BTC/USD"]) == 2


def test_summary_check_rebuilds_books(tmp_path):
    w = recorder.HourlyWriter(str(tmp_path))
    snap = {"lastUpdateId": 10, "bids": [["100", "1"]], "asks": [["101", "1"]]}
    for t, kind, data in [
        (1, "snapshot", json.dumps(snap)),
        (2, "ws", _diff(11, 11)),
        (3, "ws", _diff(13, 13)),  # a gap
        (4, "resync", "diff U=13 after u=11"),
        (6, "snapshot", json.dumps({**snap, "lastUpdateId": 13})),
        (7, "ws", json.dumps({"data": {"e": "trade", "p": "100", "q": "1", "m": True}})),
    ]:
        w.write(RawMessage("binance.T", t * 10**9, kind, data))
    w.write(RawMessage("bybit.T", 10**9, "ws", "{}"))
    w.close()
    (tmp_path / "_status.json").write_text("{}")  # not a feed
    rows = recorder.summarise(str(tmp_path), check=True)
    assert [r["feed"] for r in rows] == ["binance.T", "bybit.T"]
    c = rows[0]["check"]
    assert (c["gaps"], c["books"], c["trades"], c["crossed"]) == (1, 3, 1, 0)
    assert c["unknown_s"] == pytest.approx(3.0)  # from the gap at 3 s to the snapshot at 6 s
    text = recorder.render_summary(rows)
    assert "| binance.T | 1 | 1 | 3.0 | 3 | 0 | 1 | - |" in text
    assert "bybit.T | no replay parser" in text


def test_a_second_recorder_on_the_same_directory_is_refused(tmp_path):
    held = recorder.hold_lock(str(tmp_path))
    try:
        if os.name != "nt":  # flock is per open file: a second open in one process conflicts
            with pytest.raises(recorder.Locked):
                recorder.hold_lock(str(tmp_path))
            assert recorder.main(["--out", str(tmp_path), "--feed", "kraken:BTC/USD"]) == 3
    finally:
        held.close()
    recorder.hold_lock(str(tmp_path)).close()  # free again once closed
