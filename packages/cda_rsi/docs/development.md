# Development

## Install

gym-CDA is not on PyPI. Python 3.12, CPU torch:

```bash
git clone https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction
python3.12 -m venv .venv && source .venv/bin/activate
pip install --extra-index-url https://download.pytorch.org/whl/cpu "torch>=2.13,<3"
pip install -r gym-continuousDoubleAuction/requirements.txt -e gym-continuousDoubleAuction
pip install -e 'cda_rsi[dev]'
```

## Test

```bash
python -m pytest -q          # about 20 s, no training
ruff format --check . && python -m pyflakes cda_rsi tests
```

`ruff format` over `cda_rsi/evaluator/` changes the evaluator's hashes: re-freeze after it
(`python -m cda_rsi.evaluator.freeze --approve`), or `test_shipped_evaluator_matches_its_freeze`
fails. `CDA_RSI_CHECKPOINT=<iter_n dir>` turns on the one test that scores a trained module.

| File | What it checks |
|---|---|
| `tests/test_evaluator.py` | The freeze (refuses a changed file, re-freeze), panel splits and seeds, the sealed test split and its log, every scripted policy acting validly and repeating under a seed, idle scoring exactly 0, parallel equal to serial, invariant hits rejecting a candidate, liquidation value against a known book, Nash averaging on rock-paper-scissors and on a dominated policy |
| `tests/test_noise_floor.py` | Power and Holm against textbook values, `accept`, the noise-floor report on known numbers, the training command |
| `tests/test_recorder.py` | The recorder against a local WebSocket server: raw bytes stored, snapshot and connect events, reconnect after failure, hourly files, a flushed file readable before close, a cut last line skipped, the summary, every feed spec |

## Layout

```
cda_rsi/
  evaluator/        frozen: hashed in FROZEN.sha256 (docs/evaluator.md)
    panel.json      protocol, opponents, regimes, snapshots, each in a split
    opponents.py    scripted policies and the trained-module seat
    play.py         one episode: invariants, liquidation value
    score.py        a candidate against the panel
    crossplay.py    matrix, mean and Nash ratings, cycles
    stats.py        acceptance test, Holm, power
    freeze.py       the hashes
  noise_floor.py    seed noise floor: train, score, report (docs/phase0.md)
  live/             recorder and market-data sources (docs/recorder.md)
```
