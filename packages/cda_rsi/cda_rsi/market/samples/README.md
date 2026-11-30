# Bundled market data

`hyperliquid_BTC_2026-02-15_5m.csv` holds the first 64 rows (2026-02-15 00:00 to 05:15 UTC, in five-minute bars) of
`BTC_sample_7d.csv` from the Hugging Face dataset
[AdamAtractor/Crypto-L2-Orderbook-Depth-24-Instruments](https://huggingface.co/datasets/AdamAtractor/Crypto-L2-Orderbook-Depth-24-Instruments).
It is Imbalance Labs' 10-level Hyperliquid BTC-USDT perpetual depth, licensed CC-BY-4.0, and is
unchanged here. Each row gives the mid plus, for each side and level, the cumulative volume and
the distance from the mid in basis points. `cda_rsi.market.convert imbalance` turns it into
gym-CDA's replay format.

The full seven-day file for any of the 24 instruments is free on the same dataset page. A
recording from `cda-rsi-record` converts with `cda_rsi.market.convert binance`.
