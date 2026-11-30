# The live order-book recorder

`cda_rsi/live/` starts recording free public crypto order-book feeds in Phase 0, so months of
real data exist by Phase 5 (plan §7, §11.3). It records; it never trades.

## Run it

```bash
pip install -e '.[live]'          # websockets
python -m cda_rsi.live.recorder --out data/raw
```

With no `--feed`, it records BTC and ETH on three venues: `binance:BTCUSDT`,
`binance:ETHUSDT`, `coinbase:BTC-USD`, `coinbase:ETH-USD`, `kraken:BTC/USD`, `kraken:ETH/USD`.
Pick others with `--feed exchange:SYMBOL` (repeatable); `bybit:BTCUSDT` and `okx:BTC-USDT`
are also known. Stop with Ctrl-C; `--duration 3600` stops after an hour.

| Feed | Channels | Notes |
|---|---|---|
| Binance spot | `depth@100ms` (diff depth), `trade` | A REST depth snapshot (1,000 levels) is stored on every connect and every 10 minutes, since a diff stream is a book only from a snapshot. `binance.com` is not available from US IPs |
| Coinbase Exchange | `level2_batch`, `matches`, `heartbeat` | Public L2, batched every 50 ms |
| Kraken v2 | `book` (depth 100, CRC32 checksums), `trade` | Application ping every 30 s |
| Bybit v5 spot | `orderbook.50`, `publicTrade` | Application ping every 20 s |
| OKX v5 | `books` (400 levels, checksummed), `trades` | Text ping every 25 s |

These message formats were written from the exchanges' public documentation and tested only
against a local stand-in server; this cloud environment cannot reach the exchanges. Check
each feed with a short run (`--duration 60`, then `--summary`) before relying on it.

## What is stored

`<out>/<feed>/<YYYYMMDD>/<HH>.jsonl.gz`, one file per feed per UTC hour, one JSON line per
message:

```json
{"feed": "kraken.BTCUSD", "t_recv_ns": 1764460800123456789, "kind": "ws", "data": "<the exchange's message, unchanged>"}
```

`kind` is `ws` (a feed message), `snapshot` (a REST book), `connect` or `disconnect`. Nothing
is parsed at record time: the raw text is the record, and the Phase 6 replay adapter rebuilds
books from it. Connects and disconnects are recorded, so a gap is a fact in the data.
Reconnects back off from 1 s to 60 s.

Files are flushed every 5 s (`--flush-s`), so a crash loses at most that; a file cut mid-write
reads back up to its last complete line. A restart within an hour appends a gzip member to
the same file.

```bash
python -m cda_rsi.live.recorder --summary data/raw
```

prints, per feed: files, size, messages, snapshots, disconnects, first and last time, and the
longest gap between messages.

Size: roughly 1 to 3 GB per feed per month compressed for a BTC pair at 100 ms depth (an
estimate; measure it with `--summary` after a day).

## Keep it running

It needs an always-on machine (plan §10.2): the local machine, or a small CPU-only cloud VM.
On Linux, a systemd user service:

```ini
# ~/.config/systemd/user/cda-recorder.service
[Unit]
Description=cda_rsi order-book recorder
After=network-online.target

[Service]
WorkingDirectory=%h/cda_rsi
ExecStart=%h/cda_rsi/.venv/bin/python -m cda_rsi.live.recorder --out %h/cda_data/raw
Restart=always
RestartSec=10

[Install]
WantedBy=default.target
```

`systemctl --user enable --now cda-recorder`, and `loginctl enable-linger $USER` so it runs
while logged out. On macOS use a launchd agent with `KeepAlive`; on Windows, Task Scheduler at
logon with restart on failure.

## The source interface

[sources.py](../cda_rsi/live/sources.py) defines `MarketDataSource` (anything that yields
`RawMessage`s), `WebSocketSource` (a public feed from a `FeedSpec`) and `ReplaySource` (a
recording read back in order). The recorder, and later the adapter and shadow broker, read
only this interface; IBKR depth, when a subscription exists, is one more source.
