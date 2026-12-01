# Phase 7: the trading system

Plan §7 P7 and §11.7: turn the best frozen agent into a system that runs on its own, on the
IBKR paper account. Nothing here trades real money: the IBKR connector refuses any account that
is not a paper account (`DU...`), and the service refuses again at start. A real-money step
would need a new plan and Huan's approval, but no redesign.

Status, 2026-11-30: **built and unit-tested** with a fake broker and dry runs on synthetic
recordings. It has not run on the paper account (that needs IB Gateway on Huan's machine) and
no agent has been promoted (that needs V0 and V1 windows, Phase 6).

## Pieces (`cda_rsi/system/`)

| File | Job |
|---|---|
| `service.py` | The strategy service: feed, agent, adapter, risk manager in `enforce` mode, broker. Decides on a fixed clock; sends allowed intents (a modify is a cancel and a new order); cancels everything on a feed gap, on the kill switch and at stop; reconnects and reconciles (orders the broker has that the service did not place are cancelled); trips the kill switch on conduct flags or too many reconnects in a day; writes `status.json` |
| `ledger.py` | The account as the strategy sees it, rebuilt from the broker's fills and open orders. The broker's position is the truth: a difference raises a critical alert and is adopted |
| `simbroker.py` | The `Broker` interface over the Phase 6 shadow broker, for dry runs on recordings with the same code path |
| `monitor.py` | P&L, positions, drawdown, markouts, risk-limit hits, a stale feed, and feature drift: live observations against a reference drawn from gym-CDA (`drift-ref`). Alerts go to `alerts.jsonl`, stderr, and an optional local command |
| `promotion.py` | The retraining gate. A new agent replaces the running one only if it passed a V0 and a V1 window that started after it was trained, its module hash matches the registered one, it beat the running agent in every V1 window they shared, and a person approves. V2 and P7 results (the running system's own P&L) are never evidence. `retrain-plan` prints one cycle's commands |
| `gonogo.py`, `go_no_go_template.md` | The go/no-go write-up, filled from a run's logs; the decision and incident explanations are left for a person. Any failed automatic check makes the automatic verdict NO-GO |

The run's state directory holds `active.json` (the running agent), `promotions.jsonl`,
`status.json`, `service.jsonl` (every order action), `navs.jsonl`, `fills.jsonl`,
`alerts.jsonl`, `risk.json` (the kill switch survives restarts) and the `KILL` file.

## Commands

`python -m cda_rsi.phase7` (or `cda-rsi-phase7`): `run`, `status`, `kill`, `reset-kill`,
`drift-ref`, `promote check|bootstrap|apply`, `retrain-plan`, `gonogo`. The config file format
is in the module docstring of `cda_rsi/phase7.py`. The day-to-day procedure is the
[runbook](runbook.md).

## The Phase 5c overlay

`phase7 promote ... --overlay phi.json` promotes an agent with its Phase 5c φ
([phase5c.md](phase5c.md)). The gate then counts only windows that ran the agent with that φ,
the service applies the overlay to every action, and the risk manager takes the tighter of the
configured limits and φ's (`overlay.risk_limits`).

## Known limits

- One instrument, one agent per service. Run two services with two state directories and two
  IBKR client ids for more.
- The live loop handles the feed and the broker in one process; `ib_async` calls are
  synchronous from the service's point of view, so a slow broker call delays decisions. The
  latency is visible in `service.jsonl` timestamps.
- Conduct is checked on the whole recent order log; a market maker that requotes very often can
  trip the cancel-rate flag. Tune `service.conduct` in the config, and record why.
- A promotion takes effect at the next restart, by design (stop, promote, start).
