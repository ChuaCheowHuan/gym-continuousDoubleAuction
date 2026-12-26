# gym_continuousDoubleAuction_jax

The package: the exchange and its environment (`envs/`), self-play training (`train/`), charts (`visualize/`) and speed measurements (`bench/`), all in JAX.

The documentation is in [`docs/`](../docs/) at the repository root. Start with [getting started](../docs/00_getting_started.md), or use the [map](../docs/map.md) to find the page for a file.

```bash
python -m pytest gym_continuousDoubleAuction_jax/test -q     # from the repository root
```

Importing the package turns on JAX's 64-bit mode for the whole process, because money is stored as `int64`. Do not import it beside code that relies on 32-bit defaults.
