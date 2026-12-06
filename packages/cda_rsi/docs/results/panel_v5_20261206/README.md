# Panel version 5, 2026-12-06 (cloud)

How the dial markets were chosen, and the calibration of the frozen panel.

| File | What |
|---|---|
| `dial_sweep.py`, `dial_8ep.json`, `dial_sweep.md` | Scratch, unfrozen, before panel v5: 14 settings of the exogenous market (informed traders' lag and signal noise, the fundamental's size, no informed trader), scripted seats only, 4 validation opponents x 8 episodes. The oracle earns +0.006% to +0.013% in version 4's market, +0.22% at lag 4 with four times the movement, +0.5% at lag 16. `large_print` never beats passive at p < 0.05 |
| `predict_check.py`, `predict_check.json`, `predict_check.md` | Scratch, unfrozen: the ridge mispricing model fitted in three markets (64 episodes each) and the `predictor` seat scored there. Held-out R² 0.43 / 0.28 / 0.09; predictor +0.004% (n.s.) in version 4's market, +0.12% (p 0.006) at lag 4 x4 |
| `model.json`, `tune_predictor.json` | `python -m cda_rsi.baseline dataset --seeds 64`, `fit`, `tune --kind predictor`, in `dial_settlement` under panel v5. Held-out R² 0.279; tuned on the dataset's validation seeds (never panel cells): 5 contracts, threshold 2 ticks, +0.138%. The warm-start and calibration rule |
| `baselines.json` | passive and random under digest `25f2d3f7` |
| `calibration.json` | `sanity_gate calibrate --baseline predictor --model model.json --params '{"contracts": 5, "threshold": 2.0}'`: CALIBRATED |
| `calibration_mm_tight.json` | `sanity_gate calibrate --rule mm_tight`: also CALIBRATED |
| `score_oracle.json` | The oracle (6 contracts, threshold 1) under `25f2d3f7` |

The scratch files ran on panel version 4's protocol with its validation regimes replaced, at the
same digest's protocol keys; their regime names differ from version 5's, so their cell seeds do too.
