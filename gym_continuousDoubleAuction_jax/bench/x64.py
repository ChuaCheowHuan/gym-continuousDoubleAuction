"""What does 64-bit money cost? (docs/34_port_build_record.md, decision 2)

The money arrays are int64, so JAX's 64-bit mode must be on. This times the operation the ledger
repeats on every fill: settle each fill into its seat's cash and position, charge a fee, in a
`lax.scan` over many markets. `--width 32` is the float32/int32 baseline of the present market;
`--width 64` is int64 money with the fee in integers.

    python gym_continuousDoubleAuction_jax/bench/x64.py --width 32
    python gym_continuousDoubleAuction_jax/bench/x64.py --width 64

Run it as a script, not by importing the package: the package turns 64-bit mode on at import.
"""

import argparse
import json
import time


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--width", type=int, choices=(32, 64), required=True)
    ap.add_argument("--markets", type=int, default=4096)
    ap.add_argument("--seats", type=int, default=8)
    ap.add_argument("--fills", type=int, default=16)
    ap.add_argument("--steps", type=int, default=1024)
    ap.add_argument("--repeats", type=int, default=21)
    args = ap.parse_args()

    import jax

    jax.config.update("jax_enable_x64", args.width == 64)
    import jax.numpy as jnp

    int_t = jnp.int64 if args.width == 64 else jnp.int32
    money_t = jnp.int64 if args.width == 64 else jnp.float32
    unit = 10**8 if args.width == 64 else 1
    rate = 25_000 if args.width == 64 else 0.0025  # 2.5 bps: 2.5 x 10^4 units, or the fraction

    def settle_market(cash, pos, owner, qty, price):
        notional = qty * price
        fee = notional * rate if args.width == 64 else notional * rate
        gross = notional * unit
        cash = cash.at[owner].add((-gross - fee).astype(money_t))
        pos = pos.at[owner].add(qty)
        return cash, pos

    @jax.jit
    def run(cash, pos, owner, qty, price):
        def step(carry, xs):
            c, p = carry
            c, p = jax.vmap(settle_market)(c, p, *xs)
            return (c, p), None

        (c, p), _ = jax.lax.scan(step, (cash, pos), (owner, qty, price))
        return c.sum() + p.sum()

    key = jax.random.PRNGKey(0)
    shape = (args.steps, args.markets, args.fills)
    owner = jax.random.randint(key, shape, 0, args.seats).astype(jnp.int32)
    qty = jax.random.randint(key, shape, 1, 20).astype(int_t)
    price = jax.random.randint(key, shape, 990, 1010).astype(int_t)
    cash = jnp.zeros((args.markets, args.seats), money_t)
    pos = jnp.zeros((args.markets, args.seats), int_t)

    run(cash, pos, owner, qty, price).block_until_ready()  # compile
    times = []
    for _ in range(args.repeats):
        t = time.perf_counter()
        run(cash, pos, owner, qty, price).block_until_ready()
        times.append(time.perf_counter() - t)
    times.sort()
    best, median = times[0], times[len(times) // 2]
    print(
        json.dumps(
            {
                "device": str(jax.devices()[0]),
                "width": args.width,
                "markets": args.markets,
                "fills_per_step": args.fills,
                "steps": args.steps,
                "best_seconds": round(best, 5),
                "median_seconds": round(median, 5),
                "market_steps_per_second_median": round(args.markets * args.steps / median),
            }
        )
    )


if __name__ == "__main__":
    main()
