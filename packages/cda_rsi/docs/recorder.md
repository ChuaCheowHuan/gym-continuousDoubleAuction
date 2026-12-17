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

No account, API key or personal detail is used or sent: the recorder opens public market-data
streams, sends only their subscribe messages, and fetches Binance's public depth snapshot with
the generic `User-Agent: cda-rsi-recorder`. It never places an order.

| Feed | Channels | Notes |
|---|---|---|
| Binance spot | `depth@100ms` (diff depth), `trade` | A REST depth snapshot (1,000 levels) is stored on every connect, every 10 minutes, and within 5 s of a sequence gap (below), since a diff stream is a book only from a snapshot. `binance.com` is not available from US IPs; `binance_vision:BTCUSDT` takes the same streams from Binance's market-data-only hosts (`data-stream.binance.vision`, `data-api.binance.vision`), recorded under the same `binance.BTCUSDT` name |
| Coinbase Exchange | `level2_batch`, `matches`, `heartbeat` | Public L2, batched every 50 ms (the unbatched `level2` channel needs an authenticated key; `level2_batch` does not) |
| Kraken v2 | `book` (depth 100, CRC32 checksums), `trade` | Application ping every 30 s. Replay cuts the book to 100 levels after every update and checks the checksum (below) |
| Bybit v5 spot | `orderbook.50`, `publicTrade` | Application ping every 20 s |
| OKX v5 | `books` (400 levels, checksummed), `trades` | Text ping every 25 s |

These message formats were written from the exchanges' public documentation and tested only
against a local stand-in server; this cloud environment cannot reach the exchanges (checked
again 2026-12-07: every exchange host is refused by its network policy). Check each feed with
a short run on the PC (step 2 of the Windows section) before relying on it.

## What is stored

`<out>/<feed>/<YYYYMMDD>/<HH>.jsonl.gz`, one file per feed per UTC hour, one JSON line per
message:

```json
{"feed": "kraken.BTCUSD", "t_recv_ns": 1764460800123456789, "kind": "ws", "data": "<the exchange's message, unchanged>"}
```

`kind` is `ws` (a feed message), `snapshot` (a REST book), `connect`, `disconnect` or `resync`
(a sequence gap was seen; its `data` says which). Nothing is reconstructed at record time: the
raw text is the record, and the replay parsers (`cda_rsi/live/book.py`) rebuild books from it.
Connects and disconnects are recorded, so a gap is a fact in the data.

## Reconnects, gaps and snapshots

