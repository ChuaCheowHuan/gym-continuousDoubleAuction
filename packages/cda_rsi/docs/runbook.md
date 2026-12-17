# Runbook: the paper-trading system

For Huan's machine, which runs IB Gateway (paper login) and can reach the exchange feeds.
Everything here is the IBKR **paper** account; the software refuses any other.

## Setup, once

```bash
pip install -e '.[live,ibkr]'
python -m cda_rsi.phase7 drift-ref --out runs/p7/reference.json      # the training distribution
cp docs/system.example.json runs/p7/system.json                       # then edit: contract, limits
```

IB Gateway: paper login, API enabled, socket port 4002, "Read-Only API" off, trusted IP
127.0.0.1. Credentials stay in IB Gateway; nothing in the repository holds them.

Run the V2 plumbing check before the first start and after any IB Gateway upgrade:

```bash
python -m cda_rsi.live.paper_check --contract '<the contract JSON>' --price <near the market>
```

## Choosing the agent

Only through the gate (docs/phase7.md). The first agent:

```bash
python -m cda_rsi.phase7 promote check --name a --checkpoint CK --module policy_0 \
    --trained-utc <when it was trained> --reports runs/p6 --state-dir runs/p7
python -m cda_rsi.phase7 promote bootstrap ... --approved-by Huan
```

Later agents: `promote check`, then `promote apply --approved-by Huan`, then restart.

## Start

```bash
python -m cda_rsi.phase7 run --config runs/p7/system.json --replay data/recordings   # dry run first
python -m cda_rsi.phase7 run --config runs/p7/system.json                            # paper
```

At start the service cancels any order left from before and says so in an alert.

## Stop

`Ctrl-C` (or SIGTERM): it cancels every open order and disconnects. Positions stay open; close
them in TWS if the day is over.

## Kill switch

```bash
python -m cda_rsi.phase7 kill --state-dir runs/p7 --reason "<why>"
```

At its next decision the service cancels everything and stops sending orders, but keeps
monitoring. It trips by itself on the daily-loss limit, on conduct flags and on too many
reconnects in a day. It survives a restart. To clear it, after the checks below:

```bash
python -m cda_rsi.phase7 reset-kill --state-dir runs/p7 --confirm
```

## Restart after a disconnect

The service reconnects by itself and reconciles. If it gave up (kill switch, "reconnects"):

1. Is IB Gateway logged in? (It logs out daily; set auto-restart.)
2. `python -m cda_rsi.phase7 status --state-dir runs/p7`: is the position what TWS shows?
3. Any open orders in TWS that the service did not place? Cancel them.
4. `reset-kill --confirm`, then start.

## Every day

- `status`: connected, not killed, position within limits, drawdown.
- `alerts.jsonl`: every critical alert explained (write it in the go/no-go §6).
- Drift share: if it stays above the alert level, the market is outside what the agent learned.
  That is a reason to stop and retrain, not to tune limits.
- Markouts: a 10 s markout that is persistently negative means the agent is being picked off.

## Every week

```bash
python -m cda_rsi.phase7 gonogo --state-dir runs/p7 --out runs/p7/go_no_go-<date>.md
```

Fill §5 and §6 and keep the file.
