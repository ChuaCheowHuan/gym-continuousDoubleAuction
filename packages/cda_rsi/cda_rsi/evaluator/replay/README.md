# Evaluator replay data

`btc_hyperliquid_2026-02-15_5m.csv` is `cda_rsi/market/samples/hyperliquid_BTC_2026-02-15_5m.csv`
(64 five-minute bars of Imbalance Labs' 10-level Hyperliquid BTC depth, from the Hugging Face
dataset `AdamAtractor/Crypto-L2-Orderbook-Depth-24-Instruments`, CC-BY-4.0) converted to
gym-CDA's replay format:

    python -m cda_rsi.market.convert imbalance \
        cda_rsi/market/samples/hyperliquid_BTC_2026-02-15_5m.csv \
        cda_rsi/evaluator/replay/btc_hyperliquid_2026-02-15_5m.csv --levels 10 --tick 1

The panel's `exo_replay_btc` regime pins its SHA-256 (`replay_sha256`), and `panel.env_for`
refuses a file that differs. Replacing it (a longer file, or a recording of your own) is an
evaluator change: update the pin and re-freeze after review.
