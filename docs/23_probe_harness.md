# 23. The probe: what has a network learned about the market?

The probe takes a network, freezes it, and tests how much about the market can be read from its internal numbers. It never uses the reward, so it works before any agent trades well. The code is in [`train/probe/`](../gym_continuousDoubleAuction_jax/train/probe/).

## 1. The question

> How much about the market does the network make **easy to read**?

```mermaid
flowchart LR
    C["Observations from<br/>recorded or random play"] --> E["Frozen network"]
    E --> Z["Its internal numbers"]
    C --> RAW["The observation itself"]
    Z --> F["Fit a linear model to<br/>something a few steps ahead"]
    RAW --> F
    F --> S["Score on episodes<br/>it was not fitted on"]
```

Comparing the trained network with the same network before training shows what training added.

## 2. Running it

```bash
python -m gym_continuousDoubleAuction_jax.train.probe
python -m gym_continuousDoubleAuction_jax.train.probe --parquet runs/episode_data/<run_id>
python -m gym_continuousDoubleAuction_jax.train.probe --checkpoint runs/results/<run_id>/checkpoints/iter_00012 --module-id policy_0
```

| Flag | Meaning |
| --- | --- |
| `--encoders` | untrained networks to include; only `mlp` exists, others are skipped with a message |
| `--checkpoint`, `--module-id`, `--trained-agents` | a trained network to include; its shape is read from the current config |
| `--targets`, `--horizons` | what to predict, and how many steps ahead |
| `--episodes`, `--steps`, `--agents`, `--seed` | size of the random play |
| `--parquet`, `--max-rows`, `--book-mode`, `--per-agent` | use an episode record instead |
| `--out` | also write the report to a file |
| `--log-level` | how much to log |

Defaults are in the `cda_probe` group of [`cli_defaults.json`](../config/cli_defaults.json): `num_episodes` 3, `max_step` 512, `num_agents` 4, `horizons` 1, 5 and 20, `module_id` `policy_0`, and `log_level` null, which keeps the program's own level.

## 3. Reading the report

The numbers below only show the layout.

```text
| target        | h | metric | rows | raw     | mlp     | policy_0@ckpt | best          |
|---------------|---|--------|------|---------|---------|---------------|---------------|
| spread_change | 1 | r2     | 2400 | +0.0071 | +0.0775 | +0.1457       | policy_0@ckpt |
| two_sided     | 1 | bal.ac | 2400 | +0.4994 | +0.9987 | +0.9981       | tie           |
```

**Compare along a row, never down a column.** Rows use different measures.

| Column | What it is |
| --- | --- |
| `raw` | the observation, untouched: the floor |
| `mlp` | the network before training |
| `<module>@ckpt` | the trained network |

Training taught the network the difference between the last two. Always show both: an untrained network already scores above `raw`.

`tie` means the best two are within 0.005, which is less than the change from one seed to another. `-` means too few rows to score. A target that cannot be scored at all is left out.

## 4. Why the model is linear

A network's internal numbers are worked out from the observation, so a powerful model could score equally well on both by redoing the network's work. A linear model can only use what is already laid out plainly. If it does better on the network than on the raw observation, the network has organised the information.

The fit is a ridge regression with one setting, chosen the same way for every column. There is nothing else to tune.

## 5. Splitting the data

```mermaid
flowchart LR
    C["Episodes"] --> G{"Three or more?"}
    G -->|yes| E["Whole episodes go to<br/>fitting, choosing or testing"]
    G -->|no| R["The first 60% of rows,<br/>the next 20%, the last 20%"]
```

Rows are **never shuffled**. Neighboring observations share three of their four frames, so shuffling would put near copies of the test rows into the fitting set. Whole episodes are better still, since each has its own opening price.

## 6. What it predicts

| Target | Meaning |
| --- | --- |
| `mid_return` | change of the log midpoint |
| `mid_moves` | whether the midpoint changes at all |
| `spread_change` | change of the spread |
| `imbalance_change` | change of the balance between bids and asks |
| `two_sided` | whether both sides have orders |
| `realized_vol` | how much the midpoint moved about; needs 2 steps or more |

Most are changes, because a level that barely moves can be predicted by anything. All are public facts about the market; an agent's own position is an input, not something to predict. A target never crosses from one episode into the next.

To add one, write a function in `targets.py` and mark it with `@register`.

## 7. The data

| Source | Use |
| --- | --- |
| Random play (default) | needs nothing, but a random market does not look like a trained one |
| An episode record (`--parquet`) | the better choice once a run exists |

- One agent's rows are kept per step. `--per-agent` keeps all of them, and such a set is **refused for scoring**, because "one row ahead" would no longer mean one step ahead.
- If that agent goes bankrupt, the rows continue with another. The targets are public, so they do not change.
- Some observation widths fit both book modes. `--book-mode` says which; without it such a file is refused.

## 8. What it does not say

A network that represents the market well is not yet a good trader. That takes a training comparison over several seeds ([18](18_configuration.md) §5.4). And a good score on random play is only that.

## 9. Files

| File | Content |
| --- | --- |
| `corpus.py` | the observations and where episodes begin |
| `targets.py` | what to predict |
| `features.py` | raw, untrained and trained numbers |
| `probe.py` | the fit, the split, the scores |
| `rank.py` | effective rank |
| `report.py`, `__main__.py` | the report and the command |

## 10. Effective rank

A second table says how many directions a network's internal numbers use: the fewest that hold 99% of their total size.

```text
feature set     rank   width    used
raw               98     233     42% *
mlp              112     256     44% *
```

A falling rank can mean that a network is losing its ability to learn. Compare it only with the same width, and with its own past. `*` means that the number of rows limits the figure.

**Measure it here, on fixed data, and not on training batches.** A trained agent visits fewer kinds of market, so the rank on its own batches falls even if the network does not change. In one measurement on the RLlib version it fell 24.6% on training batches, while on fixed data it stayed within 2.5% ([16](16_verification_log.md) §16.16).