- **Reconnect.** Any failure (a dropped socket, a failed handshake, Binance's 24-hour cut)
  records a `disconnect` and reconnects, backing off from 1 s to 60 s. A connection that stays
  open but delivers nothing for 60 s (`FeedSpec.stale_s`) is treated the same way, so a
  subscription that silently failed does not record nothing for days.
- **Binance sequence gaps.** Every diff carries `U` (first update id) and `u` (last). The
  recorder checks Binance's rule live (`BinanceResync`): after a snapshot with `lastUpdateId` L,
  diffs with `u <= L` are skipped, the first applied has `U <= L + 1`, and then each `U` is the
  previous `u + 1`. On any break it records a `resync` and fetches a fresh snapshot at once (at
  most one every 5 s), instead of leaving the book unknown until the 10-minute snapshot.
- **Kraken.** Kraken sends no delete for a level pushed below the subscribed depth, so the
  replay parser cuts the book to 100 levels after every update; without that cut, levels
  Kraken stopped updating came back into view as the price moved (fixed with this change).
  Each book message's CRC32 checksum over the top 10 levels is checked from the numbers' text as
  sent. By default a mismatch is counted, not acted on, until a real recording confirms the
  check; `--kraken-checksum strict` in the converter makes a mismatch a gap.
- **Coinbase** batches carry no sequence numbers, so only a disconnect is a gap; each
  reconnect starts with a fresh `snapshot` message.
- **Replay.** A disconnect or a sequence gap makes the book unknown until the next snapshot,
  and the converters sample nothing in between: a gap in the recording is a gap in the output,
  never a stale book.

Files are flushed every 5 s (`--flush-s`), so a crash loses at most that; a file cut mid-write
reads back up to its last complete line. A restart within an hour appends a gzip member to
the same file.

Only one recorder may write to a directory: a second one exits with code 3
(`<out>/_recorder.lock`). When the disk holding `--out` has less than `--min-free-gb` free
(default 20 GB), the recorder closes its files and exits with code 2, so it never fills a disk
that training also writes to. Every minute it rewrites `<out>/_status.json`: per feed, messages
by kind, the last message's time and its age in seconds, and the free disk space.

## Check a recording

```bash
python -m cda_rsi.live.recorder --summary data/raw            # fast: counts only
python -m cda_rsi.live.recorder --summary data/raw --check    # also rebuilds every book
```

The first table gives, per feed: files, size, messages, snapshots, disconnects, first and last
time, and the longest gap between messages. `--check` adds a second: resyncs, book gaps, the
seconds the book was unknown, books rebuilt, crossed books, trades, and Kraken's checksum
results (ok / bad). A healthy hour has a few gaps at most, seconds unknown, no crossed books,
and no bad checksums. Bad checksums on nearly every Kraken message mean the check itself is
wrong, not the data; report it.

## Use a recording

| For | Command |
|---|---|
| gym-CDA replay (`exogenous.replay.path`, a new `exo_replay` regime) | `python -m cda_rsi.market.convert recording data/raw OUT.csv --feed kraken.BTCUSD --interval 1 --levels 10` (any of `binance.*`, `coinbase.*`, `kraken.*`) |
| Phase 1b calibration | `python -m cda_rsi.calibrate stats --recording data/raw --feed kraken.BTCUSD ...` ([phase1b.md](phase1b.md)) |
| Phase 6 shadow runs | `python -m cda_rsi.live.shadow_run run ... --replay data/raw` ([phase6.md](phase6.md)) |

Bybit and OKX record but have no replay parser yet.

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
while logged out. On macOS use a launchd agent with `KeepAlive`.

## Run it on the Windows PC

The cloud environment cannot reach any exchange, so long recordings run on the PC. Keep the
recorder apart from the training runs: its own clone and its own small venv (it needs only
`numpy`, `scipy` and `websockets`, not gym-CDA or torch), so pulling or switching branches for
the recorder never touches the checkout or `.venv` a training run is using.

1. Install, once (PowerShell):

   ```powershell
   cd C:\Users\User\Documents\Code\GitHub\gym_CDA
   git clone https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction cda_rsi_rec
   cd cda_rsi_rec\packages\cda_rsi
   py -3.12 -m venv rec_venv
   rec_venv\Scripts\python -m pip install -e ".[live]"
   ```

2. A one-minute test, in the foreground:

   ```powershell
   rec_venv\Scripts\python -m cda_rsi.live.recorder --out C:\Users\User\cda_data\test --duration 60
   rec_venv\Scripts\python -m cda_rsi.live.recorder --summary C:\Users\User\cda_data\test --check
   ```

   Every feed should show thousands of messages, a few snapshots, no bad checksums. A feed with
   0 messages and many disconnects is blocked or its format changed; leave it out with `--feed`
   (for Binance, try `binance_vision:BTCUSDT`).

3. Run it for weeks. [scripts/windows/record.ps1](../scripts/windows/record.ps1) starts the
   recorder at below-normal priority (training keeps the CPU), restarts it 30 s after a crash,
   writes each start's log to `C:\Users\User\cda_data\recorder_logs\`, and stops for good on
   a full disk (2) or a second copy (3).
   [scripts/windows/register_recorder.ps1](../scripts/windows/register_recorder.ps1) registers
   it as a logon task (no time limit, one copy), so it comes back after a restart:

   ```powershell
   powershell -ExecutionPolicy Bypass -File scripts\windows\register_recorder.ps1 -Out C:\Users\User\cda_data\raw
   Start-ScheduledTask -TaskName "Order-book recorder"
   ```

   Pass `-Feed "binance:BTCUSDT,kraken:BTC/USD"` for fewer feeds, `-MinFreeGB 50` for a larger
   reserve. Stop it with `Stop-ScheduledTask -TaskName "Order-book recorder"` (everything
   flushed reads back); remove it with `Unregister-ScheduledTask`.

4. Keep the PC awake: Settings, System, Power, "When plugged in, put my device to sleep after:
   Never". A sleeping PC records nothing, and the gap shows as a disconnect. Windows Update
   restarts are covered by the logon task once someone logs in.

5. Check it: open `C:\Users\User\cda_data\raw\_status.json` (rewritten every minute;
   `seconds_since_last` should stay small for every feed), and run `--summary --check` on a
   day's folder now and then.

Six feeds take roughly 6 to 18 GB a month (the estimate above), and well under one CPU core.

### Status (2026-12-13)

Not yet run against a real exchange (the cloud cannot reach one, and the PC has not started it).
Huan's choice of 2026-12-11 for the first run: Coinbase and Kraken only, Binance left out (its
terms for users in Singapore), seven days, with the PC kept awake:

```powershell
powershell -ExecutionPolicy Bypass -File scripts\windows\register_recorder.ps1 -Out C:\Users\User\cda_data\raw `
    -Feed "coinbase:BTC-USD,coinbase:ETH-USD,kraken:BTC/USD,kraken:ETH/USD"
```

On 2026-12-12 Huan put real data aside for now, so the recorder waits for his go. The IBKR
recorder for futures and equities is a separate repository,
[orderflow_rec](https://github.com/ChuaCheowHuan/orderflow_rec), kept independent: it runs as
its own process against TWS, and cda_rsi installs it (the `orderflow` extra, pinned to a commit)
only to read the session folders it saves. `python -m cda_rsi.market.convert orderflow
SESSION_DIR OUT.csv` turns one symbol's day into gym-CDA's replay format through orderflow_rec's
own reader (`iter_book_states`), so its reconnect and dropped-edit rules apply unchanged: a book
is labelled at the end of its bucket, held while no edit arrives, and nothing is sampled from a
reset to the next book. A session still recording or with unrecovered crash journals is refused
unless `--allow-incomplete`. The calibration series from its trades (`calibrate/series.py`) is
not built yet.

## The source interface

[sources.py](../cda_rsi/live/sources.py) defines `MarketDataSource` (anything that yields
`RawMessage`s), `WebSocketSource` (a public feed from a `FeedSpec`) and `ReplaySource` (a
recording read back in order). The recorder, and later the adapter and shadow broker, read
only this interface; IBKR depth, when a subscription exists, is one more source.
