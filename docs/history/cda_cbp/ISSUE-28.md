# cda_cbp#28: cbp_saturated_unit_frac counts GELU units as saturated; the 0.9 cutoff only means saturation for tanh

- Kind: issue
- State: closed (completed)
- Author: ChuaCheowHuan
- Opened: 2026-11-08T10:59:13Z
- Closed: 2026-11-09T04:29:58Z
- Labels: bug, S4-minor, agent
- Original: https://github.com/ChuaCheowHuan/cda_cbp/issues/28

## Description

## Problem

`plasticity_metrics` (`cda_cbp/cbp.py`) reports `saturated_unit_frac` as the fraction of units with batch-mean `|h| > 0.9`, for every layer. That cutoff is the tanh failure (arXiv Appendix G): past 0.9 tanh's gradient vanishes. The `transformer` and `moe_transformer` encoders' replaceable layers are all GELU feed-forward blocks (`blocks.*.ff.0`, `experts.*.0`), and GELU is unbounded with a gradient near 1 for large inputs, so a healthy, strongly active GELU unit is counted as saturated. `_cbp_log` reduces this metric with **max** across layers, so one such layer sets the module's value.

`docs/metrics.md` says the metric is "specific to tanh", but nothing stops it being logged, and read, for the GELU encoders.

## Reproduction

```
tanh(2) = 0.964, grad = 0.071
gelu(2) = 1.954, grad = 1.085
GELU layer with h = gelu(2) for every unit: saturated_unit_frac = 1.0
```

Layer kinds from `find_replaceable_layers`: `transformer` 4 layers, all GELU; `moe_transformer` 16, all GELU; `mlp` tanh.

How often a real transformer run crosses 0.9 has not been measured; the definition is wrong for these layers either way.

## Suggested fix

Compute it only for bounded activations (`nn.Tanh`, `nn.Sigmoid`, with the cutoff scaled to the range), and leave it out of the per-layer metrics otherwise, so the module value is the max over the layers where it means something. Note the change in `docs/metrics.md`.

## Discussion

### Comment by ChuaCheowHuan, 2026-11-09T04:29:58Z

Fixed on main in ccc39b1: saturation is measured only for bounded activations (tanh/sigmoid); GELU and ReLU layers omit the metric. Tests cover both paths.
