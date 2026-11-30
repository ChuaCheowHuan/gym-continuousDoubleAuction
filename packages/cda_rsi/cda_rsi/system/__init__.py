"""Phase 7: the trading system (plan §7 P7 and §11.7), on the IBKR paper account only.

- `ledger.py`: the account as the strategy sees it, rebuilt from the broker's fills and orders.
- `simbroker.py`: the `Broker` interface over a shadow broker, for dry runs on recordings.
- `service.py`: the strategy service: feed, frozen agent, adapter, risk manager (enforcing),
  broker, reconnects and reconciliation, conduct checks, the kill switch, a status file.
- `monitor.py`: P&L, positions, markouts, risk hits, feature drift against the training
  distribution, and alerts.
- `promotion.py`: the retraining gate: a new agent replaces the running one only after it
  passes V0 and V1 windows on data newer than itself, never on the running system's own P&L.
- `gonogo.py`: the go/no-go write-up, filled from a run's logs.

Nothing here trades real money: the IBKR connector refuses any account that is not a paper
account, and the service refuses a broker that does not say it is paper.
"""
